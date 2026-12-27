"""Condition packs. Gut is core and every user gets it; the other packs add
their own symptoms and lab markers (and later, their own questions).

To add a pack: write its file and list it in PACKS. Nothing else changes.
"""

from app.packs.gut import CORE_MARKERS, CORE_SYMPTOMS, MEAL_TAG_NAMES, MealTag
from app.packs.pcos import PCOS
from app.packs.thyroid import THYROID

PACKS = (PCOS, THYROID)

# Every symptom in the catalog: core first, then each pack's.
ALL_SYMPTOMS = CORE_SYMPTOMS + tuple(s for pack in PACKS for s in pack.symptoms)

# Each symptom's label by its key, e.g. "bloating" -> "Bloating".
SYMPTOM_LABELS = {s.key: s.label for s in ALL_SYMPTOMS}

# Every lab marker, core first. Markers live only in code, not in a table:
# lab_results.marker_key is plain text, so there's nothing to keep in sync.
ALL_MARKERS = CORE_MARKERS + tuple(m for pack in PACKS for m in pack.markers)

__all__ = [
    "ALL_MARKERS",
    "ALL_SYMPTOMS",
    "CORE_MARKERS",
    "CORE_SYMPTOMS",
    "MEAL_TAG_NAMES",
    "PACKS",
    "SYMPTOM_LABELS",
    "MealTag",
]
