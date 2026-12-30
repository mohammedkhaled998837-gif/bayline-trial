"""The carrier account page: one call's worth of answers in one command.

When a carrier rings, the desk wants who they are, the terms in force, what is
booked and what is owed. Each of those lives in a different record; the page
gathers them without making the operator run four commands mid-call.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli

APRIL = "2026-04-01T00:00:00"


def test_the_page_gathers_terms_bookings_and_money(site: Path) -> None:
    facility_id, carrier_id, invoice_id = bayline_cli.billable_site(site)
    bayline_cli.book_and_advance(
        site, facility_id, carrier_id, start="2026-04-02T10:00:00", end="2026-04-02T11:00:00"
    )
    bayline_cli.cli(site, "invoice", "issue", "--id", invoice_id)

    status, out, err = bayline_cli.cli(
        site, "--json", "carrier", "show", "--id", carrier_id, "--as-of", APRIL
    )

    assert status == 0, err
    account = json.loads(out)
    assert account["code"] == "ACME"
    assert account["contracts"][0]["standing"] == "in effect"
    assert len(account["upcoming"]) == 1
    assert account["open_invoices"] == 1
    # The bill was issued today, so it is in no balance at a moment before that: the money
    # figure is read at a later moment, where the same page has to show it.
    _status, later_out, _err = bayline_cli.cli(
        site, "--json", "carrier", "show", "--id", carrier_id, "--as-of", "2027-06-01T00:00:00"
    )
    assert json.loads(later_out)["outstanding_cents"] == 5000
    assert account["outstanding_cents"] == 0


def test_the_page_reads_as_a_table_for_the_desk(site: Path) -> None:
    _, carrier_id, _ = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(
        site, "carrier", "show", "--id", carrier_id, "--as-of", APRIL
    )

    assert status == 0, err
    assert out.startswith(f"carrier ACME ({carrier_id})")
    assert "bookings" in out
    assert "CONTRACT" in out and "STANDING" in out


def test_an_unknown_carrier_is_a_clean_refusal(site: Path) -> None:
    status, _, err = bayline_cli.cli(site, "carrier", "show", "--id", "car_missing")

    assert status == 2
    assert "E_NOT_FOUND" in err
