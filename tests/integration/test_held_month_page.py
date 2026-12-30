"""The money a site holds, cut by the month it arrived, as the page it keeps.

`payment unapplied --by-month` printed a table and refused `--out` outright, so the month cut
was the one view of held money with no page. These run it with `--out` and check the page says
what the table says, month by month, including how long the oldest receipt in each month has
been sitting there.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_facility, cli, site_ids


def receipt(site: Path, carrier_id: str, facility_id: str, amount: str, at: str) -> str:
    """Record money that arrived with no bill to settle it, and return its identifier."""

    status, out, err = cli(
        site,
        "--json",
        "payment",
        "receive",
        "--carrier",
        carrier_id,
        "--facility",
        facility_id,
        "--amount",
        amount,
        "--reference",
        "CHK-1",
        "--received-at",
        at,
    )
    assert status == 0, err
    return json.loads(out)["id"]


def page_of(site: Path, target: Path, *arguments: str) -> str:
    """Run `payment unapplied` with `--out` and return the page it wrote."""

    status, _, err = cli(site, "payment", "unapplied", *arguments, "--out", str(target))
    assert status == 0, err
    return target.read_text(encoding="utf-8")


def test_the_month_page_shows_each_month_and_what_it_holds(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    receipt(site, carrier_id, facility_id, "40.00", "2026-03-05T09:00:00")
    receipt(site, carrier_id, facility_id, "12.50", "2026-04-08T09:00:00")

    text = page_of(
        site,
        tmp_path / "months.txt",
        "--facility",
        facility_id,
        "--by-month",
        "--as-of",
        "2026-05-01T00:00:00",
    )
    assert "MONEY HELD ON ACCOUNT, BY MONTH" in text
    assert "North Yard (NORTH)" in text
    assert "2026-03" in text and "2026-04" in text
    assert "$40.00" in text and "$12.50" in text
    assert "Total held" in text
    assert "$52.50" in text


def test_the_page_agrees_with_the_month_table(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    receipt(site, carrier_id, facility_id, "40.00", "2026-03-05T09:00:00")

    text = page_of(site, tmp_path / "one.txt", "--facility", facility_id, "--by-month")
    _, out, _ = cli(site, "--json", "payment", "unapplied", "--facility", facility_id, "--by-month")
    (month,) = json.loads(out)
    assert month["month_start"].startswith("2026-03")
    assert f"${month['held_cents'] // 100}.{month['held_cents'] % 100:02d}" in text
    assert f"oldest {month['oldest_days']}d" in text


def test_the_page_can_be_narrowed_to_one_carrier(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    other = add_carrier(site, code="OTHER")
    receipt(site, carrier_id, facility_id, "40.00", "2026-03-05T09:00:00")
    receipt(site, other, facility_id, "9.00", "2026-03-06T09:00:00")

    text = page_of(
        site, tmp_path / "mine.txt", "--facility", facility_id, "--by-month", "--carrier", other
    )
    assert "$9.00" in text
    assert "$40.00" not in text


def test_a_page_without_a_site_is_refused(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id = site_ids(site)
    receipt(site, carrier_id, _facility_id, "10.00", "2026-03-05T09:00:00")

    status, _, err = cli(
        site, "payment", "unapplied", "--by-month", "--out", str(tmp_path / "x.txt")
    )
    assert status != 0
    assert "--facility" in err


def test_a_site_holding_nothing_says_so(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)

    text = page_of(site, tmp_path / "none.txt", "--facility", facility_id, "--by-month")
    assert "no carrier is holding money here" in text
