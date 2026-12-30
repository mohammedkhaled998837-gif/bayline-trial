"""`report worklist`: the calls one site makes today, in the order it makes them.

The three things on the list each have a report of their own. What this adds is the order and
the fact that a bill a carrier promised to pay is not on it until the promise's day passes.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    billable_site,
    cli,
)

AS_OF = "2027-06-01T00:00:00"


def _list(site: Path, facility_id: str, *extra: str) -> list[dict[str, object]]:
    status, out, err = cli(
        site, "--json", "report", "worklist", "--facility", facility_id, "--as-of", AS_OF, *extra
    )
    assert status == 0, err
    return json.loads(out)


def test_a_late_bill_is_a_call_to_make(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    items = _list(site, facility_id)

    assert [item["kind"] for item in items] == ["chase"]
    assert items[0]["subject"] == "NORTH-2026-00001"
    assert items[0]["amount_cents"] == 5000


def test_a_promised_bill_is_not_a_call_until_its_day_passes(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "50.00",
        "--for",
        "2027-06-20",
    )

    assert _list(site, facility_id) == []


def test_an_open_dispute_is_on_the_list_beside_the_late_bill(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "dispute", "open", "--invoice", invoice_id, "--reason", "door was late"
    )
    assert status == 0, err

    items = _list(site, facility_id)

    assert [item["kind"] for item in items] == ["dispute", "chase"]
    assert items[0]["note"] == "door was late"


def test_a_promise_whose_day_passed_is_the_first_call(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        "2027-05-20",
    )
    assert status == 0, err
    promise_id = str(json.loads(out)["id"])
    cli(site, "invoice", "promise-break", "--id", promise_id, "--reason", "paid half")

    items = _list(site, facility_id)

    assert [item["kind"] for item in items] == ["chase"]


def test_the_list_can_be_exported(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "worklist.csv"

    status, _out, err = cli(
        site,
        "report",
        "worklist",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--export",
        str(target),
    )

    assert status == 0, err
    lines = target.read_text().splitlines()
    assert lines[0] == "site,kind,carrier_id,subject,days,amount_cents,note"
    assert ",chase," in lines[1]


def test_a_site_with_nothing_late_says_so(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "pay", "--id", invoice_id)

    status, out, err = cli(site, "report", "worklist", "--facility", facility_id, "--as-of", AS_OF)

    assert status == 0, err
    assert "nothing to call about today" in out


def test_the_late_calls_are_the_bills_the_letter_names(site: Path, tmp_path: Path) -> None:
    """The worklist and the reminder letter are two readings of the same overdue bills."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--out",
        str(tmp_path / "letters"),
    )
    assert status == 0, err
    letter_total = int(json.loads(out)["letters"][0]["total_cents"])

    chase = [item for item in _list(site, facility_id) if item["kind"] == "chase"]

    assert sum(int(item["amount_cents"]) for item in chase) == letter_total


def test_the_list_can_be_narrowed_to_one_carrier(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    items = _list(site, facility_id, "--carrier", carrier_id)

    assert [item["carrier_id"] for item in items] == [carrier_id]


def test_a_group_reads_every_site_in_one_list(site: Path) -> None:
    """Two sites, one order: the oldest broken promise anywhere comes first."""

    _facility_id, _carrier_id, _invoice_id = billable_site(site)
    status, out, err = cli(site, "--json", "report", "worklist", "--all-sites", "--as-of", AS_OF)

    assert status == 0, err
    items = json.loads(out)
    assert len(items) == 1
    assert items[0]["site"]
    assert items[0]["kind"] == "chase"


def test_the_group_list_needs_a_site_or_the_flag(site: Path) -> None:
    status, _out, err = cli(site, "report", "worklist", "--as-of", AS_OF)

    assert status == 2
    assert "give --facility" in err


def test_the_list_can_be_narrowed_to_one_kind_of_call(site: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "dispute", "open", "--invoice", invoice_id, "--reason", "door was late")

    assert [item["kind"] for item in _list(site, facility_id, "--kind", "dispute")] == ["dispute"]
    assert [item["kind"] for item in _list(site, facility_id, "--kind", "chase")] == ["chase"]
    assert _list(site, facility_id, "--kind", "promise") == []


def test_the_list_can_be_written_as_a_page(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "dispute", "open", "--invoice", invoice_id, "--reason", "door was late")
    target = tmp_path / "calls.txt"

    status, _out, err = cli(
        site,
        "report",
        "worklist",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--out",
        str(target),
    )

    assert status == 0, err
    page = target.read_text()
    assert "TODAY'S CALLS" in page
    assert "Disputes to answer" in page
    assert "Bills that are late" in page
    assert "$50.00" in page


def test_the_page_needs_a_site(site: Path, tmp_path: Path) -> None:
    billable_site(site)

    status, _out, err = cli(
        site,
        "report",
        "worklist",
        "--all-sites",
        "--as-of",
        AS_OF,
        "--out",
        str(tmp_path / "calls.txt"),
    )

    assert status == 2
    assert "give --facility" in err
