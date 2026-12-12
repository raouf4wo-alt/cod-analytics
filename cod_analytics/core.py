"""Snapshot metrics with exact money and transparent denominators."""

import re
from collections import Counter
from dataclasses import dataclass
from decimal import (
    ROUND_HALF_EVEN,
    Context,
    Decimal,
    DivisionByZero,
    InvalidOperation,
    Overflow,
    localcontext,
)

from ._io import read_rows
from ._money import amount

STATUSES = ("pending", "in_transit", "delivered", "returned", "cancelled", "failed")
MONEY = (
    "booked_amount",
    "delivered_cod",
    "received_total",
    "delivered_received",
    "outstanding_cod",
    "overpaid_cod",
    "received_on_undelivered",
)
ZERO = Decimal(0)
_ARITHMETIC_CONTEXT = Context(
    prec=64,
    rounding=ROUND_HALF_EVEN,
    Emin=-999999,
    Emax=999999,
    capitals=1,
    clamp=0,
    flags=[],
    traps=[InvalidOperation, DivisionByZero, Overflow],
)


@dataclass(frozen=True)
class MetricsSchema:
    id_column: str = "order_id"
    amount_column: str = "expected_amount"
    received_column: str = "received_amount"
    status_column: str = "status"
    currency_column: str = "currency"
    decimal_separator: str = "."

    def __post_init__(self):
        columns = [
            self.id_column,
            self.amount_column,
            self.received_column,
            self.status_column,
            self.currency_column,
        ]
        if any(not isinstance(c, str) or not c.strip() for c in columns):
            raise ValueError("column names must be non-empty strings")
        if len(columns) != len(set(columns)):
            raise ValueError("column mappings must be distinct")
        if self.decimal_separator not in (".", ","):
            raise ValueError("decimal separator must be a dot or comma")


def _state():
    return {"counts": Counter(), **{field: ZERO for field in MONEY}, "covered": ZERO}


def _add(state, status, expected, received):
    state["counts"][status] += 1
    state["booked_amount"] += expected
    state["received_total"] += received
    if status == "delivered":
        state["delivered_cod"] += expected
        state["delivered_received"] += received
        state["covered"] += min(expected, received)
        state["outstanding_cod"] += max(expected - received, ZERO)
        state["overpaid_cod"] += max(received - expected, ZERO)
    else:
        state["received_on_undelivered"] += received


def _rate(numerator, denominator):
    if not denominator:
        return None
    return format(
        (Decimal(numerator) / Decimal(denominator)).quantize(
            Decimal("0.000001"), rounding=ROUND_HALF_EVEN
        ),
        "f",
    )


def _finish(state):
    counts = state["counts"]
    total = sum(counts.values())
    attempted = counts["delivered"] + counts["returned"] + counts["failed"]
    return {
        "order_count": total,
        "status_counts": {status: counts[status] for status in STATUSES},
        **{field: format(state[field], "f") for field in MONEY},
        "delivery_rate": _rate(counts["delivered"], total),
        "return_rate": _rate(counts["returned"], attempted),
        "attempt_success_rate": _rate(counts["delivered"], attempted),
        "cancellation_rate": _rate(counts["cancelled"], total),
        "settlement_rate": _rate(state["covered"], state["delivered_cod"]),
    }


def _group_columns(group_by):
    if isinstance(group_by, str):
        raise ValueError("group_by must be a sequence of column names, not a string")
    columns = tuple(group_by)
    if any(not isinstance(c, str) or not c.strip() for c in columns):
        raise ValueError("group columns must be non-empty strings")
    if len(columns) != len(set(columns)):
        raise ValueError("group columns must be distinct")
    return columns


def _calculate(numbered_rows, schema, group_by, currency):
    group_by = _group_columns(group_by)
    if currency is not None and (
        not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)
    ):
        raise ValueError("currency must be a three-letter uppercase code")
    overall, groups, seen = _state(), {}, set()
    currency_presence = None
    with localcontext(_ARITHMETIC_CONTEXT):
        for line, row in numbered_rows:

            def text(column):
                value = row.get(column, "")
                if not isinstance(value, str):
                    raise ValueError(f"record {line}: {column} must be a string")
                return value.strip()

            order_id = text(schema.id_column)
            if not order_id or order_id in seen:
                raise ValueError(f"record {line}: missing or duplicate order ID")
            seen.add(order_id)
            status = text(schema.status_column)
            if status not in STATUSES:
                raise ValueError(f"record {line}: unknown status")
            try:
                expected = amount(
                    text(schema.amount_column), decimal_separator=schema.decimal_separator
                )
                received = amount(
                    text(schema.received_column) or "0", decimal_separator=schema.decimal_separator
                )
            except ValueError as exc:
                raise ValueError(f"record {line}: invalid amount") from exc
            has_currency = schema.currency_column in row
            if currency_presence is not None and has_currency != currency_presence:
                raise ValueError(f"record {line}: inconsistent currency field presence")
            currency_presence = has_currency
            if has_currency:
                value = text(schema.currency_column)
                if not re.fullmatch(r"[A-Z]{3}", value):
                    raise ValueError(f"record {line}: invalid currency code")
                if currency is not None and value != currency:
                    raise ValueError(f"record {line}: mixed or conflicting currencies")
                currency = value
            key = tuple(text(column) for column in group_by)
            if any(not value for value in key):
                raise ValueError(f"record {line}: missing group value")
            _add(overall, status, expected, received)
            if group_by:
                _add(groups.setdefault(key, _state()), status, expected, received)
        return {
            "currency": currency,
            "overall": _finish(overall),
            "groups": [
                {"group": dict(zip(group_by, key)), "metrics": _finish(groups[key])}
                for key in sorted(groups)
            ],
        }


def calculate_metrics(rows, *, schema=None, group_by=(), currency=None):
    """Calculate a validated snapshot from an iterable of string dictionaries."""
    return _calculate(enumerate(rows, 2), schema or MetricsSchema(), group_by, currency)


def analyze_csv(
    path, *, schema=None, group_by=(), currency=None, delimiter=",", encoding="utf-8-sig"
):
    schema = schema or MetricsSchema()
    group_by = _group_columns(group_by)
    required = {schema.id_column, schema.amount_column, schema.status_column, *group_by}
    return _calculate(
        read_rows(path, required, delimiter=delimiter, encoding=encoding),
        schema,
        group_by,
        currency,
    )
