"""Where uploaded lab report PDFs are kept: one file per report, in the
folder set by LAB_FILES_DIR, named by the report's id so the name holds
nothing personal. The report stores only that name, so the folder can move
without touching the database.

The folder and its files can be read only by the user the app runs as. They
aren't encrypted yet; that's on the "Before launch" list.
"""

import os
import uuid
from pathlib import Path

from app.config import settings


def save(report_id: uuid.UUID, pdf: bytes) -> str:
    """Write a new report's PDF and return the name to store on it."""
    folder = settings.lab_files_dir
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    name = f"{report_id}.pdf"
    # O_EXCL: a new file only, never over another report's.
    fd = os.open(folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as file:
        file.write(pdf)
    return name


def path(name: str) -> Path:
    return settings.lab_files_dir / name


def remove(name: str) -> None:
    path(name).unlink(missing_ok=True)
