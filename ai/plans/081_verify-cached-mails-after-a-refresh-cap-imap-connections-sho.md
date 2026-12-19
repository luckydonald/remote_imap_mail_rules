# Verify cached mails after a refresh, cap IMAP connections, show real mail server errors

## Context

A refresh swaps in a new first page of a folder, but nothing checks the mails that are already in the offline cache.
A mail that was moved or deleted elsewhere stays cached, and opening it can end in a bare 502.

Findings:

- `purge` (`frontend/src/model/offline/cache.ts`) keeps a cached unread mail outside the INBOX even when it has left the folder.
- Bugsink (`REMOTE-IMAP-MAIL-RULES-25` to `-28`, `-31`) shows the 502s are mostly `[LIMIT] Maximum number of connections from user+IP exceeded`: every browser request logs in again, on top of one watcher connection per folder.
- `not_found` (`server/api/mail.py`) raises an `HTTPException`, so `iter_session` never commits what `search_moved` wrote, and every later request searches all folders again.
- `search_moved` turns one folder that cannot be searched into a 502 for the whole request.

The "caldav error" in the request is read as the mail server (IMAP) error, since this project has no CalDAV.

## 1. Server: one request that verifies cached mails

New `POST /api/mail/accounts/{account_id}/verify` in `server/api/mail.py`, read-only on IMAP, not gated by `ACTIONS_ENABLED`, one connection for everything.

- Request: `{folders: [{folder, uidvalidity, mails: [{uid, message_id?}]}]}`.
- Response per folder: `{folder, uidvalidity, reset, missing: [{uid, status: "moved" | "gone", to: {account_id, folder, uid, uidvalidity} | null}]}`.
- Per folder: `resolve_folder`, then `ImapClient.list_uids`. A folder the server no longer lists means all its mails are missing. A changed `UIDVALIDITY` sets `reset` and lists nothing.
- For a missing mail ask the log first (`mail_events.find_fate`). If it knows no new place and there is a `message_id`, search the other folders with `ImapClient.find_message_id`. Exactly one hit is `moved`, anything else is `gone`. At most 50 mails are searched per request, the rest are `gone`.
- Move the search loop of `search_moved` into a shared helper used by both, which skips a folder that raises `ImapError`.
- Do the database reads, commit, then do the IMAP work, then write `moved_to` on an existing `gone` entry, so no SQLite transaction is open while IMAP runs.
- In `not_found`, commit the session before returning the 404.

## 2. Frontend: apply the result

- `mail-api.ts`: `verifyMails(accountId, folders)`.
- `offline/cache.ts`: `cachedMails(accountId, folder?)` (UIDs from `details` and the cached lists, with `message_id` and `uidvalidity`) and `moveCached(from, to)`, which re-keys the `details` and `loaded` records and drops the old list row. A mail that the cache rules no longer claim at its new place is dropped, as `saveDetail` does already.
- `removeMail` only lowers `total` when the row was in the list.
- `store/mail.ts`: `verifyCached(accountId, folder?)`:
  - skips mails with a queued action (`queued`),
  - `reset` calls `dropFolder`, `gone` calls `removeMail`, `moved` calls `moveCached`,
  - removes the rows from the shown list without lowering the counts again, since the refresh just read them,
  - if the open mail is among them, sets `fate`, so the existing banner and `Open there` appear.
- Callers: `reloadMessages` (open folder), the folder `↻` button (whole account), and `background()` for every account after `sendQueue`, which also covers page load and reconnect.
- `applyFate` uses `moveCached` too, so both paths behave the same.

A re-keyed mail still has part URLs of its old place in its HTML and attachments. Opening it online replaces them, offline its inline images and attachments are not available.

## 3. Cap the browser's IMAP connections

- `server/imap_session.py`: one `asyncio.Semaphore(3)` per account on `app.state`, taken around the `ImapClient` block, after the `session.commit()`. Waiting longer than `imap_timeout` answers like the limit error below.
- A login refused with `[LIMIT]` answers 429 instead of 502. That is not a Sentry event, and `listPageShrinking` no longer shrinks the page size for it.
- `prefetch` and the background verification end their round on a 429.

The cap does not cover the watcher's connections. If those alone use up the server's 20, the browser still gets the error, now with its real reason.

## 4. Show the mail server error in the frontend

- `imap_session` answers 424 / 429 / 502 / 504 with `detail` `{code: "imap_login" | "imap_limit" | "imap_failed" | "imap_timeout", message, server}`. `message` is a plain sentence, `server` is the mail server's own text without the `b'...'` wrapping (`ImapLoginError.server_text`).
- `http.ts` `failure()` uses `detail.message` and `detail.server` for the error text. A 502 / 503 / 504 without a JSON body says that the app server or a proxy in front of it did not answer, so it cannot be mistaken for a mail server error.
- `MailList.vue` shows `store.error` too, so a failed reload is visible on the list pane, also on a phone.
- Check the other readers of a string `detail` for these routes (tests, `queue.ts`, `fateOf`).

## 5. Docs

Update the Decisions in `CLAUDE.md` (mail browser, login history, moved or deleted mails, offline) with the verify route, the connection cap and the error shape.

## Verification

- `tests/test_server_mail_fate.py`: verify answers for a deleted mail, a rule move from the log, a move found by `Message-ID`, an ambiguous one, a changed `UIDVALIDITY` and a removed folder. `moved_to` is still stored after the 404.
- `tests/test_server_mail.py`: a `[LIMIT]` login answers 429 with the structured detail, and no more than 3 connections of one account are open at once.
- `frontend/src/__tests__/`: `moveCached`, `cachedMails`, `verifyCached` (queued mails skipped, open mail gets the banner), `failure()` with the new shape and with a non-JSON 502.
- `frontend/e2e/mail.spec.ts`: after `↻` a moved mail leaves the list and the offline arrow, and a mocked 429 shows its message.
- Run `uv run pytest`, then in `frontend/` `yarn test`, `yarn test:e2e`, `yarn lint` and `yarn build`. Only `FakeServer` and mocks are used, never the live account.
