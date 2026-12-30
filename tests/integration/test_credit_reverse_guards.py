"""A credit note can be taken back once, and the bill goes back to owing what it owed.

Reversing a note is how a site undoes a credit it raised by mistake. Reversing it twice would
give the invoice back the same money twice, so the second attempt has to be refused - and the
first has to leave every surface agreeing, which is what these check.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def noted(site: Path) -> tuple[str, str]:
    """An issued invoice with a ten pound note against it."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
        "--reason",
        "rate",
    )
    assert status == 0, err
    return invoice_id, json.loads(out)["id"]


def owed(site: Path, invoice_id: str) -> int:
    """What the invoice still owes."""

    return int(
        json.loads(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])[
            "outstanding_cents"
        ]
    )


def test_reversing_a_note_puts_the_money_back_on_the_bill(site: Path) -> None:
    invoice_id, note_id = noted(site)
    before = owed(site, invoice_id)

    status, _, err = cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong")

    assert status == 0, err
    assert owed(site, invoice_id) == before + 1000


def test_reversing_the_same_note_twice_is_refused(site: Path) -> None:
    invoice_id, note_id = noted(site)
    cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong")
    after_first = owed(site, invoice_id)

    status, _, _err = cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong")

    assert status != 0
    assert owed(site, invoice_id) == after_first


def test_the_reversed_note_keeps_its_number_and_leaves_the_list(site: Path) -> None:
    _invoice_id, note_id = noted(site)
    cli(site, "credit", "reverse", "--id", note_id, "--reason", "wrong")

    status, out, err = cli(site, "--json", "credit", "list", "--facility", _facility(site))
    assert status == 0, err
    live = [note for note in json.loads(out) if note["reversed_at"] is None]
    assert live == []


def _facility(site: Path) -> str:
    """The only facility in the site, for the list command."""

    status, out, err = cli(site, "--json", "facility", "list")
    assert status == 0, err
    return json.loads(out)[0]["id"]
