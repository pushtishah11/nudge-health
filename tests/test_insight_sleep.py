"""The sleep insight, on made-up days built in memory (no database)."""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction

import pytest

from app.insights.days import Day
from app.insights.refresh import IN_MY_WORDS, INSIGHTS, QUESTIONS
from app.insights.sleep import TYPE, find, in_my_words, question


def _days(short, symptom_short, long, symptom_long, *, key="bloating", short_hours="6", long_hours="7.5"):
    """Checked-in days where `key` is tracked: `short` days after a night of
    `short_hours` (the symptom on `symptom_short` of them), and `long` days
    after `long_hours` (the symptom on `symptom_long` of them)."""
    days = []
    for hours, total, sick in ((short_hours, short, symptom_short), (long_hours, long, symptom_long)):
        for n in range(total):
            days.append(_day(len(days), tracked={key}, logged={key} if n < sick else set(), sleep=hours))
    return days


def _day(n, *, tracked=(), logged=(), sleep=None) -> Day:
    return Day(
        log_date=date(2026, 9, 1) + timedelta(days=n),
        tracked=frozenset(tracked),
        logged=frozenset(logged),
        meal_tags=frozenset(),
        has_meals=False,
        sleep_hours=None if sleep is None else Decimal(sleep),
    )


def test_a_pattern_is_described_with_its_counts():
    [finding] = find(_days(9, 7, 20, 4), window_days=90)

    assert (finding.type, finding.subject) == (TYPE, "bloating+sleep")
    assert finding.text == (
        "In the last 90 days: Bloating on 7 of the 9 days after you slept under 7.5 hours, and on "
        "4 of the 20 days after you slept 7.5 hours or more. A possible pattern, not proof."
    )
    assert finding.counts == {
        "days_with": 9, "symptom_with": 7, "days_without": 20, "symptom_without": 4,
        "middle_tenths": 75, "window_days": 90,
    }
    assert finding.strength == Fraction(7, 9) - Fraction(4, 20)


@pytest.mark.parametrize(
    ("counts", "shown"),
    [
        ((10, 6, 20, 7), True),  # 60% against 35%: exactly 25 points
        ((10, 6, 20, 8), False),  # 60% against 40%: 20 points
        ((5, 5, 6, 0), True),  # just enough days on both sides
        ((4, 4, 20, 0), False),  # too few shorter nights
        ((5, 2, 20, 0), False),  # the symptom after too few shorter nights
        ((10, 3, 10, 9), False),  # less often after shorter nights: never shown
        ((10, 0, 10, 0), False),  # never had the symptom
    ],
)
def test_the_thresholds(counts, shown):
    assert bool(find(_days(*counts), window_days=90)) is shown


def test_the_split_is_the_persons_own_middle_night():
    # Nights of 5, 6, 7 and 8 hours, 5 of each: the lower middle is 6, as on
    # the doctor summary, so only the 5-hour nights are under it.
    days = [
        _day(n, tracked={"bloating"}, logged={"bloating"} if hours == "5" else set(), sleep=hours)
        for n, hours in enumerate(["5", "6", "7", "8"] * 5)
    ]

    [finding] = find(days, window_days=90)

    assert finding.counts["middle_tenths"] == 60
    assert (finding.counts["days_with"], finding.counts["days_without"]) == (5, 15)
    assert "under 6 hours" in finding.text and "6 hours or more" in finding.text


def test_a_night_of_the_middle_is_on_the_longer_side():
    # Every night 7 hours: none is under the middle, so nothing to compare.
    assert find(_days(10, 10, 10, 0, short_hours="7", long_hours="7"), window_days=90) == []


def test_unknown_days_are_left_out():
    days = _days(5, 5, 6, 0)
    # Bloating on days with no sleep given, and on days it wasn't tracked:
    # neither may be counted on either side.
    days += [_day(100 + n, tracked={"bloating"}, logged={"bloating"}) for n in range(3)]
    # Their 9-hour nights still count towards the middle, which stays 7.5.
    days += [_day(200 + n, tracked={"gas"}, logged={"bloating"}, sleep="9") for n in range(3)]

    [finding] = find(days, window_days=90)

    assert (finding.counts["days_with"], finding.counts["days_without"]) == (5, 6)


def test_only_passing_symptoms_biggest_difference_first():
    # The bigger one is second alphabetically, so the order can't come from the keys.
    days = _days(10, 6, 11, 0, key="acidity")  # 60 points
    days += _days(10, 9, 11, 0, key="bloating")  # 90 points
    days += _days(10, 1, 11, 0, key="gas")  # on too few days

    found = find(days, window_days=90)

    assert [f.subject for f in found] == ["bloating+sleep", "acidity+sleep"]


def test_no_nights_given_no_findings():
    assert find([], window_days=90) == []
    assert find([_day(n, tracked={"bloating"}, logged={"bloating"}) for n in range(20)], window_days=90) == []


def test_hours_read_plainly():
    [finding] = find(_days(5, 5, 6, 0, short_hours="6.0", long_hours="7.0"), window_days=90)

    assert "under 7 hours" in finding.text
    [finding] = find(_days(5, 5, 6, 0, short_hours="8", long_hours="10"), window_days=90)
    assert "under 10 hours" in finding.text


def test_the_sentence_never_judges_or_advises():
    [finding] = find(_days(9, 7, 20, 4), window_days=90)

    for word in ("poor", "bad", "enough", "short ", "should", "more sleep", "cause", "trigger"):
        assert word not in finding.text.lower()


def test_a_finding_becomes_a_question():
    counts = {
        "days_with": 9, "symptom_with": 7, "days_without": 20, "symptom_without": 4,
        "middle_tenths": 65, "window_days": 90,
    }

    assert question("stomach_pain+sleep", counts) == (
        "Stomach pain or cramps on 7 of the 9 days after I slept under 6.5 hours, "
        "and on 4 of the 20 days after I slept 6.5 hours or more. Could they be related?"
    )


def test_it_is_counted_with_the_others():
    assert find in INSIGHTS
    assert QUESTIONS[TYPE] is question
    assert IN_MY_WORDS[TYPE] is in_my_words


def test_a_finding_in_my_words_for_the_summary():
    counts = {
        "days_with": 9, "symptom_with": 7, "days_without": 20, "symptom_without": 4,
        "middle_tenths": 65, "window_days": 90,
    }

    assert in_my_words("stomach_pain+sleep", counts) == (
        "In the last 90 days: Stomach pain or cramps on 7 of the 9 days after I slept under 6.5 hours, "
        "and on 4 of the 20 days after I slept 6.5 hours or more. A possible pattern, not proof."
    )


def test_in_my_words_differs_from_the_patterns_sentence_only_in_the_voice():
    [finding] = find(_days(10, 8, 11, 1), window_days=90)

    mine = in_my_words(finding.subject, finding.counts)

    assert "you" not in mine
    assert mine == finding.text.replace(" you ", " I ")
