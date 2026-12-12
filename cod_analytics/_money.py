"""Strict plain-decimal amount parsing."""

import re
from decimal import Decimal


def amount(value, *, decimal_separator="."):
    """Parse up to 28 integer and six fractional digits; no grouping/exponents."""
    if decimal_separator not in (".", ","):
        raise ValueError("decimal separator must be a dot or comma")
    text = str(value).strip()
    pattern = rf"[0-9]{{1,28}}(?:{re.escape(decimal_separator)}[0-9]{{1,6}})?"
    if not re.fullmatch(pattern, text):
        raise ValueError("invalid non-negative amount (plain decimal required)")
    return Decimal(text.replace(decimal_separator, "."))
