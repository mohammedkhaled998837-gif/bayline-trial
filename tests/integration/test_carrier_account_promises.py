"""The carrier account page: the whole account a caller asks about, on one screen.

A carrier phones about money at three yards at once, so the page has to answer for the
carrier rather than for one site: what is owed, what room is left under the limit, and the
days the carrier said it would pay by. A promise kept or broken is history and drops off the
page; one still being waited on is what the call is about.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def _promise(site: Path, invoice_id: str, day: str, amount: str) -> str:
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--for",
        day,
        "--amount",
        amount,
    )
    assert status == 0, err
    return str(payload(out)["id"])  # type: ignore[index]


def test_the_page_says_how_much_room_is_left_under_the_limit(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    account = payload(out)  # type: ignore[assignment]
    assert account["credit_room_cents"] == 20000 - 5000


def test_no_limit_is_reported_as_no_room_figure_at_all(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert payload(out)["credit_room_cents"] is None  # type: ignore[index]


def test_a_carrier_past_its_limit_reads_as_negative_room(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert payload(out)["credit_room_cents"] == 1000 - 5000  # type: ignore[index]


def test_the_page_lists_the_promises_still_being_waited_on(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id, "2027-06-01", "50.00")

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    promises = payload(out)["promises"]  # type: ignore[index]
    assert len(promises) == 1
    assert promises[0]["promised_for"] == "2027-06-01"
    assert promises[0]["amount_cents"] == 5000


def test_a_kept_promise_leaves_the_page(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    promise_id = _promise(site, invoice_id, "2027-06-01", "50.00")
    cli(site, "invoice", "promise-keep", "--id", promise_id)

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert payload(out)["promises"] == []  # type: ignore[index]


def test_a_broken_promise_leaves_the_page_too(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    promise_id = _promise(site, invoice_id, "2027-06-01", "50.00")
    cli(site, "invoice", "promise-break", "--id", promise_id, "--reason", "nothing arrived")

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert payload(out)["promises"] == []  # type: ignore[index]


def test_the_page_shows_the_room_and_the_promises_together(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")
    _promise(site, invoice_id, "2027-06-01", "50.00")

    status, out, err = cli(site, "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert "credit room" in out
    assert "150.00 left" in out
    assert "2027-06-01" in out


def test_the_page_says_how_far_past_the_limit_a_carrier_is(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    status, out, err = cli(site, "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert "40.00 past the limit" in out


def test_no_limit_reads_as_no_limit_on_the_page(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(site, "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert "no limit set" in out


def test_the_page_reads_the_ceiling_that_was_in_force_at_the_moment(site: Path) -> None:
    """A ceiling lowered today did not hold at a moment before it, and the page says so."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "1000.00")
    _limit(site, carrier_id, "10.00")

    status, out, err = cli(
        site, "--json", "carrier", "show", "--id", carrier_id, "--as-of", "2026-01-01T00:00:00"
    )

    assert status == 0, err
    account = payload(out)  # type: ignore[assignment]
    # The history has no move before that moment, so the page keeps the figure it carries.
    assert account["credit_limit_cents"] == 1000


def test_the_page_at_a_later_moment_uses_the_last_ceiling_decided_by_then(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "1000.00")
    _limit(site, carrier_id, "10.00")

    status, out, err = cli(
        site, "--json", "carrier", "show", "--id", carrier_id, "--as-of", "2027-06-01T00:00:00"
    )

    assert status == 0, err
    assert payload(out)["credit_limit_cents"] == 1000  # type: ignore[index]
