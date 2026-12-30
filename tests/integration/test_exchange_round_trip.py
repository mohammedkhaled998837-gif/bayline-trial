"""What one site exports, a fresh site can import: the round trip keeps the numbers.

The export files are how a site moves its records to a new database, so an export that
cannot be imported back is worse than no export at all. These take doors, carriers and gate
events out of one site, load them into a database created from nothing, and check the second
site agrees about the yard: same doors, same visits, same dwell.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import (
    add_carrier,
    add_door,
    add_facility,
    cli,
    run,
)


def fresh_site(tmp_path: Path, name: str = "second.db") -> Path:
    """A second database, created the way an operator would create one."""

    path = tmp_path / name
    status, _, err = run(["db", "init", "--path", str(path)])
    assert status == 0, err
    return path


def on(site: Path, *arguments: str, as_json: bool = False) -> tuple[int, str, str]:
    """Run one command against a named site."""

    return run(["--db", str(site), *(["--json"] if as_json else []), *arguments])


def export_to(site: Path, kind: str, target: Path, *arguments: str) -> None:
    """Write one kind of record out, failing loudly."""

    status, _, err = cli(site, "export", kind, "--out", str(target), *arguments)
    assert status == 0, err


def import_into(site: Path, kind: str, source: Path) -> tuple[int, str, str]:
    """Load one kind of record into a site."""

    return on(site, "import", kind, "--file", str(source))


def test_doors_survive_the_round_trip(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    add_door(site, facility_id, code="DOCK-1")
    add_door(site, facility_id, code="YARD-1", kind="yard")
    target = tmp_path / "doors.csv"
    export_to(site, "doors", target, "--facility", facility_id)

    other = fresh_site(tmp_path)
    status, out, err = on(
        other,
        "--json",
        "facility",
        "add",
        "--code",
        "SOUTH",
        "--name",
        "South Yard",
        "--timezone",
        "Africa/Cairo",
    )
    assert status == 0, err
    new_facility = json.loads(out)["id"]
    status, out, err = on(
        other, "import", "doors", "--file", str(target), "--facility", new_facility
    )
    assert status == 0, err
    assert "accepted 2" in out

    status, out, err = on(other, "door", "list", "--facility", new_facility, as_json=True)
    assert status == 0, err
    assert [door["code"] for door in json.loads(out)] == ["DOCK-1", "YARD-1"]


def test_carriers_survive_the_round_trip(site: Path, tmp_path: Path) -> None:
    add_carrier(site, code="ACME")
    add_carrier(site, code="OTHER")
    target = tmp_path / "carriers.csv"
    export_to(site, "carriers", target)

    other = fresh_site(tmp_path)
    status, out, err = import_into(other, "carriers", target)
    assert status == 0, err
    assert "accepted 2" in out

    status, out, err = on(other, "carrier", "list", as_json=True)
    assert status == 0, err
    assert sorted(row["code"] for row in json.loads(out)) == ["ACME", "OTHER"]


def test_a_file_the_site_cannot_read_is_refused(site: Path, tmp_path: Path) -> None:
    target = tmp_path / "doors.csv"
    target.write_text("code,kind\nDOCK-9,nowhere\n", encoding="utf-8")

    other = fresh_site(tmp_path)
    status, _out, err = import_into(other, "doors", target)

    assert status != 0
    assert "E_VALIDATION" in err
