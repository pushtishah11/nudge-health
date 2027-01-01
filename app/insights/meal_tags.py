"""Symptoms that come more often on days with a meal tag.

For each tracked symptom and each meal tag, compare two kinds of day:
days with a meal that had the tag, and days with meals logged but none with
it. Days where either answer is unknown (the symptom wasn't tracked, or no
meals were logged) are left out; app/insights/days.py decides that.

A pair is shown only when it passes the thresholds in app/insights/compare.py:
enough days on both sides, and the symptom clearly more common with the tag,
never less. About 100 pairs are compared, so some patterns will be chance.
"""

from app.insights.compare import count, difference, passes
from app.insights.days import Day
from app.insights.finding import Finding, as_labels
from app.packs import MEAL_TAG_NAMES, SYMPTOM_LABELS, MealTag

TYPE = "symptom_with_meal_tag"


def find(days: list[Day], window_days: int) -> list[Finding]:
    """The pairs that pass the thresholds, biggest difference first.
    `window_days` is how far back `days` reach, for the sentence."""
    symptoms = sorted({key for day in days for key in day.tracked})
    findings = []
    for key in symptoms:
        for tag in MealTag:
            # A day with meals logged is one side or the other; one without
            # says nothing about the tag.
            counts = count(days, key, lambda day: day.had_tag(tag))
            if passes(counts):
                findings.append(_finding(key, tag, counts, window_days))
    return sorted(findings, key=lambda f: f.strength, reverse=True)


def _finding(key: str, tag: MealTag, counts: dict[str, int], window_days: int) -> Finding:
    return Finding(
        type=TYPE,
        subject=f"{key}+{tag.value}",
        text=_sentence(key, tag, counts, window_days, who="you"),
        counts={**counts, "window_days": window_days},
        strength=difference(counts),
    )


def _sentence(key: str, tag: MealTag, counts: dict[str, int], window_days: int, *, who: str) -> str:
    """The pattern in words: to the person ("you") on Patterns, or in their
    own voice ("I") on the summary. One sentence, so the two can't differ in
    anything but the voice."""
    label = SYMPTOM_LABELS.get(key, key.replace("_", " ").capitalize())
    with_it, without_it = _sides(tag, who)
    return (
        f"In the last {window_days} days: {label} on {counts['symptom_with']} of the "
        f"{counts['days_with']} {with_it}, and on {counts['symptom_without']} of the "
        f"{counts['days_without']} {without_it}. A possible pattern, not proof."
    )


def _sides(tag: MealTag, who: str) -> tuple[str, str]:
    return f"days {who} logged {MEAL_TAG_NAMES[tag]}", f"days {who} logged meals without it"


def sides(subject: str, counts: dict[str, int]) -> tuple[str, str]:
    """The two kinds of day compared, as the sentence on Patterns names
    them, for the labels of its bars: the sentence's own words, so the two
    can't say different things."""
    _, tag = subject.split("+")
    return as_labels(_sides(MealTag(tag), "you"))


def in_my_words(subject: str, counts: dict[str, int]) -> str:
    """The insight's sentence in the person's own voice, for the summary they
    hand a doctor, which speaks as them throughout."""
    key, tag = subject.split("+")
    return _sentence(key, MealTag(tag), counts, counts["window_days"], who="I")


def question(subject: str, counts: dict[str, int]) -> str:
    """The insight turned into a question for the doctor, in the person's own
    voice. It asks, never concludes; the person can edit it."""
    key, tag = subject.split("+")
    return (
        f"{SYMPTOM_LABELS.get(key, key)} on {counts['symptom_with']} of the "
        f"{counts['days_with']} days I logged {MEAL_TAG_NAMES[MealTag(tag)]}, and on "
        f"{counts['symptom_without']} of the {counts['days_without']} days without it. "
        f"Could they be related?"
    )
