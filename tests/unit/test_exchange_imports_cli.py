"""The import commands' shared three steps, in their own module.

Reading the file, reporting the rows and saying what happened are the same for every import.
These tests check the report keeps its two shapes: a JSON body for scripts and a line for
people.
"""

from __future__ import annotations

import io

from bayline.cli.commands.exchange_imports import _report
from bayline.domain.exchange import ImportReport


def _report_of(accepted: int, rejected: int) -> ImportReport:
    return ImportReport(entity="appointment", accepted=accepted, rejected=rejected, errors=[])


def test_a_clean_import_says_how_many_landed() -> None:
    out = io.StringIO()

    status = _report(_report_of(3, 0), as_json=False, out=out)

    assert status == 0
    assert "3" in out.getvalue()


def test_the_json_shape_keeps_its_fields() -> None:
    out = io.StringIO()

    _report(_report_of(2, 1), as_json=True, out=out)

    body = out.getvalue()
    assert '"accepted": 2' in body
    assert '"rejected": 1' in body


def test_a_file_with_refusals_says_so_and_reports_it() -> None:
    out = io.StringIO()

    status = _report(_report_of(0, 2), as_json=False, out=out)

    assert status == 2
    assert "2" in out.getvalue()
