"""Repository of the watch mode per folder."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..watch_plan import WatchMode
from .models import FolderWatchMode


async def list_modes(session: AsyncSession) -> dict[UUID, dict[str, WatchMode]]:
    """The folders that do not follow the main setting, by account."""
    result: dict[UUID, dict[str, WatchMode]] = {}
    for row in await session.scalars(select(FolderWatchMode)):
        result.setdefault(row.account_id, {})[row.folder] = WatchMode(row.mode)
    # end for
    return result
# end def


async def set_mode(session: AsyncSession, account_id: UUID, folder: str, mode: WatchMode) -> None:
    """`auto` removes the row."""
    row = await session.get(FolderWatchMode, (account_id, folder))
    if mode is WatchMode.auto:
        if row is not None:
            await session.delete(row)
        # end if
    elif row is None:
        session.add(FolderWatchMode(account_id=account_id, folder=folder, mode=mode.value))
    else:
        row.mode = mode.value
    # end if
    await session.flush()
# end def
