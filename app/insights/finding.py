"""What every insight returns: a possible pattern, with its counts.

Insights are worked out from check-in days with plain counting, never an
LLM. A finding is stored as one row in the insights table, found again by
its type and subject, so recomputing updates the same row.
"""

from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Finding:
    # Which insight found it, e.g. "symptom_with_meal_tag".
    type: str
    # What it is about, e.g. "bloating+dairy". Stable, so a dismissal sticks.
    subject: str
    # The sentence shown, counts included. Never advice, never a cause.
    text: str
    # The numbers behind the sentence, e.g. {"days_with": 11, ...}.
    counts: dict[str, int]
    # How big the difference is, only for showing the biggest first.
    strength: Fraction


def as_labels(sides: tuple[str, str]) -> tuple[str, str]:
    """A pattern's two side phrases, as its sentence says them ("days you
    logged dairy"), made into labels for its bars ("Days you logged dairy")."""
    first, second = sides
    return first[0].upper() + first[1:], second[0].upper() + second[1:]
