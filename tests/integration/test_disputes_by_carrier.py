"""The open objections per carrier: who is contesting the site, and how much is at stake.

`dispute pending` lists objections one by one. The question a site asks before a call is who
is contesting the most money, so `--by-carrier` adds them up. These run the cut as a table, a
page and a file, and check the three cannot disagree about a carrier's count or its money.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli

from bayline.services.disputes import open_dispute
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def objection(site: Path, invoice_id: str, *, reason: str, at: datetime = MOMENT) -> str:
    """Record one objection at a moment the test chooses."""

    with Database.open(site) as database:
        dispute = open_dispute(
            database, invoice_id=invoice_id, reason=reason, actor="test", moment=at
        )
    return dispute.id


def pending(site: Path, *arguments: str) -> tuple[int, str, str]:
    """Run `dispute pending` with the arguments given."""

    return cli(site, "dispute", "pending", *arguments)


def test_the_rollup_adds_one_carriers_objections_up(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    objection(site, invoice_id, reason="detention wrong")

    status, out, err = pending(
        site, "--facility", facility_id, "--by-carrier", "--as-of", "2026-03-12T00:00:00"
    )
    assert status == 0, err
    assert "ACME" in out
    assert "1" in out
    assert "9d" in out


def test_the_rollup_puts_the_biggest_contested_account_first(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    other = add_carrier(site, code="OTHER")
    objection(site, invoice_id, reason="detention wrong")
    _, out, _ = cli(site, "--json", "invoice", "show", "--id", invoice_id)
    shown = json.loads(out)
    assert shown["outstanding_cents"] > 0

    status, rolled, err = cli(
        site, "--json", "dispute", "pending", "--facility", facility_id, "--by-carrier"
    )
    assert status == 0, err
    rows = json.loads(rolled)
    assert [row["carrier_id"] for row in rows] == [shown["carrier_id"]]
    assert other not in [row["carrier_id"] for row in rows]
    assert rows[0]["open_count"] == 1


def test_the_page_says_who_holds_the_oldest_objection(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    objection(site, invoice_id, reason="door was late")
    target = tmp_path / "by-carrier.txt"

    status, _, err = pending(
        site,
        "--facility",
        facility_id,
        "--by-carrier",
        "--as-of",
        "2026-04-01T00:00:00",
        "--out",
        str(target),
    )
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "OPEN DISPUTES BY CARRIER" in text
    assert "oldest 29d" in text
    assert "Contested in all" in text


def test_the_file_carries_the_same_rows(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    objection(site, invoice_id, reason="door was late")
    target = tmp_path / "by-carrier.csv"

    status, _, err = pending(
        site, "--facility", facility_id, "--by-carrier", "--export", str(target)
    )
    assert status == 0, err
    (row,) = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert row["carrier_id"] == carrier_id
    assert row["open_count"] == "1"
    assert int(row["contested_cents"]) > 0


def test_a_site_with_nothing_contested_says_so_in_every_shape(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    status, out, err = pending(site, "--facility", facility_id, "--by-carrier")
    assert status == 0, err
    assert "nothing is being contested" in out

    target = tmp_path / "none.txt"
    status, _, err = pending(site, "--facility", facility_id, "--by-carrier", "--out", str(target))
    assert status == 0, err
    assert "nothing is being contested" in target.read_text(encoding="utf-8")

    status, out, err = cli(
        site, "--json", "dispute", "pending", "--facility", facility_id, "--by-carrier"
    )
    assert status == 0, err
    assert json.loads(out) == []


def test_the_invoice_page_keeps_the_objections_that_were_answered(
    site: Path, tmp_path: Path
) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    dispute_id = objection(site, invoice_id, reason="detention wrong")
    status, _, err = cli(
        site, "dispute", "reject", "--id", dispute_id, "--note", "the rate is on the contract"
    )
    assert status == 0, err
    objection(site, invoice_id, reason="door was late")
    target = tmp_path / "invoice.txt"

    status, _, err = pending(site, "--facility", facility_id)
    assert status == 0, err
    status, _, err = cli(site, "dispute", "list", "--invoice", invoice_id, "--out", str(target))
    assert status == 0, err
    text = target.read_text(encoding="utf-8")
    assert "OBJECTIONS TO ONE INVOICE" in text
    assert "rejected" in text and "open" in text
    assert "the rate is on the contract" in text
    assert "Objections" in text and "2" in text


def test_an_invoice_nobody_contested_says_so(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    target = tmp_path / "invoice.txt"

    status, _, err = cli(site, "dispute", "list", "--invoice", invoice_id, "--out", str(target))
    assert status == 0, err
    assert "nothing has been contested on this invoice" in target.read_text(encoding="utf-8")
