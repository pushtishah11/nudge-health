"""The shared comparison every two-sided insight uses, on made-up days built
in memory (no database). The meal-tag and other insights' own tests check
the thresholds through them; these check the counting itself, with a side
that has nothing to do with meals."""

from datetime import date, timedelta
from fractions import Fraction

from app.insights.compare import MIN_DAYS_EACH_SIDE, MIN_DIFFERENCE, MIN_SYMPTOM_DAYS, count, difference, passes
from app.insights.days import Day


def _day(n, *, tracked=("bloating",), logged=()) -> Day:
    return Day(
        log_date=date(2026, 9, 1) + timedelta(days=n),
        tracked=frozenset(tracked),
        logged=frozenset(logged),
        meal_tags=frozenset(),
        has_meals=False,
    )


# Days 0-9 are the first kind, 10-19 the second, and 20 and on can't be told.
def _side(day: Day) -> bool | None:
    n = (day.log_date - date(2026, 9, 1)).days
    return None if n >= 20 else n < 10


def test_each_side_counts_its_days_and_the_days_the_symptom_came():
    days = [_day(n, logged={"bloating"} if n in (0, 1, 2, 10) else ()) for n in range(20)]

    assert count(days, "bloating", _side) == {
        "days_with": 10, "symptom_with": 3, "days_without": 10, "symptom_without": 1,
    }


def test_a_day_whose_side_or_symptom_is_unknown_is_left_out():
    days = [_day(n, logged={"bloating"}) for n in range(20, 25)]  # side unknown
    days += [_day(n, tracked=(), logged={"bloating"}) for n in range(5)]  # not tracked

    assert count(days, "bloating", _side) == {
        "days_with": 0, "symptom_with": 0, "days_without": 0, "symptom_without": 0,
    }


def test_the_difference_is_exact():
    counts = {"days_with": 10, "symptom_with": 6, "days_without": 20, "symptom_without": 7}

    assert difference(counts) == Fraction(25, 100) == MIN_DIFFERENCE
    assert passes(counts)


def test_the_thresholds_are_the_ones_written_down():
    assert (MIN_DAYS_EACH_SIDE, MIN_SYMPTOM_DAYS, MIN_DIFFERENCE) == (5, 3, Fraction(1, 4))
