"""A month close is the record of a month that happened, and it says so when asked wrong.

The close writes a folder of pages a bookkeeper files and hands to an auditor, so a pack
dated after today is a document nobody can defend: the reports behind it have nothing to
read. These pin the refusals and check nothing is written when one fires.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import add_facility, cli


def close(site: Path, facility_id: str, month: str, target: Path) -> tuple[int, str, str]:
    """Close one month into a folder."""

    return cli(
        site, "report", "close", "--facility", facility_id, "--month", month, "--out", str(target)
    )


def test_a_month_that_has_not_begun_is_refused(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    target = tmp_path / "close"

    status, _, err = close(site, facility_id, "2099-01", target)

    assert status == 2
    assert "has not begun" in err
    assert not target.exists()


def test_the_all_sites_close_refuses_a_month_that_has_not_begun(site: Path, tmp_path: Path) -> None:
    """The batch close files one folder per site, and it owes the same rule as the one-site path.

    The rule lives where the pack is built, so closing every site cannot skip it: a month that
    has not begun is refused before any folder exists.
    """

    add_facility(site)
    target = tmp_path / "portfolio"

    status, _, err = cli(
        site, "report", "close", "--all-sites", "--month", "2099-01", "--out", str(target)
    )

    assert status == 2
    assert "has not begun" in err
    assert not target.exists()


def test_a_month_that_is_not_a_month_is_refused_by_name(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    target = tmp_path / "close"

    status, _, err = close(site, facility_id, "2026-13", target)

    assert status == 2
    assert "month number runs from 1 to 12" in err
    assert not target.exists()


def test_a_month_written_as_a_word_is_refused(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    target = tmp_path / "close"

    status, _, err = close(site, facility_id, "March", target)

    assert status == 2
    assert "YYYY-MM" in err


def test_a_month_that_has_begun_closes(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    target = tmp_path / "close"

    status, _, err = close(site, facility_id, "2026-03", target)

    assert status == 0, err
    assert (target / "aging.txt").exists()


def test_the_close_needs_a_site_or_the_group_flag(site: Path, tmp_path: Path) -> None:
    status, _, err = cli(
        site, "report", "close", "--month", "2026-03", "--out", str(tmp_path / "c")
    )

    assert status == 2
    assert "--facility" in err
