"""The PCOS pack."""

from app.packs.base import PackDef, SymptomDef

PCOS = PackDef(
    key="pcos",
    name="PCOS",
    symptoms=(
        SymptomDef("acne", "Acne"),
        SymptomDef("excess_hair_growth", "Extra hair growth"),
        SymptomDef("period_cramps", "Period cramps"),
        SymptomDef("pelvic_pain", "Pelvic pain"),
        SymptomDef("mood_swings", "Mood swings"),
    ),
)
