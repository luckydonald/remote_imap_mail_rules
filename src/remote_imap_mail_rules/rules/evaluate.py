"""Evaluates a rule expression tree against a mail."""

from datetime import UTC, datetime
from typing import Any, Never

from ..mail import Mail
from .extract import address_values, bool_values, date_value, header_values, number_values, text_values
from .fields import (
    AddressField,
    AddressPart,
    BoolField,
    CompareOperator,
    DateField,
    NumberField,
    PresenceOperator,
    Quantifier,
    TextField,
)
from .models import (
    AddressCondition,
    AllExpression,
    AnyExpression,
    BoolCondition,
    DateCondition,
    Expression,
    HeaderCondition,
    NotExpression,
    NumberCondition,
    PresenceCondition,
    TextCondition,
)
from .operators import compare_any, compare_text
from .values import AbsoluteTime, RelativeDuration


type ValueExpression = (
    TextCondition[Never] | HeaderCondition[Never] | AddressCondition[Never] | NumberCondition[Never] | DateCondition[Never] | BoolCondition[Never]
)
"""The conditions that compare each value of the mail."""
type LeafExpression = ValueExpression | PresenceCondition[Never]


def quantify(results: list[bool], quantifier: Quantifier) -> bool:
    """Combines per-value results. No values at all is a missing field, which is false for every quantifier."""
    if not results:
        return False
    # end if
    match quantifier:
        case Quantifier.any:
            return any(results)
        case Quantifier.all:
            return all(results)
        case Quantifier.none:
            return not any(results)
    # end match
    return False
# end def


async def text_field_values(mail: Mail, field: TextField) -> list[str] | None:
    if field in {TextField.body_text, TextField.body_html}:
        bodies = await mail.load_bodies()
        return text_values(mail, field, bodies.text, bodies.html)
    # end if
    return text_values(mail, field, None, None)
# end def


def resolve_time(value: AbsoluteTime | RelativeDuration, now: datetime) -> datetime:
    return value.resolve(now)
# end def


def aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value
# end def


async def presence_values(condition: PresenceCondition[Never], mail: Mail) -> list | None:
    if condition.header is not None:
        return header_values(mail, condition.header)
    # end if
    field = condition.field
    if isinstance(field, TextField):
        return await text_field_values(mail, field)
    elif isinstance(field, AddressField):
        return address_values(mail, field, AddressPart.address)
    elif isinstance(field, NumberField):
        return number_values(mail, field)
    elif isinstance(field, DateField):
        date = date_value(mail, field)
        return [date] if date is not None else None
    elif isinstance(field, BoolField):
        return bool_values(mail, field)
    # end if
    return None
# end def


async def leaf_values(condition: LeafExpression, mail: Mail) -> list | None:
    """What the mail has for a single condition, `None` if the field or header is missing."""
    match condition:
        case TextCondition():
            return await text_field_values(mail, condition.field)
        case HeaderCondition():
            return header_values(mail, condition.name)
        case AddressCondition():
            return address_values(mail, condition.field, condition.part)
        case NumberCondition():
            return number_values(mail, condition.field)
        case DateCondition():
            date = date_value(mail, condition.field)
            return [date] if date is not None else None
        case BoolCondition():
            return bool_values(mail, condition.field)
        case PresenceCondition():
            return await presence_values(condition, mail)
    # end match
    raise ValueError(f"unsupported condition {condition!r}")
# end def


def expected_time(condition: DateCondition[Never], now: datetime) -> datetime | tuple[datetime, ...]:
    """The moment(s) a date condition compares with; a pair is sorted."""
    expected = condition.value
    if isinstance(expected, tuple):
        return tuple(sorted(aware(resolve_time(item, now)) for item in expected))
    # end if
    return aware(resolve_time(expected, now))
# end def


def value_hit(condition: ValueExpression, value: Any, now: datetime) -> bool:
    """Whether one value of the mail satisfies the condition, before the quantifier. Not for `presence`, which looks at all values at once."""
    match condition:
        case TextCondition() | HeaderCondition() | AddressCondition():
            return compare_text(condition.operator, value, condition.value, condition.case_sensitive)
        case NumberCondition():
            return compare_any(condition.operator, value, condition.value)
        case DateCondition():
            expected = expected_time(condition, now)
            if condition.operator == CompareOperator.between and not isinstance(expected, tuple):
                return False
            # end if
            return compare_any(condition.operator, aware(value), expected)
        case BoolCondition():
            return value == condition.value
    # end match
    raise ValueError(f"unsupported condition {condition!r}")
# end def


def presence_matches(condition: PresenceCondition[Never], values: list | None) -> bool:
    present = values is not None
    if condition.operator == PresenceOperator.exists:
        return present == condition.value
    # end if
    if not present:
        return False
    # end if
    is_empty = all(value == "" for value in values)
    return is_empty == condition.value
# end def


async def evaluate(expression: Expression[Never], mail: Mail, now: datetime | None = None) -> bool:
    """True if the mail matches. `now` is the reference for relative durations."""
    now = now or datetime.now(UTC)
    match expression:
        case AllExpression():
            for child in expression.conditions:
                if not await evaluate(child, mail, now):
                    return False
                # end if
            # end for
            return True
        case AnyExpression():
            for child in expression.conditions:
                if await evaluate(child, mail, now):
                    return True
                # end if
            # end for
            return False
        case NotExpression():
            return not await evaluate(expression.condition, mail, now)
        case PresenceCondition():
            return presence_matches(expression, await presence_values(expression, mail))
    # end match
    values = await leaf_values(expression, mail)
    if values is None:
        return False
    # end if
    quantifier = Quantifier.any if isinstance(expression, DateCondition) else expression.quantifier
    return quantify([value_hit(expression, value, now) for value in values], quantifier)
# end def
