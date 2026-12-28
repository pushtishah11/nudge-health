"""The doctor summary as a printable page: plain HTML, standard library only.

The person opens it in a browser and prints it or saves it as a PDF. It is
written in their voice ("what I logged"), because they hand it over. Black
on white, no colours and no words like "high" or "poor": only counts.

Everything shown that a person or the catalog wrote (free-text symptoms,
activities, questions, insight sentences, lab results, medicines) goes
through html.escape, so a question that contains "<script>" is printed as
text, never run.
"""

from datetime import date
from decimal import Decimal
from html import escape

from app.labs.reports import LabReportOut, LabResultOut
from app.medications import MedicationOut
from app.summary.build import Summary
from app.summary.sections import (
    ActivityLine,
    BowelSection,
    PeriodSection,
    RatingLine,
    SleepLine,
    SymptomLine,
)

# What the ends of each 1-5 scale mean, from the words people use for them.
SCALE_ENDS = {
    "energy": ("Energy", "1 exhausted, 5 full of energy"),
    "mood": ("Mood", "1 very low, 5 great"),
    "stress": ("Stress", "1 none, 5 very high"),
}

STYLE = """
body { font: 11pt/1.4 system-ui, sans-serif; color: #000; background: #fff;
       max-width: 46em; margin: 2em auto; padding: 0 1em; }
h1 { font-size: 16pt; margin: 0; }
h2 { font-size: 12pt; margin: 1.2em 0 0.3em; border-bottom: 1px solid #000; }
h3 { font-size: 11pt; margin: 0.6em 0 0.2em; }
ul, ol { margin: 0; padding-left: 1.4em; }
p { margin: 0.2em 0; }
.note { font-style: italic; }
@media print { body { margin: 0; } }
"""


def render(summary: Summary) -> str:
    """The whole page. Sections with nothing in them are left out, except
    the ones a doctor would look for (symptoms, ratings, bowel), which say
    "Nothing logged" so an empty one isn't mistaken for a missing one."""
    title = f"Health summary, {_day(summary.start)} to {_day(summary.end)}"
    parts = [
        f"<h1>{escape(title)}</h1>",
        f"<p>Check-ins on {summary.check_in_days} of {_days(summary.days_in_range)}.</p>",
        f'<p class="note">{escape(summary.note)}</p>',
        _symptoms(summary.symptoms),
        _ratings(summary.ratings, summary.sleep),
        _bowel(summary.bowel),
    ]
    if summary.activities:
        parts.append(_activities(summary.activities))
    if summary.medications:
        parts.append(_medications(summary.medications))
    if summary.periods.periods:
        parts.append(_periods(summary.periods))
    if summary.labs:
        parts.append(_labs(summary.labs))
    if summary.red_flags:
        parts.append(_section(
            "Things worth checking",
            "<p>I mentioned these, and Nudge suggested getting them checked by a doctor:</p>"
            + _list(f"{_day(f.log_date)}: {f.name}" for f in summary.red_flags),
        ))
    if summary.insights:
        parts.append(_section(
            "Possible patterns",
            # Word for word, so "you" in them means me: say whose they are.
            "<p>As Nudge showed them to me, counted from what I logged (no AI):</p>"
            + _list(i.text for i in summary.insights),
        ))
    if summary.questions:
        parts.append(_section("Questions for my doctor", _list((q.text for q in summary.questions), "ol")))

    return (
        '<!DOCTYPE html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n"
        + "\n".join(parts)
        + "\n</body>\n</html>\n"
    )


def _symptoms(lines: list[SymptomLine]) -> str:
    items = []
    for line in lines:
        if line.out_of is None:
            text = f"{line.label}: logged on {_days(line.days)}"
        else:
            text = f"{line.label}: {line.days} of {_days(line.out_of)}"
        worst = [f"{name} {count}" for name, count in line.severity.items() if count]
        if worst:
            text += f" ({', '.join(worst)})"
        items.append(text)
    body = _list(items) if items else "<p>Nothing logged.</p>"
    return _section(
        "Symptoms",
        "<p>Days present, out of the check-in days I was tracking it. In brackets:"
        " how bad it was on those days, at its worst each day.</p>" + body,
    )


def _ratings(lines: list[RatingLine], sleep: SleepLine) -> str:
    items = []
    for line in lines:
        name, ends = SCALE_ENDS[line.name]
        if line.days_reported:
            scores = ", ".join(
                f"{score} on {_days(count)}" for score, count in line.days_by_score.items() if count
            )
        else:
            scores = "not reported"
        items.append(f"{name} ({ends}): {scores}")
    if sleep.days_reported:
        items.append(
            f"Sleep, in hours: middle night {_hours(sleep.middle)}, shortest {_hours(sleep.shortest)}, "
            f"longest {_hours(sleep.longest)} ({_nights(sleep.days_reported)} reported)"
        )
    else:
        items.append("Sleep: not reported")
    return _section("How my days were", _list(items))


def _bowel(section: BowelSection) -> str:
    items = [
        f"Bristol type {stool_type}: {_entries(count)}"
        for stool_type, count in section.entries_by_type.items() if count
    ]
    if section.type_not_said:
        items.append(f"Type not said: {_entries(section.type_not_said)}")
    if section.no_movement_days:
        items.append(f"No bowel movement: {_days(section.no_movement_days)}")
    return _section("Bowel movements", _list(items) if items else "<p>Nothing logged.</p>")


def _activities(lines: list[ActivityLine]) -> str:
    """"evening walk: logged on 12 days, 20 to 45 minutes on the 8 days I
    said how long": the words as said, and minutes only as said, for one
    time, never added up."""
    items = []
    for line in lines:
        text = f"{line.what}: logged on {_days(line.days)}"
        if line.shortest_minutes is not None:
            if line.shortest_minutes == line.longest_minutes:
                minutes = _minutes(line.shortest_minutes)
            else:
                minutes = f"{line.shortest_minutes} to {_minutes(line.longest_minutes)}"
            said_on = "the day" if line.days_minutes_said == 1 else f"the {_days(line.days_minutes_said)}"
            text += f", {minutes} on {said_on} I said how long"
        items.append(text)
    return _section(
        "Activity",
        "<p>As I said it. Only what I logged: a day without one says nothing.</p>" + _list(items),
    )


def _medications(meds: list[MedicationOut]) -> str:
    """"Thyronorm, 50 mcg: since 3 Jun 2026": the name and dose as typed,
    and the days as far as they're known."""
    items = []
    for med in meds:
        name = f"{med.name}, {med.dose}" if med.dose else med.name
        if med.stopped_on is None:
            days = f"since {_day(med.started_on)}" if med.started_on else "start day not recorded"
        elif med.started_on is None:
            days = f"stopped {_day(med.stopped_on)}, start day not recorded"
        else:
            days = f"{_day(med.started_on)} to {_day(med.stopped_on)}"
        items.append(f"{name}: {days}")
    return _section(
        "Medicines and supplements",
        "<p>Taken on at least one of these days, as I typed them.</p>" + _list(items),
    )


def _periods(section: PeriodSection) -> str:
    """Each start with how long it lasted and the days since the start
    before it. Only what was recorded: nothing says late, regular or next."""
    items = []
    for period in section.periods:
        length = _days(period.days) if period.end_date else f"still going, {_days(period.days)} so far"
        text = f"Started {_day(period.start_date)}: {length}"
        if period.days_after_previous is not None:
            text += f", {_days(period.days_after_previous)} after the start of the one before"
        items.append(text)
    body = (
        "<p>Only the periods I recorded: if I missed one, the days between starts"
        " look longer than they were.</p>" + _list(items)
    )
    # Said only when it's a range: with one gap, or all the same, each line has it.
    if section.shortest_gap != section.longest_gap:
        body += (
            f"<p>From one start to the next: shortest {_days(section.shortest_gap)},"
            f" longest {_days(section.longest_gap)}.</p>"
        )
    return _section("Periods", body)


def _labs(reports: list[LabReportOut]) -> str:
    body = (
        "<p>Typed in from my lab reports. Each result is compared only with the range"
        " printed on its own report.</p>"
    )
    for report in reports:
        heading = _day(report.collected_on) + (f", {report.lab_name}" if report.lab_name else "")
        body += f"<h3>{escape(heading)}</h3>" + _list(_lab_line(r) for r in report.results)
    return _section("Lab results", body)


def _lab_line(result: LabResultOut) -> str:
    """"TSH: 4.31 mIU/L (report's range 0.40 to 4.0 mIU/L): above". Only the
    report's own range, and only below, within or above it."""
    unit = f" {result.unit}" if result.unit else ""
    line = f"{result.marker}: {result.value}{unit}"
    if result.low and result.high:
        reach = f"{result.low} to {result.high}{unit}"
    elif result.high:
        reach = f"up to {result.high}{unit}"
    elif result.low:
        reach = f"from {result.low}{unit}"
    else:
        return f"{line} (no range on the report)"
    return f"{line} (report's range {reach}): {result.position or 'not compared'}"


def _section(heading: str, body: str) -> str:
    return f"<section>\n<h2>{escape(heading)}</h2>\n{body}\n</section>"


def _list(items, tag: str = "ul") -> str:
    return f"<{tag}>" + "".join(f"<li>{escape(item)}</li>" for item in items) + f"</{tag}>"


def _day(day: date) -> str:
    return f"{day.day} {day:%b %Y}"


def _hours(hours: Decimal | None) -> str:
    # 7.0 reads as 7, 6.5 stays 6.5.
    return f"{hours.normalize():f}" if hours is not None else ""


def _days(count: int) -> str:
    return f"{count} day" if count == 1 else f"{count} days"


def _nights(count: int) -> str:
    return f"{count} night" if count == 1 else f"{count} nights"


def _minutes(count: int) -> str:
    return f"{count} minute" if count == 1 else f"{count} minutes"


def _entries(count: int) -> str:
    return f"{count} entry" if count == 1 else f"{count} entries"
