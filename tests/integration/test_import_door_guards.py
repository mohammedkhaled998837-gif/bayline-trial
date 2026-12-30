"""A doors file with one bad row keeps the good ones, and never doubles a door.

Import is the one command that writes a whole file at once, so the rule that matters is what
happens to the rest of the file when a row is wrong: the operator gets a report naming the
row, the good rows land, and the yard does not end up with two doors on one code.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_facility, cli

HEADER = "facility_id,code,kind,trailer_limit_ft,hazmat_allowed\n"


def doors(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The doors the site says it has."""

    status, out, err = cli(site, "--json", "door", "list", "--facility", facility_id)
    assert status == 0, err
    return json.loads(out)


def test_a_duplicate_code_is_reported_and_the_rest_lands(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    source = tmp_path / "doors.csv"
    source.write_text(
        HEADER
        + f"{facility_id},DOCK-1,dock,53,no\n"
        + f"{facility_id},DOCK-1,dock,53,no\n"
        + f"{facility_id},DOCK-2,dock,53,yes\n",
        encoding="utf-8",
    )

    status, out, _err = cli(site, "import", "doors", "--file", str(source))

    assert status != 0
    assert "accepted 2" in out
    assert "rejected 1" in out
    assert [door["code"] for door in doors(site, facility_id)] == ["DOCK-1", "DOCK-2"]


def test_importing_the_same_file_twice_does_not_double_the_doors(
    site: Path, tmp_path: Path
) -> None:
    facility_id = add_facility(site)
    source = tmp_path / "doors.csv"
    source.write_text(HEADER + f"{facility_id},DOCK-1,dock,53,no\n", encoding="utf-8")

    assert cli(site, "import", "doors", "--file", str(source))[0] == 0
    assert cli(site, "import", "doors", "--file", str(source))[0] != 0

    assert len(doors(site, facility_id)) == 1


def test_a_door_kind_the_site_does_not_know_is_rejected(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    source = tmp_path / "doors.csv"
    source.write_text(HEADER + f"{facility_id},DOCK-9,helipad,53,no\n", encoding="utf-8")

    status, out, _err = cli(site, "import", "doors", "--file", str(source))

    assert status != 0
    assert "rejected 1" in out
    assert doors(site, facility_id) == []


def test_a_missing_column_stops_the_file_before_any_row_lands(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    source = tmp_path / "doors.csv"
    source.write_text("code,kind\nDOCK-1,dock\n", encoding="utf-8")

    status, _, err = cli(site, "import", "doors", "--file", str(source))

    assert status == 2
    assert "missing required columns" in err
    assert doors(site, facility_id) == []


def test_a_file_that_is_not_there_is_refused_by_name(site: Path, tmp_path: Path) -> None:
    add_facility(site)

    status, _, err = cli(site, "import", "doors", "--file", str(tmp_path / "gone.csv"))

    assert status == 2
    assert "does not exist" in err
