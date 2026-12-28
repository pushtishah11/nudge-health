"""The rest of Kiara's made-up record: her medicines, two lab reports, her
doctor visits and a question, each placed by its day in her 90 days (0 is
the first). Made up, never a real person's, and in the shapes the API
itself checks (MedicationIn, LabReportIn, VisitIn, QuestionIn), so nothing
here could be refused by the app.

Her periods and doses aren't here: she says those in her check-ins, in
app/demo/days.py, so they go through chat like a real person's.
"""

from datetime import date, timedelta

from app.api.doctor_questions import QuestionIn
from app.api.doctor_visits import VisitIn
from app.api.lab_reports import LabReportIn, LabResultIn
from app.api.medications import MedicationIn

THYRONORM = "Thyronorm"
VITAMIN_D = "Vitamin D"
# The day she started vitamin D, taken on Sundays from then on.
VITAMIN_D_FROM = 30

# The first day of each period she records, and how many days each lasts,
# both ends counted. Gaps of 31 and 32 days.
PERIOD_STARTS = (8, 39, 71)
PERIOD_DAYS = 5

LAB = "Made-up Diagnostics"
LAB_DAYS = (5, 70)


def medicines(first: date) -> list[MedicationIn]:
    return [
        # Taken since long before the demo starts.
        MedicationIn(name=THYRONORM, dose="50 mcg", started_on=first - timedelta(days=480)),
        MedicationIn(name=VITAMIN_D, dose="60,000 IU once a week", started_on=_on(first, VITAMIN_D_FROM)),
        # Stopped two weeks in, so the Medicines page has something under "Stopped".
        MedicationIn(
            name="Iron tablets",
            dose="1 a day",
            started_on=first - timedelta(days=60),
            stopped_on=_on(first, 14),
        ),
    ]


def lab_reports(first: date) -> list[LabReportIn]:
    """Two reports with the same tests on both, so "Each test over time"
    has something to line up, and a result below, within and above its
    report's range, plus one that isn't a plain number."""
    before, after = LAB_DAYS
    return [
        LabReportIn(
            collected_on=_on(first, before),
            lab_name=LAB,
            results=[
                _result("TSH", "tsh", "6.2", "µIU/mL", "0.4", "4.5"),
                _result("Free T4", "free_t4", "0.9", "ng/dL", "0.8", "1.8"),
                _result("Vitamin D (25-OH)", "vitamin_d", "16", "ng/mL", "30", "100"),
                _result("Haemoglobin", "haemoglobin", "11.4", "g/dL", "12.0", "15.5"),
                _result("Ferritin", "ferritin", "14", "ng/mL", "15", "150"),
                _result("CRP", "crp", "<1.0", "mg/L", None, "5.0"),
            ],
        ),
        LabReportIn(
            collected_on=_on(first, after),
            lab_name=LAB,
            results=[
                _result("TSH", "tsh", "3.4", "µIU/mL", "0.4", "4.5"),
                _result("Free T4", "free_t4", "1.2", "ng/dL", "0.8", "1.8"),
                _result("Vitamin D (25-OH)", "vitamin_d", "27", "ng/mL", "30", "100"),
                _result("Haemoglobin", "haemoglobin", "12.3", "g/dL", "12.0", "15.5"),
                _result("Ferritin", "ferritin", "32", "ng/mL", "15", "150"),
                _result("Total testosterone", "total_testosterone", "48", "ng/dL", "8", "60"),
                _result("Fasting glucose", "fasting_glucose", "92", "mg/dL", "70", "100"),
            ],
        ),
    ]


def visits(first: date, last: date) -> list[VisitIn]:
    """Two had, in her own words, and one still to come."""
    return [
        VisitIn(visit_date=_on(first, 12), notes="Thyroid follow-up. Went over the blood test."),
        VisitIn(visit_date=_on(first, 74), notes="Second blood test results."),
        VisitIn(visit_date=last + timedelta(days=10), notes="First gastro appointment."),
    ]


# Typed in by her, beside the one made from a pattern.
QUESTIONS = [QuestionIn(text="Could my thyroid have anything to do with feeling tired?")]


def _result(
    marker: str, key: str, value: str, unit: str, low: str | None, high: str | None
) -> LabResultIn:
    return LabResultIn(marker=marker, marker_key=key, value=value, unit=unit, low=low, high=high)


def _on(first: date, index: int) -> date:
    return first + timedelta(days=index)
