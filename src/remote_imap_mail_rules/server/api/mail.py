"""Mail browsing, mounted at `/api/mail`. The folder is a query parameter, since folder names contain the delimiter.
It is passed through `resolve_folder`, so a name written like in a rule (`Boxed In/Updates`) works on servers with an `INBOX.` namespace.

Reading is read-only (`EXAMINE`, `BODY.PEEK`). The two write routes (`/flags`, `/move`) only work with `ACTIONS_ENABLED`."""

from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import mail_events
from ...db.models import EventKind
from ...imap.client import ImapClient, ImapError
from ...imap.models import FolderCounts
from ...mail import Mail
from ..html_sanitize import sanitize_html
from ..imap_session import imap_session
from ..mail_view import DetailOut, FolderOut, PageOut, addresses, attachment_out, detail_fields, folder_out, summary_fields, summary_out
from ..settings import ServerSettings
from .accounts import get_session

router = APIRouter()

MAX_PAGE = 200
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


async def search_moved(client: ImapClient, session: AsyncSession, account_id: UUID, folder: str, uid: int) -> None:
    """For a `gone` mail that no watcher saw arrive anywhere: looks for its `Message-ID` in the other folders and writes the one hit as `moved_to`."""
    gone = next((event for event in await mail_events.list_events(session, account_id, folder, uid) if mail_events.is_gone(event)), None)
    if gone is None or not gone.message_id or "moved_to" in gone.detail or "searched" in gone.detail:
        return
    # end if
    hits: list[tuple[str, int]] = []
    for info in await client.list_folders():
        if info.selectable and info.name != folder:
            found = await client.find_message_id(info.name, gone.message_id)
            if found is not None:
                hits.append((info.name, found))
            # end if
        # end if
    # end for
    # Written either way, so the folders are searched once per mail; a single hit is the move, several are ambiguous (copies).
    gone.detail = {**gone.detail, "searched": True, **({"moved_to": {"account_id": str(account_id), "folder": hits[0][0], "uid": hits[0][1]}} if len(hits) == 1 else {})}
    await session.flush()
# end def


async def not_found(client: ImapClient, session: AsyncSession, account_id: UUID, folder: str, uid: int) -> HTTPException:
    """404, with `detail` `{status: "moved", account_id, folder, uid}` or `{status: "gone"}` when the log knows what became of the mail."""
    fate = await mail_events.find_fate(session, account_id, folder, uid)
    if fate is not None and fate.status == "gone":
        await search_moved(client, session, account_id, folder, uid)
        fate = await mail_events.find_fate(session, account_id, folder, uid)
    # end if
    if fate is None:
        return HTTPException(status_code=404, detail="No such message.")
    # end if
    return HTTPException(
        status_code=404,
        detail={"status": fate.status, "account_id": str(fate.account_id) if fate.account_id else None, "folder": fate.folder, "uid": fate.uid},
    )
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
