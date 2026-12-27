"""The PCOS pack."""

from app.packs.base import MarkerDef, PackDef, SymptomDef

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
    markers=(
        MarkerDef("total_testosterone", "Total testosterone"),
        MarkerDef("lh", "LH"),
        MarkerDef("fsh", "FSH"),
        MarkerDef("amh", "AMH"),
        MarkerDef("prolactin", "Prolactin"),
        MarkerDef("shbg", "SHBG"),
        MarkerDef("dhea_s", "DHEA-S"),
        MarkerDef("fasting_insulin", "Fasting insulin"),
    ),
)
