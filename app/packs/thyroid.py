"""The thyroid pack."""

from app.packs.base import MarkerDef, PackDef, SymptomDef

THYROID = PackDef(
    key="thyroid",
    name="Thyroid",
    symptoms=(
        SymptomDef("feeling_cold", "Feeling cold"),
        SymptomDef("feeling_hot", "Feeling hot"),
        SymptomDef("dry_skin", "Dry skin"),
        SymptomDef("palpitations", "Palpitations"),
    ),
    markers=(
        MarkerDef("tsh", "TSH"),
        MarkerDef("free_t4", "Free T4"),
        MarkerDef("free_t3", "Free T3"),
        MarkerDef("anti_tpo", "Anti-TPO"),
    ),
)
