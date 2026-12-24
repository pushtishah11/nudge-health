"""The shapes a pack definition is written in."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SymptomDef:
    # Stable name used by code and stored in the database. Never change it
    # once released: logged entries point at it. The label can change freely.
    key: str
    label: str


@dataclass(frozen=True)
class PackDef:
    key: str
    name: str
    symptoms: tuple[SymptomDef, ...]
