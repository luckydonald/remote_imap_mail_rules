"""The matrix shared with the frontend (`frontend/src/__tests__/rule-check-matrix.spec.ts`).

The server evaluates single conditions for the rule check, the browser combines them and follows the rule order (`model/check.ts`).
This side shows that `evaluate()`, `explain()` and `run_chain` answer what the matrix says, so the browser's copy cannot drift from them.
"""

import json
from datetime import datetime
from email import message_from_string, policy
from pathlib import Path
from typing import Any, Never
from uuid import UUID

import pytest

from remote_imap_mail_rules.actions import VirtualWriter, run_chain
from remote_imap_mail_rules.dry_run import as_planned
from remote_imap_mail_rules.mail import Mail
from remote_imap_mail_rules.rules.evaluate import evaluate
from remote_imap_mail_rules.rules.explain import explain, parse_leaf
from remote_imap_mail_rules.rules.models import Rule, RuleFile

from .conftest import NOW

MATRIX = json.loads((Path(__file__).parent / "fixtures" / "rule_check_matrix.json").read_text(encoding="utf-8"))
ACCOUNT = UUID(MATRIX["account"])


def make_mail(flags: list[str]) -> Mail:
    source = MATRIX["mail"]
    return Mail(
        account_id=ACCOUNT, folder=source["folder"], uid=1, headers=message_from_string(source["headers"], policy=policy.default),
        flags=frozenset(flags), date_received=datetime.fromisoformat(source["date_received"]), size=source["size"],
    )
# end def


def expanded(node: Any, templates: dict[str, Any]) -> Any:
    """The editor's `{type: template, ref, variables}` as the merged form of the rule file."""
    if isinstance(node, list):
        return [expanded(item, templates) for item in node]
    # end if
    if not isinstance(node, dict):
        return node
    # end if
    if node.get("type") == "template" and "ref" in node:
        definition = templates[node["ref"]]
        return {"type": "template", "defaults": definition["defaults"], "variables": node["variables"], "content": expanded(definition["content"], templates)}
    # end if
    return {key: expanded(value, templates) for key, value in node.items()}
# end def


def rules_of(case: dict[str, Any]) -> list[Rule[Never]]:
    return RuleFile.model_validate({"rules": expanded(case["rules"], case["templates"])}).concrete().rules
# end def


def covers(rule: Rule[Never], mail: Mail) -> bool:
    return any(location.account_id == ACCOUNT and location.folder == mail.folder for location in rule.locations)
# end def


@pytest.mark.parametrize("case", MATRIX["cases"], ids=lambda case: case["name"])
async def test_leaves(case: dict[str, Any]) -> None:
    for item in case["leaves"]:
        result = await explain(parse_leaf(item["leaf"]), make_mail(item.get("flags", case["flags"])), NOW)
        assert result.matched is item["matched"], item
    # end for
# end def


@pytest.mark.parametrize("case", MATRIX["cases"], ids=lambda case: case["name"])
async def test_verdicts(case: dict[str, Any]) -> None:
    rules = rules_of(case)
    mail = make_mail(case["flags"])
    assert [covers(rule, mail) for rule in rules] == case["covered"]
    chain = await run_chain([rule for rule in rules if rule.enabled and covers(rule, mail)], make_mail(case["flags"]), VirtualWriter())
    ran = {round_.rule.name: as_planned(round_.steps) for round_ in chain.rounds}
    assert list(ran) == [rules[index].name for index in case["rounds"]]
    for rule, expected in zip(rules, case["expect"], strict=True):
        state = await evaluate(rule.when, mail, NOW)
        assert state is expected["state"], rule.name
        if not rule.enabled:
            verdict = "disabled"
        elif not covers(rule, mail):
            verdict = "not_covered"
        elif rule.name in ran:
            verdict = "acts"
            steps = [{"type": step.type, "status": step.status.value, "reason": step.reason, "args": step.args} for step in ran[rule.name]]
            assert steps == expected["steps"], rule.name
        elif state:
            verdict = "shadowed"
            assert chain.rounds[0].rule.name == expected["shadowed_by"]
        else:
            verdict = "no_match"
        # end if
        assert verdict == expected["verdict"], rule.name
    # end for
# end def
