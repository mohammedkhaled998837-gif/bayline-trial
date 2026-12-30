"""The open objections by the month they were raised in.

An objection nobody answers belongs to the month it was raised in, and that is how an office
decides what to finish. These run `dispute pending --by-month` as a table, a page and a file,
and check the months run oldest first and the totals match the sheet.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

from bayline.services.disputes import open_dispute
from bayline.store.db import Database


def objection(site: Path, invoice_id: str, reason: str, when: datetime) -> str:
    """Record one objection at a moment the test chooses."""

    with Database.open(site) as database:
        dispute = open_dispute(
            database, invoice_id=invoice_id, reason=reason, actor="test", moment=when
        )
    return dispute.id


def two_months(site: Path) -> tuple[str, str]:
    """A site with one objection raised in November and one in December."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    objection(site, invoice_id, "first", datetime(2026, 11, 5, 9, tzinfo=timezone.utc))
    objection(site, invoice_id, "second", datetime(2026, 12, 6, 9, tzinfo=timezone.utc))
    return facility_id, invoice_id


def pending(site: Path, *arguments: str) -> tuple[int, str, str]:
    """Run `dispute pending` with the arguments given."""

    return cli(site, "dispute", "pending", *arguments)


def test_the_months_run_from_the_oldest(site: Path) -> None:
    facility_id, _invoice_id = two_months(site)

    status, out, err = cli(
        site,
        "--json",
        "dispute",
        "pending",
        "--facility",
        facility_id,
        "--by-month",
        "--as-of",
        "2027-01-01T00:00:00",
    )
    assert status == 0, err
    rows = json.loads(out)
    assert [row["month_start"] for row in rows] == ["2026-11-01", "2026-12-01"]
    assert [row["open_count"] for row in rows] == [1, 1]
    assert rows[0]["oldest_days"] > rows[1]["oldest_days"]


def test_the_page_names_the_month_and_its_oldest(site: Path, tmp_path: Path) -> None:
    facility_id, _invoice_id = two_months(site)
    target = tmp_path / "months.txt"

    status, _, err = pending(
        site,
        "--facility",
        facility_id,
        "--by-month",
        "--as-of",
        "2027-01-01T00:00:00",
        "--out",
        str(target),
    )
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "OPEN DISPUTES BY MONTH RAISED" in text
    assert "2026-11" in text and "2026-12" in text
    assert "Contested in all" in text


def test_the_file_carries_the_same_months(site: Path, tmp_path: Path) -> None:
    facility_id, _invoice_id = two_months(site)
    target = tmp_path / "months.csv"

    status, _, err = pending(site, "--facility", facility_id, "--by-month", "--export", str(target))
    assert status == 0, err
    rows = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert [row["month_start"] for row in rows] == ["2026-11-01", "2026-12-01"]
    assert sum(int(row["contested_cents"]) for row in rows) == 10000


def test_both_cuts_at_once_are_refused(site: Path) -> None:
    facility_id, _invoice_id = two_months(site)

    status, _, err = pending(site, "--facility", facility_id, "--by-month", "--by-carrier")
    assert status != 0
    assert "--by-carrier or --by-month" in err


def test_a_site_with_nothing_contested_says_so(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = pending(site, "--facility", facility_id, "--by-month")
    assert status == 0, err
    assert "nothing is being contested" in out
