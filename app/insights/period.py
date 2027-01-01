"""Symptoms that come more often during a period the person recorded.

For each tracked symptom, compare check-in days inside a recorded period
against the other check-in days. Periods are recorded on their own page, so
a day outside one only means none was recorded then (app/insights/days.py).
A period that wasn't recorded puts its days on the other side, which can
hide a pattern but never make one up, and someone who records no periods
never sees this one.

Period cramps are left out: they come with periods by definition, so the
pattern would always show and say nothing.

A symptom is shown only when it passes the thresholds in
app/insights/compare.py, the same as every other insight, and only when it
comes more often during a period, never less. The sentence never says cause
or trigger, and nothing here predicts a period.
"""

from app.insights.compare import count, difference, passes
from app.insights.days import Day
from app.insights.finding import Finding, as_labels
from app.packs import SYMPTOM_LABELS

TYPE = "symptom_during_period"

# Symptoms that are part of a period, so never a pattern worth showing.
LEFT_OUT = frozenset({"period_cramps"})


def _in_period(day: Day) -> bool:
    return day.in_period


def find(days: list[Day], window_days: int) -> list[Finding]:
    """The symptoms that pass the thresholds, biggest difference first.
    `window_days` is how far back `days` reach, for the sentence."""
    symptoms = sorted({key for day in days for key in day.tracked} - LEFT_OUT)
    findings = []
    for key in symptoms:
        counts = count(days, key, _in_period)
        if passes(counts):
            findings.append(_finding(key, counts, window_days))
    return sorted(findings, key=lambda f: f.strength, reverse=True)


def _finding(key: str, counts: dict[str, int], window_days: int) -> Finding:
    counts = {**counts, "window_days": window_days}
    return Finding(
        type=TYPE,
        subject=f"{key}+period",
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
    during, other = _sides(who)
    return (
        f"{label} on {counts['symptom_with']} of the {counts['days_with']} {during}, "
        f"and on {counts['symptom_without']} of the {counts['days_without']} {other}."
    )


def _sides(who: str) -> tuple[str, str]:
    return f"days in a period {who} recorded", "other days"


def sides(subject: str, counts: dict[str, int]) -> tuple[str, str]:
    """The two kinds of day compared, as the sentence on Patterns names
    them, for the labels of its bars: the sentence's own words, so the two
    can't say different things."""
    return as_labels(_sides("you"))


def in_my_words(subject: str, counts: dict[str, int]) -> str:
    """The insight's sentence in the person's own voice, for the summary they
    hand a doctor, which speaks as them throughout."""
    return _sentence(subject.removesuffix("+period"), counts, who="I")


def question(subject: str, counts: dict[str, int]) -> str:
    """The insight turned into a question for the doctor, in the person's own
    voice. It asks, never concludes; the person can edit it."""
    return f"{_compared(subject.removesuffix('+period'), counts, 'I')} Could they be related?"
