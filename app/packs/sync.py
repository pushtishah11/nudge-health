"""Copies the pack definitions in app/packs into the packs and symptoms tables.

Run it after migrations:
    python -m app.packs.sync

Safe to run any number of times. Rows are matched on their key: new keys are
added, and changed names or labels are updated. Nothing is ever deleted,
because people may have logged a symptom; keys that are in the database but
no longer in code are reported instead.
"""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionLocal
from app.models import Pack, Symptom
from app.packs import CORE_SYMPTOMS, PACKS
from app.packs.base import SymptomDef


def sync(session: Session) -> list[str]:
    """Bring the packs and symptoms tables in line with the definitions.

    Doesn't commit: the caller decides. Returns the keys found in the
    database that are no longer defined in code.
    """
    for pack in PACKS:
        pack_id = _upsert_pack(session, pack.key, pack.name)
        _upsert_symptoms(session, pack.symptoms, pack_id)
    _upsert_symptoms(session, CORE_SYMPTOMS, pack_id=None)
    return _keys_not_in_code(session)


def _upsert_pack(session: Session, key: str, name: str):
    # Insert the pack, or if its key already exists, update the name.
    # Either way, hand back its id so its symptoms can point at it.
    statement = insert(Pack).values(key=key, name=name)
    statement = statement.on_conflict_do_update(
        index_elements=[Pack.key], set_={"name": statement.excluded.name}
    ).returning(Pack.id)
    return session.execute(statement).scalar_one()


def _upsert_symptoms(session: Session, symptoms: tuple[SymptomDef, ...], pack_id) -> None:
    rows = [{"key": s.key, "label": s.label, "pack_id": pack_id} for s in symptoms]
    statement = insert(Symptom).values(rows)
    # Updating pack_id too means moving a symptom into core (or into a pack)
    # is just a change in the definition files.
    statement = statement.on_conflict_do_update(
        index_elements=[Symptom.key],
        set_={"label": statement.excluded.label, "pack_id": statement.excluded.pack_id},
    )
    session.execute(statement)


def _keys_not_in_code(session: Session) -> list[str]:
    pack_keys = {pack.key for pack in PACKS}
    symptom_keys = {s.key for s in CORE_SYMPTOMS}
    symptom_keys |= {s.key for pack in PACKS for s in pack.symptoms}

    stale_packs = set(session.scalars(select(Pack.key))) - pack_keys
    stale_symptoms = set(session.scalars(select(Symptom.key))) - symptom_keys
    return [f"pack {k}" for k in sorted(stale_packs)] + [
        f"symptom {k}" for k in sorted(stale_symptoms)
    ]


def main() -> None:
    with SessionLocal() as session:
        stale = sync(session)
        session.commit()

    symptom_count = len(CORE_SYMPTOMS) + sum(len(p.symptoms) for p in PACKS)
    print(f"Synced {len(PACKS)} packs and {symptom_count} symptoms.")
    for key in stale:
        print(f"Warning: {key} is in the database but no longer defined in code.")


if __name__ == "__main__":
    main()
