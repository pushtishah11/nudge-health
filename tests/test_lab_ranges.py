"""A lab value is below, within or above its own report's range, and only a
plain number with a range printed is compared at all."""

from decimal import Decimal

import pytest

from app.labs.ranges import Position, plain_number, position


@pytest.mark.parametrize(
    ("text", "number"),
    [("4.31", Decimal("4.31")), ("12", Decimal("12")), ("-0.5", Decimal("-0.5")),
     (" 7.0 ", Decimal("7.0"))],
)
def test_a_plain_number_is_read_as_printed(text, number):
    assert plain_number(text) == number


def test_every_printed_digit_is_kept():
    assert str(plain_number("4.310")) == "4.310"


@pytest.mark.parametrize(
    "text",
    ["<0.01", ">100", "Negative", "1,200", "4,31", "", "4.31 mIU/L", ".5", "5.", "+5",
     "1e3", "NaN", "Infinity"],
)
def test_anything_else_is_not_a_number(text):
    assert plain_number(text) is None


def d(text: str | None) -> Decimal | None:
    return None if text is None else Decimal(text)


@pytest.mark.parametrize(
    ("value", "low", "high", "expected"),
    [
        ("0.2", "0.4", "4.0", Position.BELOW),
        ("0.4", "0.4", "4.0", Position.WITHIN),
        ("2.5", "0.4", "4.0", Position.WITHIN),
        ("4.0", "0.4", "4.0", Position.WITHIN),
        ("4.31", "0.4", "4.0", Position.ABOVE),
        # One-sided ranges: "< 5.0" and "> 30".
        ("5.0", None, "5.0", Position.WITHIN),
        ("5.1", None, "5.0", Position.ABOVE),
        ("-3", None, "5.0", Position.WITHIN),
        ("29.9", "30", None, Position.BELOW),
        ("30", "30", None, Position.WITHIN),
        ("1000", "30", None, Position.WITHIN),
    ],
)
def test_a_value_sits_against_its_reports_range(value, low, high, expected):
    assert position(d(value), d(low), d(high)) == expected


def test_nothing_is_compared_without_a_range():
    assert position(Decimal("4.31"), None, None) is None


def test_nothing_is_compared_without_a_number():
    assert position(None, Decimal("0.4"), Decimal("4.0")) is None
