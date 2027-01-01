"""The period insight, on made-up days built in memory (no database)."""

from datetime import date, timedelta
from fractions import Fraction

import pytest

from app.insights.days import Day
from app.insights.period import TYPE, find, in_my_words, question
from app.insights.refresh import IN_MY_WORDS, INSIGHTS, QUESTIONS


def _days(during, symptom_during, other, symptom_other, *, key="bloating"):
    """Checked-in days where `key` is tracked: `during` days in a recorded
    period (the symptom on `symptom_during` of them), and `other` days
    outside one (the symptom on `symptom_other` of them)."""
    days = []
    for in_period, total, sick in ((True, during, symptom_during), (False, other, symptom_other)):
        for n in range(total):
            days.append(_day(len(days), tracked={key}, logged={key} if n < sick else set(), in_period=in_period))
    return days


def _day(n, *, tracked=(), logged=(), in_period=False) -> Day:
    return Day(
        log_date=date(2026, 9, 1) + timedelta(days=n),
        tracked=frozenset(tracked),
        logged=frozenset(logged),
        meal_tags=frozenset(),
        has_meals=False,
        in_period=in_period,
    )


def test_a_pattern_is_described_with_its_counts():
    [finding] = find(_days(8, 6, 52, 9), window_days=90)

    assert (finding.type, finding.subject) == (TYPE, "bloating+period")
    assert finding.text == (
        "In the last 90 days: Bloating on 6 of the 8 days in a period you recorded, and on "
        "9 of the 52 other days. A possible pattern, not proof."
    )
    assert finding.counts == {
        "days_with": 8, "symptom_with": 6, "days_without": 52, "symptom_without": 9, "window_days": 90,
    }
    assert finding.strength == Fraction(6, 8) - Fraction(9, 52)


@pytest.mark.parametrize(
    ("counts", "shown"),
    [
        ((10, 6, 20, 7), True),  # 60% against 35%: exactly 25 points
        ((10, 6, 20, 8), False),  # 60% against 40%: 20 points
        ((5, 5, 6, 0), True),  # just enough days on both sides
        ((4, 4, 20, 0), False),  # too few days in a period
        ((5, 5, 4, 0), False),  # too few other days
        ((5, 2, 20, 0), False),  # the symptom on too few period days
        ((10, 3, 10, 9), False),  # less often during a period: never shown
        ((10, 0, 10, 0), False),  # never had the symptom
    ],
)
def test_the_thresholds(counts, shown):
    assert bool(find(_days(*counts), window_days=90)) is shown


def test_period_cramps_are_never_a_pattern():
    days = _days(8, 8, 20, 0, key="period_cramps") + _days(8, 8, 20, 0, key="pelvic_pain")

    assert [f.subject for f in find(days, window_days=90)] == ["pelvic_pain+period"]


def test_untracked_days_are_left_out():
    days = _days(5, 5, 6, 0)
    # Bloating logged on period days when it wasn't tracked: not counted.
    days += [_day(100 + n, tracked={"gas"}, logged={"bloating"}, in_period=True) for n in range(3)]

    [finding] = find(days, window_days=90)

    assert (finding.counts["days_with"], finding.counts["days_without"]) == (5, 6)


def test_no_periods_recorded_no_findings():
    # Every day outside a period: nothing to compare.
    assert find(_days(0, 0, 30, 10), window_days=90) == []
    assert find([], window_days=90) == []


def test_only_passing_symptoms_biggest_difference_first():
    # The bigger one is second alphabetically, so the order can't come from the keys.
    days = _days(10, 6, 11, 0, key="acidity")  # 60 points
    days += _days(10, 9, 11, 0, key="bloating")  # 90 points
    days += _days(10, 1, 11, 0, key="gas")  # on too few days

    assert [f.subject for f in find(days, window_days=90)] == ["bloating+period", "acidity+period"]


def test_the_sentence_never_judges_predicts_or_advises():
    [finding] = find(_days(8, 6, 52, 9), window_days=90)

    for word in ("cause", "trigger", "should", "late", "next", "expect", "cycle", "normal", "regular"):
        assert word not in finding.text.lower()


def test_a_finding_becomes_a_question():
    counts = {"days_with": 8, "symptom_with": 6, "days_without": 52, "symptom_without": 9, "window_days": 90}

    assert question("stomach_pain+period", counts) == (
        "Stomach pain or cramps on 6 of the 8 days in a period I recorded, "
        "and on 9 of the 52 other days. Could they be related?"
    )


def test_a_finding_in_my_words_for_the_summary():
    counts = {"days_with": 8, "symptom_with": 6, "days_without": 52, "symptom_without": 9, "window_days": 90}

    assert in_my_words("stomach_pain+period", counts) == (
        "In the last 90 days: Stomach pain or cramps on 6 of the 8 days in a period I recorded, "
        "and on 9 of the 52 other days. A possible pattern, not proof."
    )


def test_in_my_words_differs_from_the_patterns_sentence_only_in_the_voice():
    [finding] = find(_days(10, 8, 11, 1), window_days=90)

    mine = in_my_words(finding.subject, finding.counts)

    assert "you" not in mine
    assert mine == finding.text.replace(" you ", " I ")


def test_it_is_counted_with_the_others():
    assert find in INSIGHTS
    assert QUESTIONS[TYPE] is question
    assert IN_MY_WORDS[TYPE] is in_my_words
