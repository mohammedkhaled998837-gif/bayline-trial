"""Rate cards exported are rate cards imported: the terms move with the freight.

A contract is the price a site bills a carrier at, so a file that loses a rate moves money.
`export contracts` writes the columns `import contracts` reads; these take a rate card out,
load it into a second yard, and check every term arrives - the free minutes, the per diem, the
increment and the cap - because a contract that arrives cheaper is a contract the site is
billing wrong.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, add_contract, add_facility, cli


def contracts_of(site: Path, facility_id: str) -> list[dict[str, object]]:
    """The rate cards a yard says it has."""

    status, out, err = cli(site, "--json", "contract", "list", "--facility", facility_id)
    assert status == 0, err
    return json.loads(out)


def test_the_file_carries_every_term_of_the_card(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    add_contract(site, facility_id, carrier_id, cap="150.00")
    target = tmp_path / "contracts.csv"

    status, _, err = cli(
        site, "export", "contracts", "--out", str(target), "--facility", facility_id
    )

    assert status == 0, err
    (row,) = list(csv.DictReader(io.StringIO(target.read_text(encoding="utf-8"))))
    assert row["code"] == "STD"
    assert row["free_minutes"] == "120"
    assert row["per_diem"] == "50.00"
    assert row["increment_minutes"] == "1440"
    assert row["max_per_diem"] == "150.00"


def test_the_rate_card_moves_to_a_second_yard(site: Path, tmp_path: Path) -> None:
    facility_id = add_facility(site)
    carrier_id = add_carrier(site)
    add_contract(site, facility_id, carrier_id)
    target = tmp_path / "contracts.csv"
    cli(site, "export", "contracts", "--out", str(target), "--facility", facility_id)

    second = add_facility(site, code="SOUTH")
    source = tmp_path / "contracts-second.csv"
    source.write_text(
        target.read_text(encoding="utf-8").replace(facility_id, second), encoding="utf-8"
    )
    status, out, err = cli(site, "import", "contracts", "--file", str(source))

    assert status == 0, err
    assert "accepted 1" in out
    (moved,) = contracts_of(site, second)
    assert moved["free_minutes"] == 120
    assert moved["per_diem_rate_cents"] == 5000
    assert moved["per_diem_increment_minutes"] == 1440


def test_a_card_for_a_carrier_the_yard_does_not_have_is_rejected(
    site: Path, tmp_path: Path
) -> None:
    facility_id = add_facility(site)
    add_carrier(site)
    source = tmp_path / "contracts.csv"
    source.write_text(
        "facility_id,carrier_id,code,effective_from,effective_to,free_minutes,per_diem,"
        "increment_minutes,max_per_diem\n"
        f"{facility_id},car_missing,STD,2026-02-01T00:00:00,,120,50.00,1440,\n",
        encoding="utf-8",
    )

    status, out, _err = cli(site, "import", "contracts", "--file", str(source))

    assert status != 0
    assert "rejected 1" in out
    assert contracts_of(site, facility_id) == []
