"""`explain()` answers like `evaluate()` and names the values it looked at."""

import pytest
import yaml

from remote_imap_mail_rules.mail import Bodies
from remote_imap_mail_rules.rules.evaluate import evaluate, leaf_values, value_hit
from remote_imap_mail_rules.rules.explain import EXCERPT, MAX_VALUES, explain, parse_leaf

from .conftest import NOW, make_mail


@pytest.mark.parametrize(
    "source",
    [
        "{type: text, field: subject, operator: contains, value: newsletter}",
        "{type: text, field: body_text, operator: equals, value: nope}",
        "{type: text, field: body_html, operator: contains, value: x}",
        "{type: header, name: x-custom, operator: equals, value: hello}",
        "{type: address, field: to, part: domain, operator: equals, value: example.net, quantifier: all}",
        "{type: number, field: size, operator: between, value: [1, 4096]}",
        "{type: number, field: spam_score, operator: gt, value: 5}",
        "{type: number, field: modseq, operator: gt, value: 1}",
        "{type: date, field: date_received, operator: lt, value: {relative: true, value: 1d}}",
        "{type: date, field: date_sent, operator: between, value: [{value: '2026-01-01T00:00:00'}, {value: '2027-01-01T00:00:00Z'}]}",
        "{type: bool, field: seen, value: false}",
        "{type: bool, field: spam_flag}",
        "{type: presence, field: list_id, value: false}",
        "{type: presence, header: x-empty, operator: empty}",
        "{type: presence, header: x-missing, operator: empty}",
        "{type: presence, field: from}",
        "{type: presence, field: body_text}",
        "{type: presence, field: size}",
        "{type: presence, field: date_sent}",
        "{type: presence, field: seen}",
    ],
)
async def test_agrees_with_evaluate(source: str) -> None:
    condition = parse_leaf(yaml.safe_load(source))
    result = await explain(condition, make_mail(), NOW)
    assert result.matched is await evaluate(condition, make_mail(), NOW)
    assert result.missing is (await leaf_values(condition, make_mail()) is None)
# end def


async def test_values_hits_and_expected() -> None:
    result = await explain(parse_leaf({"type": "address", "field": "to", "part": "domain", "operator": "equals", "value": "example.net"}), make_mail(), NOW)
    assert [(value.text, value.hit) for value in result.values] == [("example.org", False), ("example.net", True)]
    result = await explain(parse_leaf({"type": "number", "field": "size", "operator": "gt", "value": 1}), make_mail(), NOW)
    assert [value.text for value in result.values] == ["2048"]
    result = await explain(parse_leaf({"type": "bool", "field": "seen"}), make_mail(), NOW)
    assert [value.text for value in result.values] == ["true"]
    result = await explain(parse_leaf({"type": "date", "field": "date_received", "operator": "lt", "value": {"relative": True, "value": "1d"}}), make_mail())
    assert len(result.expected) == 1 and result.values[0].text.startswith("2026-10-26T08:01")
    result = await explain(parse_leaf({"type": "number", "field": "size", "operator": "eq", "value": 2048}), make_mail(size=2048.5), NOW)
    assert result.values[0].text == "2048.5"
# end def


@pytest.mark.parametrize(
    ("operator", "value", "start", "end"),
    [
        ("contains", "needle", "…", "…"),
        ("regex", "need(le)", "…", "…"),
        ("contains", "absent", "a", "…"),
        ("in", ["x"], "a", "…"),
    ],
)
async def test_long_values_are_cut_around_the_hit(operator: str, value: object, start: str, end: str) -> None:
    async def load() -> Bodies:
        return Bodies(text="a" * 500 + "needle" + "b" * 500)
    # end def

    condition = parse_leaf({"type": "text", "field": "body_text", "operator": operator, "value": value, "case_sensitive": operator == "regex"})
    [shown] = (await explain(condition, make_mail(body_loader=load), NOW)).values
    assert shown.text.startswith(start) and shown.text.endswith(end) and len(shown.text) <= EXCERPT + 2
    assert ("needle" in shown.text) is (start == "…")
# end def


async def test_many_values_are_capped() -> None:
    raw = "".join(f"X-Many: {i}\n" for i in range(MAX_VALUES + 3)) + "\n"
    result = await explain(parse_leaf({"type": "header", "name": "x-many", "operator": "equals", "value": "0"}), make_mail(raw), NOW)
    assert (len(result.values), result.more, result.matched) == (MAX_VALUES, 3, True)
# end def


@pytest.mark.parametrize("data", [{"type": "all", "conditions": []}, {"type": "bool", "field": {"var": "x"}}, {"type": "nope"}])
def test_only_concrete_leaves(data: dict) -> None:
    with pytest.raises(ValueError):
        parse_leaf(data)
    # end with
# end def


async def test_presence_has_no_single_value_comparison() -> None:
    with pytest.raises(ValueError):
        value_hit(parse_leaf({"type": "presence", "field": "size"}), 1.0, NOW)
    # end with
    with pytest.raises(ValueError):
        await leaf_values(None, make_mail())  # type: ignore[arg-type]
    # end with
# end def
