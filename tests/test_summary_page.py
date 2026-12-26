"""The printable page, rendered from made-up summaries (no database)."""

import uuid
from datetime import date
from decimal import Decimal

from app.summary.build import NOT_A_DIAGNOSIS, InsightLine, Summary
from app.summary.page import render
from app.summary.sections import (
    BowelSection,
    QuestionLine,
    RatingLine,
    RedFlagLine,
    SleepLine,
    SymptomLine,
)

NONE = {"mild": 0, "moderate": 0, "severe": 0, "not said": 0}


def _summary(**changes) -> Summary:
    empty = {
        "start": date(2026, 10, 1),
        "end": date(2026, 12, 29),
        "days_in_range": 90,
        "check_in_days": 52,
        "note": NOT_A_DIAGNOSIS,
        "symptoms": [],
        "ratings": [
            RatingLine(name=name, days_reported=0, days_by_score=dict.fromkeys(range(1, 6), 0))
            for name in ("energy", "mood", "stress")
        ],
        "sleep": SleepLine(days_reported=0, middle=None, shortest=None, longest=None),
        "bowel": BowelSection(
            entries=0, entries_by_type=dict.fromkeys(range(1, 8), 0), type_not_said=0, no_movement_days=0
        ),
        "red_flags": [],
        "insights": [],
        "questions": [],
    }
    return Summary(**(empty | changes))


def test_the_header():
    page = render(_summary())

    assert page.startswith("<!DOCTYPE html>")
    assert "<title>Health summary, 1 Oct 2026 to 29 Dec 2026</title>" in page
    assert "<p>Check-ins on 52 of 90 days.</p>" in page
    assert NOT_A_DIAGNOSIS in page


def test_a_one_day_summary_says_day():
    one_day = date(2026, 12, 29)
    page = render(_summary(start=one_day, end=one_day, days_in_range=1, check_in_days=1))

    assert "<p>Check-ins on 1 of 1 day.</p>" in page


def test_symptom_lines():
    page = render(_summary(symptoms=[
        SymptomLine(label="Bloating", days=31, out_of=52, severity=NONE | {"mild": 12, "moderate": 15, "severe": 4}),
        SymptomLine(label="itchy eyes", days=1, out_of=None, severity=NONE | {"not said": 1}),
        SymptomLine(label="Gas", days=0, out_of=1, severity=NONE),
    ]))

    assert "<li>Bloating: 31 of 52 days (mild 12, moderate 15, severe 4)</li>" in page
    assert "<li>itchy eyes: logged on 1 day (not said 1)</li>" in page
    assert "<li>Gas: 0 of 1 day</li>" in page


def test_ratings_and_sleep():
    page = render(_summary(
        ratings=[
            RatingLine(name="energy", days_reported=12, days_by_score={1: 2, 2: 10, 3: 0, 4: 0, 5: 0}),
            RatingLine(name="mood", days_reported=1, days_by_score={1: 0, 2: 0, 3: 0, 4: 1, 5: 0}),
            RatingLine(name="stress", days_reported=0, days_by_score=dict.fromkeys(range(1, 6), 0)),
        ],
        sleep=SleepLine(days_reported=40, middle=Decimal("7.0"), shortest=Decimal("5.5"), longest=Decimal("10.0")),
    ))

    assert "<li>Energy (1 exhausted, 5 full of energy): 1 on 2 days, 2 on 10 days</li>" in page
    assert "<li>Mood (1 very low, 5 great): 4 on 1 day</li>" in page
    assert "<li>Stress (1 none, 5 very high): not reported</li>" in page
    assert "<li>Sleep, in hours: middle night 7, shortest 5.5, longest 10 (40 nights reported)</li>" in page


def test_one_night_of_sleep():
    page = render(_summary(
        sleep=SleepLine(days_reported=1, middle=Decimal("6.5"), shortest=Decimal("6.5"), longest=Decimal("6.5")),
    ))

    assert "<li>Sleep, in hours: middle night 6.5, shortest 6.5, longest 6.5 (1 night reported)</li>" in page


def test_bowel_lines():
    page = render(_summary(bowel=BowelSection(
        entries=5, entries_by_type=dict.fromkeys(range(1, 8), 0) | {4: 3, 6: 1},
        type_not_said=1, no_movement_days=2,
    )))

    assert "<li>Bristol type 4: 3 entries</li><li>Bristol type 6: 1 entry</li>" in page
    assert "<li>Type not said: 1 entry</li>" in page
    assert "<li>No bowel movement: 2 days</li>" in page


def test_empty_core_sections_say_so():
    page = render(_summary())

    assert page.count("<p>Nothing logged.</p>") == 2  # symptoms and bowel
    assert "<li>Sleep: not reported</li>" in page


def test_empty_optional_sections_are_left_out():
    page = render(_summary())

    for heading in ("Things worth checking", "Possible patterns", "Questions for my doctor"):
        assert heading not in page


def test_red_flags_insights_and_questions():
    page = render(_summary(
        red_flags=[RedFlagLine(log_date=date(2026, 12, 3), kind="blood_in_stool", name="blood in stool")],
        insights=[InsightLine(id=uuid.uuid4(), text="In the last 90 days: Bloating on 8 of the 11 days.")],
        questions=[QuestionLine(id=uuid.uuid4(), text="First?"), QuestionLine(id=uuid.uuid4(), text="Second?")],
    ))

    assert "<li>3 Dec 2026: blood in stool</li>" in page
    assert "<li>In the last 90 days: Bloating on 8 of the 11 days.</li>" in page
    assert "<ol><li>First?</li><li>Second?</li></ol>" in page


def test_everything_written_is_escaped():
    attack = '<script>alert("x")</script> & more'
    page = render(_summary(
        symptoms=[SymptomLine(label=attack, days=1, out_of=None, severity=NONE | {"not said": 1})],
        questions=[QuestionLine(id=uuid.uuid4(), text=attack)],
        insights=[InsightLine(id=uuid.uuid4(), text=attack)],
    ))

    assert "<script>" not in page
    assert page.count("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; more") == 3
