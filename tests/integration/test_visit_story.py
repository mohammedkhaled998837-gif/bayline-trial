"""The gate is history: a wrong departure cannot be rewritten under an invoice.

Gate events are append-only, so a second departure for a trailer that is not on
site is refused rather than silently replacing the first one. What that means for
billing is the point of this file: the issued invoice keeps the number it was
sent with, and a period is re-billed only after the invoice on it is voided.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import (
    add_contract,
    add_door,
    billable_site,
    book,
    cli,
    correct_departure,
    draft_invoice,
    gate,
    site_ids,
)
from tests.support import payload


def visits_between(site: Path, facility_id: str, start: str, end: str) -> list[dict]:
    """The visits the gate reports for one window."""

    status, out, err = cli(
        site, "--json", "gate", "visits", "--facility", facility_id, "--start", start, "--end", end
    )
    assert status == 0, err
    return payload(out)  # type: ignore[return-value]


def visits(site: Path, facility_id: str) -> list[dict]:
    """Every visit the gate reports for the March window."""

    return visits_between(site, facility_id, "2026-03-01T00:00:00", "2026-04-01T00:00:00")


def test_a_second_departure_is_refused_and_the_invoice_is_untouched(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    before = visits(site, facility_id)
    first = before[0]["appointment_id"]
    assert before[0]["dwell_minutes"] == 26 * 60

    status, _, err = gate(
        site, facility_id, carrier_id, "departure", "2026-03-03T16:00:00", appointment_id=first
    )

    assert status == 1
    # The trailer did arrive; it had already left. Saying "no recorded arrival" sent an
    # operator looking for an arrival that was on the screen, so the refusal names the
    # departure it found instead.
    # The departure was keyed at noon on the site's clock; the refusal names the instant.
    assert "already left at 2026-03-03T10:00:00+00:00" in err
    assert visits(site, facility_id) == before
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["total_cents"] == 5000
    assert invoice["lines"][0]["quantity_minutes"] == 1440


def test_a_correction_fixes_the_yard_and_leaves_the_invoice_as_sent(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)

    status, _, err = correct_departure(site, facility_id, carrier_id, "2026-03-03T16:00:00")

    assert status == 0, err
    assert visits(site, facility_id)[0]["dwell_minutes"] == 30 * 60
    invoice = payload(cli(site, "--json", "invoice", "show", "--id", invoice_id)[1])
    assert invoice["total_cents"] == 5000


def test_the_corrected_minutes_are_what_a_fresh_draft_bills(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    correct_departure(site, facility_id, carrier_id, "2026-03-03T16:00:00")

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err
    status, out = draft_invoice(site, facility_id, carrier_id)

    assert status == 0
    assert payload(out)["total_cents"] == 10000
    assert payload(out)["lines"][0]["quantity_minutes"] == 1680


def test_a_void_invoice_lets_the_period_be_billed_from_the_events_again(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(site, "invoice", "void", "--id", invoice_id)
    assert status == 0, err
    status, out = draft_invoice(site, facility_id, carrier_id)

    assert status == 0
    again = payload(out)
    assert again["total_cents"] == 5000
    assert again["number"] != "NORTH-2026-00001"


def test_a_visit_still_open_is_never_billed(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)
    gate(
        site,
        facility_id,
        carrier_id,
        "arrival",
        "2026-03-02T10:00:00",
        appointment_id=appointment_id,
    )

    status, out = draft_invoice(site, facility_id, carrier_id)

    assert status == 1
    assert payload(out)["code"] == "E_CONFLICT"
    assert payload(cli(site, "--json", "invoice", "list", "--facility", facility_id)[1]) == []


def test_a_visit_that_arrived_before_the_window_is_one_visit(site: Path) -> None:
    facility_id, _, _ = billable_site(site)

    straddled = visits_between(site, facility_id, "2026-03-03T00:00:00", "2026-03-04T00:00:00")

    assert [visit["dwell_minutes"] for visit in straddled] == [26 * 60]

    status, out, err = cli(
        site,
        "--json",
        "report",
        "dwell",
        "--facility",
        facility_id,
        "--start",
        "2026-03-03T00:00:00",
        "--end",
        "2026-03-04T00:00:00",
    )

    assert status == 0, err
    assert [row["visits"] for row in payload(out)] == [1]
