# Rule check: why does (or doesn't) a rule match this mail?

## Context

There is no way to see why a rule does or doesn't act on a given mail.
The dry run only lists mails a rule affects, so a mail that is missing from it stays unexplained.

The goal is to pick a mail and see, for every rule, whether it would act, with each node of the `all` / `any` / `not` tree marked and explained.
It is reachable from a mail (`Rule ▾`) and from a rule.
In the rule editor the marks are calculated on the fly against the selected example mail, and a dialog shows the detail.
It has to stay fast while editing very large rules.

## Approach

- The server evaluates **single conditions (leaves) only**, so matching text, dates and headers stays in Python.
- The browser combines `all` / `any` / `not` and derives the verdict (acts, shadowed, steps).
- A leaf is identified by **its content**, not by its position in the tree.
  Moving, regrouping or reordering needs no request, identical conditions are checked once, and editing one condition requests exactly that one.
  Tree positions are not used, because the server would need the whole YAML on every request and positions shift with every edit.
- A newly pasted or loaded subtree sends all its not yet known leaves in one request.
- The logic that now exists twice is pinned by one JSON test matrix that both implementations must pass.

The server reads with `EXAMINE` / `BODY.PEEK` only and writes nothing, neither to the mailbox nor to the log.
The check needs the server, so it is unavailable offline.

## Shared test matrix: `tests/fixtures/rule_check_matrix.json`

Each case holds a mail, a rule list and the expected leaf results, node states, verdicts and steps.

- `tests/test_rule_check_matrix.py` runs it against `evaluate()` and `actions.run_chain` with `VirtualWriter`.
- `frontend/src/__tests__/rule-check-matrix.spec.ts` runs the same file against the TypeScript logic, taking the leaf results from the case.
- The Python test also asserts that those leaf results are what the server really answers, so the two cannot drift apart.
- Cases cover every group type and nesting, every action type, `noop`, `superseded`, several rounds, a move, disabled and not covered rules, and templates.
- 100 % line and branch coverage is enforced for the new logic modules (`rules/explain.py`, `model/check.ts`), with `pytest-cov` and `@vitest/coverage-v8` as new dev dependencies.

## Backend

### `rules/explain.py` (new)

`async explain(leaf, mail, now) -> LeafResult(matched, values, expected, missing)`.

- `matched` comes from `evaluate()` itself.
- `values` lists what the mail has, each with its own hit flag, and `missing` marks an absent field.
- `expected` is the resolved moment of a date value.
- Long values are cut to an excerpt, around the hit for `contains` / `regex`.
- Move the "values of this leaf" selection in `rules/evaluate.py` into one helper both use.

### `POST /api/dry-run/check` (in `server/api/dry_run.py`)

- Request: `{account_id, folder, uid, leaves: {key: condition}, flags?, locations?: [{folder, recursive}], refresh?}`.
- Response: `{flags, leaves: {key: LeafResult}, locations: [covered]}`.
- Leaves arrive concrete (templates already filled in) and are validated with the pydantic condition models, groups are refused.
- One invalid leaf gets its own error entry and does not fail the others.
- `locations` asks whether the mail's folder is covered, which needs `ImapClient.expand_folder`.
- `flags` overrides the mail's flags, for rounds after an earlier rule changed them.
- A mail that is gone answers 404, errors are mapped by `imap_session`.

### Mail cache for the check

Logging in and fetching is the slow part, so the fetched mail (headers, structure, bodies) is kept in memory for 5 minutes, at most a few mails.
An edited condition is then answered without any IMAP connection.
`refresh` bypasses it (used when the dialog opens or the mail changes), and account changes drop it.

## Frontend

### Logic: `model/check.ts` (pure)

- `leafKey(condition)` and `collectLeaves(expr)`, with templates filled in through the expansion `expandRules` in `model/yaml-io.ts` already does.
- `stateOf(expr, results)` is three-valued (`true`, `false`, unknown).
  An `all` with one false child is false even while another is still being checked, `any` is the mirror image.
- `runChain(rules, results, flags)`, a port of `plan_steps` and `run_chain` from `actions.py`: first match wins, `noop`, only the first move, move last, each rule once, at most 10 rounds.
  A round with changed flags asks for the flag dependent leaves again under those flags, which are part of their cache key.

### State: `model/store/check.ts`

- `useCheck`, composed into the one `useStore`: results by `leafKey` for the current mail, pending keys and which dialog is open.
- It collects the unknown leaves of what is shown, debounces (about 500 ms) and asks for only those.
- States of groups and rules are `computed`, so a changed leaf bubbles up by itself.
- Results are dropped when the mail changes, and after 5 minutes because of relative dates.
- A condition that is still incomplete is left unknown, the rest of the rule is checked as usual.

### Rule editor (inline)

- A verdict bar below `MailChip` in `RuleEditor.vue` with the verdict and a `Details` button.
  Without an example mail it offers `Check against a mail…`, which opens the example mail panel (`store.panelOpen`).
- `ConditionNode.vue` shows ✓ / ✗ / … on its node bar, from its own expression, so `GroupEditor.vue` passes nothing down.
- The chip's × (`fillDetached`) also removes the marks.

### Dialog (`RuleCheckDialog.vue`, `RuleCheckNode.vue`)

- Teleported `.modal-backdrop`, full screen under 700 px, with `MailPreview` at the top.
- First page: all rules with their verdict. Second page: one rule's tree, with `‹ All rules`.
- Groups say what they need and got ("needs all, 2 of 3"), leaves show the mail's actual values.
- The deciding branches are open and highlighted.
- A template use is labelled `template <ref>(variables)` and expands into its content.
- Below the tree: the steps (`describeStep`), a note when `ACTIONS_ENABLED` is off, and `Open rule`.

### Entry points

- `MailRuleMenu.vue`: a new item `Check rules …` opens the dialog on the rule list, disabled offline.
- The rule editor's `Details` button opens the dialog on that rule.

## Docs

Add a "Rule check" entry to the Decisions in `CLAUDE.md`, including that a change to evaluation or chain logic needs a matrix case.

## Verification

Only `FakeServer`, mocks and `TEST_*` settings, never the live account.

- The shared matrix in both test suites, with the coverage gate.
- `tests/test_server_check.py`: leaves, flag override, coverage of locations, the cache (no second connection), a gone mail and that no write command is sent.
- `frontend/src/__tests__/rule-check.spec.ts`: editing one condition requests only that leaf, moving or regrouping requests none, stale answers are dropped.
- `frontend/e2e/rule-check.spec.ts`: both entry points, marks bubbling up after an edit and the drill-down, with a mocked endpoint.
- `uv run pytest`, then in `frontend/`: `yarn test`, `yarn test:e2e`, `yarn build`, `yarn lint`.
