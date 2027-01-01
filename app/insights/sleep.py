"""Symptoms that come more often after the person's shorter nights.

The sleep given in a check-in is the night before that day, so each day's
symptoms are compared with the night just before them. For each tracked
symptom, compare check-in days after a night under the person's own middle
night against days after one of the middle or longer. The middle is the same
"middle night" the doctor summary shows, worked out from the nights in the
window, so the split is the person's own and never a number of ours. The
sentence names it in hours and never says "poor", "short" or "enough".

A day with no sleep given, or with the symptom not tracked, is left out
(app/insights/days.py). A symptom is shown only when it passes the
thresholds in app/insights/compare.py, the same as every other insight, and
only when it comes more often after the shorter nights, never less. The
sentence never says cause or trigger, or anything about sleeping more.
"""

import statistics
from collections.abc import Callable
from decimal import Decimal

from app.insights.compare import count, difference, passes
from app.insights.days import Day
from app.insights.finding import Finding, as_labels
from app.packs import SYMPTOM_LABELS

TYPE = "symptom_with_sleep"


def find(days: list[Day], window_days: int) -> list[Finding]:
    """The symptoms that pass the thresholds, biggest difference first.
    `window_days` is how far back `days` reach, for the sentence."""
    nights = sorted(day.sleep_hours for day in days if day.sleep_hours is not None)
    if not nights:
        return []
    middle = statistics.median_low(nights)
    shorter = _shorter_than(middle)
    symptoms = sorted({key for day in days for key in day.tracked})
    findings = []
    for key in symptoms:
        counts = count(days, key, shorter)
        if passes(counts):
            findings.append(_finding(key, counts, middle, window_days))
    return sorted(findings, key=lambda f: f.strength, reverse=True)


def _shorter_than(middle: Decimal) -> Callable[[Day], bool | None]:
    def shorter(day: Day) -> bool | None:
        return None if day.sleep_hours is None else day.sleep_hours < middle
    return shorter


def _finding(key: str, counts: dict[str, int], middle: Decimal, window_days: int) -> Finding:
    # Counts are stored as whole numbers, so the middle is kept in tenths of
    # an hour, the precision sleep is logged in.
    counts = {**counts, "middle_tenths": int(middle * 10), "window_days": window_days}
    return Finding(
        type=TYPE,
        subject=f"{key}+sleep",
        text=_sentence(key, counts, who="you"),
        counts=counts,
        strength=difference(counts),
    )


def _sentence(key: str, counts: dict[str, int], *, who: str) -> str:
    """The pattern in words: to the person ("you") on Patterns, or in their
    own voice ("I") on the summary. One sentence, so the two can't differ in
    anything but the voice."""
    return f"In the last {counts['window_days']} days: {_compared(key, counts, who)} A possible pattern, not proof."


def _compared(key: str, counts: dict[str, int], who: str) -> str:
    label = SYMPTOM_LABELS.get(key, key.replace("_", " ").capitalize())
    shorter, longer = _sides(counts, who)
    return (
        f"{label} on {counts['symptom_with']} of the {counts['days_with']} {shorter}, "
        f"and on {counts['symptom_without']} of the {counts['days_without']} {longer}."
    )


def _sides(counts: dict[str, int], who: str) -> tuple[str, str]:
    middle = _hours(counts["middle_tenths"])
    return f"days after {who} slept under {middle}", f"days after {who} slept {middle} or more"


def sides(subject: str, counts: dict[str, int]) -> tuple[str, str]:
    """The two kinds of day compared, as the sentence on Patterns names
    them, for the labels of its bars: the sentence's own words, so the two
    can't say different things."""
    return as_labels(_sides(counts, "you"))


def _hours(tenths: int) -> str:
    # 70 reads as "7 hours", 65 as "6.5 hours", and 100 as "10 hours", never
    # the "1E+1" a normalised Decimal prints by itself.
    return f"{(Decimal(tenths) / 10).normalize():f} hours"


def in_my_words(subject: str, counts: dict[str, int]) -> str:
    """The insight's sentence in the person's own voice, for the summary they
    hand a doctor, which speaks as them throughout."""
    return _sentence(subject.removesuffix("+sleep"), counts, who="I")


def question(subject: str, counts: dict[str, int]) -> str:
    """The insight turned into a question for the doctor, in the person's own
    voice. It asks, never concludes; the person can edit it."""
    return f"{_compared(subject.removesuffix('+sleep'), counts, 'I')} Could they be related?"
