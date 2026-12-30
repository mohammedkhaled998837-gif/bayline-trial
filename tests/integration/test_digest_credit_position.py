"""The weekly page names the accounts already past their ceiling.

A limit checked only when a bill is issued is discovered a week late: the carrier is over it
the whole time and nobody reads the credit report on a Monday. The digest names those accounts
so the week starts with them, furthest past first, and reads the same rows the credit report
does rather than working the ceiling out again.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def _digest(site: Path, as_of: str = "2027-06-01T00:00:00") -> dict[str, object]:
    status, out, err = cli(site, "--json", "report", "digest", "--as-of", as_of)
    assert status == 0, err
    return json.loads(out)


def test_a_week_with_no_limits_names_no_accounts(site: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)

    found = _digest(site)

    assert found["over_limit"] == []
    assert found["over_limit_cents"] == 0


def test_an_account_inside_its_limit_is_not_named(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    found = _digest(site)

    assert found["over_limit"] == []


def test_an_account_past_its_limit_is_named_with_how_far_past(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    found = _digest(site)

    accounts = found["over_limit"]
    assert len(accounts) == 1
    assert accounts[0]["code"] == "ACME"
    assert accounts[0]["past_by_cents"] == 4000
    assert found["over_limit_cents"] == 4000


def test_the_page_names_the_account_too(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    status, out, err = cli(site, "report", "digest", "--as-of", "2027-06-01T00:00:00")

    assert status == 0, err
    assert "Over its limit" in out
    assert "ACME" in out


def test_a_week_with_no_over_limit_accounts_says_nothing_about_limits(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    status, out, err = cli(site, "report", "digest", "--as-of", "2027-06-01T00:00:00")

    assert status == 0, err
    assert "Over its limit" not in out


def test_the_digest_and_the_credit_report_name_the_same_account(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    found = _digest(site)
    _status, out, _err = cli(site, "--json", "report", "credit-limits", "--over-only")

    over = json.loads(out)
    assert [row["code"] for row in over] == [account["code"] for account in found["over_limit"]]
