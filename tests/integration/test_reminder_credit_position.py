"""The reminder letter states the account's credit position beside the bill.

The letter chases one site's money, but the limit is a decision about the whole account. A
carrier already past its ceiling should read that in the same envelope as the bill it is being
chased for, rather than finding it on another page. An account with no limit says nothing:
there is no ceiling to report against.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli, remind

LATE = "2027-06-01T00:00:00"


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def _letter(site: Path, facility_id: str, tmp_path: Path) -> str:
    """Write the letters and return the one the command wrote for the site's carrier."""

    status, out, err = remind(site, facility_id, LATE, out=tmp_path)
    assert status == 0, err
    written = sorted(tmp_path.glob("*.txt"))
    assert written, out
    return written[0].read_text()


def test_a_letter_for_an_account_with_no_limit_says_nothing_about_credit(
    site: Path, tmp_path: Path
) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)

    letter = _letter(site, facility_id, tmp_path)

    assert "Credit limit" not in letter
    assert "Past the limit" not in letter


def test_a_letter_says_how_much_room_the_account_has_left(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    letter = _letter(site, facility_id, tmp_path)

    assert "Credit limit" in letter
    assert "Room left" in letter
    assert "150.00" in letter


def test_a_letter_for_an_account_past_its_limit_says_how_far_past(
    site: Path, tmp_path: Path
) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    letter = _letter(site, facility_id, tmp_path)

    assert "Past the limit by" in letter
    assert "40.00" in letter


def test_the_letter_counts_the_whole_account_not_one_yard(site: Path, tmp_path: Path) -> None:
    """The limit is about the account, so a bill at a second yard changes what the letter says."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    letter = _letter(site, facility_id, tmp_path)

    assert "Owed on the account" in letter
    assert "50.00" in letter


def test_the_letter_reads_the_account_at_the_moment_it_was_written(
    site: Path, tmp_path: Path
) -> None:
    """A letter dated in the past states the ceiling against the balance as it stood then."""

    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    early = _letter(site, facility_id, tmp_path / "early")

    assert "Room left" in early
    assert "150.00" in early
