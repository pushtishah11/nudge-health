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
from app.insights.finding import Finding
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
    label = SYMPTOM_LABELS.get(key, key.replace("_", " ").capitalize())
    text = (
        f"In the last {window_days} days: {label} on {counts['symptom_with']} of the "
        f"{counts['days_with']} days you logged {MEAL_TAG_NAMES[tag]}, and on "
        f"{counts['symptom_without']} of the {counts['days_without']} days you logged "
        f"meals without it. A possible pattern, not proof."
    )
    return Finding(
        type=TYPE,
        subject=f"{key}+{tag.value}",
        text=text,
        counts={**counts, "window_days": window_days},
        strength=difference(counts),
    )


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
