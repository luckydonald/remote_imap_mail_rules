# Moved or deleted mails in the mail browser

## Context

Opening a mail that was moved or deleted on the server (by a rule, by the user in another client, or in this browser) fails with a 502 or 404 and a "Could not load the message" error.
The browser's offline cache keeps the stale copy and the stale list row, and nothing ever removes them.
The action log already knows what happened: a rule move writes an `action` event `{type: move, status: done, folder}` under the source key and a `moved_in` event under the target key (`detail.from` = old key, with the new uid and `message_id` on the target row).
The watcher writes `user_action` `{type: "gone"}` when a mail disappears without a rule having done it (moved or deleted, not told apart).
Goal: ask the log what became of the mail, answer with a `moved` or `gone` status, and let the frontend show the mail from its cache with a banner.

## Backend

1. `db/mail_events.py`: add `find_fate(session, account_id, folder, uid, uidvalidity=None)`.
   It reads the events of the key (`list_events`), then returns one of
   - `moved` with `{folder, uid | None}`: the newest `action` event of type `move` and status `done`, taking the new uid from the `moved_in` event that has the same `message_id` and `detail.from` equal to this key (`list_events_by_message_id`, kind `action`);
   - `gone`: a `user_action` event of type `gone`;
   - `None`: nothing known.
   A browser move (`post_move`) is logged too, see below, so it is found the same way.
   Moves by another mail client: the watcher only logs `gone` (`message_id` is kept on that row), but the target folder's watcher logs `first_seen` for the same `Message-ID` under a new key.
   So a `gone` is upgraded lazily to `moved`: if a `first_seen` with the same `message_id` exists under a different key, created at or after the `gone` event (or shortly before, since the two watchers race), the answer is `moved` with that folder and uid.
   The `gone` row is never rewritten, the log stays a record of what was observed.
   This only covers folders the watcher watches.
   For other folders `get_message` falls back to one `ImapClient.find_message_id` search per selectable folder of the account (bounded, only when a `gone` has a `message_id` and no `first_seen` match, and cached in the answer's 404 for that request only).
   A mail seen in no folder stays `gone`.
2. `server/api/mail.py`:
   - `get_message` and `get_part`: when `fetch_message` returns `None`, ask `find_fate` and answer `404` with `detail = {"status": "moved", "folder", "uid"}`, or `{"status": "gone"}`, or the plain "No such message." when unknown.
     The `404` stays a 404 so the existing `ApiError` handling and the "never answered from cache on an ApiError" rule keep working.
   - Find out where the 502 really comes from before relying on the 404 path (reproduce with `FakeServer`: a uid that was expunged, and a source folder that no longer resolves).
     If a server answers a fetch of an expunged uid with `NO` / `BAD`, `check()` raises `ImapError` and `imap_session` turns that into 502.
     Catch `ImapError` around `fetch_message` in `get_message` / `get_part` and treat it as "not found" only when a `SEARCH UID` / the uid list says the uid is absent, so a real server failure stays a 502.
   - `post_move`: record a `user_action` event `{type: "move", folder, uid}` under the source key with the new uid from `MoveOut`, so a browser move is a `moved` and not a `gone`.
     Check `OwnChanges` so the watcher does not write a second `gone` for it.
3. Tests in `tests/` next to the mail API tests (`FakeServer`): moved by a rule, moved in the browser, deleted (`gone`), moved by another client (`gone` plus a `first_seen` of the same `Message-ID` in another folder, and the IMAP search fallback), unknown uid (plain 404), and an expunged uid answered with `NO` (no 502).

## Frontend

1. `model/http.ts`: `ApiError` keeps the parsed `detail` object, `model/mail-api.ts` exports a helper `fateOf(error)` returning `{status: 'moved', folder, uid} | {status: 'gone'} | null`.
2. `model/store/mail.ts` `openMessage` / `restoreOpenMail` (via `model/offline/reads.ts` `readMail`):
   - On a 404 with a fate, show the cached detail if there is one (`loadDetail`) and set a new store ref `fate` (`'moved' | 'gone'` with target); no error, no refetch of anything else.
   - `moved`: move the cached mail to the target key (`saveDetail` under the new folder and uid when uid is known, `removeMail` under the old key), drop the row from `messages`, adjust folder counts like `applyMove` does.
     The view stays on the old key until the mail is closed, so the open mail does not jump.
   - `gone`: `removeMail` and drop the row, nothing else is loaded.
   - Without a cached copy the banner shows alone with a link to the new place for `moved`.
   - `fate` resets in `openMessage` and when the mail is closed.
3. `MailMessage.vue`: banner at the top ("Already moved to <folder>" with an "Open there" link when the uid is known, or "This mail was deleted"), toolbar actions disabled meanwhile.
   `MailList.vue` drops the stale row; the cached-offline arrow follows `cachedUids`.
4. Same handling in `model/offline/queue.ts` `flush`: a queued change for a mail with a `moved` fate is rewritten to the new key like a queued move already is, a `gone` one is dropped (it already drops on 404 / 409).

## Verification

- `uv run pytest` including the new tests, `uv run alembic` check unaffected (no schema change).
- `cd frontend && yarn test && yarn lint && yarn build`.
- Playwright (`yarn test:e2e`, `mail.spec.ts`, mocked API, per the Playwright-not-Chrome rule): open a cached mail whose API answers 404 `moved`, check the banner, the stale row removed and the mail still shown; same for `gone` and for a plain 404 (error as before).
- Never against the live account, only `FakeServer` and mocks.
- Update `CLAUDE.md` (Decisions: the fate lookup and the `user_action` move entry).
