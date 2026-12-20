<summary>
1. **Primary Request and Intent**
   - The user keeps getting `The mail server refused the login, it has too many connections open. The mail server said: [LIMIT] Maximum number of connections from user+IP exceeded (mail_max_userip_connections=20)` "very often" and asked how to reduce it.
   - They asked for a plan ("Yeah write a plan.").
   - They asked to keep the feature of watching the folders specified in the rules, but make the way each is watched a user setting: per folder (auto / force / release, "or something better named"), plus a global main setting whose auto mode decides by folder count (more than 10 folders means the cycle approach for all folders after INBOX).
   - They then **approved the plan** (ExitPlanMode: "User has approved your plan. You can now start coding. Start with updating your todo list if applicable"). So the task now is to **implement the approved plan**.

2. **Key Technical Concepts**
   - Python 3.14 with `uv`, async, FastAPI, SQLAlchemy async + Alembic, aioimaplib, Dovecot; Vue 3 + TS + Pinia + Vitest frontend. Tests: `uv run pytest`; frontend `cd frontend && yarn test`, `yarn test:e2e`, `yarn build`, `yarn lint`.
   - Follow the repo's CLAUDE.md and the `/code-style` skill (`.claude/skills/code-style/references/{py,ts,vue,md}.md`; md.md already read this session: wrap prose only at sentence ends, ~140 chars guidance. Read py.md / ts.md / vue.md before writing code). Python style uses `# end if` / `# end def` / `# end class` markers.
   - Repo hooks reject Co-Authored-By/Claude-Session commit trailers. Commit/push only when asked. The `commit-with-lplp-style` skill says to use it in `luckydonald/*` repos. Main branch is `mane`; current branch `clean-turtle`.
   - Constraints (from memory/settings): **Never touch the live account** (action/write features: only `TEST_*`, FakeServer, separate-port servers). `.env` and `.env.example` are blocked for agents (`.example-env` is the documented template). Deny rules: Read(**/.env*), Read(**/*.env*.bak), Read(**/env.php*), Read(**/*.pem), Read(**/*.key), Read(**/secrets/**), Read(**/credentials/**), Read(**/.aws/**), Read(**/.ssh/**), Bash(find /), Bash(find /*), Bash(find * /*). Verify frontend with Playwright, never Chrome tools. Use Edit tool, not `sed -i`. One central Pinia `useStore` (component-local refs stay in components). `git rm` for tracked files; rename untracked ones to `*.YYYY-MM-DD.bak.ext`. New scripts in Python with a `uv run --script` shebang. Don't use bare `git stash` / `git stash pop` (shared stash across worktrees). Don't spawn agents unless the user asks. Progress panel: use paseo progress_* tools (deferred, load via ToolSearch `mcp__paseo__progress_start`, `progress_ticker`, `progress_deliverable_add`, `progress_finish`) for jobs over about five steps — applies to this implementation.

3. **Files and Code Sections**
   - Work directory: `/Users/user/.paseo/worktrees/2ohqmgex/clean-turtle` (git worktree; `.venv` was created there by a `uv run` during this session, it did not exist before).
   - **Created by me:** `ai/plans/083_reduce-imap-connections.md` (untracked). It holds the OLDER plan version (before the watch-mode settings); the approved plan says to save the final plan over it. The final approved plan is at `/Users/user/.claude/plans/zazzy-floating-wilkinson-of-2bae0974-7ee5-4770-8ab2-2d528b54d007.md`, so the first step is `cp` of that file over `ai/plans/083_...`.
   - `frontend/public/favicon.ico` was already modified before the session (not mine; do not commit it).
   - `src/remote_imap_mail_rules/imap/client.py`: `ImapClient.connect()` (builds via factory, `release(connection)` on any BaseException), `close()`, `release()`:
     ```python
     async def release(connection):
         try:
             if connection.has_pending_idle():
                 connection.idle_done()
             await connection.logout()
         except (TimeoutError, aioimaplib.AioImapException, OSError):
             pass
         finally:
             await cancel_leftover_tasks(connection)
     ```
     Never closes the transport. `ImapLoginError` has `transient`, `limit`. `poll_state(folder)` uses STATUS; `examine`, `list_uids`, `iter_pages`, `fetch_new`, `fetch_changed`, `expand_folder`, `condstore`, `has_capability`.
   - `imap/watcher.py`: `watch(client, folder, poll_interval, idle_timeout, on_schedule)` IDLE or poll; `idle_once` calls `connection.idle_start`, `wait_server_push`, in `finally` `if connection.has_pending_idle(): connection.idle_done(); await _wait_idle_ended(connection)`; `_wait_idle_ended` shields and swallows TimeoutError/CancelledError (5 s).
   - `.venv/lib/python3.14/site-packages/aioimaplib/aioimaplib.py`: protocol is `connection.protocol` with `transport`; `IMAP4.logout` = `wait_for(protocol.logout(), timeout)` and does not close transport; `IMAP4.idle_done` cancels `_idle_waiter` and sends `DONE`; `idle_start` creates `idle` and `wait_for_ack` tasks in `self.tasks`, schedules `stop_wait_server_push`; `has_pending_idle` = pending sync command named IDLE; `_response_done` raises `Abort` on unexpected tagged response.
   - `matching.py`: `rules_by_folder(client, rule_file, account_id)` -> dict folder -> rules; `load_existing(...)` returns highest UID, fills `known`; `follow_changes(...)` loop over `watch()` with `poll_state`, UIDVALIDITY reload, new mails (`uidnext > highest_uid+1`), changed via modseq/CONDSTORE (FlagChange), gone mails via `list_uids` (every poll without CONDSTORE); `follow_folder` one `ImapClient` per folder, puts errors on queue; `matches(settings, rule_file, factory, follow, on_inspect, on_change, on_poll, on_schedule)` first opens a client to expand folders, then one task per folder; any error cancels all tasks. `demo.py` uses `matches()`.
   - `server/watcher.py`: `Watcher(session_factory, rules_store, secret_key, imap_factory, *, enabled, retry_delay=30.0, actions_enabled)`; `start/stop/restart` (no lock), `run`, `watch_account` (retry after fixed retry_delay), `follow` (creates `ActionRunner`, recorder task, iterates `matches()`), `due`, `jobs`, `scheduled(account_id, folder, due)`, `working`, `uncancellable`.
   - `actions.py`: `ActionRunner(settings, rule_file, factory, lookup, allow_move)`: `client` + `target_clients` kept until `close()`; `open()`, `target(account_id)`, `run(mail)`.
   - `server/imap_session.py`: `MAX_CONNECTIONS = 3`, `connection_slot` semaphore per account (`app.state.imap_slots`), maps errors (`429 imap_limit`, `504`, `424`, `502`), waits `imap_timeout` for a slot.
   - `server/api/dry_run.py` / `dry_run.py` use `ImapClient` directly with `app.state.imap_factory` (outside the slots). `server/api/accounts.py` restarts watcher via `background.add_task` (lines ~143, 226, 240); `server/rules_save.py` `after_rules_saved` restarts watcher then git auto. `server/app.py` wraps factory in `recording_factory`, `raw_imap_factory` for account check.
   - `config.py` `ImapSettings` (env-read; per-account settings built by `repository.imap_settings`); `server/settings.py` `ServerSettings`. New `IMAP_MAX_CONNECTIONS` goes there (plan says "server setting"); update `.example-env`, `docker-compose.coolify.yml` (`tests/test_coolify_compose.py` keeps names in sync).
   - DB: `db/models/user_settings.py` (`UserSettings`, table `user_settings`, one row ROW_ID=1; columns cache_*, `auto_read` String(16) with server_default), `db/user_settings.py` `get_settings` / `save_settings`, `server/api/settings.py` (`SettingsOut`, GET/PUT `/api/settings`). Migrations `migrations/versions/0001..0010_user_settings_auto_read.py`; next is `0011`. A test checks models and migrations don't drift.
   - Frontend: `src/router.ts` (~lines 56-73: `/settings` children general, accounts, git, log, stats with `component: empty`), components `SettingsView.vue`, `SettingsGeneral.vue`, `SettingsStats.vue`, `SegmentedToggle.vue`, `OnlineOnly.vue`; API files like `stats-api.ts`, `http.ts` (`ApiError`).
   - Tests: `tests/fake_imap.py` (`FakeServer` with `add`, `set_flags`, `delete`, `push`, `capabilities`, `commands`, `login_answer`, `stall_idle`, `connect`; `FakeConnection` with `protocol` = `FakeProtocol(capabilities, state)`, no transport; `logout`, `status`, `examine`, `list`, `idle_start` ~line 315), `tests/test_matching.py`, `tests/test_server_watcher.py` (`retry_delay=0.05`), `tests/test_server_mail.py` (imports `MAX_CONNECTIONS`), `tests/test_imap.py`.
   - `rules/example.yml` has a `recursive: true` location.

4. **Errors and fixes**
   - A bash command that included `cat .env.example` was blocked by a deny rule; I then read `.example-env` instead and did not retry the blocked file.
   - A few commands with `cd src/...` / relative paths failed because cwd had moved; use absolute `cd` to the worktree root.
   - The system twice asked for a brief status update during long work; keep the user informed with short notes.
   - `ExitPlanMode` was first answered with a user message (the folder-settings request) instead of approval; I updated the plan and resubmitted, then it was approved.

5. **Problem Solving / findings (from code and Bugsink project id 24 "remote imap mail rules (backend)")**
   - Main cause: watcher holds one connection per watched folder, plus ActionRunner, browser (3), dry run.
   - Probable leak on rules save: issues `REMOTE-IMAP-MAIL-RULES-34` to `-43` (LOGOUT `BAD`, all at 2026-12-19 23:47:08), `-12`/`-29`/`-33` (`unexpected tagged DONE`); socket never closed. Not yet reproduced; step 1 starts with a failing test.
   - `[LIMIT]` issues `-25,-26,-27,-28,-31`.
   - Account `c60a6510-…` failed auth >42,595 times every 30 s; user says it is another account they added that never managed to log in, not the main one.
   - `database is locked` errors `-18`, `-21` are out of scope.
   - Checks run: no tests, lint or builds were run; no source code changed; nothing committed. Only reads, Bugsink reads, and writing the plan files.

6. **All user messages**
   1. "I'm still getting `The mail server refused the login, it has too many connections open. The mail server said: [LIMIT] Maximum number of connections from user+IP exceeded (mail_max_userip_connections=20)`  very often. How can we reduce that?"
   2. "Yeah write a plan."
   3. "The login errors are likely from another account which I added, which never managed to log in, not from the main account. Let me approve the plan."
   4. (mid-turn) "However, I think there was the feature to watch the folders specified in the rules. I'd like to kinda keep this feature, but have it be a user setting. I think I can clean up my config a bit more to check less folders, but until then this would already help.
The setting would also allow you to toggle each of those folders's connection between (release/auto/force) or something better named. The intention is that you may have folders other than INBOX itself which are for that particular user a MUST have instant action. Auto is the same as not storing a setting, i.e. follow the main setting. And there we can have an auto setting which decides based on count of how many folders we would need to look into, more than 10 would mean the cycle approach for all folders after INBOX in auto mode."
   5. Plan approval via the ExitPlanMode tool result.

7. **Pending Tasks**
   - Implement the approved plan (full text in `/Users/user/.claude/plans/zazzy-floating-wilkinson-of-2bae0974-7ee5-4770-8ab2-2d528b54d007.md`):
     - Step 1: failing test for cancel at each IDLE stage (extend fake: DONE outside IDLE behaves like the server, transport records close); `release()` closes transport in `finally`; `DONE` at most once per IDLE and wait for tagged reply before LOGOUT. Small and independent.
     - Step 2: watch modes `live` / `scheduled` / `auto`; main setting (auto: ≤10 watched folders all live, else INBOX live, rest scheduled; `live`; `scheduled` = only INBOX live); per-folder override (auto stored as nothing); live cap `IMAP_MAX_CONNECTIONS - 4`, order INBOX, forced live, rest by name; no IDLE → one scheduled connection; pure `plan_watch(folders, main_mode, overrides, live_max)` in new `watch_plan.py`; `FolderWatch` class with `check(client)`; one task per live folder plus one poll task; `matches()` gets the plan via callback (default auto); migration 0011 (`user_settings.watch_mode`, table `folder_watch(account_id, folder, mode)` non-auto rows only, FK with ON UPDATE/DELETE CASCADE); `server/api/watch.py` at `/api/watch` (GET main mode + per account folders with stored/effective mode and reason; PUT stores and restarts watcher; folder list from Watcher memory, no IMAP); page `/settings/watching` (`SettingsWatching.vue`, `watch-api.ts`, router, `SettingsView.vue`, `OnlineOnly`, `SegmentedToggle` `[ Auto | Live | Scheduled ]`, effective mode and live count); tests incl. `tests/test_server_watch.py` and a Vitest spec.
     - Step 3: `imap/limits.py` semaphore per `(host, port, username)`; `ImapClient.connect()` takes / `close()` frees a slot; `IMAP_MAX_CONNECTIONS` default 15, minimum 5 (+ `.example-env`, compose); wait timeout = `imap_timeout`, answered as `429 imap_limit`; `ActionRunner` closes connections after 60 s idle; browser cap 3 stays.
     - Step 4: restart only the failed task; poll task skips a failing folder for the round; backoff 30 s doubling to 15 min, reset on success; `[LIMIT]` starts at 5 min; rejected password up to 1 h; lock in `Watcher.restart()`.
     - Finish: copy the plan over `ai/plans/083_reduce-imap-connections.md`; update CLAUDE.md Decisions ("One connection and task per folder") and README.md; run `uv run pytest`.

8. **Current Work**
   - The plan was just approved and plan mode exited. Implementation has not started. No progress panel entry has been started yet.

9. **Optional Next Step**
   - Per the approval ("You can now start coding. Start with updating your todo list if applicable"): start the Paseo progress panel (`progress_start`), copy the approved plan over `ai/plans/083_reduce-imap-connections.md`, read `.claude/skills/code-style/references/py.md`, then begin step 1: "First write a failing test that cancels a watcher at each stage of `IDLE` (before the `+ idling` answer, while waiting, while leaving) and checks what was sent and whether the socket was closed."
</summary>