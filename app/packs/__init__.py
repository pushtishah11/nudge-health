"""Condition packs. Gut is core and every user gets it; the other packs add
their own symptoms (and later, their own questions and lab markers).

To add a pack: write its file and list it in PACKS. Nothing else changes.
"""

from app.packs.gut import CORE_SYMPTOMS, MEAL_TAG_NAMES, MealTag
from app.packs.pcos import PCOS
from app.packs.thyroid import THYROID

PACKS = (PCOS, THYROID)

# Every symptom in the catalog: core first, then each pack's.
ALL_SYMPTOMS = CORE_SYMPTOMS + tuple(s for pack in PACKS for s in pack.symptoms)

# Each symptom's label by its key, e.g. "bloating" -> "Bloating".
SYMPTOM_LABELS = {s.key: s.label for s in ALL_SYMPTOMS}

__all__ = ["ALL_SYMPTOMS", "CORE_SYMPTOMS", "MEAL_TAG_NAMES", "PACKS", "SYMPTOM_LABELS", "MealTag"]
