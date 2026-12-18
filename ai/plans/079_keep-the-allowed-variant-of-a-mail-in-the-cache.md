# Keep the allowed variant of a mail in the cache

## Context

When the user loads a mail's remote images and/or styles, the cached copy should become that allowed variant and stay it.
Today only the `allow()` call in `store/mail.ts` writes the allowed HTML into the `details` store (via `readMail` → `saveDetail`).
The allowance itself is remembered in the separate `loaded` store (`rememberLoaded` / `loadedFor` in `model/offline/cache.ts`), and only `openMessage` / `allow` consult it.
Every other `readMail` caller does not, notably the background `prefetch` (`store/mail.ts:361`, passes `{}`).
It fetches the plain variant and `saveDetail` overwrites the cached allowed HTML with the blocked one, so the choice is lost from the cache (and offline, `readMail`'s fallback returns that blocked copy).

## Approach

1. `model/offline/reads.ts` `readMail`: merge `loadedFor(accountId, folder, uid)` into `options` before `getMessage`, so any fetch of a mail (prefetch, refresh, open, allow) asks for at least what the user allowed before, and the cached record is never downgraded.
   After a successful fetch with allowances, call `rememberLoaded` there (keeps it in one place), so `allow()` in `store/mail.ts:550` can drop its own `rememberLoaded` call.
2. `store/mail.ts` `openMessage`: keep merging `loadedFor` into `bodyOptions` (the UI needs it for the buttons), the cached-copy check at 522-527 stays correct because the cached record now carries the allowed variant.
3. `model/offline/cache.ts` `saveDetail`: when the old record has `remote_images_allowed` or `styles_allowed` and the new detail has it false, keep the old flag's variant by not overwriting (defensive guard; with step 1 it should not trigger, covers a call that bypasses `readMail`).
4. Leave the `loaded` store as is: it still decides what to request when the cached record is gone, and is dropped with the mail / wiped on logout.

## Files

- `frontend/src/model/offline/reads.ts` (main change)
- `frontend/src/model/store/mail.ts` (remove the duplicate `rememberLoaded`)
- `frontend/src/model/offline/cache.ts` (downgrade guard)
- Tests in `frontend/src/__tests__/` next to the existing offline cache / reads tests (fake-indexeddb): allow images, then a prefetch `readMail(..., {}, rules, false)` must request `remote_images=true` and leave the cached detail `remote_images_allowed: true`; offline fallback returns the allowed HTML.
- Update the Offline paragraph in `CLAUDE.md` (cached mail keeps the allowed variant, `readMail` merges `loadedFor`).

## Verification

- `cd frontend && yarn test`, `yarn lint`, `yarn build` (type check).
- Existing `e2e/mail.spec.ts` offline cases via `yarn test:e2e`.
