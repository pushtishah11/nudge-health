"""Recounting a user's insights and saving them.

Insights are recounted when they are read: check-ins change from several
places (chat, the dashboard's save, edit and delete), and only reading needs
fresh numbers, so recounting there keeps it in one place. For one user and
90 days it is a few small queries and some counting.

Each finding is one row, found again by its type and subject:
- still passing: its text and counts are updated
- new: a row is added
- no longer passing: its row is deleted, unless the user dismissed it. A
  dismissed row is kept, so the insight stays dismissed if it comes back.

Nothing here commits; the caller does.
"""

from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.dates import local_today
from app.insights import meal_tags, period, sleep, stress
from app.insights.days import check_in_days
from app.models import Insight, User

# Patterns from the person's life now, not from a year ago.
WINDOW_DAYS = 90

# Every insight type: (check-in days, window) -> findings. Add new ones here.
INSIGHTS = (meal_tags.find, stress.find, sleep.find, period.find)
# Every insight type's question for the doctor: (subject, counts) -> text.
QUESTIONS = {
    meal_tags.TYPE: meal_tags.question,
    stress.TYPE: stress.question,
    sleep.TYPE: sleep.question,
    period.TYPE: period.question,
}
# Every insight type's two kinds of day, as labels for its bars on Patterns:
# (subject, counts) -> (first, second).
SIDES = {
    meal_tags.TYPE: meal_tags.sides,
    stress.TYPE: stress.sides,
    sleep.TYPE: sleep.sides,
    period.TYPE: period.sides,
}
# Every insight type's sentence in the person's own voice, for the summary:
# (subject, counts) -> text.
IN_MY_WORDS = {
    meal_tags.TYPE: meal_tags.in_my_words,
    stress.TYPE: stress.in_my_words,
    sleep.TYPE: sleep.in_my_words,
    period.TYPE: period.in_my_words,
}


def refresh(session: Session, user: User, *, today: date | None = None) -> list[Insight]:
    """Recount and save this user's insights. Returns the ones to show (not
    dismissed), biggest difference first. `today` is for tests."""
    # One refresh per user at a time: two at once could both add the same new
    # insight and break the one-row-per-subject rule.
    session.execute(select(User.id).where(User.id == user.id).with_for_update())

    today = today or local_today(user.timezone)
    days = check_in_days(session, user.id, today - timedelta(days=WINDOW_DAYS - 1), today)
    findings = sorted(
        (finding for find in INSIGHTS for finding in find(days, WINDOW_DAYS)),
        key=lambda finding: finding.strength,
        reverse=True,
    )

    saved = {
        (row.type, row.subject): row
        for row in session.scalars(select(Insight).where(Insight.user_id == user.id))
    }
    shown = []
    for finding in findings:
        row = saved.pop((finding.type, finding.subject), None)
        if row is None:
            row = Insight(user_id=user.id, type=finding.type, subject=finding.subject)
            session.add(row)
        row.text = finding.text
        row.counts = finding.counts
        if row.dismissed_at is None:
            shown.append(row)

    # What's left no longer passes.
    for row in saved.values():
        if row.dismissed_at is None:
            session.delete(row)
    session.flush()
    return shown
