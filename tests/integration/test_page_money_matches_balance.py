"""The printed page has to add up to the balance it prints.

A receipt written for more than the bill it settled used to be printed at its own size, so the
page subtracted the whole cheque from a bill that never owed it, and the balance due read zero
while the carrier still owed money. The page now prints what each receipt applied to this
invoice, one line per allocation, and the lines add up to the balance.
"""

from __future__ import annotations

import re
from pathlib import Path

from tests.integration.cli_support import billable_site, cli, receive


def _page(site: Path, invoice_id: str, tmp_path: Path) -> str:
    target = tmp_path / "invoice.txt"
    status, _out, err = cli(site, "invoice", "document", "--id", invoice_id, "--out", str(target))
    assert status == 0, err
    return target.read_text()


def _allocate(site: Path, receipt_id: str, invoice_id: str, amount: str) -> None:
    status, _out, err = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt_id,
        "--invoice",
        invoice_id,
        "--amount",
        amount,
    )
    assert status == 0, err


def _money(text: str) -> int:
    return round(float(text.replace("$", "").replace(",", "")) * 100)


def test_an_overpaid_receipt_is_printed_at_what_it_applied(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "120.00")
    _allocate(site, str(receipt["id"]), invoice_id, "50.00")

    page = _page(site, invoice_id, tmp_path)

    assert "-$50.00" in page
    assert "-$120.00" not in page


def test_the_page_balance_is_what_the_invoice_still_owes(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "120.00")
    _allocate(site, str(receipt["id"]), invoice_id, "20.00")

    page = _page(site, invoice_id, tmp_path)
    _status, out, _err = cli(site, "--json", "invoice", "show", "--id", invoice_id)

    due = re.search(r"Balance due\s+\$([\d,]+\.\d\d)", page)
    assert due is not None
    assert _money(due.group(1)) == int(out and __import__("json").loads(out)["outstanding_cents"])


def test_the_page_prints_one_line_per_receipt(site: Path, tmp_path: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    first = receive(site, invoice_id, "20.00")
    _allocate(site, str(first["id"]), invoice_id, "20.00")
    second = receive(site, invoice_id, "30.00")
    _allocate(site, str(second["id"]), invoice_id, "30.00")

    page = _page(site, invoice_id, tmp_path)

    # Two receipt lines and the subtotal they add up to.
    assert page.count("Received") == 3


def test_the_statement_shows_only_the_money_a_receipt_still_holds(
    site: Path, tmp_path: Path
) -> None:
    """A receipt that paid a bill in full leaves nothing unapplied, so it is not a memo."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "120.00")
    _allocate(site, str(receipt["id"]), invoice_id, "50.00")

    target = tmp_path / "statement.txt"
    status, _out, err = cli(
        site,
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2027-07-01T00:00:00",
        "--out",
        str(target),
    )

    assert status == 0, err
    page = target.read_text()
    assert "$70.00" in page
    assert "$120.00" not in page
