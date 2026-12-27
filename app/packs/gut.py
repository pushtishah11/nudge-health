"""Core symptoms. Gut is core: every user gets these, so they belong to no pack.

A symptom that fits more than one pack also lives here (e.g. hair fall,
which fits both PCOS and thyroid).

Red-flag symptoms (blood in stool, severe pain, ...) are deliberately not in
any catalog: they are never logged, they get a "see a doctor" reply.

Core lab markers live here too: the tests that fit gut and more than one
pack (iron and vitamins, inflammation, blood sugar).

Meal tags live here too, because gut is core and every user's meals get them.
"""

from enum import StrEnum

from app.packs.base import MarkerDef, SymptomDef

CORE_SYMPTOMS = (
    SymptomDef("bloating", "Bloating"),
    SymptomDef("gas", "Gas"),
    SymptomDef("stomach_pain", "Stomach pain or cramps"),
    SymptomDef("acidity", "Acidity or heartburn"),
    SymptomDef("nausea", "Nausea"),
    SymptomDef("burping", "Burping"),
    SymptomDef("loss_of_appetite", "Loss of appetite"),
    SymptomDef("constipation", "Constipation"),
    SymptomDef("diarrhoea", "Diarrhoea"),
    SymptomDef("fatigue", "Fatigue"),
    SymptomDef("headache", "Headache"),
    SymptomDef("brain_fog", "Brain fog"),
    SymptomDef("hair_fall", "Hair fall"),
)

CORE_MARKERS = (
    MarkerDef("haemoglobin", "Haemoglobin"),
    MarkerDef("ferritin", "Ferritin"),
    MarkerDef("vitamin_b12", "Vitamin B12"),
    MarkerDef("vitamin_d", "Vitamin D"),
    MarkerDef("crp", "CRP"),
    MarkerDef("fasting_glucose", "Fasting glucose"),
    MarkerDef("hba1c", "HbA1c"),
    MarkerDef("ttg_iga", "tTG-IgA (coeliac screen)"),
)


class MealTag(StrEnum):
    """Labels for what was in a meal, so insights can count things like
    "bloating on 8 of 11 days with dairy". They describe a meal and never
    judge it: no tag means healthy or unhealthy. Stored in meals.tags, so a
    value must never change once released; add new tags instead."""

    DAIRY = "dairy"
    WHEAT = "wheat"
    SPICY = "spicy"
    FRIED = "fried"
    CAFFEINE = "caffeine"
    ALCOHOL = "alcohol"
    LEGUMES = "legumes"  # rajma, chana, dal
    ONION_GARLIC = "onion_garlic"


# How each tag reads, in a sentence or beside a checkbox. Plain descriptions,
# never judgements. Unlike the values, these can be reworded.
MEAL_TAG_NAMES = {
    MealTag.DAIRY: "dairy",
    MealTag.WHEAT: "wheat",
    MealTag.SPICY: "spicy food",
    MealTag.FRIED: "fried food",
    MealTag.CAFFEINE: "caffeine",
    MealTag.ALCOHOL: "alcohol",
    MealTag.LEGUMES: "legumes (like rajma, chana or dal)",
    MealTag.ONION_GARLIC: "onion or garlic",
}
