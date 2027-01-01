"""Symptoms that come more often on days stress was rated 4 or 5.

For each tracked symptom, compare check-in days with stress rated 4 or 5
against days rated 1 to 3: the person's own scale, split down the middle.
The sentence gives those numbers and never says "high stress". A day with
no rating, or with the symptom not tracked, is left out (app/insights/days.py).

A symptom is shown only when it passes the thresholds in
app/insights/compare.py, the same as every other insight, and only when it
comes more often on the days rated 4 or 5, never less. The sentence never
says cause or trigger.
"""

from app.insights.compare import count, difference, passes
from app.insights.days import Day
from app.insights.finding import Finding, as_labels
from app.packs import SYMPTOM_LABELS

TYPE = "symptom_with_stress"

# Days rated this or more are one side ("4 or 5"); the rest the other ("1 to 3").
FROM_RATING = 4


def _rated_4_or_5(day: Day) -> bool | None:
    return None if day.stress is None else day.stress >= FROM_RATING


def find(days: list[Day], window_days: int) -> list[Finding]:
    """The symptoms that pass the thresholds, biggest difference first.
    `window_days` is how far back `days` reach, for the sentence."""
    symptoms = sorted({key for day in days for key in day.tracked})
    findings = []
    for key in symptoms:
        counts = count(days, key, _rated_4_or_5)
        if passes(counts):
            findings.append(_finding(key, counts, window_days))
    return sorted(findings, key=lambda f: f.strength, reverse=True)


def _finding(key: str, counts: dict[str, int], window_days: int) -> Finding:
    return Finding(
        type=TYPE,
        subject=f"{key}+stress",
        text=_sentence(key, counts, window_days, who="you", whose="your"),
        counts={**counts, "window_days": window_days},
        strength=difference(counts),
    )


def _sentence(key: str, counts: dict[str, int], window_days: int, *, who: str, whose: str) -> str:
    """The pattern in words: to the person ("you", "your") on Patterns, or in
    their own voice ("I", "my") on the summary. One sentence, so the two
    can't differ in anything but the voice."""
    label = SYMPTOM_LABELS.get(key, key.replace("_", " ").capitalize())
    rated_high, rated_low = _sides(who, whose)
    return (
        f"In the last {window_days} days: {label} on {counts['symptom_with']} of the "
        f"{counts['days_with']} {rated_high}, and on {counts['symptom_without']} of the "
        f"{counts['days_without']} {rated_low}. A possible pattern, not proof."
    )


def _sides(who: str, whose: str) -> tuple[str, str]:
    return f"days {who} rated {whose} stress 4 or 5", f"days {who} rated it 1 to 3"


def sides(subject: str, counts: dict[str, int]) -> tuple[str, str]:
    """The two kinds of day compared, as the sentence on Patterns names
    them, for the labels of its bars: the sentence's own words, so the two
    can't say different things."""
    return as_labels(_sides("you", "your"))


def in_my_words(subject: str, counts: dict[str, int]) -> str:
    """The insight's sentence in the person's own voice, for the summary they
    hand a doctor, which speaks as them throughout."""
    return _sentence(subject.removesuffix("+stress"), counts, counts["window_days"], who="I", whose="my")


def question(subject: str, counts: dict[str, int]) -> str:
    """The insight turned into a question for the doctor, in the person's own
    voice. It asks, never concludes; the person can edit it."""
    key = subject.removesuffix("+stress")
    return (
        f"{SYMPTOM_LABELS.get(key, key)} on {counts['symptom_with']} of the "
        f"{counts['days_with']} days I rated my stress 4 or 5, and on "
        f"{counts['symptom_without']} of the {counts['days_without']} days I rated it 1 to 3. "
        f"Could they be related?"
    )
