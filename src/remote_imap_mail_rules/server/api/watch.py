"""How the watcher watches each folder, mounted at `/api/watch`. The folders are those the running watcher expanded, so nothing here talks IMAP."""

from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from ...db import accounts as account_repository
from ...db import folder_watch, user_settings
from ...imap.utf7 import decode_folder_name
from ...watch_plan import Reason, WatchMode, plan_watch
from .accounts import get_session

router = APIRouter()


class FolderOut(BaseModel):
    folder: str
    """The server's name, what `PUT` takes."""
    name: str
    """Readable."""
    mode: WatchMode
    live: bool
    reason: Reason
# end class


class AccountWatchOut(BaseModel):
    account_id: UUID
    name: str
    folders: list[FolderOut]
    """Empty until the watcher has listed the folders, or when no rule has a folder of this account."""
    live_count: int
# end class


class WatchOut(BaseModel):
    mode: WatchMode
    watcher_enabled: bool
    accounts: list[AccountWatchOut]
# end class


class FolderUpdate(BaseModel):
    account_id: UUID
    folder: str
    mode: WatchMode
# end class


class WatchUpdate(BaseModel):
    """Only what is named changes."""

    mode: WatchMode | None = None
    folders: list[FolderUpdate] = []
# end class


async def snapshot(request: Request, session: AsyncSession) -> WatchOut:
    watcher = request.app.state.watcher
    main_mode = WatchMode((await user_settings.get_settings(session)).watch_mode)
    modes = await folder_watch.list_modes(session)
    accounts: list[AccountWatchOut] = []
    for account in await account_repository.list_accounts(session):
        overrides = modes.get(account.id, {})
        known = watcher.folders.get(account.id)
        plans = [] if known is None else plan_watch(known.folders, main_mode, overrides, known.live_max, known.idle)
        folders = [
            FolderOut(folder=plan.folder, name=decode_folder_name(plan.folder), mode=overrides.get(plan.folder, WatchMode.auto), live=plan.live, reason=plan.reason)
            for plan in plans
        ]
        accounts.append(AccountWatchOut(account_id=account.id, name=account.name or account.username, folders=folders, live_count=sum(plan.live for plan in plans)))
    # end for
    return WatchOut(mode=main_mode, watcher_enabled=watcher.enabled, accounts=accounts)
# end def


@router.get("")
async def get_watch(request: Request, session: AsyncSession = Depends(get_session)) -> WatchOut:
    return await snapshot(request, session)
# end def


@router.put("")
async def put_watch(update: WatchUpdate, request: Request, background: BackgroundTasks, session: AsyncSession = Depends(get_session)) -> WatchOut:
    known = {account.id for account in await account_repository.list_accounts(session)}
    if any(item.account_id not in known for item in update.folders):
        raise HTTPException(status_code=404, detail="Unknown account")
    # end if
    if update.mode is not None:
        await user_settings.save_settings(session, {"watch_mode": update.mode.value})
    # end if
    for item in update.folders:
        await folder_watch.set_mode(session, item.account_id, item.folder, item.mode)
    # end for
    # Before the restart, which reads the new settings in its own session.
    await session.commit()
    background.add_task(request.app.state.watcher.restart)
    return await snapshot(request, session)
# end def
