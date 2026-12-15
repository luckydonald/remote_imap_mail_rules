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

## Commit 2: credential route checked before git runs

- `src/remote_imap_mail_rules/server/api/git.py` (`put_settings`, next to the existing 422 checks): `auth_method == "ssh"` with an `https://` remote is 422 "Use an SSH URL (git@host:owner/repo.git) with the SSH deploy key."; `auth_method == "https"` with a non-HTTPS remote is 422; `auth_method == "https"` with no stored token and no token in the request is 422 "Save a token first.".
- `src/remote_imap_mail_rules/server/git_service.py` (`GitService.load`): the same check at run time, raising `GitError` so existing `last_error` handling shows it, for settings saved before this change.
- `frontend/src/components/GitView.vue`: show the same hint next to the URL field (SSH key + https URL shows the warning, disables Push).
- Tests: `tests/test_server_git.py` (422 cases and the run-time `GitError` case), using the existing `GitSettingsUpdate` fixture style.

## Verification

- `uv run pytest tests/test_server_git.py tests/test_coolify_compose.py`
- `cd frontend && yarn test` (git-url and git-api specs), `yarn lint`, `yarn build` (type check)
- Manual: `/settings/git` with HTTPS + username + token, Save, Push. Expect no "Username" prompt; with the SSH key and an https URL, Save is refused with the hint.
- No commits without the lplp procedure; push only if the user asks.
