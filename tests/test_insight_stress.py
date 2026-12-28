"""The stress insight, on made-up days built in memory (no database)."""

from datetime import date, timedelta
from fractions import Fraction

import pytest

from app.insights.days import Day
from app.insights.refresh import IN_MY_WORDS, INSIGHTS, QUESTIONS
from app.insights.stress import TYPE, find, in_my_words, question


def _days(rated_high, symptom_high, rated_low, symptom_low, *, key="bloating", high=4, low=3):
    """Checked-in days where `key` is tracked: `rated_high` days with stress
    rated `high` (the symptom on `symptom_high` of them), and `rated_low`
    days rated `low` (the symptom on `symptom_low` of them)."""
    days = []
    for stress, total, sick in ((high, rated_high, symptom_high), (low, rated_low, symptom_low)):
        for n in range(total):
            days.append(_day(len(days), tracked={key}, logged={key} if n < sick else set(), stress=stress))
    return days


def _day(n, *, tracked=(), logged=(), stress=None) -> Day:
    return Day(
        log_date=date(2026, 9, 1) + timedelta(days=n),
        tracked=frozenset(tracked),
        logged=frozenset(logged),
        meal_tags=frozenset(),
        has_meals=False,
        stress=stress,
    )


def test_a_pattern_is_described_with_its_counts():
    [finding] = find(_days(9, 7, 20, 4), window_days=90)

    assert (finding.type, finding.subject) == (TYPE, "bloating+stress")
    assert finding.text == (
        "In the last 90 days: Bloating on 7 of the 9 days you rated your stress 4 or 5, and on "
        "4 of the 20 days you rated it 1 to 3. A possible pattern, not proof."
    )
    assert finding.counts == {
        "days_with": 9, "symptom_with": 7, "days_without": 20, "symptom_without": 4, "window_days": 90,
    }
    assert finding.strength == Fraction(7, 9) - Fraction(4, 20)


@pytest.mark.parametrize(
    ("counts", "shown"),
    [
        ((10, 6, 20, 7), True),  # 60% against 35%: exactly 25 points
        ((10, 6, 20, 8), False),  # 60% against 40%: 20 points
        ((5, 5, 5, 0), True),  # just enough days on both sides
        ((4, 4, 20, 0), False),  # too few days rated 4 or 5
        ((20, 15, 4, 0), False),  # too few days rated 1 to 3
        ((5, 2, 20, 0), False),  # the symptom on too few days rated 4 or 5
        ((10, 3, 10, 9), False),  # less often when rated 4 or 5: never shown
        ((10, 0, 10, 0), False),  # never had the symptom
    ],
)
def test_the_thresholds(counts, shown):
    assert bool(find(_days(*counts), window_days=90)) is shown


@pytest.mark.parametrize(("high", "low"), [(4, 3), (5, 1), (5, 2)])
def test_4_and_5_are_one_side_and_1_to_3_the_other(high, low):
    [finding] = find(_days(5, 5, 5, 0, high=high, low=low), window_days=90)

    assert (finding.counts["days_with"], finding.counts["days_without"]) == (5, 5)


def test_3_is_not_on_the_4_or_5_side():
    # Every day rated 3: there is nothing to compare with.
    assert find(_days(0, 0, 10, 10), window_days=90) == []
    assert find(_days(10, 10, 0, 0, high=3), window_days=90) == []


def test_unknown_days_are_left_out():
    days = _days(5, 5, 5, 0)
    # Bloating on days with no stress rating, and on days it wasn't tracked:
    # neither may be counted on either side.
    days += [_day(100 + n, tracked={"bloating"}, logged={"bloating"}) for n in range(3)]
    days += [_day(200 + n, tracked={"gas"}, logged={"bloating"}, stress=5) for n in range(3)]

    [finding] = find(days, window_days=90)

    assert (finding.counts["days_with"], finding.counts["days_without"]) == (5, 5)


def test_only_passing_symptoms_biggest_difference_first():
    # The bigger one is second alphabetically, so the order can't come from the keys.
    days = _days(10, 6, 10, 0, key="acidity")  # 60 points
    days += _days(10, 9, 10, 0, key="bloating")  # 90 points
    days += _days(10, 1, 10, 0, key="gas")  # on too few days

    found = find(days, window_days=90)

    assert [f.subject for f in found] == ["bloating+stress", "acidity+stress"]


def test_no_days_no_findings():
    assert find([], window_days=90) == []


def test_a_finding_becomes_a_question():
    counts = {"days_with": 9, "symptom_with": 7, "days_without": 20, "symptom_without": 4, "window_days": 90}

    assert question("stomach_pain+stress", counts) == (
        "Stomach pain or cramps on 7 of the 9 days I rated my stress 4 or 5, "
        "and on 4 of the 20 days I rated it 1 to 3. Could they be related?"
    )


def test_it_is_counted_with_the_others():
    assert find in INSIGHTS
    assert QUESTIONS[TYPE] is question
    assert IN_MY_WORDS[TYPE] is in_my_words


def test_a_finding_in_my_words_for_the_summary():
    counts = {"days_with": 9, "symptom_with": 7, "days_without": 20, "symptom_without": 4, "window_days": 90}

    assert in_my_words("stomach_pain+stress", counts) == (
        "In the last 90 days: Stomach pain or cramps on 7 of the 9 days I rated my stress 4 or 5, "
        "and on 4 of the 20 days I rated it 1 to 3. A possible pattern, not proof."
    )


def test_in_my_words_differs_from_the_patterns_sentence_only_in_the_voice():
    [finding] = find(_days(10, 8, 10, 1), window_days=90)

    mine = in_my_words(finding.subject, finding.counts)

    assert "you" not in mine
    assert mine == finding.text.replace(" you ", " I ").replace(" your ", " my ")
