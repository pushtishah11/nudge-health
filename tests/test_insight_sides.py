"""The labels for a pattern's bars, on made-up days built in memory (no
database). Every kind of pattern is found from the same days, so a new kind
is checked here as soon as it's in INSIGHTS."""

import sys
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.insights.days import Day
from app.insights.refresh import INSIGHTS, SIDES, WINDOW_DAYS


def _day(n: int, *, first_side: bool) -> Day:
    # Bloating on every day of the first kind, for every comparison at once:
    # dairy and spicy food (two tags, so no label can be one tag's), stress
    # rated 5, 5 hours of sleep, inside a period. None on the others: meals
    # without tags, stress 1, 8 hours, no period.
    return Day(
        log_date=date(2026, 9, 1) + timedelta(days=n),
        tracked=frozenset({"bloating"}),
        logged=frozenset({"bloating"} if first_side else ()),
        meal_tags=frozenset({"dairy", "spicy"} if first_side else ()),
        has_meals=True,
        stress=5 if first_side else 1,
        sleep_hours=Decimal("5" if first_side else "8"),
        in_period=first_side,
    )


DAYS = [_day(n, first_side=n < 10) for n in range(22)]
FINDINGS = [finding for find in INSIGHTS for finding in find(DAYS, WINDOW_DAYS)]


def test_every_kind_of_pattern_is_found_here():
    # So the tests below cover each one.
    assert {finding.type for finding in FINDINGS} == {sys.modules[find.__module__].TYPE for find in INSIGHTS}


@pytest.mark.parametrize(
    ("subject", "labels"),
    [
        ("bloating+dairy", ("Days you logged dairy", "Days you logged meals without it")),
        ("bloating+spicy", ("Days you logged spicy food", "Days you logged meals without it")),
        ("bloating+stress", ("Days you rated your stress 4 or 5", "Days you rated it 1 to 3")),
        ("bloating+sleep", ("Days after you slept under 8 hours", "Days after you slept 8 hours or more")),
        ("bloating+period", ("Days in a period you recorded", "Other days")),
    ],
)
def test_each_kind_of_pattern_names_its_two_sides(subject, labels):
    [finding] = [f for f in FINDINGS if f.subject == subject]

    assert SIDES[finding.type](finding.subject, finding.counts) == labels


@pytest.mark.parametrize("finding", FINDINGS, ids=lambda f: f.subject)
def test_each_label_is_the_sentences_own_words_with_its_count(finding):
    first, second = SIDES[finding.type](finding.subject, finding.counts)

    # "on 10 of the 10 days you logged dairy": the label, with its count before it.
    assert f"{finding.counts['days_with']} {first[0].lower()}{first[1:]}" in finding.text
    assert f"{finding.counts['days_without']} {second[0].lower()}{second[1:]}" in finding.text


@pytest.mark.parametrize("finding", FINDINGS, ids=lambda f: f.subject)
def test_no_label_judges(finding):
    labels = " ".join(SIDES[finding.type](finding.subject, finding.counts)).lower()

    for word in ("high", "low", "poor", "bad", "good", "short", "enough", "normal", "should"):
        assert word not in labels.split()
