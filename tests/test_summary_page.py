"""The printable page, rendered from made-up summaries (no database)."""

import uuid
from datetime import date
from decimal import Decimal

from app.labs.reports import LabReportOut, LabResultOut
from app.medications import MedicationOut
from app.periods import PeriodOut
from app.summary.build import NOT_A_DIAGNOSIS, InsightLine, Summary
from app.summary.page import render
from app.summary.sections import (
    ActivityLine,
    BowelSection,
    PeriodSection,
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
        "activities": [],
        "labs": [],
        "medications": [],
        "periods": PeriodSection(periods=[], shortest_gap=None, longest_gap=None),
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

    for heading in ("Activity", "Medicines and supplements", "Periods", "Lab results", "Things worth checking", "Possible patterns", "Questions for my doctor"):
        assert heading not in page


def test_red_flags_insights_and_questions():
    page = render(_summary(
        red_flags=[RedFlagLine(log_date=date(2026, 12, 3), kind="blood_in_stool", name="blood in stool")],
        insights=[InsightLine(id=uuid.uuid4(), text="In the last 90 days: Bloating on 8 of the 11 days.")],
        questions=[QuestionLine(id=uuid.uuid4(), text="First?"), QuestionLine(id=uuid.uuid4(), text="Second?")],
    ))

    assert "<li>3 Dec 2026: blood in stool</li>" in page
    assert "<p>Counted by Nudge from what I logged (no AI):</p>" in page
    assert "<li>In the last 90 days: Bloating on 8 of the 11 days.</li>" in page
    assert "<ol><li>First?</li><li>Second?</li></ol>" in page


def _result(marker: str, value: str, unit=None, low=None, high=None, position=None) -> LabResultOut:
    return LabResultOut(marker=marker, marker_key=None, value=value, unit=unit, low=low, high=high,
                        position=position)


def _lab_report(day: date, results, lab_name=None) -> LabReportOut:
    return LabReportOut(id=uuid.uuid4(), collected_on=day, lab_name=lab_name, results=results)


def test_lab_results_say_the_reports_own_range_and_where_each_sits():
    page = render(_summary(labs=[
        _lab_report(date(2026, 10, 2), [_result("Ferritin", "8", "ng/mL", "15", "150", "below")]),
        _lab_report(date(2026, 12, 3), lab_name="Made-up Labs", results=[
            _result("TSH (Ultrasensitive)", "4.31", "mIU/L", "0.40", "4.0", "above"),
            _result("Free T4", "1.1", "ng/dL", "0.8", "1.8", "within"),
            _result("Anti-TPO", "<0.01", high="34"),
            _result("Vitamin D", "31", "ng/mL", low="30", position="within"),
            _result("Homocysteine", "12"),
        ]),
    ]))

    assert "<h2>Lab results</h2>" in page
    assert "compared only with the range printed on its own report" in page
    assert page.index("<h3>2 Oct 2026</h3>") < page.index("<h3>3 Dec 2026, Made-up Labs</h3>")
    assert (
        "<li>TSH (Ultrasensitive): 4.31 mIU/L (report&#x27;s range 0.40 to 4.0 mIU/L): above</li>"
        "<li>Free T4: 1.1 ng/dL (report&#x27;s range 0.8 to 1.8 ng/dL): within</li>"
        "<li>Anti-TPO: &lt;0.01 (report&#x27;s range up to 34): not compared</li>"
        "<li>Vitamin D: 31 ng/mL (report&#x27;s range from 30 ng/mL): within</li>"
        "<li>Homocysteine: 12 (no range on the report)</li>"
    ) in page
    assert "<li>Ferritin: 8 ng/mL (report&#x27;s range 15 to 150 ng/mL): below</li>" in page


def test_lab_results_sit_after_bowel_movements_and_before_red_flags():
    page = render(_summary(
        labs=[_lab_report(date(2026, 12, 3), [_result("TSH", "2.0")])],
        red_flags=[RedFlagLine(log_date=date(2026, 12, 3), kind="blood_in_stool", name="blood in stool")],
    ))

    assert page.index("Bowel movements") < page.index("Lab results") < page.index("Things worth checking")


def _medicine(name, dose=None, started=None, stopped=None) -> MedicationOut:
    return MedicationOut(id=uuid.uuid4(), name=name, dose=dose, started_on=started, stopped_on=stopped)


def _activity(what, days, said=0, shortest=None, longest=None) -> ActivityLine:
    return ActivityLine(what=what, days=days, days_minutes_said=said, shortest_minutes=shortest,
                        longest_minutes=longest)


def test_activities_say_the_words_the_days_and_minutes_only_as_said():
    page = render(_summary(activities=[
        _activity("evening walk", 12, 8, 20, 45),
        _activity("yoga", 3, 1, 30, 30),
        _activity("swim", 2, 2, 1, 1),
        _activity("gym", 1),
    ]))

    assert "<h2>Activity</h2>" in page
    assert "<p>As I said it. Only what I logged: a day without one says nothing.</p>" in page
    assert (
        "<ul><li>evening walk: logged on 12 days, 20 to 45 minutes on the 8 days I said how long</li>"
        "<li>yoga: logged on 3 days, 30 minutes on the day I said how long</li>"
        "<li>swim: logged on 2 days, 1 minute on the 2 days I said how long</li>"
        "<li>gym: logged on 1 day</li></ul>"
    ) in page
    # Nothing that totals, scores or sets a goal.
    for word in ("total", "average", "goal", "active days", "enough", "streak"):
        assert word not in page.lower()


def test_activity_sits_after_bowel_movements_and_before_medicines():
    page = render(_summary(activities=[_activity("walk", 1)], medications=[_medicine("Iron")]))

    assert page.index("Bowel movements") < page.index("<h2>Activity</h2>") < page.index("Medicines and supplements")


def test_medicines_say_the_name_and_dose_as_typed_and_the_days_as_known():
    page = render(_summary(medications=[
        _medicine("Thyronorm", "50 mcg", started=date(2026, 6, 3)),
        _medicine("Vitamin D"),
        _medicine("Metformin", "500 mg", date(2026, 8, 3), date(2026, 11, 20)),
        _medicine("Iron", stopped=date(2026, 10, 2)),
    ]))

    assert "<h2>Medicines and supplements</h2>" in page
    assert "<p>Taken on at least one of these days, as I typed them.</p>" in page
    assert (
        "<ul><li>Thyronorm, 50 mcg: since 3 Jun 2026</li>"
        "<li>Vitamin D: start day not recorded</li>"
        "<li>Metformin, 500 mg: 3 Aug 2026 to 20 Nov 2026</li>"
        "<li>Iron: stopped 2 Oct 2026, start day not recorded</li></ul>"
    ) in page


def test_medicines_sit_after_bowel_movements_and_before_periods():
    page = render(_summary(
        medications=[_medicine("Iron")],
        periods=PeriodSection(periods=[_period(date(2026, 11, 1), None, 2, None)], shortest_gap=None,
                              longest_gap=None),
    ))

    assert page.index("Bowel movements") < page.index("Medicines and supplements") < page.index("<h2>Periods</h2>")


def _period(start: date, end: date | None, days: int, after: int | None) -> PeriodOut:
    return PeriodOut(id=uuid.uuid4(), start_date=start, end_date=end, days=days, days_after_previous=after)


def test_periods_say_each_start_its_length_and_the_days_since_the_one_before():
    page = render(_summary(periods=PeriodSection(
        periods=[
            _period(date(2026, 10, 3), date(2026, 10, 7), 5, None),
            _period(date(2026, 11, 1), date(2026, 11, 1), 1, 29),
            _period(date(2026, 12, 26), None, 4, 55),
        ],
        shortest_gap=29,
        longest_gap=55,
    )))

    assert "<h2>Periods</h2>" in page
    assert "Only the periods I recorded" in page
    assert (
        "<li>Started 3 Oct 2026: 5 days</li>"
        "<li>Started 1 Nov 2026: 1 day, 29 days after the start of the one before</li>"
        "<li>Started 26 Dec 2026: still going, 4 days so far, 55 days after the start of the one before</li>"
    ) in page
    assert "<p>From one start to the next: shortest 29 days, longest 55 days.</p>" in page


def test_with_one_gap_there_is_no_range_to_say():
    page = render(_summary(periods=PeriodSection(
        periods=[_period(date(2026, 11, 1), date(2026, 11, 5), 5, 28)], shortest_gap=28, longest_gap=28,
    )))

    assert "<li>Started 1 Nov 2026: 5 days, 28 days after the start of the one before</li>" in page
    assert "From one start to the next" not in page


def test_periods_sit_after_bowel_movements_and_before_lab_results():
    page = render(_summary(
        periods=PeriodSection(periods=[_period(date(2026, 11, 1), None, 2, None)], shortest_gap=None,
                              longest_gap=None),
        labs=[_lab_report(date(2026, 12, 3), [_result("TSH", "2.0")])],
    ))

    assert page.index("Bowel movements") < page.index("<h2>Periods</h2>") < page.index("Lab results")


def test_periods_use_no_judging_or_predicting_words():
    page = render(_summary(periods=PeriodSection(
        periods=[_period(date(2026, 10, 3), date(2026, 10, 7), 5, None),
                 _period(date(2026, 11, 20), None, 3, 48)],
        shortest_gap=48,
        longest_gap=48,
    ))).lower()

    for word in ("late", "early", "regular", "irregular", "average", "expected", "next period", "cycle"):
        assert word not in page


def test_everything_written_is_escaped():
    attack = '<script>alert("x")</script> & more'
    page = render(_summary(
        symptoms=[SymptomLine(label=attack, days=1, out_of=None, severity=NONE | {"not said": 1})],
        questions=[QuestionLine(id=uuid.uuid4(), text=attack)],
        insights=[InsightLine(id=uuid.uuid4(), text=attack)],
        labs=[_lab_report(date(2026, 12, 3), lab_name=attack, results=[_result(attack, attack, attack)])],
        medications=[_medicine(attack, attack)],
        activities=[_activity(attack, 1)],
    ))

    assert "<script>" not in page
    # The lab's name, then the test's name, its value and its unit; a
    # medicine's name and dose; an activity.
    assert page.count("&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; more") == 10
