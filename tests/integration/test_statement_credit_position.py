"""The statement states the account's credit position beside the balance it closes on.

The statement is the whole account over a period, so the balance it closes on is the figure
the limit is measured against. A carrier reading why it owes what it owes should also read
whether that is inside what the site agreed to carry. An account with no limit says nothing.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, statement_for


def _page(site: Path, carrier_id: str, tmp_path: Path) -> str:
    """The statement as the page that goes to the carrier, read back off disk."""

    target = tmp_path / "statement.txt"
    status, _out, err = statement_for(site, carrier_id, out=target)
    assert status == 0, err
    pages = [path for path in tmp_path.glob("*") if path.suffix == ".txt"]
    assert pages
    return pages[0].read_text()


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def test_a_statement_for_an_account_with_no_limit_says_nothing_about_credit(
    site: Path, tmp_path: Path
) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    page = _page(site, carrier_id, tmp_path)

    assert "Credit limit" not in page
    assert "Room left" not in page


def test_a_statement_says_how_much_room_the_account_has_left(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    page = _page(site, carrier_id, tmp_path)

    assert "Credit limit" in page
    assert "Room left" in page
    assert "150.00" in page


def test_a_statement_for_an_account_past_its_limit_says_how_far_past(
    site: Path, tmp_path: Path
) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    page = _page(site, carrier_id, tmp_path)

    assert "Past the limit by" in page
    assert "40.00" in page


def test_the_statement_and_the_credit_report_read_the_same_room(site: Path, tmp_path: Path) -> None:
    """Both surfaces measure the ceiling against what the account owes, so they agree."""

    import json

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    page = _page(site, carrier_id, tmp_path)
    _status, out, _err = cli(site, "--json", "report", "credit-limits")

    room = json.loads(out)[0]["room_cents"]
    assert room == 15000
    assert "150.00" in page


def test_the_statement_reads_the_ceiling_in_force_at_the_end_of_its_period(
    site: Path, tmp_path: Path
) -> None:
    """The page states the limit in force when the period closed: the last decision by then."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "1000.00")
    _limit(site, carrier_id, "10.00")

    page = _page(site, carrier_id, tmp_path)

    assert "Credit limit" in page
    assert "$10.00" in page
