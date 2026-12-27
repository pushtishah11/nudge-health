"""Where a lab value sits against the range printed on its own report.

Only ever the report's own range, never reference values of ours, and only
below, within or above it: never "normal" or "abnormal". Nothing here is
stored; it's worked out each time from a result's value and range.
"""

import re
from decimal import Decimal
from enum import StrEnum

# "4.31", "12", "-0.5". Anything else ("<0.01", "Negative", "1,200") isn't a
# plain number, so it's shown as printed and never compared.
_PLAIN_NUMBER = re.compile(r"-?\d+(\.\d+)?")


class Position(StrEnum):
    BELOW = "below"
    WITHIN = "within"
    ABOVE = "above"


def plain_number(text: str) -> Decimal | None:
    """The value as a number, if the report printed a plain one.

    Symbols aren't read: "<0.01" against a range of 0.4-4.0 looks clearly
    below, but guessing what a symbol means is how a comparison goes wrong,
    and "not compared" is always safe. A comma could be thousands ("1,200")
    or a decimal point ("4,31"), so it isn't read either.
    """
    text = text.strip()
    return Decimal(text) if _PLAIN_NUMBER.fullmatch(text) else None


def position(
    value: Decimal | None, low: Decimal | None, high: Decimal | None
) -> Position | None:
    """Below, within or above the range, or None when there's nothing to
    compare: a value that isn't a plain number, or no range printed.

    Both ends count as within. A one-sided range ("< 5.0") has only one end,
    and a stored range can't tell "< 5.0" from "<= 5.0", so a value exactly
    on an end is within, whichever way the report wrote it.
    """
    if value is None or (low is None and high is None):
        return None
    if low is not None and value < low:
        return Position.BELOW
    if high is not None and value > high:
        return Position.ABOVE
    return Position.WITHIN
