"""The catalog: core symptoms, each pack with its symptoms, and meal tags.

The setup screen uses this to show pre-ticked lists. It's the same for
everyone and holds no personal data, so it needs no sign-in.

It reads the database (filled by `python -m app.packs.sync`) rather than the
definition files, because onboarding checks keys against the database: what
this lists is exactly what can be chosen. Meal tags come from the code: they
aren't stored as a table, only as values in meals.tags.
"""

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import SessionDep
from app.models import Pack, Symptom
from app.packs import MEAL_TAG_NAMES

router = APIRouter(tags=["catalog"])


class SymptomOut(BaseModel):
    key: str
    label: str


class PackOut(BaseModel):
    key: str
    name: str
    symptoms: list[SymptomOut]


class MealTagOut(BaseModel):
    value: str  # what is stored, e.g. "legumes"
    name: str  # what is shown, e.g. "legumes (like rajma, chana or dal)"


class CatalogOut(BaseModel):
    core: list[SymptomOut]
    packs: list[PackOut]
    meal_tags: list[MealTagOut]


@router.get("/catalog", response_model=CatalogOut)
def read_catalog(session: SessionDep) -> CatalogOut:
    # Alphabetical, so the order is stable and easy to scan.
    symptoms = session.scalars(select(Symptom).order_by(Symptom.label)).all()
    packs = session.scalars(select(Pack).order_by(Pack.name)).all()

    def symptoms_in(pack_id) -> list[SymptomOut]:
        return [
            SymptomOut(key=s.key, label=s.label) for s in symptoms if s.pack_id == pack_id
        ]

    return CatalogOut(
        core=symptoms_in(None),
        packs=[
            PackOut(key=p.key, name=p.name, symptoms=symptoms_in(p.id)) for p in packs
        ],
        # In the order they're defined, which groups similar ones together.
        meal_tags=[MealTagOut(value=tag, name=name) for tag, name in MEAL_TAG_NAMES.items()],
    )
