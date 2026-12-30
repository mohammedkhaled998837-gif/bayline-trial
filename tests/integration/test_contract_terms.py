"""`contract show`: the rate sheet an operator reads to a carrier.

When a carrier calls about a detention charge, the desk needs the terms that
were agreed and whether they were in force on the day. Both answers already
live in the database; this command puts them on one page instead of asking an
operator to read a list row and work out the rest.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli


def add_contract(site: Path, facility_id: str, carrier_id: str, *extra: str) -> str:
    """Draft the standard contract, with any extra arguments, and return its id."""

    arguments = [
        "--json",
        "contract",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--code",
        "STD",
        "--from",
        "2026-02-01T00:00:00",
        "--free-minutes",
        "120",
        "--per-diem",
        "50.00",
        "--increment-minutes",
        "1440",
        *extra,
    ]
    _, out, _ = bayline_cli.cli(site, *arguments)
    return json.loads(out)["id"]


def test_a_draft_contract_reads_back_with_its_terms(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    contract_id = add_contract(site, facility_id, carrier_id, "--tier", "2880:75.00")

    status, out, err = bayline_cli.cli(site, "contract", "show", "--id", contract_id)

    assert status == 0, err
    assert out.startswith(f"contract STD ({contract_id})")
    assert "status      draft" in out
    assert "free time   120 minutes" in out
    assert "rate        $50.00 per 1440 minutes" in out
    assert "AFTER (MIN)" in out
    assert "2880" in out


def test_an_active_contract_says_it_is_in_effect(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    contract_id = add_contract(site, facility_id, carrier_id)
    bayline_cli.cli(site, "contract", "activate", "--id", contract_id)

    status, out, err = bayline_cli.cli(site, "--json", "contract", "show", "--id", contract_id)

    assert status == 0, err
    shown = json.loads(out)
    assert shown["standing"] == "in effect"
    assert shown["facility_code"] == "NORTH"
    assert shown["carrier_code"] == "ACME"
    assert shown["free_minutes"] == 120


def test_a_contract_whose_range_has_run_out_says_ended(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    contract_id = add_contract(site, facility_id, carrier_id, "--to", "2026-02-10T00:00:00")
    bayline_cli.cli(site, "contract", "activate", "--id", contract_id)

    status, out, err = bayline_cli.cli(site, "contract", "show", "--id", contract_id)

    assert status == 0, err
    assert "standing    ended" in out
    assert "effective   2026-02-01 to 2026-02-10" in out


def test_an_unknown_contract_is_a_clean_refusal(site: Path) -> None:
    status, _, err = bayline_cli.cli(site, "contract", "show", "--id", "con_missing")

    assert status == 2
    assert "E_NOT_FOUND" in err


def test_a_quote_prices_the_visit_with_the_contract_tiers(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    contract_id = add_contract(site, facility_id, carrier_id, "--tier", "2880:75.00")

    status, out, err = bayline_cli.cli(
        site,
        "--json",
        "contract",
        "quote",
        "--id",
        contract_id,
        "--dwell-minutes",
        "4320",
    )

    assert status == 0, err
    quote = json.loads(out)
    assert quote["dwell_minutes"] == 4320
    assert quote["free_minutes"] == 120
    assert quote["billable_minutes"] == 4200
    # 2760 minutes at 50.00 a day, then 1440 at the escalated 75.00.
    assert [line["rate_cents"] for line in quote["lines"]] == [5000, 7500]
    assert quote["total_cents"] == 5000 * 2 + 7500
    assert quote["capped"] is False


def test_a_quote_over_the_cap_says_it_is_capped(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    contract_id = add_contract(site, facility_id, carrier_id, "--max-per-diem", "60.00")

    status, out, err = bayline_cli.cli(
        site, "contract", "quote", "--id", contract_id, "--dwell-minutes", "14400"
    )

    assert status == 0, err
    assert "total $60.00 (capped)" in out


def test_a_contract_starting_at_midnight_reads_as_that_day_not_the_day_before(
    site: Path,
) -> None:
    """The stored instant is UTC, so its own date is the day before in Cairo.

    A desk reading the terms out to a carrier must see the day the contract starts where the
    site is, not where the server keeps its clock.
    """

    facility_id, carrier_id = bayline_cli.site_ids(site)
    add_contract(site, facility_id, carrier_id, "--from", "2026-02-01T00:00:00")

    status, out, err = bayline_cli.cli(
        site, "--timezone", "Africa/Cairo", "contract", "list", "--facility", facility_id
    )

    assert status == 0, err
    assert "2026-02-01" in out
    assert "2026-01-31" not in out


def test_the_carrier_page_reads_contract_dates_in_the_site_clock(site: Path) -> None:
    """The same day rule holds wherever the contract dates are printed."""

    facility_id, carrier_id = bayline_cli.site_ids(site)
    add_contract(site, facility_id, carrier_id, "--from", "2026-02-01T00:00:00")

    status, out, err = bayline_cli.cli(
        site, "--timezone", "Africa/Cairo", "carrier", "show", "--id", carrier_id
    )

    assert status == 0, err
    assert "2026-02-01" in out
    assert "2026-01-31" not in out


def test_an_invoice_period_reads_in_the_site_clock_on_the_list(site: Path) -> None:
    """A March period starts on the first of March where the site is, not in UTC."""

    facility_id, _carrier_id, _invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(
        site, "--timezone", "Africa/Cairo", "invoice", "list", "--facility", facility_id
    )

    assert status == 0, err
    assert "2026-03-01" in out
    assert "2026-02-28" not in out
