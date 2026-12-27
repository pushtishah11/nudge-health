"""Try the drafter on a made-up reply, on your own machine:

    python -m app.chat.try_draft "pet phool raha tha after lunch, chai pi"
    python -m app.chat.try_draft "cramps since morning" --track period_cramps bloating

It runs the same steps a real message will: the safety rules first (a flag
stops here, without calling the API), then the real model, then the draft
check that confirming also runs. It prints what each step found.

Development only, and each run is a real, billed API call. Sign in once with
`ant auth login`, or set ANTHROPIC_API_KEY in .env. Use made-up messages only:
the text is sent to the API and printed.
"""

import argparse
import json
import logging
import sys
from datetime import date

from app.chat.parse import DraftingFailed, make_draft
from app.claude import DrafterNotConfigured
from app.config import settings
from app.dates import local_today
from app.packs import ALL_SYMPTOMS
from app.safety.red_flags import check, check_draft

CATALOG_KEYS = {s.key for s in ALL_SYMPTOMS}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Draft a made-up reply with the real model.")
    parser.add_argument("text", help="the reply, in quotes")
    parser.add_argument("--date", type=date.fromisoformat, help="day being logged, YYYY-MM-DD")
    parser.add_argument("--timezone", default="Asia/Kolkata", help="for today's date")
    parser.add_argument("--track", nargs="*", default=[], metavar="KEY", help="tracked symptoms")
    args = parser.parse_args(argv)

    if settings.environment != "development":
        sys.exit("This command only runs in development.")
    unknown = sorted(set(args.track) - CATALOG_KEYS)
    if unknown:
        sys.exit(f"Unknown symptom keys: {unknown}")

    if flag := check(args.text):
        print(f"Safety rules flagged it: {flag}. The API was not called.")
        return

    # Shows the token counts make_draft logs, so each run's cost is visible.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    log_date = args.date or local_today(args.timezone)
    try:
        reply = make_draft(args.text, log_date, set(args.track))
    except DraftingFailed as error:
        sys.exit(f"No draft: {error}")
    except DrafterNotConfigured as error:
        sys.exit(f"Not set up: {error}. Run `ant auth login`, or set ANTHROPIC_API_KEY in .env.")

    if reply.red_flag:
        print(f"The model flagged it: {reply.red_flag}. Nothing would be logged.")
        return
    # Only what was filled in, so the output is easy to read.
    shown = reply.draft.model_dump(mode="json", exclude_defaults=True, exclude_none=True)
    print(json.dumps(shown, indent=2))
    if flag := check_draft(reply.draft):
        print(f"Confirming would flag it: {flag}. Nothing would be logged.")


if __name__ == "__main__":
    main()
