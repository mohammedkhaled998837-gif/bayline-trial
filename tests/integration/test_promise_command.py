"""`invoice promise`: the day a carrier said the money would arrive.

The rule lives in the domain and the sum in the service; this walks the commands, because
the day the operator typed has to reach the stored row, and a promise has to be able to end
exactly once.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def _later(days: int = 30) -> str:
    return (date.today() + timedelta(days=days)).isoformat()


def test_the_command_records_a_promise_and_leaves_the_balance_alone(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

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
        _later(),
        "--note",
        "the cheque clears",
    )

    assert status == 0, err
    promised = json.loads(out)
    assert promised["amount_cents"] == 2000
    assert promised["state"] == "open"

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)

    assert status == 0, err
    assert json.loads(out)["outstanding_cents"] == 5000


def test_a_promise_above_the_balance_is_refused_by_the_command(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "90.00",
        "--for",
        _later(),
    )

    assert status == 1
    assert "left to promise" in err


def test_a_promise_for_a_past_day_is_refused_by_the_command(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "10.00",
        "--for",
        _later(-5),
    )

    assert status == 2
    assert "already passed" in err


def test_the_listing_shows_what_was_promised(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "promise", "--id", invoice_id, "--amount", "20.00", "--for", _later())

    status, out, err = cli(site, "--json", "invoice", "promises", "--id", invoice_id)

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["amount_cents"] == 2000


def test_a_promise_can_be_kept_once(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _status, out, _err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        _later(),
    )
    promise_id = json.loads(out)["id"]

    status, out, err = cli(site, "--json", "invoice", "promise-keep", "--id", promise_id)

    assert status == 0, err
    assert json.loads(out)["state"] == "kept"

    status, _, err = cli(site, "invoice", "promise-keep", "--id", promise_id)

    assert status == 1
    assert "already kept" in err


def test_a_promise_can_be_broken_with_a_reason(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _status, out, _err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        _later(),
    )
    promise_id = json.loads(out)["id"]

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise-break",
        "--id",
        promise_id,
        "--reason",
        "paid half instead",
    )

    assert status == 0, err
    broken = json.loads(out)
    assert broken["state"] == "broken"
    assert broken["broken_reason"] == "paid half instead"


def test_a_kept_promise_cannot_then_be_broken(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _status, out, _err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        _later(),
    )
    promise_id = json.loads(out)["id"]
    cli(site, "invoice", "promise-keep", "--id", promise_id)

    status, _, err = cli(
        site, "invoice", "promise-break", "--id", promise_id, "--reason", "changed my mind"
    )

    assert status == 1
    assert "already kept" in err


def test_the_invoice_page_shows_the_days_that_were_promised(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(
        site,
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        _later(),
        "--note",
        "the cheque clears",
    )

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)

    assert status == 0, err
    shown = json.loads(out)
    assert shown["promises"][0]["amount_cents"] == 2000
    assert shown["promises"][0]["state"] == "open"

    status, out, err = cli(site, "invoice", "show", "--id", invoice_id)

    assert status == 0, err
    assert "PROMISED FOR" in out
    assert "the cheque clears" in out


def test_a_second_promise_on_the_same_bill_is_refused(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "promise", "--id", invoice_id, "--amount", "20.00", "--for", _later())

    status, _, err = cli(
        site, "invoice", "promise", "--id", invoice_id, "--amount", "20.00", "--for", _later(40)
    )

    assert status == 1
    assert "already has a promise" in err


def test_a_broken_promise_leaves_room_for_the_next_one(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _status, out, _err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--for",
        _later(),
    )
    promise_id = json.loads(out)["id"]
    cli(site, "invoice", "promise-break", "--id", promise_id, "--reason", "paid half")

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
        _later(40),
    )

    assert status == 0, err
    assert json.loads(out)["state"] == "open"
