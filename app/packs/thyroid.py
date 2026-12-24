"""The thyroid pack."""

from app.packs.base import PackDef, SymptomDef

THYROID = PackDef(
    key="thyroid",
    name="Thyroid",
    symptoms=(
        SymptomDef("feeling_cold", "Feeling cold"),
        SymptomDef("feeling_hot", "Feeling hot"),
        SymptomDef("dry_skin", "Dry skin"),
        SymptomDef("palpitations", "Palpitations"),
    ),
)
