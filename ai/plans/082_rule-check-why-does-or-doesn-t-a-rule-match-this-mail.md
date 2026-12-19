# Rule check: why does (or doesn't) a rule match this mail?

## Context

There is no way to see why a rule does or doesn't act on a given mail.
The dry run only lists mails a rule affects, so a mail that is missing from it stays unexplained.

The goal is to pick a mail and see, for every rule, whether it would act, with each node of the `all` / `any` / `not` tree marked and explained.
It is reachable from a mail (`Rule ▾`) and from a rule.
In the rule editor the verdict is also calculated on the fly against the selected example mail, shown as marks on the condition boxes, with a dialog for the detail.

The server does the evaluation, so there is only one evaluator (Python).
It reads with `EXAMINE` / `BODY.PEEK` only and writes nothing, neither to the mailbox nor to the log.
It needs the server, so it is unavailable offline.

## Backend

### `rules/explain.py` (new)

`async explain(expression, mail, now) -> Trace`, with `Trace(matched, children, values, expected, missing)`.

- Every child is evaluated, without short-circuit, so the whole tree is explained.
- A leaf's `matched` comes from `evaluate()` itself, so the two cannot disagree. A group combines its children.
- `values` lists what the mail has for this leaf, each with its own hit flag (for the `any` / `all` / `none` quantifier).
- `missing` marks an absent field, which is why even `ne` is false then.
- `expected` holds the resolved moment of a date value (`7d` becomes the actual timestamp).
- Long values (bodies) are cut to an excerpt, around the hit for `contains` / `regex`.
- Reuse `text_field_values` and `quantify` from `rules/evaluate.py`, the extractors in `rules/extract.py` and `compare_text` / `compare_any` from `rules/operators.py`.
  Move the "values of this leaf" selection into one helper in `evaluate.py` that both use.

### `check.py` (new, next to `dry_run.py`)

For one mail and the whole rule file, per rule in file order:

- `verdict`: `acts`, `shadowed` (matches, but an earlier rule wins, named in `shadowed_by`), `no_match`, `disabled` or `not_covered` (no location for this account and folder).
- `trace`, also for disabled and not covered rules, so their conditions can still be tried.
- `steps`, what the actions would do, including `noop` with its reason.

The verdicts come from `actions.run_chain` with `VirtualWriter` on a copy of the mail, with `dry_run.as_planned` for the statuses.
Coverage uses `client.expand_folder` per location, like `matching.rules_by_folder`.

A rule that runs in a later round sees flags an earlier rule changed.
Its trace is therefore built on the flags of that round (`with_flags` over the earlier steps), and the result names the rule that changed them.

### `POST /api/dry-run/check` (in `server/api/dry_run.py`)

- Request: `{account_id, folder, uid, yaml?}`, where `yaml` is the editor's unsaved text as for the dry run.
- Response: `{actions_enabled, rules: [{index, name, verdict, shadowed_by, changed_by, trace, steps}]}`.
- Reuse `load_rule_file`, `imap_session` (error mapping and connection limit) and `client.resolve_folder` / `fetch_message`.
- A mail that is gone answers 404.

## Frontend

### State

- `model/check-api.ts`: client and types.
- `model/store/check.ts`: `useCheck`, composed into the one `useStore`.
  It holds the result together with the mail and YAML it belongs to, debounces (about 1 s), drops stale answers and holds which dialog is open.
- It only asks while something shows the result (a rule view with `fillContext`, or the dialog), while online and while the rules have no `problems`.
- A result for older YAML is not shown, so marks never sit on the wrong node.

### Rule editor (inline)

- A verdict bar below `MailChip` in `RuleEditor.vue`: "matches, would move to Archive", "does not match", "shadowed by X", and so on, with a `Details` button.
  Its states also cover "checking…", "fix the problems first" and server errors.
- Without an example mail the bar offers `Check against a mail…`, which opens the existing example mail panel (`store.panelOpen`).
- `ConditionNode.vue` gets an optional `trace` prop and shows ✓ / ✗ on its node bar.
  `GroupEditor.vue` passes `trace.children[i]` down, and a `not` passes `children[0]`.
- The chip's × (`fillDetached`) also removes the marks.
- A template use shows one mark for the whole use, the dialog shows its inside.

### Dialog (`RuleCheckDialog.vue`, `RuleCheckNode.vue`)

- Teleported `.modal-backdrop` like the other dialogs, full screen under 700 px, with `MailPreview` at the top.
- First page: all rules with their verdict badge. Second page: one rule, with `‹ All rules`.
- The tree uses `typeLabels`, the `--node-*` colors and `describeExpression`.
  Each group says what it needs and what it got ("needs all, 2 of 3").
  Each leaf shows the mail's actual values or "the mail has no such field".
- The branches that decide the outcome are open and highlighted, the others are collapsible.
- A template use is labelled `template <ref>(variables)` and expands into its content.
  The server's trace has no template names, so the dialog walks the editor's expression and the trace together (a pure function in `model/check.ts`).
- Below the tree: the steps (`describeStep`), a note when `ACTIONS_ENABLED` is off, and `Open rule`.

### Entry points

- `MailRuleMenu.vue`: a new item `Check rules …` opens the dialog on the rule list, disabled offline.
- The rule editor's `Details` button opens the dialog on that rule.

## Docs

Add a "Rule check" entry to the Decisions in `CLAUDE.md` and mention `explain.py` / `check.py` in the Layout.

## Verification

Only `FakeServer`, mocks and `TEST_*` settings, never the live account.

- `tests/test_rules_explain.py`: `explain().matched` equals `evaluate()` for the cases in `tests/test_rules_evaluate.py`, plus missing fields, quantifiers, `not`, relative dates and excerpts.
- `tests/test_check.py`: each verdict, a second round after `mark_read`, unsaved YAML, a gone mail, and that no write command is sent.
- `frontend/src/__tests__/rule-check.spec.ts`: the template walk, and stale or debounced results in the store.
- `frontend/e2e/rule-check.spec.ts`: both entry points, the marks updating after an edit, and the drill-down, with a mocked `/api/dry-run/check`.
- `uv run pytest`, then in `frontend/`: `yarn test`, `yarn test:e2e`, `yarn build`, `yarn lint`.
