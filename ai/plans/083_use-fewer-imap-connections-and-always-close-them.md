# Use fewer IMAP connections and always close them

## Context

The mail server often refuses logins with `[LIMIT] Maximum number of connections from user+IP exceeded (mail_max_userip_connections=20)`.
The goal is that the app stays well below that limit, however many folders the rules cover.

Findings from the code and Bugsink (project `remote imap mail rules (backend)`):

- `matches()` (`matching.py`) opens one connection per watched folder and holds it forever. A `recursive` location counts every subfolder.
- On a rules save (2026-12-19 23:47:08) ten separate `... LOGOUT ... BAD Error in IMAP command` issues (`REMOTE-IMAP-MAIL-RULES-34` to `-43`) appeared at once, next to `unexpected tagged (b'DONE') response` (`-12`).
  So at least ten connections were torn down at once, and their teardown is broken.
- Probable effect of that teardown: the `Abort` is raised inside `aioimaplib`'s reader, `release()` (`imap/client.py`) runs into the `LOGOUT` timeout, and nothing closes the socket.
  Each rules save would then leave connections open on the server next to the new ones. Step 1 has to reproduce this before relying on it.
- A failure of one folder cancels all folder tasks of the account, and `Watcher.watch_account` reconnects all of them after a fixed 30 s.
- `ActionRunner` keeps its connection (and one per move target account) until the watcher restarts.
- The mail browser is capped at 3 connections, but the dry run and the watcher are not counted.
- Separate problem seen on the way: account `c60a6510-…` has failed to log in more than 42 000 times, one attempt every 30 s.
  It is most likely a second account that was added and never managed to log in, not the main one.
  It can still get the server's IP banned (`fail2ban`), so fix or delete it. Step 4 slows such retries down.

## 1. Close every connection for real

In `imap/client.py`, `imap/watcher.py` and `imap/connection.py`.

- First write a failing test that cancels a watcher at each stage of `IDLE` (before the `+ idling` answer, while waiting, while leaving) and checks what was sent and whether the socket was closed.
  Extend `tests/fake_imap.py` so that a `DONE` outside `IDLE` behaves like the real server and the transport records being closed.
- `release()` closes the transport in its `finally`, whether or not `LOGOUT` succeeded.
- `DONE` is sent at most once per `IDLE`, and `release()` waits for the tagged reply before `LOGOUT`.

This is small and independent, so it can be committed and deployed first.

## 2. Watcher: a watch mode per folder

Every folder named in a rule (with its subfolders when `recursive`) stays watched, as today.
What changes is how: **live** (own connection with `IDLE`, instant) or **scheduled** (checked in turn over one shared connection, within one poll interval).

### Which mode a folder gets

- Main setting, one for all accounts: `auto` (default), `live` (every folder), `scheduled` (only `INBOX` is live).
- `auto`: an account with at most 10 watched folders has all of them live. With more, `INBOX` is live and all other folders are scheduled.
- Per folder setting: `auto` (follow the main setting, stored as nothing), `live` (always instant) or `scheduled` (never, also possible for `INBOX`).
- Live folders are capped at `IMAP_MAX_CONNECTIONS - 4`, leaving room for the shared connection, the actions and two browser requests.
  `INBOX` comes first, then the folders forced to `live`, then the rest by name. A folder over the cap is scheduled and the screen says why.
- A server without `IDLE` has one scheduled connection and no live folders.

The choice is a pure function, `plan_watch(folders, main_mode, overrides, live_max)`, in a new `watch_plan.py`.

### Watching

- In `matching.py`, start one task per live folder (as today) and one poll task for all scheduled folders.
  `matches()` gets the plan from a callback, so `demo.py` keeps working with the `auto` default.
- The poll task loads its folders one after another at start-up, then checks each with `STATUS` every `IMAP_POLL_INTERVAL`,
  and only opens a folder whose `UIDNEXT`, `HIGHESTMODSEQ` or `UIDVALIDITY` moved. Without `CONDSTORE` it still lists the UIDs each round.
- Move the per folder state (`highest_uid`, `modseq`, `uidvalidity`, `known`) into a `FolderWatch` class with one `check(client)` method,
  used by both kinds of task. Most of `follow_changes` moves there unchanged.
- `on_schedule`, `on_poll` and `on_inspect` stay per folder, so `Watcher.due`, `jobs` and the log screen keep working.

### Storing and editing

- Migration `0011`: column `watch_mode` on `user_settings`, and a table `folder_watch` (`account_id`, `folder`, `mode`) holding only the non `auto` rows,
  with `ON UPDATE CASCADE` / `ON DELETE CASCADE` on the account, like `mail_events`, so changing an account id keeps them.
- New `server/api/watch.py` at `/api/watch`, behind the login: `GET` answers the main mode and, per account, each watched folder with its stored mode,
  what it gets in effect and why. `PUT` stores and restarts the watcher.
  The folder list is the one the `Watcher` expanded at start-up, kept in memory, so the screen opens no IMAP connection.
- New page `/settings/watching` (`SettingsWatching.vue`, `watch-api.ts`, route in `router.ts`, entry in `SettingsView.vue`), wrapped in `OnlineOnly`:
  a `SegmentedToggle` `[ Auto | Live | Scheduled ]` for the main setting and one per folder, grouped by account,
  with the effective mode and the number of live connections.

Tests: `plan_watch` for 10 and 11 folders, overrides and the cap; `tests/test_matching.py` for 30 folders using 2 connections and still reporting
new, changed and gone mails of a scheduled folder; API tests in `tests/test_server_watch.py`; a Vitest spec for the screen.

## 3. One connection limit per account

- New `imap/limits.py`: a semaphore per `(host, port, username)`, because the server counts per mailbox login and two account entries can share one.
- `ImapClient.connect()` takes a slot and `close()` gives it back, so the watcher, actions, mail browser, dry run and connection test are all covered without changes of their own.
- New server setting `IMAP_MAX_CONNECTIONS`, default 15, minimum 5. That fits 10 live folders, the actions and the browser, and leaves 5 of the 20 for other mail clients. Add it to `.example-env` and `docker-compose.coolify.yml`.
- Waiting for a slot gives up after `imap_timeout` with a new error, which `imap_session` answers as the existing `429 imap_limit`. The timeout also prevents a deadlock between two cross account moves.
- `ActionRunner` closes its connections after 60 s without a mail to process.
- `MAX_CONNECTIONS = 3` of the browser stays, so the browser alone cannot use up the limit.

Tests: no more than the limit is ever open while the watcher, several browser requests and a dry run overlap, and a failed or cancelled login frees its slot.

## 4. Gentler retries

- A failure of the push or poll task restarts only that task. A folder that fails inside the poll task is skipped for that round.
- The delay doubles from 30 s up to 15 min and resets after a successful check.
- `[LIMIT]` starts at 5 min.
- A rejected password goes up to 1 h. Editing the account restarts the watcher, so a corrected password is tried at once.
- A lock in `Watcher.restart()` keeps two saves in quick succession from running old and new connections side by side.

Tests (`tests/test_server_watcher.py`): one failing task leaves the other connected, the delays grow, and two concurrent restarts leave one watcher.

## Finish

- Save this plan over `ai/plans/083_reduce-imap-connections.md`.
- Update the Decisions in `CLAUDE.md` ("One connection and task per folder" is no longer true) and the setting in `README.md`.
- Run `uv run pytest`. All tests use `FakeServer`, never the live account.
- After deploying, watch Bugsink for `[LIMIT]` and `LOGOUT` issues for a day. On the mail server, `doveadm who` should show at rest at most 11 connections with up to 10 folders, and about 3 plus the forced live folders with more.

## Not part of this

- Reusing connections between mail browser requests. It saves logins but does not lower the peak.
- The `database is locked` errors (`-18`, `-21`), partly caused by writing every failed login. Step 4 makes them rarer.
