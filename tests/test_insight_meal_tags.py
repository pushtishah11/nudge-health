"""The meal-tag insight, on made-up days built in memory (no database)."""

from datetime import date, timedelta
from fractions import Fraction

import pytest

from app.insights.days import Day
from app.insights.meal_tags import TYPE, find, in_my_words, question
from app.insights.refresh import IN_MY_WORDS, QUESTIONS


def _days(with_tag, symptom_with, without_tag, symptom_without, *, key="bloating", tag="dairy"):
    """Checked-in days where `key` is tracked and meals were logged:
    `with_tag` days had `tag` (the symptom on `symptom_with` of them),
    `without_tag` days didn't (the symptom on `symptom_without` of them)."""
    days = []
    for had_tag, total, sick in ((True, with_tag, symptom_with), (False, without_tag, symptom_without)):
        for n in range(total):
            days.append(_day(len(days), tracked={key}, logged={key} if n < sick else set(),
                             tags={tag} if had_tag else set(), has_meals=True))
    return days


def _day(n, *, tracked=(), logged=(), tags=(), has_meals=True) -> Day:
    return Day(
        log_date=date(2026, 9, 1) + timedelta(days=n),
        tracked=frozenset(tracked),
        logged=frozenset(logged),
        meal_tags=frozenset(tags),
        has_meals=has_meals,
    )


def test_a_pattern_is_described_with_its_counts():
    [finding] = find(_days(11, 8, 14, 3), window_days=90)

    assert (finding.type, finding.subject) == (TYPE, "bloating+dairy")
    assert finding.text == (
        "In the last 90 days: Bloating on 8 of the 11 days you logged dairy, and on "
        "3 of the 14 days you logged meals without it. A possible pattern, not proof."
    )
    assert finding.counts == {
        "days_with": 11, "symptom_with": 8, "days_without": 14, "symptom_without": 3, "window_days": 90,
    }
    assert finding.strength == Fraction(8, 11) - Fraction(3, 14)


@pytest.mark.parametrize(
    ("counts", "shown"),
    [
        ((10, 6, 20, 7), True),  # 60% against 35%: exactly 25 points
        ((10, 6, 20, 8), False),  # 60% against 40%: 20 points
        ((5, 5, 5, 0), True),  # just enough days on both sides
        ((4, 4, 20, 0), False),  # too few days with the tag
        ((20, 15, 4, 0), False),  # too few days without it
        ((5, 2, 20, 0), False),  # the symptom on too few days with the tag
        ((10, 3, 10, 9), False),  # less often with the tag (30% against 90%): never shown
        ((10, 0, 10, 0), False),  # never had the symptom
    ],
)
def test_the_thresholds(counts, shown):
    assert bool(find(_days(*counts), window_days=90)) is shown


def test_unknown_days_are_left_out():
    days = _days(5, 5, 5, 0)
    # Bloating logged on days it wasn't tracked, and on days with no meals:
    # neither may be counted on either side.
    days += [_day(100 + n, tracked={"gas"}, logged={"bloating"}, tags={"dairy"}) for n in range(3)]
    days += [_day(200 + n, tracked={"bloating"}, logged={"bloating"}, has_meals=False) for n in range(3)]

    [finding] = find(days, window_days=90)

    assert finding.counts["days_with"] == 5
    assert finding.counts["days_without"] == 5


def test_only_passing_pairs_biggest_difference_first():
    # Each symptom is tracked only on its own days, so the pairs don't mix.
    # The bigger one is second alphabetically, so the order can't come from the keys.
    days = _days(10, 6, 10, 0, key="acidity", tag="spicy")  # 60 points
    days += _days(10, 9, 10, 0, key="bloating", tag="dairy")  # 90 points

    found = find(days, window_days=90)

    assert [f.subject for f in found] == ["bloating+dairy", "acidity+spicy"]


def test_no_days_no_findings():
    assert find([], window_days=90) == []


def test_a_finding_becomes_a_question():
    counts = {"days_with": 11, "symptom_with": 8, "days_without": 14, "symptom_without": 3, "window_days": 90}

    assert question("stomach_pain+legumes", counts) == (
        "Stomach pain or cramps on 8 of the 11 days I logged legumes (like rajma, chana or dal), "
        "and on 3 of the 14 days without it. Could they be related?"
    )
    assert QUESTIONS[TYPE] is question


def test_a_finding_in_my_words_for_the_summary():
    counts = {"days_with": 11, "symptom_with": 8, "days_without": 14, "symptom_without": 3, "window_days": 90}

    assert in_my_words("stomach_pain+legumes", counts) == (
        "In the last 90 days: Stomach pain or cramps on 8 of the 11 days I logged legumes (like rajma, "
        "chana or dal), and on 3 of the 14 days I logged meals without it. A possible pattern, not proof."
    )
    assert IN_MY_WORDS[TYPE] is in_my_words


def test_in_my_words_differs_from_the_patterns_sentence_only_in_the_voice():
    [finding] = find(_days(10, 8, 10, 1), window_days=90)

    mine = in_my_words(finding.subject, finding.counts)

    assert "you" not in mine
    assert mine == finding.text.replace(" you ", " I ")
