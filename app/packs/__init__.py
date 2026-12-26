"""Condition packs. Gut is core and every user gets it; the other packs add
their own symptoms (and later, their own questions and lab markers).

To add a pack: write its file and list it in PACKS. Nothing else changes.
"""

from app.packs.gut import CORE_SYMPTOMS, MealTag
from app.packs.pcos import PCOS
from app.packs.thyroid import THYROID

PACKS = (PCOS, THYROID)

__all__ = ["CORE_SYMPTOMS", "PACKS", "MealTag"]
