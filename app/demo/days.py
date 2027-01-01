"""Kiara's made-up days: what she says each evening, and the draft of it.

Made-up data for the demo account, never a real person's. Every day comes
from one fixed random seed, so the demo is the same each time it's made,
and three patterns are built in so Patterns has something to find:
bloating more often on days with dairy, and on days rated 4 or 5 for
stress, and fatigue more often during her periods. Each message says exactly what its draft holds, as a real
check-in's would, half in English and half in Hinglish. She also says when
a period starts and ends, and whether she took her medicines, so those go
through chat too.

Nothing here touches the database: app/demo/make.py writes these days
through the same code a real person's check-ins go through.
"""

import random
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.chat.draft import (
    Draft,
    DraftActivity,
    DraftBowel,
    DraftDay,
    DraftDose,
    DraftMeal,
    DraftSymptom,
    PeriodSaid,
)
from app.demo.records import PERIOD_DAYS, PERIOD_STARTS, THYRONORM, VITAMIN_D, VITAMIN_D_FROM
from app.models.moments import PartOfDay
from app.packs import MealTag

SEED = 2026
# About 1 day in 6 has no check-in, so gaps show as gaps.
NO_CHECK_IN = 1 / 6
# About 1 day in 12 she says she forgot her Thyronorm.
FORGETS = 1 / 12

# What Kiara tracks: gut symptoms, and some from the PCOS and thyroid packs.
TRACKED = [
    "bloating", "gas", "acidity", "constipation", "fatigue", "headache", "acne", "feeling_cold", "period_cramps",
]


@dataclass(frozen=True)
class Meal:
    words: str
    tags: tuple[MealTag, ...] = ()


BREAKFASTS = [
    Meal("poha", (MealTag.ONION_GARLIC,)),
    Meal("paneer paratha", (MealTag.DAIRY, MealTag.WHEAT)),
    Meal("upma"),
    Meal("curd with fruit", (MealTag.DAIRY,)),
    Meal("toast and eggs", (MealTag.WHEAT,)),
]
LUNCHES = [
    Meal("rajma chawal", (MealTag.LEGUMES, MealTag.ONION_GARLIC)),
    Meal("dal roti", (MealTag.LEGUMES, MealTag.WHEAT)),
    Meal("curd rice", (MealTag.DAIRY,)),
    Meal("veg pulao"),
    Meal("chole bhature", (MealTag.LEGUMES, MealTag.WHEAT, MealTag.FRIED)),
]
DINNERS = [
    Meal("khichdi", (MealTag.LEGUMES,)),
    Meal("paneer tikka", (MealTag.DAIRY, MealTag.SPICY)),
    Meal("masala dosa", (MealTag.SPICY,)),
    Meal("roti sabzi", (MealTag.WHEAT,)),
    Meal("maggi", (MealTag.WHEAT, MealTag.SPICY)),
]
# (what, minutes): minutes only where she says a number.
ACTIVITIES = [("evening walk", 30), ("yoga", 20), ("walk", None), ("badminton", 45), ("yoga", None)]

# How she says a symptom, by severity, in each voice. Never a word the
# safety rules read as severe.
SYMPTOM_WORDS = {
    "bloating": "bloating",
    "gas": "gas",
    "acidity": "acidity",
    "constipation": "constipation",
    "fatigue": "tiredness",
    "headache": "headache",
    "acne": "acne",
    "feeling_cold": "feeling cold",
    "period_cramps": "period cramps",
}
HOW_BAD = {"english": {1: "a little", 2: "quite a bit of"}, "hinglish": {1: "thodi", 2: "kaafi"}}


@dataclass(frozen=True)
class CheckIn:
    text: str
    draft: Draft


def made_up_days(days: list[date]) -> dict[date, CheckIn]:
    """A check-in for most of these days, oldest first, the same every time.
    Always one on the day a period starts or ends, since chat can only
    record it on its own day."""
    rng = random.Random(SEED)
    check_ins = {}
    for index, day in enumerate(days):
        # Drawn on every day, so whether a day is skipped never shifts the rest.
        skipped = rng.random() < NO_CHECK_IN
        period = _period_on(index)
        check_in = _day(rng, day, index, period)
        if period or not skipped:
            check_ins[day] = check_in
    return check_ins


def _period_on(index: int) -> PeriodSaid | None:
    if index in PERIOD_STARTS:
        return "started"
    if index - (PERIOD_DAYS - 1) in PERIOD_STARTS:
        return "ended"
    return None


def _in_period(index: int) -> bool:
    # Every day of a period, read from the periods she records, so the two agree.
    return any(start <= index < start + PERIOD_DAYS for start in PERIOD_STARTS)


def _day(rng: random.Random, day: date, index: int, period: PeriodSaid | None) -> CheckIn:
    voice = rng.choice(["english", "hinglish"])
    meals = [
        (rng.choice(BREAKFASTS), PartOfDay.MORNING),
        (rng.choice(LUNCHES), PartOfDay.AFTERNOON),
        (rng.choice(DINNERS), PartOfDay.EVENING),
    ]
    tags = {tag for meal, _ in meals for tag in meal.tags}
    stress = rng.choices([1, 2, 3, 4, 5], weights=[2, 4, 4, 3, 1])[0]
    energy = rng.choices([1, 2, 3, 4, 5], weights=[1, 3, 4, 3, 1])[0]
    mood = rng.choices([1, 2, 3, 4, 5], weights=[1, 2, 4, 4, 2])[0]
    sleep = Decimal(rng.choice(["5.5", "6", "6.5", "7", "7", "7.5", "8", "8.5"]))

    # The built-in patterns, and some symptoms that come and go on their own.
    during_period = _in_period(index)
    chances = {
        "bloating": 0.12 + (0.5 if MealTag.DAIRY in tags else 0) + (0.25 if stress >= 4 else 0),
        "gas": 0.2,
        "acidity": 0.1 + (0.15 if MealTag.SPICY in tags else 0),
        "fatigue": 0.1 + (0.35 if energy <= 2 else 0) + (0.4 if during_period else 0),
        "headache": 0.08 + (0.2 if sleep < 6.5 else 0),
        "acne": 0.15,
        "feeling_cold": 0.1,
    }
    symptoms = [
        DraftSymptom(symptom_key=key, severity=rng.choice([1, 1, 2]))
        for key, chance in chances.items()
        if rng.random() < chance
    ]

    none_today = rng.random() < 0.07
    constipated = not none_today and rng.random() < 0.08
    if none_today:
        bowel = []
    elif constipated:
        bowel = [DraftBowel(stool_type=2)]
        symptoms.append(DraftSymptom(symptom_key="constipation", severity=1))
    else:
        bowel = [DraftBowel(stool_type=rng.choice([3, 4, 4, 5])) for _ in range(rng.choice([1, 1, 2]))]

    if period == "started":
        symptoms.append(DraftSymptom(symptom_key="period_cramps", severity=2))
    # In her words; the app matches them to her medicines by name.
    doses = [DraftDose(said=THYRONORM.lower(), taken=rng.random() >= FORGETS)]
    if day.weekday() == 6 and index >= VITAMIN_D_FROM:
        doses.append(DraftDose(said=VITAMIN_D.lower(), taken=True))

    activity = rng.choice(ACTIVITIES) if rng.random() < 0.35 else None
    draft = Draft(
        day=DraftDay(energy=energy, mood=mood, stress=stress, sleep_hours=sleep, no_bowel_movement=none_today),
        symptoms=symptoms,
        meals=[DraftMeal(description=meal.words, tags=list(meal.tags), part_of_day=when) for meal, when in meals],
        bowel=bowel,
        doses=doses,
        activities=[DraftActivity(what=activity[0], minutes=activity[1])] if activity else [],
        period=period,
    )
    return CheckIn(text=_say(voice, draft), draft=draft)


def _say(voice: str, draft: Draft) -> str:
    """The message that draft was made from, in her voice for the day."""
    english = voice == "english"
    breakfast, lunch, dinner = (meal.description for meal in draft.meals)
    parts = [
        f"Breakfast was {breakfast}, lunch {lunch} and dinner {dinner}."
        if english
        else f"Aaj breakfast mein {breakfast}, lunch mein {lunch} aur dinner mein {dinner}."
    ]
    if draft.symptoms:
        felt = [f"{HOW_BAD[voice][s.severity]} {SYMPTOM_WORDS[s.symptom_key]}" for s in draft.symptoms]
        parts.append(f"Had {_and(felt, english)}." if english else f"{_and(felt, english).capitalize()} thi.")
    day = draft.day
    hours = f"{day.sleep_hours:g}"
    parts.append(
        f"Slept {hours} hours. Energy {day.energy}, mood {day.mood}, stress {day.stress}."
        if english
        else f"{hours} ghante soyi. Energy {day.energy}, mood {day.mood}, stress {day.stress}."
    )
    parts.append(_bowel(draft, english))
    for activity in draft.activities:
        parts.append(_activity(activity, english))
    for dose in draft.doses:
        parts.append(_dose(dose, english))
    if draft.period:
        parts.append(_period(draft.period, english))
    return " ".join(parts)


def _dose(dose: DraftDose, english: bool) -> str:
    if dose.said == VITAMIN_D.lower():
        return "Took vitamin D too." if english else "Vitamin D bhi li."
    if dose.taken:
        return f"Took my {dose.said}." if english else f"{dose.said.capitalize()} le li."
    return f"Forgot my {dose.said}." if english else f"{dose.said.capitalize()} lena bhool gayi."


def _period(said: PeriodSaid, english: bool) -> str:
    if said == "started":
        return "Period started today." if english else "Aaj period start hua."
    return "Period ended today." if english else "Aaj period khatam hua."


def _bowel(draft: Draft, english: bool) -> str:
    if draft.day.no_bowel_movement:
        return "No bowel movement today." if english else "Aaj potty nahi hui."
    types = _and([str(b.stool_type) for b in draft.bowel], english)
    if len(draft.bowel) == 1:
        return f"Bowel movement once, type {types}." if english else f"Ek baar potty gayi, type {types}."
    return f"Bowel movements twice, types {types}." if english else f"Do baar potty gayi, type {types}."


def _activity(activity: DraftActivity, english: bool) -> str:
    if activity.minutes is None:
        return f"Did some {activity.what}." if english else f"Thoda {activity.what} kiya."
    return (
        f"Did {activity.minutes} minutes of {activity.what}."
        if english
        else f"{activity.minutes} minute {activity.what} kiya."
    )


def _and(words: list[str], english: bool) -> str:
    if len(words) == 1:
        return words[0]
    return f"{', '.join(words[:-1])} {'and' if english else 'aur'} {words[-1]}"
