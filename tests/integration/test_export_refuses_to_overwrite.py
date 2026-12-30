"""An export never replaces a file that is already there.

The path comes from the operator, and a site's export folder holds last month's file under
the same name. Replacing it is the one mistake no later report repairs, so the write refuses
unless the operator says so, and the file that was there is left exactly as it was.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def export(site: Path, facility_id: str, target: Path, *extra: str) -> tuple[int, str, str]:
    return cli(
        site,
        "export",
        "collection",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--out",
        str(target),
        *extra,
    )


def test_an_export_refuses_a_file_that_is_already_there(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "collection.csv"
    target.write_text("the file that was here\n", encoding="utf-8")

    status, _, err = export(site, facility_id, target)

    assert status == 2
    assert "already exists" in err
    assert "--force" in err
    assert target.read_text(encoding="utf-8") == "the file that was here\n"


def test_force_writes_over_it(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "collection.csv"
    target.write_text("old\n", encoding="utf-8")

    status, _, err = export(site, facility_id, target, "--force")

    assert status == 0, err
    assert target.read_text(encoding="utf-8").startswith("number,carrier,invoice_id")


def test_the_report_level_export_refuses_one_too(site: Path, tmp_path: Path) -> None:
    """The same rule holds when the CSV comes from a report rather than the export command."""

    facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "free-time.csv"
    target.write_text("kept\n", encoding="utf-8")

    status, _, err = cli(
        site,
        "report",
        "free-time",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--export",
        str(target),
    )

    assert status == 2
    assert "already exists" in err
    assert target.read_text(encoding="utf-8") == "kept\n"


def test_the_digest_page_refuses_to_replace_one(site: Path, tmp_path: Path) -> None:
    """A page written to a path the operator named is refused there too, not just a CSV."""

    _facility_id, _carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "digest.txt"
    target.write_text("kept\n", encoding="utf-8")

    status, _, err = cli(
        site,
        "report",
        "digest",
        "--as-of",
        "2026-03-05T07:00:00",
        "--out",
        str(target),
    )

    assert status == 2
    assert "already exists" in err
    assert target.read_text(encoding="utf-8") == "kept\n"


def test_a_statement_page_refuses_to_replace_one(site: Path, tmp_path: Path) -> None:
    """The page a carrier is sent is the file most worth keeping, so it is refused too."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    target = tmp_path / "statement.txt"
    target.write_text("kept\n", encoding="utf-8")

    status, _, err = cli(
        site,
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--out",
        str(target),
    )

    assert status == 2
    assert "already exists" in err
    assert target.read_text(encoding="utf-8") == "kept\n"

    status, _, err = cli(
        site,
        "report",
        "statement",
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
        "--out",
        str(target),
        "--force",
    )

    assert status == 0, err
    assert target.read_text(encoding="utf-8") != "kept\n"
