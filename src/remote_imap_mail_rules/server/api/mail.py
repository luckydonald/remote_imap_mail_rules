"""Mail browsing, mounted at `/api/mail`. The folder is a query parameter, since folder names contain the delimiter.
It is passed through `resolve_folder`, so a name written like in a rule (`Boxed In/Updates`) works on servers with an `INBOX.` namespace.

Reading is read-only (`EXAMINE`, `BODY.PEEK`). The two write routes (`/flags`, `/move`) only work with `ACTIONS_ENABLED`."""

from typing import Literal
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import mail_events
from ...db.models import EventKind, MailEvent
from ...imap.client import ImapClient, ImapError
from ...imap.models import FolderCounts, FolderInfo
from ...mail import Mail
from ..html_sanitize import sanitize_html
from ..imap_session import imap_session
from ..mail_view import DetailOut, FolderOut, PageOut, addresses, attachment_out, detail_fields, folder_out, summary_fields, summary_out
from ..settings import ServerSettings
from .accounts import get_session

router = APIRouter()

MAX_PAGE = 200
MAX_SEARCHED = 50  # mails one verify request looks for in other folders
USER_FLAGS = {"\\Seen", "\\Flagged", "\\Answered"}  # what the mail view may change
INLINE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp", "application/pdf"}


async def fetch_or_none(client: ImapClient, account_id: UUID, folder: str, uid: int) -> Mail | None:
    """The mail, or `None` if it is not there. A server that answers a fetch of an expunged UID with `NO` counts as not there when a search agrees."""
    try:
        return await client.fetch_message(account_id, folder, uid)
    except ImapError as e:
        if await client.search_uids("UID", str(uid)):  # a failing search is a real server failure too
            raise e
        # end if
        return None
    # end try
# end def


async def find_elsewhere(client: ImapClient, folders: list[FolderInfo], folder: str, message_id: str) -> list[tuple[str, int, int | None]]:
    """Where else a mail with this `Message-ID` is: `(folder, uid, uidvalidity)` per folder that has it. A folder that cannot be searched is skipped."""
    hits: list[tuple[str, int, int | None]] = []
    for info in folders:
        if info.selectable and info.name != folder:
            try:
                found = await client.find_message_id(info.name, message_id)
            except ImapError:
                continue
            # end try
            if found is not None:
                hits.append((info.name, found, client.state.uidvalidity if client.state is not None else None))
            # end if
        # end if
    # end for
    return hits
# end def


async def unsearched_gone(session: AsyncSession, account_id: UUID, folder: str, uid: int) -> MailEvent | None:
    """The `gone` entry of a mail the other folders were not yet looked at for."""
    gone = next((event for event in await mail_events.list_events(session, account_id, folder, uid) if mail_events.is_gone(event)), None)
    if gone is None or "moved_to" in gone.detail or "searched" in gone.detail:
        return None
    # end if
    return gone
# end def


def note_search(gone: MailEvent, account_id: UUID, hits: list[tuple[str, int, int | None]]) -> None:
    """Written either way, so the folders are searched once per mail; a single hit is the move, several are ambiguous (copies)."""
    moved_to = {"moved_to": {"account_id": str(account_id), "folder": hits[0][0], "uid": hits[0][1]}} if len(hits) == 1 else {}
    gone.detail = {**gone.detail, "searched": True, **moved_to}
# end def


async def search_moved(client: ImapClient, session: AsyncSession, account_id: UUID, folder: str, uid: int) -> None:
    """For a `gone` mail that no watcher saw arrive anywhere: looks for its `Message-ID` in the other folders and writes the one hit as `moved_to`."""
    gone = await unsearched_gone(session, account_id, folder, uid)
    if gone is None or not gone.message_id:
        return
    # end if
    await session.commit()  # no transaction stays open while the mail server is asked
    note_search(gone, account_id, await find_elsewhere(client, await client.list_folders(), folder, gone.message_id))
    await session.flush()
# end def


async def not_found(client: ImapClient, session: AsyncSession, account_id: UUID, folder: str, uid: int) -> HTTPException:
    """404, with `detail` `{status: "moved", account_id, folder, uid}` or `{status: "gone"}` when the log knows what became of the mail."""
    fate = await mail_events.find_fate(session, account_id, folder, uid)
    if fate is not None and fate.status == "gone":
        await search_moved(client, session, account_id, folder, uid)
        fate = await mail_events.find_fate(session, account_id, folder, uid)
    # end if
    await session.commit()  # the exception below would otherwise roll back what the search wrote
    if fate is None:
        return HTTPException(status_code=404, detail="No such message.")
    # end if
    return HTTPException(
        status_code=404,
        detail={"status": fate.status, "account_id": str(fate.account_id) if fate.account_id else None, "folder": fate.folder, "uid": fate.uid},
    )
# end def


class CachedMailIn(BaseModel):
    uid: int = Field(ge=1)
    message_id: str | None = Field(default=None, max_length=998, pattern=r"^[^\r\n\x00]*$")  # goes into an IMAP command
# end class


class CachedFolderIn(BaseModel):
    folder: str
    uidvalidity: int | None = None
    mails: list[CachedMailIn]
# end class


class VerifyIn(BaseModel):
    folders: list[CachedFolderIn]
# end class


class MovedToOut(BaseModel):
    account_id: UUID
    folder: str
    uid: int | None = None
    uidvalidity: int | None = None
# end class


class MissingOut(BaseModel):
    uid: int
    status: Literal["moved", "gone"]
    to: MovedToOut | None = None
# end class


class VerifiedFolderOut(BaseModel):
    folder: str
    uidvalidity: int | None = None
    reset: bool = False
    missing: list[MissingOut] = []
# end class


class VerifyOut(BaseModel):
    folders: list[VerifiedFolderOut]
# end class


@router.post("/accounts/{account_id}/verify")
async def verify_cached(request: Request, account_id: UUID, body: VerifyIn, session: AsyncSession = Depends(get_session)) -> VerifyOut:
    """Which of the mails a browser cached are not in their folder any more, and where they went. Read-only on the mail server, one connection.

    The log is asked first; a mail it has no new place for is looked for by its `Message-ID`, at most `MAX_SEARCHED` per request.
    """
    results: list[VerifiedFolderOut] = []
    searched = 0
    async with imap_session(request, session, account_id) as client:
        folders = await client.list_folders()
        selectable = {info.name for info in folders if info.selectable}
        for entry in body.folders:
            name = await client.resolve_folder(entry.folder)
            present: set[int] = set()
            uidvalidity: int | None = None
            if name in selectable:
                present = set(await client.list_uids(name))
                uidvalidity = client.state.uidvalidity if client.state is not None else None
            # end if
            result = VerifiedFolderOut(folder=entry.folder, uidvalidity=uidvalidity)
            results.append(result)
            if uidvalidity is not None and entry.uidvalidity is not None and uidvalidity != entry.uidvalidity:
                result.reset = True  # every UID means something else now
                continue
            # end if
            for mail in entry.mails:
                if mail.uid in present:
                    continue
                # end if
                fate = await mail_events.find_fate(session, account_id, name, mail.uid)
                gone = await unsearched_gone(session, account_id, name, mail.uid)
                await session.commit()  # no transaction stays open while the mail server is asked
                to = (
                    MovedToOut(account_id=fate.account_id or account_id, folder=fate.folder, uid=fate.uid)
                    if fate is not None and fate.status == "moved" and fate.folder is not None
                    else None
                )
                message_id = mail.message_id or (gone.message_id if gone is not None else None)
                already_searched = fate is not None and fate.status == "gone" and gone is None
                if (to is None or to.uid is None) and message_id and not already_searched and searched < MAX_SEARCHED:
                    searched += 1
                    hits = await find_elsewhere(client, folders, name, message_id)
                    if len(hits) == 1:
                        folder, uid, validity = hits[0]
                        to = MovedToOut(account_id=account_id, folder=folder, uid=uid, uidvalidity=validity)
                    # end if
                    if gone is not None:
                        note_search(gone, account_id, hits)
                        await session.commit()
                    # end if
                # end if
                result.missing.append(MissingOut(uid=mail.uid, status="moved" if to is not None else "gone", to=to))
            # end for
        # end for
    # end with
    return VerifyOut(folders=results)
# end def


@router.get("/accounts/{account_id}/folders")
async def list_folders(request: Request, account_id: UUID, session: AsyncSession = Depends(get_session)) -> list[FolderOut]:
    async with imap_session(request, session, account_id) as client:
        folders: list[FolderOut] = []
        for info in await client.list_folders():
            counts: FolderCounts | None = None
            if info.selectable:
                try:
                    counts = await client.folder_counts(info.name)
                except ImapError:
                    counts = None  # a folder that cannot be asked is still shown
                # end try
            # end if
            folders.append(folder_out(info, counts))
        # end for
        return folders
    # end with
# end def


@router.get("/accounts/{account_id}/messages")
async def list_messages(
    request: Request,
    account_id: UUID,
    folder: str = "INBOX",
    before_uid: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=MAX_PAGE),
    session: AsyncSession = Depends(get_session),
) -> PageOut:
    """Newest first. Pass the `next_before_uid` of the previous page to get the next one."""
    async with imap_session(request, session, account_id) as client:
        folder = await client.resolve_folder(folder)
        mails, total = await client.list_page(account_id, folder, limit, before_uid)
    # end with
    last = mails[-1].uid if len(mails) == limit else None
    return PageOut(
        messages=[summary_out(mail) for mail in mails], total=total, next_before_uid=last, uidvalidity=mails[0].uidvalidity if mails else None
    )
# end def


@router.get("/accounts/{account_id}/messages/{uid}")
async def get_message(
    request: Request,
    account_id: UUID,
    uid: int,
    folder: str = "INBOX",
    remote_images: bool = False,
    styles: bool = False,
    session: AsyncSession = Depends(get_session),
) -> DetailOut:
    """`remote_images` and `styles` let the HTML load remote images and keep its CSS, both are left out by default."""
    async with imap_session(request, session, account_id) as client:
        folder = await client.resolve_folder(folder)
        mail = await fetch_or_none(client, account_id, folder, uid)
        if mail is None:
            raise await not_found(client, session, account_id, folder, uid)
        # end if
        bodies = await mail.load_bodies()
    # end with
    attachments = [attachment_out(account_id, mail, attachment) for attachment in mail.attachments if attachment.part]
    by_content_id = {attachment.content_id.lower(): attachment.url for attachment in attachments if attachment.content_id}
    sanitized = (
        sanitize_html(bodies.html, lambda content_id: by_content_id.get(content_id.lower()), allow_remote=remote_images, allow_styles=styles)
        if bodies.html
        else None
    )
    return DetailOut(
        **summary_fields(mail),  # type: ignore[arg-type]
        **detail_fields(mail),  # type: ignore[arg-type]
        to=addresses(mail, "To"),
        cc=addresses(mail, "Cc"),
        reply_to=addresses(mail, "Reply-To"),
        message_id=str(mail.headers["Message-ID"]) if mail.headers.get("Message-ID") else None,
        text=bodies.text,
        html=sanitized.html if sanitized else None,
        blocked_images=sanitized.blocked_images if sanitized else [],
        broken_embeds=sanitized.broken_embeds if sanitized else [],
        styles_blocked=sanitized.styles_blocked if sanitized else False,
        remote_images_allowed=remote_images,
        styles_allowed=styles,
        attachments=attachments,
    )
# end def


@router.get("/accounts/{account_id}/messages/{uid}/parts/{part}")
async def get_part(
    request: Request, account_id: UUID, uid: int, part: str, folder: str = "INBOX", session: AsyncSession = Depends(get_session)
) -> Response:
    """An attachment or inline image. Anything that a browser could run is forced to download and sandboxed."""
    async with imap_session(request, session, account_id) as client:
        folder = await client.resolve_folder(folder)
        found = await client.fetch_part(folder, uid, part)
        if found is None:
            raise await not_found(client, session, account_id, folder, uid)
        # end if
    # end with
    info, data = found
    disposition = "inline" if info.mime_type in INLINE_TYPES else "attachment"
    filename = quote(info.filename or f"part-{part}")
    return Response(
        content=data,
        media_type=info.mime_type,
        headers={
            "Content-Disposition": f"{disposition}; filename*=UTF-8''{filename}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox; default-src 'none'",
            "Cache-Control": "private, max-age=3600",
        },
    )
# end def


class FlagsIn(BaseModel):
    add: list[str] = []
    remove: list[str] = []
# end class


class MoveIn(BaseModel):
    folder: str
# end class


class MoveOut(BaseModel):
    folder: str
    uid: int | None = None
# end class


def require_actions(request: Request) -> None:
    settings: ServerSettings = request.app.state.settings
    if not settings.actions_enabled:
        raise HTTPException(status_code=409, detail="actions_disabled")
    # end if
# end def


@router.post("/accounts/{account_id}/messages/{uid}/flags", status_code=204)
async def post_flags(
    request: Request, account_id: UUID, uid: int, body: FlagsIn, folder: str = "INBOX", session: AsyncSession = Depends(get_session)
) -> Response:
    """Sets or clears `\\Seen`, `\\Flagged` and `\\Answered`, nothing else."""
    require_actions(request)
    unknown = [flag for flag in (*body.add, *body.remove) if flag not in USER_FLAGS]
    if unknown:
        raise HTTPException(status_code=422, detail=f"Flags not allowed: {', '.join(unknown)}")
    # end if
    async with imap_session(request, session, account_id) as client:
        folder = await client.resolve_folder(folder)
        await client.store_flags(folder, uid, add=tuple(body.add), remove=tuple(body.remove))
    # end with
    return Response(status_code=204)
# end def


@router.post("/accounts/{account_id}/messages/{uid}/move")
async def post_move(
    request: Request, account_id: UUID, uid: int, body: MoveIn, folder: str = "INBOX", session: AsyncSession = Depends(get_session)
) -> MoveOut:
    """Moves the mail to another folder of the same account."""
    require_actions(request)
    if body.folder == folder:
        raise HTTPException(status_code=422, detail="The mail is in that folder already.")
    # end if
    async with imap_session(request, session, account_id) as client:
        folder = await client.resolve_folder(folder)
        moved = await client.move(folder, uid, body.folder)
        await mail_events.record_event(
            session, account_id, folder, uid, EventKind.user_action,
            detail={"type": "gone", "moved_to": {"account_id": str(account_id), "folder": moved.folder, "uid": moved.uid}},
        )  # so it reads as a move, the watcher's own `gone` for it is skipped
    # end with
    return MoveOut(folder=moved.folder, uid=moved.uid)
# end def
