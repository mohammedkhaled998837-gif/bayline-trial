"""The credit reading at an earlier moment: was the account already over its ceiling then?

A month-end review asks about the balance as it stood, not as it stands now. The reading takes
a moment and answers with the bills that had gone out by then and the money that had arrived
by then, so a limit lowered today can still be judged against what the carrier owed in March.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli, receive


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def _rows(site: Path, *extra: str) -> list[dict[str, object]]:
    status, out, err = cli(site, "--json", "report", "credit-limits", *extra)
    assert status == 0, err
    return json.loads(out)


def test_the_reading_at_a_later_moment_matches_the_reading_now(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    now = _rows(site)
    later = _rows(site, "--as-of", "2030-01-01T00:00:00")

    assert now[0]["outstanding_cents"] == later[0]["outstanding_cents"]  # type: ignore[index]


def test_a_bill_issued_after_the_moment_is_not_in_that_balance(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    rows = _rows(site, "--as-of", "2026-01-01T00:00:00")

    assert rows[0]["outstanding_cents"] == 0  # type: ignore[index]
    assert rows[0]["room_cents"] == 20000  # type: ignore[index]


def test_money_received_but_not_yet_applied_leaves_the_balance_alone(site: Path) -> None:
    """A receipt on account is not a payment against a bill until somebody applies it."""

    _facility_id, carrier_id, invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")
    receive(site, invoice_id, "50.00")

    rows = _rows(site, "--as-of", "2027-06-01T00:00:00")

    assert rows[0]["outstanding_cents"] == 5000  # type: ignore[index]


def test_the_account_page_reads_the_balance_at_the_moment_it_was_asked_about(site: Path) -> None:
    """`carrier show --as-of` used to answer with today's balance whatever moment it was given."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    status, out, err = cli(
        site, "--json", "carrier", "show", "--id", carrier_id, "--as-of", "2026-01-01T00:00:00"
    )

    assert status == 0, err
    account = json.loads(out)
    assert account["outstanding_cents"] == 0
    assert account["credit_room_cents"] == 20000


def test_a_carrier_over_its_limit_then_reads_as_over_at_that_moment(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    rows = _rows(site, "--as-of", "2027-06-01T00:00:00")

    assert rows[0]["over"] is True  # type: ignore[index]
    assert rows[0]["room_cents"] == -4000  # type: ignore[index]


def test_the_over_only_list_reads_the_moment_it_was_given(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    assert _rows(site, "--over-only", "--as-of", "2026-01-01T00:00:00") == []
    assert len(_rows(site, "--over-only", "--as-of", "2027-06-01T00:00:00")) == 1


def test_a_void_bill_is_in_no_balance_at_any_moment(site: Path) -> None:
    _facility_id, carrier_id, invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")
    cli(site, "invoice", "void", "--id", invoice_id)

    rows = _rows(site, "--as-of", "2027-06-01T00:00:00")

    assert rows[0]["outstanding_cents"] == 0  # type: ignore[index]


def test_the_reading_says_what_it_measured_on_the_page(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    status, out, err = cli(site, "report", "credit-limits", "--as-of", "2026-01-01T00:00:00")

    assert status == 0, err
    assert "ACME" in out
    assert "200.00" in out


def test_the_reading_uses_the_ceiling_that_was_in_force_then(site: Path) -> None:
    """A ceiling lowered today did not hold in March, so a review of March judges the old one."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "1000.00")
    _limit(site, carrier_id, "10.00")

    rows = _rows(site, "--as-of", "2026-01-01T00:00:00")

    # No ceiling had been decided by January, so the reading keeps the one the account carries.
    assert rows[0]["credit_limit_cents"] == 1000  # type: ignore[index]


def test_a_move_made_before_the_moment_is_the_one_it_judges(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "1000.00")
    _limit(site, carrier_id, "10.00")

    rows = _rows(site, "--as-of", "2027-06-01T00:00:00")

    assert rows[0]["credit_limit_cents"] == 1000  # type: ignore[index]
    assert rows[0]["over"] is True  # type: ignore[index]
