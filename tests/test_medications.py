"""Which medicine a dose in a chat message was: plain matching by name,
with made-up medicines (no database)."""

import uuid
from datetime import date

from app.medications import MedicationOut, match_medicine, taken_between


def _medicine(name, started=None, stopped=None) -> MedicationOut:
    return MedicationOut(id=uuid.uuid4(), name=name, dose=None, started_on=started, stopped_on=stopped)


THYRONORM, VITAMIN_D, IRON = _medicine("Thyronorm"), _medicine("Vitamin D"), _medicine("Iron")
MEDS = [THYRONORM, VITAMIN_D, IRON]


def test_a_name_in_the_words_is_that_medicine_whatever_the_capitals():
    assert match_medicine(MEDS, "Thyronorm") == THYRONORM.id
    assert match_medicine(MEDS, "took my THYRONORM tablet") == THYRONORM.id
    assert match_medicine(MEDS, "vitamin d, after lunch") == VITAMIN_D.id
    assert match_medicine(MEDS, "iron ki goli") == IRON.id


def test_words_without_a_name_are_never_guessed():
    assert match_medicine(MEDS, "my thyroid tablet") is None
    assert match_medicine(MEDS, "my tablet") is None
    assert match_medicine([], "Iron") is None


def test_only_whole_words_count():
    # "Iron" at the start of another word, and "Vitamin D" inside "Vitamin D3"...
    assert match_medicine(MEDS, "ironing done, then my pill") is None
    assert match_medicine(MEDS, "vitamin d3") is None
    # ... and at the end of another word.
    assert match_medicine(MEDS, "a multivitamin d drink") is None


def test_more_than_one_name_is_left_to_the_person():
    assert match_medicine(MEDS, "iron and vitamin d") is None
    # Two with the same name, e.g. a morning and an evening dose.
    assert match_medicine([IRON, _medicine("Iron")], "iron") is None


def test_a_name_with_symbols_is_matched_as_typed():
    d3 = _medicine("Vitamin D3 (60k)")
    assert match_medicine([d3], "had my vitamin d3 (60k) today") == d3.id


def test_taken_between_counts_an_unknown_start_and_both_ends():
    day = date(2026, 12, 10)
    meds = [
        _medicine("unknown start"),
        _medicine("starts that day", started=day),
        _medicine("stops that day", stopped=day),
        _medicine("starts after", started=date(2026, 12, 11)),
        _medicine("stopped before", stopped=date(2026, 12, 9)),
    ]

    assert [m.name for m in taken_between(meds, day, day)] == ["unknown start", "starts that day", "stops that day"]
