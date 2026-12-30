"""A promise left open on a bill that was taken back.

The money check has a unit test for the stored row. This walks the two commands an operator
would use, because the void is now refused: a bill the site promised to wait on cannot be
taken back without closing the promise first, which is what keeps the row out of a live site.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def _promise(site: Path, invoice_id: str) -> None:
    status, _out, err = cli(
        site, "invoice", "promise", "--id", invoice_id, "--amount", "50.00", "--for", "2030-01-15"
    )
    assert status == 0, err


def test_a_bill_a_carrier_promised_to_pay_cannot_be_voided(site: Path) -> None:
    """The promise is a decision about the bill, so the void says so instead of going ahead."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)

    status, _out, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 1
    assert "close the promise" in err


def test_the_void_goes_through_once_the_promise_is_closed(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "50.00",
        "--for",
        "2030-01-15",
    )
    assert status == 0, err
    promise_id = payload(out)["id"]
    status, _out, err = cli(
        site, "invoice", "promise-break", "--id", promise_id, "--reason", "bill taken back"
    )
    assert status == 0, err

    status, _out, err = cli(site, "invoice", "void", "--id", invoice_id)

    assert status == 0, err
    assert (
        payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])["status"] == "void"
    )


def test_the_preview_says_the_void_would_be_refused(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id)

    status, out, err = cli(site, "--json", "invoice", "void", "--id", invoice_id, "--dry-run")

    assert status == 0, err
    assert payload(out)["blocked"] is True  # type: ignore[index]
    assert payload(out)["open_promises"] == 1  # type: ignore[index]
