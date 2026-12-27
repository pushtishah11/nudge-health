"""Try the lab report reader on a made-up PDF, on your own machine:

    python -m app.labs.try_extract made-up-thyroid-report.pdf

It sends the PDF to the real model, the same way an upload will, and prints
the draft the person would be asked to check.

Development only, and each run is a real, billed API call. Sign in once with
`ant auth login`, or set ANTHROPIC_API_KEY in .env. Use made-up reports only:
the whole file is sent to the API and its values are printed.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

from app.claude import DrafterNotConfigured
from app.config import settings
from app.labs.extract import ExtractionFailed, read_report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Read a made-up lab report PDF with the real model.")
    parser.add_argument("pdf", type=Path, help="path to the PDF")
    args = parser.parse_args(argv)

    if settings.environment != "development":
        sys.exit("This command only runs in development.")
    try:
        pdf = args.pdf.read_bytes()
    except OSError as error:
        sys.exit(f"Can't read {args.pdf}: {error.strerror}")
    # The same first check an upload gets, so a wrong file isn't paid for.
    if not pdf.startswith(b"%PDF-"):
        sys.exit(f"{args.pdf} isn't a PDF.")

    # Shows the token counts read_report logs, so each run's cost is visible.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        draft = read_report(pdf)
    except ExtractionFailed as error:
        sys.exit(f"No draft: {error}")
    except DrafterNotConfigured as error:
        sys.exit(f"Not set up: {error}. Run `ant auth login`, or set ANTHROPIC_API_KEY in .env.")

    # Only what was filled in, so the output is easy to read.
    print(json.dumps(draft.model_dump(mode="json", exclude_none=True), indent=2))


if __name__ == "__main__":
    main()
