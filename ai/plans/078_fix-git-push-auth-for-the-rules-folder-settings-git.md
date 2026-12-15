# Fix git push auth for the rules folder (`/settings/git`)

**Commit style:** Skill `/commit-with-lplp-style` is active — auto-commit following it for this implementation.

## Context

The app's auto-push of the rules folder fails in two ways on GitHub:

- `could not read Username for 'https://github.com': terminal prompts disabled`
- `could not read Password for 'https://luckydonald@github.com': terminal prompts disabled`

Cause: `GitRepo.build_env` (`src/remote_imap_mail_rules/server/git_repo.py`) only sets `GIT_ASKPASS` for `auth_method == "https"`, and `GIT_TERMINAL_PROMPT=0` is always set. So when the credential is the SSH deploy key, an HTTPS remote URL makes git prompt, and the prompt fails. A username in the URL (`https://luckydonald@…`) only moves the failure to the password prompt. The Credentials setting (`/settings/git`) decides the route; the remote URL must match it.

Intended outcome, one commit each:

1. The username field of the HTTPS credentials builds `username@` into the remote URL, reactively in the frontend, so git no longer asks for a username.
2. The password (token) and the SSH route are checked before git runs: an HTTPS URL without a token, or an HTTPS URL under the SSH key, fails with a clear message instead of git's prompt error.

## Commit 1: username in the HTTPS remote URL

- `frontend/src/components/GitView.vue` (username field at ~line 211, remote URL field at ~line 196): the Remote URL input is shown as the base URL, and the value saved is `remoteWithUser(baseUrl, username)`, recomputed on every change of username (`computed`, reactive).
- New pure helper in `frontend/src/model/git-url.ts`: strips any existing `user@` (and `user:pass@`) from an `https://` URL, inserts `encodeURIComponent(username)@` when the username is non-empty, returns other schemes unchanged.
- Backend unchanged: `ensure_remote` already writes `config.remote_url` as given, and the username still reaches askpass.
- Test: `frontend/src/__tests__/git-url.spec.ts` (Vitest): empty username, username added, username replaced, existing userinfo removed, `git@` / `ssh://` URLs untouched.
- Fold the pending prompt commit `7c6dcd27 ai: updated prompt` into this commit (lplp rule 2).

## Commit 2: credential route follows the URL, mismatches are blocked

- `frontend/src/model/git-url.ts`: add `urlForAuth(url, method)` converting between `https://host/owner/repo.git` and `git@host:owner/repo.git` (`ssh://` accepted as SSH), and `urlMatchesAuth(url, method)`.
- `frontend/src/components/GitView.vue`: switching Credentials between HTTPS token and SSH deploy key rewrites the base URL reactively with `urlForAuth` (a watcher on `form.auth_method`; the username from commit 1 is only applied for HTTPS).
- A mismatch (for example a hand-typed https URL under the SSH key) disables Save and shows a hint under the URL field with a quick-fix button, `Use <converted URL>`, which applies `urlForAuth`.
- `src/remote_imap_mail_rules/server/api/git.py` (`put_settings`, next to the existing 422 checks): the same mismatch is a 422, and `auth_method == "https"` with no stored token and none in the request is 422 "Save a token first.".
- `src/remote_imap_mail_rules/server/git_service.py` (`GitService.load`): the same check at run time, raising `GitError` so the existing `last_error` handling shows it, for settings saved before this change.
- Tests: `frontend/src/__tests__/git-url.spec.ts` (conversions both ways, mismatch detection) and `tests/test_server_git.py` (422 cases and the run-time `GitError` case).

## Verification

- `uv run pytest tests/test_server_git.py tests/test_coolify_compose.py`
- `cd frontend && yarn test` (git-url and git-api specs), `yarn lint`, `yarn build` (type check)
- Manual: `/settings/git` with HTTPS + username + token, Save, Push. Expect no "Username" prompt; switching to the SSH key rewrites the URL, and a hand-typed mismatch disables Save and offers the quick fix.
- No commits without the lplp procedure; push only if the user asks.
