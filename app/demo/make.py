"""Make the demo account: Kiara, with 90 days of made-up history, so every
page has something to show:

    python -m app.demo.make            # refuses if the account exists
    python -m app.demo.make --replace  # deletes it first, then makes it again

Development only, made-up data only, and no AI call: each day's draft is
written by hand in app/demo/days.py. Everything else goes through the code a
real person's data goes through: setup through complete_onboarding, each
check-in as a chat message through save_inbound and draft_message (safety
rules and medicine matching included), then confirm_draft, which also
records her periods. Lab reports go through save_report, as on the Labs
page, and a question is made from a pattern as the Patterns page makes
one. Medicines, visits and questions are checked by the API's own input
shapes (app/demo/records.py). So the demo can't hold anything the app
itself would refuse, and it looks exactly like a real person's data.

Her history ends yesterday: today has no check-in yet, so one can be typed
in during a demo.
"""

import argparse
import sys
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.orm import Session

from app.api.lab_reports import save_report
from app.chat import reply
from app.chat.confirm import BadDraft, confirm_draft
from app.chat.inbox import draft_message, save_inbound, send_reply
from app.chat.prompt import LlmReply
from app.config import settings
from app.dates import check_in_day
from app.db import SessionLocal
from app.demo import records
from app.demo.days import TRACKED, CheckIn, made_up_days
from app.insights import meal_tags
from app.insights.refresh import QUESTIONS, refresh
from app.labs import files
from app.models import DoctorQuestion, DoctorVisit, LabReport, Medication, User
from app.models.lasting import LabReportStatus
from app.models.people import Channel, PackStatus
from app.users.accounts import create_user, delete_account, find_user_by_email
from app.users.choices import PackChoice
from app.users.onboarding import complete_onboarding

EMAIL = "made-up-demo@example.com"
NAME = "Kiara"
TIMEZONE = "Asia/Kolkata"
DAYS = 90
PACKS = [PackChoice("pcos", PackStatus.SUSPECTED), PackChoice("thyroid", PackStatus.DIAGNOSED)]
# When she sends her check-in, and when she saves it, in her own time.
SENDS_AT = time(21, 30)
SAVES_AFTER = timedelta(minutes=2)


class DemoRefused(Exception):
    """The app refused a made-up day, so the demo data is wrong somewhere.
    Says only the day and why, never the message."""


def make_demo(session: Session, *, email: str = EMAIL, now: datetime | None = None) -> User:
    """Make Kiara and her history, ending the day before `now`'s check-in day.
    Doesn't commit."""
    now = now or datetime.now(UTC)
    last = check_in_day(TIMEZONE, now) - timedelta(days=1)
    days = [last - timedelta(days=n) for n in reversed(range(DAYS))]

    user = create_user(session, email, TIMEZONE)
    # Set up on the first morning, so every symptom is tracked from day one.
    complete_onboarding(
        session,
        user,
        timezone=TIMEZONE,
        packs=PACKS,
        symptom_keys=TRACKED,
        name=NAME,
        now=_at(days[0], time(9)),
    )
    # Before the check-ins, so the doses she mentions have medicines to match.
    for medicine in records.medicines(days[0]):
        session.add(Medication(user_id=user.id, **medicine.model_dump()))
    session.flush()
    for day, check_in in made_up_days(days).items():
        _check_in(session, user, day, check_in)
    for report in records.lab_reports(days[0]):
        save_report(session, user, LabReport(user_id=user.id, status=LabReportStatus.CONFIRMED), report)
    for visit in records.visits(days[0], last):
        session.add(DoctorVisit(user_id=user.id, **visit.model_dump()))
    _questions(session, user, last)
    session.flush()
    return user


def _questions(session: Session, user: User, last: date) -> None:
    """Her typed question, and one made from the dairy pattern, worded as
    the Patterns page words it."""
    for question in records.QUESTIONS:
        session.add(DoctorQuestion(user_id=user.id, text=question.text))
    found = {(insight.type, insight.subject): insight for insight in refresh(session, user, today=last)}
    dairy = found.get((meal_tags.TYPE, "bloating+dairy"))
    if dairy is None:
        raise DemoRefused("the dairy pattern wasn't found")
    text = QUESTIONS[dairy.type](dairy.subject, dairy.counts)
    session.add(DoctorQuestion(user_id=user.id, text=text, insight_id=dairy.id))


def _check_in(session: Session, user: User, day: date, check_in: CheckIn) -> None:
    """One evening's chat, as it would go in the app: her message, the
    draft and our reply, then her saving it and our thanks."""
    sent = _at(day, SENDS_AT)
    message = save_inbound(session, user, check_in.text, Channel.IN_APP, now=sent)
    # Stamped with the evening it's about, since the conversation is in
    # time order: left alone, the database would stamp every one with now.
    message.created_at = sent
    got_it = draft_message(session, user, message, lambda *_: LlmReply(red_flag=None, draft=check_in.draft))
    got_it.created_at = sent
    if message.red_flag:
        raise DemoRefused(f"{day} was read as {message.red_flag}")

    saved_at = sent + SAVES_AFTER
    try:
        flag = confirm_draft(session, user, message.id, now=saved_at)
    except BadDraft as error:
        raise DemoRefused(f"{day} couldn't be saved: {error}") from None
    if flag:
        raise DemoRefused(f"{day} was read as {flag} when saved")
    send_reply(session, message, reply.SAVED).created_at = saved_at
    session.flush()


def _at(day: date, clock: time) -> datetime:
    return datetime.combine(day, clock, tzinfo=ZoneInfo(TIMEZONE)).astimezone(UTC)


def replace_demo(session: Session, email: str) -> list[str]:
    """Delete the demo account if there is one, through the real account
    delete. Returns the names of its PDFs, to remove once that's committed.
    Doesn't commit."""
    user = find_user_by_email(session, email)
    return delete_account(session, user) if user else []


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Make the made-up demo account, Kiara.")
    parser.add_argument("--email", default=EMAIL)
    parser.add_argument("--replace", action="store_true", help="delete the account first if it exists")
    args = parser.parse_args(argv)

    if settings.environment != "development":
        sys.exit("This command only runs in development.")

    with SessionLocal() as session:
        pdfs = replace_demo(session, args.email) if args.replace else []
        try:
            email = make_demo(session, email=args.email).email
        except (ValueError, DemoRefused) as error:
            sys.exit(str(error))
        session.commit()
    # Only once the old account is gone, as the account delete route does.
    for name in pdfs:
        files.remove(name)
    print(f"Made {NAME}'s demo account, {email}. Sign in with it on the dashboard;")
    print("the sign-in link is printed in the API's log.")


if __name__ == "__main__":
    main()
