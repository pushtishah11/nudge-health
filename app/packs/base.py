"""The shapes a pack definition is written in."""

from dataclasses import dataclass


@dataclass(frozen=True)
class SymptomDef:
    # Stable name used by code and stored in the database. Never change it
    # once released: logged entries point at it. The label can change freely.
    key: str
    label: str


@dataclass(frozen=True)
class MarkerDef:
    # Our stable name for a lab test, stored in lab_results.marker_key so the
    # same test from different labs lines up. Never change it once released.
    # The label is what the person picks from, not what a report prints.
    key: str
    label: str


@dataclass(frozen=True)
class PackDef:
    key: str
    name: str
    symptoms: tuple[SymptomDef, ...]
    markers: tuple[MarkerDef, ...]
