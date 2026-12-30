"""A negative amount is never a credit, a refund or a payment: it is a typo.

Every command that takes money refuses a negative and a zero at the parser, before any
service is reached, because a minus sign that reaches the ledger turns a charge into a
credit and a receipt into a payment out. These pin the refusal at each door and check the
database is untouched afterwards.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def test_a_negative_receipt_is_refused(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "-10.00",
    )

    assert status == 2
    assert "more than zero" in err


def test_a_zero_receipt_is_refused(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "0.00",
    )

    assert status == 2
    assert "more than zero" in err


def test_a_negative_refund_is_refused(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "20.00",
    )
    assert status == 0, err
    payment_id = json.loads(out)["id"]

    status, _, err = cli(
        site, "refund", "create", "--payment", payment_id, "--amount", "-5.00", "--reason", "typo"
    )

    assert status == 2
    assert "more than zero" in err


def test_a_negative_credit_is_refused(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(
        site, "credit", "add", "--invoice", invoice_id, "--amount", "-1.00", "--reason", "typo"
    )

    assert status == 2
    assert "more than zero" in err


def test_a_negative_allocation_is_refused(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "20.00",
    )
    assert status == 0, err
    payment_id = json.loads(out)["id"]

    status, _, err = cli(
        site,
        "payment",
        "allocate",
        "--id",
        payment_id,
        "--invoice",
        invoice_id,
        "--amount",
        "-1.00",
    )

    assert status == 2


def test_nothing_reached_the_ledger(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    cli(
        site,
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        "-10.00",
    )
    cli(site, "credit", "add", "--invoice", invoice_id, "--amount", "-1.00", "--reason", "typo")

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)

    assert status == 0, err
    payload = json.loads(out)
    assert payload["credited_cents"] == 0
    assert payload["paid_cents"] == 0
