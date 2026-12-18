"""Repository of the action log per mail."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import Select, String, cast, delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from .models import EventKind, MailEvent


async def record_event(
    session: AsyncSession,
    account_id: UUID,
    folder: str,
    uid: int,
    kind: EventKind,
    *,
    uidvalidity: int | None = None,
    message_id: str | None = None,
    rule_name: str | None = None,
    detail: dict[str, Any] | None = None,
) -> MailEvent:
    event = MailEvent(
        account_id=account_id,
        folder=folder,
        uid=uid,
        kind=kind.value,
        uidvalidity=uidvalidity,
        message_id=message_id,
        rule_name=rule_name,
        detail=detail or {},
    )
    session.add(event)
    await session.flush()
    return event
# end def


async def list_events(session: AsyncSession, account_id: UUID, folder: str, uid: int) -> list[MailEvent]:
    """The log of one mail, oldest first."""
    query = (
        select(MailEvent)
        .where(MailEvent.account_id == account_id, MailEvent.folder == folder, MailEvent.uid == uid)
        .order_by(MailEvent.created_at, MailEvent.id)
    )
    return list((await session.scalars(query)).all())
# end def


async def list_events_by_message_id(session: AsyncSession, message_id: str, kind: EventKind | None = None) -> list[MailEvent]:
    """Everything logged for mails with this `Message-ID`, across folders and accounts, oldest first. Links a moved mail's keys."""
    query = select(MailEvent).where(MailEvent.message_id == message_id)
    if kind is not None:
        query = query.where(MailEvent.kind == kind.value)
    # end if
    return list((await session.scalars(query.order_by(MailEvent.created_at, MailEvent.id))).all())
# end def


async def has_event(
    session: AsyncSession,
    account_id: UUID,
    folder: str,
    uid: int,
    kind: EventKind,
    *,
    uidvalidity: int | None = None,
    rule_name: str | None = None,
) -> bool:
    """Whether the mail already has such an entry; `uidvalidity` tells a reused uid from the old mail."""
    query = select(MailEvent.id).where(
        MailEvent.account_id == account_id,
        MailEvent.folder == folder,
        MailEvent.uid == uid,
        MailEvent.kind == kind.value,
        MailEvent.uidvalidity.is_(None) if uidvalidity is None else MailEvent.uidvalidity == uidvalidity,
        MailEvent.rule_name.is_(None) if rule_name is None else MailEvent.rule_name == rule_name,
    )
    return (await session.scalars(query.limit(1))).first() is not None
# end def


def as_utc(value: datetime) -> datetime:
    """The stored times are UTC; SQLite hands them back without a zone, so a naive value counts as UTC."""
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
# end def


def like_pattern(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"
# end def


def filter_log(
    query: Select[Any],
    *,
    account_id: UUID | None = None,
    folder: str | None = None,
    kinds: Sequence[EventKind] = (),
    rule: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    text: str | None = None,
) -> Select[Any]:
    """The `WHERE` of the log filters, shared by listing and clearing."""
    if account_id is not None:
        query = query.where(MailEvent.account_id == account_id)
    # end if
    if folder is not None:
        query = query.where(MailEvent.folder == folder)
    # end if
    if kinds:
        query = query.where(MailEvent.kind.in_([kind.value for kind in kinds]))
    # end if
    if rule is not None:
        query = query.where(MailEvent.rule_name == rule)
    # end if
    if since is not None:
        query = query.where(MailEvent.created_at >= as_utc(since))
    # end if
    if until is not None:
        query = query.where(MailEvent.created_at <= as_utc(until))
    # end if
    if text:
        pattern = like_pattern(text)
        query = query.where(or_(*(column.ilike(pattern, escape="\\") for column in (
            MailEvent.rule_name, MailEvent.folder, MailEvent.message_id, cast(MailEvent.detail, String),
        ))))
    # end if
    return query
# end def


async def list_log(
    session: AsyncSession,
    *,
    account_id: UUID | None = None,
    folder: str | None = None,
    kinds: Sequence[EventKind] = (),
    rule: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    text: str | None = None,
    before: tuple[datetime, UUID] | None = None,
    limit: int = 50,
) -> list[MailEvent]:
    """The log across all mails, newest first. `before` is the `(created_at, id)` of the last entry of the previous page.

    `text` looks (case insensitive) into the rule name, folder, `Message-ID` and the detail.
    """
    query = filter_log(select(MailEvent), account_id=account_id, folder=folder, kinds=kinds, rule=rule, since=since, until=until, text=text)
    if before is not None:
        created, event_id = before
        query = query.where(or_(MailEvent.created_at < as_utc(created), (MailEvent.created_at == as_utc(created)) & (MailEvent.id < event_id)))
    # end if
    return list((await session.scalars(query.order_by(MailEvent.created_at.desc(), MailEvent.id.desc()).limit(limit))).all())
# end def


async def delete_log(
    session: AsyncSession,
    *,
    account_id: UUID | None = None,
    folder: str | None = None,
    kinds: Sequence[EventKind] = (),
    rule: str | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    text: str | None = None,
) -> int:
    """Deletes the entries the filters select (all of them without filters) and returns how many."""
    ids = filter_log(select(MailEvent.id), account_id=account_id, folder=folder, kinds=kinds, rule=rule, since=since, until=until, text=text)
    result = await session.execute(delete(MailEvent).where(MailEvent.id.in_(ids)))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]
# end def


async def last_event_at(session: AsyncSession, kinds: Sequence[EventKind]) -> datetime | None:
    """When the newest entry of one of these kinds was logged."""
    newest = await session.scalar(select(func.max(MailEvent.created_at)).where(MailEvent.kind.in_([kind.value for kind in kinds])))
    return None if newest is None else as_utc(newest)
# end def


async def first_event_at(session: AsyncSession) -> datetime | None:
    """When the oldest entry of any kind was logged."""
    oldest = await session.scalar(select(func.min(MailEvent.created_at)))
    return None if oldest is None else as_utc(oldest)
# end def


async def count_by_kind(session: AsyncSession) -> dict[str, int]:
    """How many entries each kind has; kinds without entries are left out."""
    rows = await session.execute(select(MailEvent.kind, func.count()).group_by(MailEvent.kind))
    return {kind: count for kind, count in rows.all()}
# end def


LINK_WINDOW = timedelta(days=1)
"""How far apart the `gone` of a mail and its `first_seen` in the target folder may be to count as one move."""


def is_gone(event: MailEvent) -> bool:
    return event.kind == EventKind.user_action.value and event.detail.get("type") == "gone"
# end def


def key_of(event: MailEvent) -> dict[str, Any]:
    return {"account_id": str(event.account_id), "folder": event.folder, "uid": event.uid}
# end def


async def link_move(session: AsyncSession, gone: MailEvent, seen: MailEvent) -> None:
    """Records that the mail of the `gone` entry is the one of the `first_seen` entry: `moved_to` on the first, `moved_from` on the second."""
    gone.detail = {**gone.detail, "moved_to": key_of(seen)}
    seen.detail = {**seen.detail, "moved_from": key_of(gone)}
    await session.flush()
# end def


async def link_after(session: AsyncSession, event: MailEvent, window: timedelta = LINK_WINDOW) -> bool:
    """Called after a `gone` or a `first_seen` entry with a `message_id` was written: pairs it with the other half, if exactly one exists.

    A mail has a new key after every move, so only the `Message-ID` ties them together. It is not unique (copies, resends, missing), so nothing is
    linked unless the account and the id match, the window holds, and the other half is unambiguous. Both folder watchers race, so either order works.
    """
    if not event.message_id:
        return False
    # end if
    gone_side = is_gone(event)
    if not gone_side and event.kind != EventKind.first_seen.value:
        return False
    # end if
    query = select(MailEvent).where(
        MailEvent.account_id == event.account_id,
        MailEvent.message_id == event.message_id,
        MailEvent.id != event.id,
        MailEvent.created_at >= datetime.now(UTC) - window,
        MailEvent.kind == (EventKind.first_seen if gone_side else EventKind.user_action).value,
    )
    candidates = [
        other
        for other in (await session.scalars(query)).all()
        if (other.folder, other.uid) != (event.folder, event.uid)
        and ("moved_from" not in other.detail if gone_side else is_gone(other) and "moved_to" not in other.detail)
    ]
    if len(candidates) != 1:
        return False
    # end if
    if gone_side:
        await link_move(session, event, candidates[0])
    else:
        await link_move(session, candidates[0], event)
    # end if
    return True
# end def


@dataclass(frozen=True)
class Fate:
    """What became of a mail that is no longer at its key; `uid` is `None` when the new one is not known (no `UIDPLUS`)."""

    status: Literal["moved", "gone"]
    account_id: UUID | None = None
    folder: str | None = None
    uid: int | None = None
# end class


async def find_fate(session: AsyncSession, account_id: UUID, folder: str, uid: int) -> Fate | None:
    """Asks the log: a rule moved it (`move` action, new key from `moved_in`), another client moved it (`moved_to` on `gone`), or it is gone."""
    events = await list_events(session, account_id, folder, uid)
    for event in reversed(events):
        if event.kind == EventKind.action.value and event.detail.get("type") == "move" and event.detail.get("status") == "done":
            target = str(event.detail.get("account_id") or account_id)
            found: Fate | None = None
            if event.message_id:
                for entry in await list_events_by_message_id(session, event.message_id, EventKind.action):
                    origin = entry.detail.get("from") if entry.detail.get("type") == "moved_in" else None
                    if origin and origin == {"account_id": str(account_id), "folder": folder, "uid": uid}:
                        found = Fate("moved", entry.account_id, entry.folder, entry.uid)
                    # end if
                # end for
            # end if
            return found or Fate("moved", UUID(target), event.detail.get("folder"), None)
        # end if
        if is_gone(event):
            moved_to = event.detail.get("moved_to")
            if moved_to:
                return Fate("moved", UUID(moved_to["account_id"]), moved_to["folder"], moved_to["uid"])
            # end if
            return Fate("gone")
        # end if
    # end for
    return None
# end def
