"""Which folders are watched live (own connection with `IDLE`) and which are scheduled (checked in turn over one shared connection)."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

AUTO_LIVE_FOLDERS = 10
"""With `auto`, an account with at most this many watched folders has all of them live."""

RESERVED_CONNECTIONS = 4
"""Kept free of live folders: the shared poll connection, the actions and two browser requests."""


class WatchMode(StrEnum):
    auto = "auto"
    live = "live"
    scheduled = "scheduled"
# end class


class Reason(StrEnum):
    """Why a folder got what it got."""

    folder_setting = "folder_setting"
    main_setting = "main_setting"
    few_folders = "few_folders"
    many_folders = "many_folders"
    inbox = "inbox"
    over_limit = "over_limit"
    no_idle = "no_idle"
# end class


@dataclass(frozen=True)
class FolderPlan:
    folder: str
    live: bool
    reason: Reason
# end class


def is_inbox(folder: str) -> bool:
    return folder.upper() == "INBOX"
# end def


def wanted(folder: str, count: int, main_mode: WatchMode, override: WatchMode) -> FolderPlan:
    """What the settings ask for, before the limits."""
    if override is not WatchMode.auto:
        return FolderPlan(folder, override is WatchMode.live, Reason.folder_setting)
    # end if
    if main_mode is WatchMode.live:
        return FolderPlan(folder, True, Reason.main_setting)
    # end if
    if main_mode is WatchMode.auto and count <= AUTO_LIVE_FOLDERS:
        return FolderPlan(folder, True, Reason.few_folders)
    # end if
    if is_inbox(folder):
        return FolderPlan(folder, True, Reason.inbox)
    # end if
    return FolderPlan(folder, False, Reason.many_folders if main_mode is WatchMode.auto else Reason.main_setting)
# end def


def plan_watch(folders: list[str], main_mode: WatchMode, overrides: Mapping[str, WatchMode], live_max: int, idle: bool = True) -> list[FolderPlan]:
    """The plan of one account, in the order live connections are handed out: `INBOX`, the folders forced to live, then by name.

    At most `live_max` folders are live, and none when the server has no `IDLE`.
    """
    plans = [wanted(folder, len(folders), main_mode, overrides.get(folder, WatchMode.auto)) for folder in folders]
    plans.sort(key=lambda plan: (not is_inbox(plan.folder), overrides.get(plan.folder) is not WatchMode.live, plan.folder))
    result: list[FolderPlan] = []
    live = 0
    for plan in plans:
        if plan.live and not idle:
            plan = FolderPlan(plan.folder, False, Reason.no_idle)
        elif plan.live and live >= live_max:
            plan = FolderPlan(plan.folder, False, Reason.over_limit)
        # end if
        live += plan.live
        result.append(plan)
    # end for
    return result
# end def
