"""The ageing trend read by quarter: the money as a board sees it four times a year.

`report aging --by-quarter` runs the same ageing calculation the daily report uses at the
last instant of each calendar quarter, so a quarter row is what the report would have said
on that day rather than a second ageing rule.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def aged_site(site: Path) -> str:
    """A facility with one issued invoice outstanding."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)
    return facility_id


def aging(
    site: Path, facility_id: str, *arguments: str, as_json: bool = False
) -> tuple[int, str, str]:
    """Run the ageing report as of the end of 2027."""

    return cli(
        site,
        *(["--json"] if as_json else []),
        "report",
        "aging",
        "--facility",
        facility_id,
        "--as-of",
        "2027-12-31T00:00:00",
        *arguments,
    )


def test_the_quarter_trend_names_a_quarter_end(site: Path) -> None:
    facility_id = aged_site(site)

    status, out, err = aging(site, facility_id, "--by-quarter", "--quarters", "4", as_json=True)

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 4
    for row in rows:
        assert row["quarter_end"][5:7] in {"03", "06", "09", "12"}
    assert [row["quarter_end"][:7] for row in rows] == [
        "2027-03",
        "2027-06",
        "2027-09",
        "2027-12",
    ]


def test_the_last_quarter_agrees_with_the_day_report(site: Path) -> None:
    facility_id = aged_site(site)

    status, out, err = aging(site, facility_id, "--by-quarter", as_json=True)
    assert status == 0, err
    (last,) = json.loads(out)[-1:]
    status, out, err = aging(site, facility_id, as_json=True)
    assert status == 0, err
    buckets = json.loads(out)
    assert last["total_cents"] == sum(bucket["total_cents"] for bucket in buckets)


def test_the_quarter_trend_reads_as_a_table(site: Path) -> None:
    facility_id = aged_site(site)

    status, out, err = aging(site, facility_id, "--by-quarter")

    assert status == 0, err
    assert out.splitlines()[0].split() == [
        "QUARTER",
        "END",
        "UNDER",
        "30",
        "31-60",
        "61-90",
        "90+",
        "TOTAL",
    ]
    assert "2027-12-31" in out


def test_the_quarter_trend_comes_out_as_a_file(site: Path, tmp_path: Path) -> None:
    facility_id = aged_site(site)
    target = tmp_path / "aging-quarters.csv"

    status, _, err = aging(site, facility_id, "--by-quarter", "--export", str(target))

    assert status == 0, err
    lines = target.read_text(encoding="utf-8").splitlines()
    assert lines[0].startswith("month_end,")
    assert len(lines) == 5


def test_a_carrier_can_be_read_by_quarter(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = aging(
        site, facility_id, "--by-quarter", "--carrier", carrier_id, as_json=True
    )

    assert status == 0, err
    assert len(json.loads(out)) == 4


def test_two_trend_cuts_at_once_are_refused(site: Path) -> None:
    facility_id = aged_site(site)

    status, _, err = aging(site, facility_id, "--by-quarter", "--by-month")

    assert status != 0
    assert "not both" in err


def test_the_quarter_trend_refuses_the_page_it_cannot_write(site: Path, tmp_path: Path) -> None:
    facility_id = aged_site(site)
    target = tmp_path / "aging.txt"

    status, _, err = aging(site, facility_id, "--by-quarter", "--out", str(target))

    assert status != 0
    assert "--by-quarter" in err
    assert not target.exists()
