"""How often a symptom came on two kinds of check-in day, and whether the
difference is big enough to show. Every insight that compares two kinds of
day ("with dairy" and "without", say) counts and judges it here, so they all
use the same thresholds.

`side` says which kind a day is: True for the first ("with"), False for the
second ("without"), None when it can't be told. Days where that, or whether
the symptom was there, is unknown are left out of both sides.

The thresholds are fixed and explainable, not statistics. With many pairs
compared, some patterns will be chance, which is why every sentence says
"possible pattern". Only "more often" passes: "less often with dairy" would
read like a reason to eat it, and Nudge never advises.
"""

from collections.abc import Callable
from fractions import Fraction

from app.insights.days import Day

# At least this many days on each side.
MIN_DAYS_EACH_SIDE = 5
# The symptom on at least this many of the first kind of day.
MIN_SYMPTOM_DAYS = 3
# How much more often, e.g. 73% of days with it against 21% without.
MIN_DIFFERENCE = Fraction(25, 100)


def count(days: list[Day], key: str, side: Callable[[Day], bool | None]) -> dict[str, int]:
    """How many days of each kind, and on how many of them the symptom came.
    These names are stored with each insight, so they never change."""
    counts = {"days_with": 0, "symptom_with": 0, "days_without": 0, "symptom_without": 0}
    for day in days:
        present, first = day.had_symptom(key), side(day)
        if present is None or first is None:
            continue
        name = "with" if first else "without"
        counts[f"days_{name}"] += 1
        counts[f"symptom_{name}"] += present
    return counts


def difference(counts: dict[str, int]) -> Fraction:
    """How much more often on the first kind of day. Fractions, so a
    difference of exactly 25 points is exactly 25 points."""
    return Fraction(counts["symptom_with"], counts["days_with"]) - Fraction(
        counts["symptom_without"], counts["days_without"]
    )


def passes(counts: dict[str, int]) -> bool:
    return (
        counts["days_with"] >= MIN_DAYS_EACH_SIDE
        and counts["days_without"] >= MIN_DAYS_EACH_SIDE
        and counts["symptom_with"] >= MIN_SYMPTOM_DAYS
        and difference(counts) >= MIN_DIFFERENCE
    )
