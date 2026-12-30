"""Closed days: the site is shut, so the booking and the search both say no.

Weekly hours answer when a site is normally open. A closure is the exception,
and it has to reach every answer that depends on the site being open: a booking
refused with the reason, a slot search that offers nothing, a peak report with
no open minutes, and an operator who can open the day again.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli

MONDAY = "2026-03-02"


def add_closure(site: Path, facility_id: str, *extra: str) -> tuple[int, str, str]:
    """Run the closure command and report exactly what it said."""

    return bayline_cli.cli(
        site, "--json", "facility", "closure", "add", "--facility", facility_id, *extra
    )


def closed_site(site: Path, *extra: str) -> tuple[str, str, str]:
    """A facility with a door and a closure on the Monday under test."""

    facility_id, carrier_id = bayline_cli.site_ids(site)
    bayline_cli.add_door(site, facility_id)
    status, out, err = add_closure(site, facility_id, "--date", MONDAY, *extra)
    assert status == 0, err
    return facility_id, carrier_id, json.loads(out)[0]["id"]


def test_a_booking_on_a_closed_day_is_refused_with_the_reason(site: Path) -> None:
    facility_id, carrier_id, _ = closed_site(site, "--reason", "Eid holiday")

    status, _, err = bayline_cli.book_at(
        site, facility_id, carrier_id, start="2026-03-02T10:00:00", end="2026-03-02T11:00:00"
    )

    assert status == 1
    assert "closed on 2026-03-02 (Eid holiday)" in err


def test_the_slot_search_offers_nothing_on_a_closed_day(site: Path) -> None:
    facility_id, _, _ = closed_site(site)

    arguments = bayline_cli.slots_arguments(facility_id, day=MONDAY, as_of="2026-03-02T00:00:00")
    status, out, _ = bayline_cli.cli(site, "--json", *arguments)

    assert status == 0
    assert json.loads(out) == []


def test_the_peak_report_has_no_open_minutes_on_a_closed_day(site: Path) -> None:
    facility_id, _, closure_id = closed_site(site)
    bayline_cli.set_hours(site, facility_id, "Monday=06:00-08:00")
    window = ("--start", "2026-03-01T22:00:00", "--end", "2026-03-02T22:00:00")

    status, out, _ = bayline_cli.cli(
        site, "--json", "report", "peak", "--facility", facility_id, *window
    )
    assert status == 0
    assert json.loads(out) == []

    bayline_cli.cli(site, "facility", "closure", "remove", "--id", closure_id)
    status, out, _ = bayline_cli.cli(
        site, "--json", "report", "peak", "--facility", facility_id, *window
    )
    assert status == 0
    assert [row["hour"] for row in json.loads(out)] == [6, 7]


def test_a_closed_day_can_be_listed_and_opened_again(site: Path) -> None:
    facility_id, carrier_id, closure_id = closed_site(site, "--reason", "stocktake")

    status, listing, err = bayline_cli.cli(
        site, "facility", "closure", "list", "--facility", facility_id
    )
    assert status == 0, err
    assert "stocktake" in listing

    status, _, err = bayline_cli.cli(site, "facility", "closure", "remove", "--id", closure_id)
    assert status == 0, err

    status, _, err = bayline_cli.book_at(
        site, facility_id, carrier_id, start="2026-03-02T10:00:00", end="2026-03-02T11:00:00"
    )
    assert status == 0, err


def test_the_same_day_cannot_be_closed_twice(site: Path) -> None:
    facility_id, _, _ = closed_site(site)

    status, out, _ = add_closure(site, facility_id, "--date", MONDAY)

    assert status == 1
    assert "already closed" in json.loads(out)["message"]


def test_a_holiday_closes_every_day_it_covers(site: Path) -> None:
    facility_id, carrier_id, _ = closed_site(site, "--until", "2026-03-05", "--reason", "Eid")

    status, listing, _ = bayline_cli.cli(
        site,
        "--json",
        "facility",
        "closure",
        "list",
        "--facility",
        facility_id,
        "--from",
        "2026-03-02",
        "--to",
        "2026-03-05",
    )

    assert status == 0
    days = [closure["day"] for closure in json.loads(listing)]
    assert days == ["2026-03-02", "2026-03-03", "2026-03-04", "2026-03-05"]
    status, _, err = bayline_cli.book_at(
        site, facility_id, carrier_id, start="2026-03-04T10:00:00", end="2026-03-04T11:00:00"
    )
    assert status == 1
    assert "closed on 2026-03-04 (Eid)" in err


def test_a_holiday_that_touches_a_closed_day_is_refused_whole(site: Path) -> None:
    facility_id, _, _ = closed_site(site)

    status, out, _ = add_closure(site, facility_id, "--date", "2026-03-01", "--until", "2026-03-03")

    assert status == 1
    assert "already closed on 2026-03-02" in json.loads(out)["message"]
    _, listing, _ = bayline_cli.cli(
        site, "--json", "facility", "closure", "list", "--facility", facility_id
    )
    assert [closure["day"] for closure in json.loads(listing)] == ["2026-03-02"]


def test_a_range_that_runs_backwards_is_refused(site: Path) -> None:
    facility_id, _, _ = closed_site(site)

    status, out, _ = add_closure(site, facility_id, "--date", "2026-04-02", "--until", "2026-04-01")

    assert status == 2
    assert json.loads(out)["code"] == "E_VALIDATION"


def test_a_closed_day_is_skipped_by_the_weekly_run_not_refused(site: Path) -> None:
    facility_id, carrier_id, _ = closed_site(site, "--reason", "stocktake")
    status, _, err = bayline_cli.add_template(site, facility_id, carrier_id)
    assert status == 0, err

    status, out, err = bayline_cli.cli(
        site,
        "--json",
        "template",
        "apply",
        "--facility",
        facility_id,
        "--week-start",
        "2026-03-02",
    )

    assert status == 0, err
    outcomes = json.loads(out)
    assert [row["day"] for row in outcomes] == ["2026-03-02"]
    assert outcomes[0]["appointment_id"] is None
    assert outcomes[0]["refused_because"] is None
    assert outcomes[0]["skipped_because"] == "closed: 2026-03-02 (stocktake)"
