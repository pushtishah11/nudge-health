"""Keeping uploaded PDFs on disk. Each test has its own empty folder (the
lab_files fixture in conftest.py)."""

import stat
import uuid

import pytest

from app.labs import files

PDF = b"%PDF-1.7 made-up"


def test_a_pdf_is_saved_by_id_where_only_the_app_can_read_it(lab_files):
    report_id = uuid.uuid4()

    name = files.save(report_id, PDF)

    assert name == f"{report_id}.pdf"
    assert files.path(name) == lab_files / name
    assert files.path(name).read_bytes() == PDF
    assert stat.S_IMODE(lab_files.stat().st_mode) == 0o700
    assert stat.S_IMODE(files.path(name).stat().st_mode) == 0o600


def test_a_file_is_never_written_over(lab_files):
    report_id = uuid.uuid4()
    files.save(report_id, PDF)

    with pytest.raises(FileExistsError):
        files.save(report_id, b"%PDF-1.7 something else")
    assert files.path(f"{report_id}.pdf").read_bytes() == PDF


def test_removing_deletes_it_and_a_missing_file_is_fine(lab_files):
    name = files.save(uuid.uuid4(), PDF)

    files.remove(name)
    files.remove(name)

    assert list(lab_files.iterdir()) == []
