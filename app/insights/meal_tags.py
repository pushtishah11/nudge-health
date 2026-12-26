"""Symptoms that come more often on days with a meal tag.

For each tracked symptom and each meal tag, compare two kinds of day:
days with a meal that had the tag, and days with meals logged but none with
it. Days where either answer is unknown (the symptom wasn't tracked, or no
meals were logged) are left out; app/insights/days.py decides that.

A pair is shown only when there are enough days on both sides and the
symptom is clearly more common with the tag. These are fixed, explainable
thresholds, not statistics. With about 100 pairs compared, some patterns
will be chance, which is why every sentence says "possible pattern".

Only "more often" is shown. "Less bloating on dairy days" would read like a
reason to eat dairy, and Nudge never advises.
"""

from fractions import Fraction

from app.insights.days import Day
from app.insights.finding import Finding
from app.packs import SYMPTOM_LABELS, MealTag

TYPE = "symptom_with_meal_tag"

# At least this many days with the tag, and as many without it.
MIN_DAYS_EACH_SIDE = 5
# The symptom on at least this many of the days with the tag.
MIN_SYMPTOM_DAYS = 3
# How much more often, e.g. 73% of days with it against 21% without.
MIN_DIFFERENCE = Fraction(25, 100)

# How each tag reads in a sentence. Plain descriptions, never judgements.
TAG_NAMES = {
    MealTag.DAIRY: "dairy",
    MealTag.WHEAT: "wheat",
    MealTag.SPICY: "spicy food",
    MealTag.FRIED: "fried food",
    MealTag.CAFFEINE: "caffeine",
    MealTag.ALCOHOL: "alcohol",
    MealTag.LEGUMES: "legumes (like rajma, chana or dal)",
    MealTag.ONION_GARLIC: "onion or garlic",
}


def find(days: list[Day], window_days: int) -> list[Finding]:
    """The pairs that pass the thresholds, biggest difference first.
    `window_days` is how far back `days` reach, for the sentence."""
    symptoms = sorted({key for day in days for key in day.tracked})
    findings = []
    for key in symptoms:
        for tag in MealTag:
            counts = _count(days, key, tag)
            if _passes(counts):
                findings.append(_finding(key, tag, counts, window_days))
    return sorted(findings, key=lambda f: f.strength, reverse=True)


def _count(days: list[Day], key: str, tag: MealTag) -> dict[str, int]:
    counts = {"days_with": 0, "symptom_with": 0, "days_without": 0, "symptom_without": 0}
    for day in days:
        present, ate = day.had_symptom(key), day.had_tag(tag)
        if present is None or ate is None:
            continue
        side = "with" if ate else "without"
        counts[f"days_{side}"] += 1
        counts[f"symptom_{side}"] += present
    return counts


def _difference(counts: dict[str, int]) -> Fraction:
    # Fractions, so a difference of exactly 25 points is exactly 25 points.
    return Fraction(counts["symptom_with"], counts["days_with"]) - Fraction(
        counts["symptom_without"], counts["days_without"]
    )


def _passes(counts: dict[str, int]) -> bool:
    return (
        counts["days_with"] >= MIN_DAYS_EACH_SIDE
        and counts["days_without"] >= MIN_DAYS_EACH_SIDE
        and counts["symptom_with"] >= MIN_SYMPTOM_DAYS
        and _difference(counts) >= MIN_DIFFERENCE
    )


def _finding(key: str, tag: MealTag, counts: dict[str, int], window_days: int) -> Finding:
    label = SYMPTOM_LABELS.get(key, key.replace("_", " ").capitalize())
    text = (
        f"In the last {window_days} days: {label} on {counts['symptom_with']} of the "
        f"{counts['days_with']} days you logged {TAG_NAMES[tag]}, and on "
        f"{counts['symptom_without']} of the {counts['days_without']} days you logged "
        f"meals without it. A possible pattern, not proof."
    )
    return Finding(
        type=TYPE,
        subject=f"{key}+{tag.value}",
        text=text,
        counts={**counts, "window_days": window_days},
        strength=_difference(counts),
    )


def question(subject: str, counts: dict[str, int]) -> str:
    """The insight turned into a question for the doctor, in the person's own
    voice. It asks, never concludes; the person can edit it."""
    key, tag = subject.split("+")
    return (
        f"{SYMPTOM_LABELS.get(key, key)} on {counts['symptom_with']} of the "
        f"{counts['days_with']} days I logged {TAG_NAMES[MealTag(tag)]}, and on "
        f"{counts['symptom_without']} of the {counts['days_without']} days without it. "
        f"Could they be related?"
    )
