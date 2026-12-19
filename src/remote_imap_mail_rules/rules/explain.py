"""Explains a single condition for a mail: whether it matches and which values of the mail that is based on.

Only leaves are explained. The frontend combines `all` / `any` / `not` itself, so an edit of one condition needs one small request.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pydantic import TypeAdapter

from ..mail import Mail
from .evaluate import LeafExpression, expected_time, leaf_values, presence_matches, quantify, value_hit
from .fields import Quantifier, TextOperator
from .models import (
    AddressCondition,
    BoolCondition,
    DateCondition,
    HeaderCondition,
    NumberCondition,
    PresenceCondition,
    TextCondition,
)

EXCERPT = 200
"""Longest value shown, a body is cut to the part around the hit."""
MAX_VALUES = 50

leaf_adapter: TypeAdapter = TypeAdapter(
    TextCondition | HeaderCondition | AddressCondition | NumberCondition | DateCondition | BoolCondition | PresenceCondition
)


@dataclass(frozen=True)
class LeafValue:
    text: str
    hit: bool | None = None
    """Whether this value satisfies the comparison, `None` for `presence`."""
# end class


@dataclass(frozen=True)
class LeafResult:
    matched: bool
    missing: bool = False
    """The mail has no such field, which is false for every operator, even `ne`."""
    values: list[LeafValue] = field(default_factory=list)
    more: int = 0
    """How many further values are not listed."""
    expected: list[str] = field(default_factory=list)
    """The resolved moments of a date condition."""
# end class


def parse_leaf(data: Any) -> LeafExpression:
    """A single concrete condition. Groups, templates and unfilled variables are refused with a `ValueError`."""
    return leaf_adapter.validate_python(data).concrete()
# end def


def excerpt(text: str, condition: LeafExpression) -> str:
    """The text itself, or the `EXCERPT` characters around what the condition looks for."""
    if len(text) <= EXCERPT:
        return text
    # end if
    at = 0
    if isinstance(condition, TextCondition | HeaderCondition | AddressCondition) and isinstance(condition.value, str):
        flags = 0 if condition.case_sensitive else re.IGNORECASE
        pattern = condition.value if condition.operator == TextOperator.regex else re.escape(condition.value)
        found = re.search(pattern, text, flags)
        at = found.start() if found else 0
    # end if
    start = max(0, min(at - EXCERPT // 4, len(text) - EXCERPT))
    end = start + EXCERPT
    return f"{'…' if start else ''}{text[start:end]}{'…' if end < len(text) else ''}"
# end def


def shown(value: Any, condition: LeafExpression) -> str:
    if isinstance(value, datetime):
        return value.isoformat()
    # end if
    if isinstance(value, bool):
        return "true" if value else "false"
    # end if
    if isinstance(value, float):
        return f"{value:g}" if value != int(value) else str(int(value))
    # end if
    return excerpt(str(value), condition)
# end def


async def explain(condition: LeafExpression, mail: Mail, now: datetime | None = None) -> LeafResult:
    """Same outcome as `evaluate()` for the condition, with the values it was based on."""
    now = now or datetime.now(UTC)
    expected: list[str] = []
    if isinstance(condition, DateCondition):
        moment = expected_time(condition, now)
        expected = [item.isoformat() for item in (moment if isinstance(moment, tuple) else (moment,))]
    # end if
    values = await leaf_values(condition, mail)
    hits: list[bool | None]
    if isinstance(condition, PresenceCondition):
        matched = presence_matches(condition, values)
        hits = [None] * len(values or [])
    elif values is None:
        matched, hits = False, []
    else:
        results = [value_hit(condition, value, now) for value in values]
        quantifier = Quantifier.any if isinstance(condition, DateCondition) else condition.quantifier
        matched, hits = quantify(results, quantifier), list(results)
    # end if
    listed = [LeafValue(shown(value, condition), hit) for value, hit in zip(values or [], hits)]
    return LeafResult(matched=matched, missing=values is None, values=listed[:MAX_VALUES], more=max(0, len(listed) - MAX_VALUES), expected=expected)
# end def
