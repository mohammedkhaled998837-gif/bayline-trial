"""The open objections as the sheet an office works down.

`dispute pending` printed a table on a screen. The same rows on paper are the morning's work
list, and the file beside them is what the carrier's accountant gets. These run the command
and check the sheet says what is contested, by whom and for how long, and that the CSV carries
the same figures the page printed.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli
from tests.support import MOMENT

from bayline.clock import format_instant
from bayline.services.disputes import open_dispute
from bayline.store.db import Database


def open_objection(site: Path, invoice_id: str, *, reason: str, at: datetime | None = None) -> str:
    """Record an objection, either through the CLI or at a moment the test chooses."""

    if at is None:
        status, out, err = cli(
            site, "--json", "dispute", "open", "--invoice", invoice_id, "--reason", reason
        )
        assert status == 0, err
        return json.loads(out)["id"]
    with Database.open(site) as database:
        dispute = open_dispute(
            database, invoice_id=invoice_id, reason=reason, actor="test", moment=at
        )
    return dispute.id


def pending_sheet(site: Path, page: Path, *arguments: str) -> str:
    """Write the open objections to a page and return what it says."""

    status, _, err = cli(site, "dispute", "pending", *arguments, "--out", str(page))
    assert status == 0, err
    return page.read_text(encoding="utf-8")


def test_the_sheet_counts_how_long_each_objection_has_waited(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    open_objection(
        site,
        invoice_id,
        reason="detention ran from the wrong arrival",
        at=datetime(2026, 3, 2, 9, 30, tzinfo=timezone.utc),
    )

    text = pending_sheet(
        site, tmp_path / "disputes.txt", "--facility", facility_id, "--as-of", "2026-04-01T00:00:00"
    )
    assert "OPEN DISPUTES" in text
    assert "North Yard (NORTH)" in text
    assert "Printed" in text and "2026-04-01" in text
    assert "open 29d" in text
    assert "detention ran from the wrong arrival" in text
    assert "Contested in all" in text


def test_the_sheet_is_narrowed_to_one_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    other = add_carrier(site, code="OTHER")
    open_objection(site, invoice_id, reason="wrong rate", at=MOMENT)

    mine = pending_sheet(
        site, tmp_path / "mine.txt", "--facility", facility_id, "--carrier", carrier_id
    )
    assert "wrong rate" in mine
    assert "every open objection" not in mine

    theirs = pending_sheet(
        site, tmp_path / "theirs.txt", "--facility", facility_id, "--carrier", other
    )
    assert "nothing is being contested" in theirs


def test_a_site_with_nothing_contested_says_so(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    text = pending_sheet(site, tmp_path / "none.txt", "--facility", facility_id)
    assert "nothing is being contested" in text
    assert "every site" not in text


def test_the_file_carries_the_same_figures_as_the_page(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    open_objection(site, invoice_id, reason="door was late", at=MOMENT)

    target = tmp_path / "disputes.csv"
    status, _, err = cli(
        site,
        "dispute",
        "pending",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-12T00:00:00",
        "--export",
        str(target),
    )
    assert status == 0, err

    (row,) = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert row["carrier_id"] == carrier_id
    assert row["reason"] == "door was late"
    assert row["days_open"] == "9"
    assert row["opened_at"] == format_instant(MOMENT)
    contested = int(row["contested_cents"])
    assert contested > 0

    page = pending_sheet(
        site, tmp_path / "page.txt", "--facility", facility_id, "--as-of", "2026-03-12T00:00:00"
    )
    assert f"open {row['days_open']}d" in page
    assert f"{contested // 100}.{contested % 100:02d}" in page


def test_the_sheet_and_the_file_are_never_both_asked_for(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "dispute",
        "pending",
        "--facility",
        facility_id,
        "--out",
        str(tmp_path / "page.txt"),
        "--export",
        str(tmp_path / "page.csv"),
    )
    assert status != 0
    assert "--out or --export" in err
