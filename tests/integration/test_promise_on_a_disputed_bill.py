"""A promise taken on a bill the carrier is disputing.

The carrier is saying the charge is wrong, so its promise to pay the charge is not a promise
the site can wait on: the dispute has to be answered first. The command refuses it rather
than leaving a day in the books that contradicts the dispute beside it.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def _disputed(site: Path) -> str:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _out, err = cli(
        site, "dispute", "open", "--invoice", invoice_id, "--reason", "door was late"
    )
    assert status == 0, err
    return invoice_id


def test_a_promise_on_a_disputed_bill_is_refused(site: Path) -> None:
    invoice_id = _disputed(site)

    status, _out, err = cli(
        site, "invoice", "promise", "--id", invoice_id, "--amount", "50.00", "--for", "2030-01-15"
    )

    assert status == 1
    assert "open dispute" in err


def test_the_promise_goes_through_once_the_dispute_is_answered(site: Path) -> None:
    invoice_id = _disputed(site)
    status, out, err = cli(site, "--json", "dispute", "list", "--invoice", invoice_id)
    assert status == 0, err
    dispute_id = str(__import__("json").loads(out)[0]["id"])
    status, _out, err = cli(site, "dispute", "reject", "--id", dispute_id, "--note", "dock record")
    assert status == 0, err

    status, _out, err = cli(
        site, "invoice", "promise", "--id", invoice_id, "--amount", "50.00", "--for", "2030-01-15"
    )

    assert status == 0, err
