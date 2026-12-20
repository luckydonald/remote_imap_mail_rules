"""The core generator: yields the mails that match the rules, first the existing ones, then new and changed ones as they arrive."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Never
from uuid import UUID

from aioimaplib import AioImapException

from .backoff import Backoff
from .config import ImapSettings
from .imap.client import ConnectionFactory, ImapClient, ImapError, connect_aioimaplib
from .imap.watcher import watch
from .mail import Mail
from .rules.evaluate import evaluate
from .rules.models import Rule, RuleFile
from .watch_plan import RESERVED_CONNECTIONS, FolderPlan, WatchMode, plan_watch

logger = logging.getLogger(__name__)

InspectCallback = Callable[[Mail], None]
"""Called once for every mail a rule evaluation looks at, matching or not."""


@dataclass(frozen=True)
class FlagChange:
    """The flags of a mail already known to us changed on the server."""

    mail: Mail
    old_flags: frozenset[str]
# end class


@dataclass(frozen=True)
class MailGone:
    """A mail we knew is no longer in the folder (deleted, expunged or moved away)."""

    account_id: UUID
    folder: str
    uidvalidity: int | None
    uid: int
    message_id: str | None
# end class


Change = FlagChange | MailGone

ChangeCallback = Callable[[Change], None]
"""Called for every flag change and every vanished mail the watching sees, whether or not a rule matches the mail.

The first load of a folder is the baseline and reports nothing.
"""


PlanCallback = Callable[[list[str], bool], list[FolderPlan]]

RetryPolicy = Callable[[], Backoff]
"""Makes the `Backoff` of one watching task."""

PollCallback = Callable[[], None]
ScheduleCallback = Callable[[str, datetime | None], None]
"""Called every time the watching of a folder wakes up (a push or a poll), whether or not anything changed."""


@dataclass
class Known:
    """What we remember of a mail to notice later changes."""

    flags: frozenset[str]
    message_id: str | None
    uidvalidity: int | None
# end class


KnownMails = dict[int, Known]
"""The mails of one folder by UID."""


def remember(known: KnownMails, mails: list[Mail]) -> None:
    for mail in mails:
        value = mail.headers.get("Message-ID")
        known[mail.uid] = Known(flags=frozenset(mail.flags), message_id=str(value) if value else None, uidvalidity=mail.uidvalidity)
    # end for
# end def


class MatchKind(StrEnum):
    existing = "existing"
    new = "new"
    changed = "changed"
# end class


@dataclass(frozen=True)
class RuleMatch:
    rule: Rule[Never]
    mail: Mail
    kind: MatchKind
# end class


async def rules_by_folder(client: ImapClient, rule_file: RuleFile[Never], account_id: UUID) -> dict[str, list[Rule[Never]]]:
    """Which enabled rules apply to which folder of this account; `recursive` locations are expanded via `LIST`."""
    result: dict[str, list[Rule[Never]]] = {}
    for rule in rule_file.rules:
        if not rule.enabled:
            continue
        # end if
        for location in rule.locations:
            if location.account_id != account_id:
                logger.debug("Rule %r: skipping location of account %s, this is account %s", rule.name, location.account_id, account_id)
                continue
            # end if
            for folder in await client.expand_folder(location.folder, location.recursive):
                rules = result.setdefault(folder, [])
                if rule not in rules:
                    rules.append(rule)
                # end if
            # end for
        # end for
    # end for
    return result
# end def


async def match_mails(rules: list[Rule[Never]], mails: list[Mail], kind: MatchKind, on_inspect: InspectCallback | None = None) -> list[RuleMatch]:
    found: list[RuleMatch] = []
    for mail in mails:
        if on_inspect is not None:
            on_inspect(mail)
        # end if
        for rule in rules:
            if await evaluate(rule.when, mail):
                found.append(RuleMatch(rule=rule, mail=mail, kind=kind))
            # end if
        # end for
    # end for
    return found
# end def


class Finished:
    """Put on the queue when a watching task ends without failure."""
# end class


Queued = RuleMatch | BaseException | Finished


async def load_existing(
    client: ImapClient, settings: ImapSettings, folder: str, rules: list[Rule[Never]], queue: "asyncio.Queue[Queued]", on_inspect: InspectCallback | None = None,
    known: KnownMails | None = None,
) -> int:
    """Puts the matches of all mails currently in the folder on the queue. Returns the highest UID seen."""
    highest_uid = 0
    if known is not None:
        known.clear()
    # end if
    async for page in client.iter_pages(settings.imap_account_id, folder, settings.imap_page_size):
        highest_uid = max([highest_uid, *(mail.uid for mail in page)])
        if known is not None:
            remember(known, page)
        # end if
        for item in await match_mails(rules, page, MatchKind.existing, on_inspect):
            await queue.put(item)
        # end for
    # end async for
    return highest_uid
# end def


class FolderWatch:
    """What is known about one watched folder. It holds no connection, so several folders can take turns on one."""

    def __init__(
        self, settings: ImapSettings, folder: str, rules: list[Rule[Never]], queue: "asyncio.Queue[Queued]",
        on_inspect: InspectCallback | None = None, on_change: ChangeCallback | None = None,
    ) -> None:
        self.settings = settings
        self.folder = folder
        self.rules = rules
        self.queue = queue
        self.on_inspect = on_inspect
        self.on_change = on_change
        self.known: KnownMails = {}
        self.highest_uid = 0
        self.validity: int | None = None
        self.modseq: int | None = None
        self.loaded = False
    # end def

    async def load(self, client: ImapClient) -> None:
        """Puts the matches of the existing mails on the queue and takes the baseline for `check()`."""
        self.loaded = False
        self.highest_uid = await load_existing(client, self.settings, self.folder, self.rules, self.queue, self.on_inspect, self.known)
        state = client.state
        assert state is not None
        self.validity, self.modseq = state.uidvalidity, state.highestmodseq
        self.loaded = True
    # end def

    async def check(self, client: ImapClient) -> None:
        """Puts matches of new and changed mails on the queue. With `on_change`, flag changes and vanished mails are reported too."""
        if not self.loaded:
            await self.load(client)
            return
        # end if
        folder, account_id = self.folder, self.settings.imap_account_id
        current = await client.poll_state(folder)
        if current.uidvalidity != self.validity:
            logger.warning("UIDVALIDITY of %s changed, reloading the folder", folder)
            await self.load(client)
            return
        # end if
        known_uid, modseq = self.highest_uid, self.modseq
        if current.uidnext > self.highest_uid + 1:
            await client.examine(folder)
            fresh = await client.fetch_new(account_id, folder, self.highest_uid)
            self.highest_uid = max([self.highest_uid, *(mail.uid for mail in fresh)])
            remember(self.known, fresh)
            for item in await match_mails(self.rules, fresh, MatchKind.new, self.on_inspect):
                await self.queue.put(item)
            # end for
        # end if
        if modseq is not None and current.highestmodseq is not None and current.highestmodseq > modseq:
            await client.examine(folder)
            changed = await client.fetch_changed(account_id, folder, modseq)
            if self.on_change is not None:
                for mail in changed:
                    before = self.known.get(mail.uid)
                    if before is not None and before.flags != frozenset(mail.flags):
                        self.on_change(FlagChange(mail=mail, old_flags=before.flags))
                        before.flags = frozenset(mail.flags)
                    # end if
                # end for
            # end if
            for item in await match_mails(self.rules, [mail for mail in changed if mail.uid <= known_uid], MatchKind.changed, self.on_inspect):
                await self.queue.put(item)
            # end for
        # end if
        # Without CONDSTORE nothing tells us a mail was expunged, so every poll has to look.
        if self.on_change is not None and (modseq is None or current.highestmodseq is None or current.highestmodseq > modseq):
            present = set(await client.list_uids(folder))
            for uid in sorted(set(self.known) - present):
                gone = self.known.pop(uid)
                self.on_change(MailGone(account_id=account_id, folder=folder, uidvalidity=gone.uidvalidity, uid=uid, message_id=gone.message_id))
            # end for
        # end if
        self.modseq = current.highestmodseq if current.highestmodseq is not None else modseq
    # end def
# end class


async def follow_live(
    client: ImapClient, watched: FolderWatch, on_poll: PollCallback | None = None, on_schedule: ScheduleCallback | None = None,
    on_success: Callable[[], None] | None = None,
) -> None:
    """Waits for changes of one folder, which keeps the connection to itself."""
    schedule = None if on_schedule is None else lambda due: on_schedule(watched.folder, due)
    async for _event in watch(client, watched.folder, watched.settings.imap_poll_interval, on_schedule=schedule):
        if on_poll is not None:
            on_poll()
        # end if
        await watched.check(client)
        if on_success is not None:
            on_success()
        # end if
    # end async for
# end def


def report_next_poll(folder: str, poll_interval: float, on_schedule: ScheduleCallback | None) -> None:
    if on_schedule is not None:
        on_schedule(folder, datetime.now(UTC) + timedelta(seconds=poll_interval))
    # end if
# end def


async def check_in_turn(client: ImapClient, watched: FolderWatch) -> None:
    """One folder of the poll task. A command the server refuses (a deleted folder, say) skips the folder for this round.

    A broken or silent connection raises something else, which restarts the task.
    """
    try:
        await watched.check(client)
    except ImapError as error:
        logger.warning("Checking folder %s failed, trying again next round: %s", watched.folder, error)
    # end try
# end def


async def follow_scheduled(
    client: ImapClient, watched: list[FolderWatch], poll_interval: float, on_poll: PollCallback | None = None,
    on_schedule: ScheduleCallback | None = None, on_success: Callable[[], None] | None = None,
) -> None:
    """Checks the folders in turn over one connection, one round every `poll_interval`."""
    while True:
        await asyncio.sleep(poll_interval)
        for item in watched:
            if on_poll is not None:
                on_poll()
            # end if
            await check_in_turn(client, item)
            report_next_poll(item.folder, poll_interval, on_schedule)
        # end for
        if on_success is not None:
            on_success()
        # end if
    # end while
# end def


async def watch_folders(
    settings: ImapSettings,
    factory: ConnectionFactory,
    watched: list[FolderWatch],
    live: bool,
    follow: bool,
    on_poll: PollCallback | None = None,
    on_schedule: ScheduleCallback | None = None,
    on_success: Callable[[], None] | None = None,
) -> None:
    """Loads the folders one after another over one connection, then watches them: live (exactly one folder) or scheduled."""
    async with ImapClient(settings, factory) as client:
        for item in watched:
            item.loaded = False  # a new connection starts from the folder's current content
            if live:
                await item.load(client)
            else:
                await check_in_turn(client, item)
                # Also ends the folder's job: a scheduled folder is idle again until its turn comes.
                report_next_poll(item.folder, settings.imap_poll_interval, on_schedule)
            # end if
        # end for
        if on_success is not None:
            on_success()
        # end if
        if follow and live:
            [only] = watched
            await follow_live(client, only, on_poll, on_schedule, on_success)
        elif follow:
            await follow_scheduled(client, watched, settings.imap_poll_interval, on_poll, on_schedule, on_success)
        # end if
    # end async with
# end def


async def run_folders(
    settings: ImapSettings,
    factory: ConnectionFactory,
    watched: list[FolderWatch],
    live: bool,
    queue: "asyncio.Queue[Queued]",
    follow: bool,
    on_poll: PollCallback | None = None,
    on_schedule: ScheduleCallback | None = None,
    retry: RetryPolicy | None = None,
) -> None:
    """One watching task. Without `retry` a failure is put on the queue; with it, the task alone connects again after a while."""
    backoff = None if retry is None else retry()
    while True:
        try:
            await watch_folders(settings, factory, watched, live, follow, on_poll, on_schedule, None if backoff is None else backoff.reset)
            break
        except asyncio.CancelledError:
            raise
        except Exception as error:  # noqa: BLE001 - retried, or handed to the consumer, which re-raises it
            if backoff is None:
                await queue.put(error)
                return
            # end if
            delay = backoff.delay(error)
            names = ", ".join(item.folder for item in watched)
            if isinstance(error, (ImapError, AioImapException, OSError, TimeoutError)):
                logger.warning("Watching %s failed, retrying in %.0f s: %s", names, delay, error)
            else:
                logger.exception("Watching %s crashed, retrying in %.0f s", names, delay)
            # end if
            for item in watched:
                report_next_poll(item.folder, delay, on_schedule)
            # end for
            await asyncio.sleep(delay)
        # end try
    # end while
    await queue.put(Finished())
# end def


async def matches(
    settings: ImapSettings, rule_file: RuleFile[Never], factory: ConnectionFactory = connect_aioimaplib, follow: bool = True,
    on_inspect: InspectCallback | None = None, on_change: ChangeCallback | None = None, on_poll: PollCallback | None = None,
    on_schedule: ScheduleCallback | None = None, plan: PlanCallback | None = None, retry: RetryPolicy | None = None,
) -> AsyncIterator[RuleMatch]:
    """Yields every mail matching a rule: existing mails first (oldest first per folder, so moved mails keep their order), then new and changed ones as they arrive.

    A live folder gets its own connection and task, because `IDLE` blocks the connection it runs on. The scheduled folders share one.
    `plan` is called with the folders and whether the server has `IDLE`, and decides which are live, by default `plan_watch` with `auto`.
    With `retry` a failing task connects again by itself, waiting as the `Backoff` it makes says; a failure to list the folders is raised either way.
    With `follow=False` only the existing mails are yielded and the generator ends.
    `on_inspect` is called for every mail that gets evaluated, whether or not a rule matches it.
    `on_change` is called with a `FlagChange` or `MailGone` for every change the watching notices after the first load, matching or not.
    `on_poll` is called whenever the watching of any folder wakes up, so a caller can tell the watching is alive.
    `on_schedule` is called with a folder and its next poll time, or `None` when that folder waits for a server push.
    """
    async with ImapClient(settings, factory) as client:
        folders = await rules_by_folder(client, rule_file, settings.imap_account_id)
        idle = client.has_capability("IDLE")
    # end with
    if not folders:
        logger.warning(
            "No folder to watch: none of the enabled rules has a location for account %s (IMAP_ACCOUNT_ID); rules refer to %s",
            settings.imap_account_id,
            sorted({str(location.account_id) for rule in rule_file.rules if rule.enabled for location in rule.locations}),
        )
    # end if
    for folder, folder_rules in folders.items():
        logger.debug("Queued folder %s with rules %s", folder, [rule.name for rule in folder_rules])
    # end for
    logger.debug("Inspecting %d folders: %s", len(folders), list(folders))
    queue: asyncio.Queue[Queued] = asyncio.Queue()
    if plan is None:
        plans = plan_watch(list(folders), WatchMode.auto, {}, settings.imap_max_connections - RESERVED_CONNECTIONS, idle)
    else:
        plans = plan(list(folders), idle)
    # end if
    watched = {folder: FolderWatch(settings, folder, rules, queue, on_inspect, on_change) for folder, rules in folders.items()}
    groups = [(True, [watched[item.folder]]) for item in plans if item.live]
    scheduled = [watched[item.folder] for item in plans if not item.live]
    if scheduled:
        groups.append((False, scheduled))
    # end if
    logger.debug("%d folders live, %d scheduled", len(groups) - bool(scheduled), len(scheduled))
    tasks = [asyncio.create_task(run_folders(settings, factory, group, live, queue, follow, on_poll, on_schedule, retry)) for live, group in groups]
    running = len(tasks)
    try:
        while running:
            item = await queue.get()
            if isinstance(item, BaseException):
                raise item
            # end if
            if isinstance(item, Finished):
                running -= 1
                continue
            # end if
            yield item
        # end while
    finally:
        for task in tasks:
            task.cancel()
        # end for
        await asyncio.gather(*tasks, return_exceptions=True)
    # end try
# end def
