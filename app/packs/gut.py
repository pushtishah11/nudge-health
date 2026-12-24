"""Core symptoms. Gut is core: every user gets these, so they belong to no pack.

A symptom that fits more than one pack also lives here (e.g. hair fall,
which fits both PCOS and thyroid).

Red-flag symptoms (blood in stool, severe pain, ...) are deliberately not in
any catalog: they are never logged, they get a "see a doctor" reply.
"""

from app.packs.base import SymptomDef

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
