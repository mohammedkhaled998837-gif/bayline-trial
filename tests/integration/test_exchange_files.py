"""Import files as they arrive in real life: Excel exports, CRLF, quoted fields.

An operator's CSV usually comes out of a spreadsheet, not a text editor. These
tests feed the importer the shapes that produces and hold the two promises the
report makes: a good row lands, a bad row is named, and neither takes the other
with it.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.integration import cli_support as bayline_cli
from tests.integration.cli_support import run

HEADER = "code,name,scac,contact_email"


def carriers_file(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "carriers.csv"
    path.write_bytes(text.encode("utf-8"))
    return path


def import_carriers(site: Path, source: Path) -> tuple[int, dict[str, object], str]:
    status, out, err = run(
        ["--db", str(site), "--json", "import", "carriers", "--file", str(source)]
    )
    return status, json.loads(out) if out.strip().startswith("{") else {}, err


@pytest.mark.parametrize(
    ("label", "text", "accepted"),
    [
        ("excel_bom", f"\ufeff{HEADER}\r\nACME,Acme,ACME,ops@acme.example\r\n", 1),
        ("unknown_column", f"{HEADER},notes\r\nACME,Acme,ACME,ops@acme.example,hi\r\n", 1),
        ("header_only", f"{HEADER}\r\n", 0),
        ("trailing_blank_line", f"{HEADER}\r\nACME,Acme,ACME,ops@acme.example\r\n\r\n", 1),
    ],
)
def test_a_spreadsheet_export_imports_cleanly(
    site: Path, tmp_path: Path, label: str, text: str, accepted: int
) -> None:
    """Excel writes a BOM, extra columns and trailing blank lines; none of it stops an import."""

    status, report, err = import_carriers(site, carriers_file(tmp_path, text))

    assert status == 0, (label, err)
    assert report["accepted"] == accepted
    assert report["rejected"] == 0


def test_crlf_and_a_quoted_comma_survive_the_round_trip(site: Path, tmp_path: Path) -> None:
    source = carriers_file(tmp_path, f'{HEADER}\r\nACME,"Acme, Freight",ACME,ops@acme.example\r\n')

    status, _, err = import_carriers(site, source)

    assert status == 0, err
    listed = json.loads(run(["--db", str(site), "--json", "carrier", "list"])[1])
    assert [carrier["name"] for carrier in listed] == ["Acme, Freight"]


def test_a_missing_column_names_the_column_and_writes_nothing(site: Path, tmp_path: Path) -> None:
    source = carriers_file(tmp_path, "code,name,scac\r\nACME,Acme,ACME\r\n")

    status, report, _ = import_carriers(site, source)

    assert status == 2
    assert report["code"] == "E_VALIDATION"
    assert "contact_email" in str(report["message"])
    assert json.loads(run(["--db", str(site), "--json", "carrier", "list"])[1]) == []


def test_one_bad_row_does_not_take_the_good_rows_with_it(site: Path, tmp_path: Path) -> None:
    source = carriers_file(
        tmp_path,
        f"{HEADER}\r\nACME,Acme,ACME,ops@acme.example\r\n"
        ",Broken,BRKN,broken@example.com\r\nZZZ,Zed,ZZZE,ops@zed.example\r\n",
    )

    status, report, err = import_carriers(site, source)

    assert status == 1, err
    assert report["accepted"] == 2
    assert report["rejected"] == 1
    assert report["partial"] is True
    assert report["errors"][0]["row"] == 3


def test_the_same_code_twice_is_refused_by_the_second_row(site: Path, tmp_path: Path) -> None:
    source = carriers_file(
        tmp_path,
        f"{HEADER}\r\nACME,Acme,ACME,ops@acme.example\r\nACME,Again,ACMY,again@acme.example\r\n",
    )

    status, report, err = import_carriers(site, source)

    assert status == 1, err
    assert report["accepted"] == 1
    assert report["rejected"] == 1
    assert "ACME" in str(report["errors"][0]["message"])


def test_a_file_past_the_row_cap_is_refused_before_anything_is_written(
    site: Path, tmp_path: Path
) -> None:
    rows = "".join(
        f"CAR{index},Carrier {index},CARR,ops@example.com\r\n" for index in range(20_001)
    )
    source = carriers_file(tmp_path, f"{HEADER}\r\n{rows}")

    status, report, _ = import_carriers(site, source)

    assert status == 2
    assert report["code"] == "E_VALIDATION"
    assert "20000" in str(report["message"])
    assert json.loads(run(["--db", str(site), "--json", "carrier", "list"])[1]) == []


def test_a_few_thousand_rows_land_one_by_one(site: Path, tmp_path: Path) -> None:
    rows = "".join(f"CAR{index},Carrier {index},CARR,ops@example.com\r\n" for index in range(2_000))
    source = carriers_file(tmp_path, f"{HEADER}\r\n{rows}")

    status, report, err = import_carriers(site, source)

    assert status == 0, err
    assert report["accepted"] == 2_000
    assert len(json.loads(run(["--db", str(site), "--json", "carrier", "list"])[1])) == 2_000


CONTRACT_HEADER = (
    "facility_id,carrier_id,code,effective_from,effective_to,free_minutes,per_diem,"
    "increment_minutes,max_per_diem"
)


def contracts_file(tmp_path: Path, *rows: str) -> Path:
    """A rate sheet with the header every contract import expects."""

    path = tmp_path / "contracts.csv"
    path.write_text("\n".join((CONTRACT_HEADER, *rows)) + "\n", encoding="utf-8")
    return path


def import_contracts(site: Path, source: Path) -> tuple[int, dict[str, object]]:
    status, out, _ = bayline_cli.cli(site, "--json", "import", "contracts", "--file", str(source))
    return status, json.loads(out)


def test_a_rate_sheet_lands_as_drafts_and_never_bills_by_itself(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    source = contracts_file(
        tmp_path,
        f"{facility_id},{carrier_id},STD,2026-02-01T00:00:00,2026-05-31T00:00:00,120,50.00,1440,200.00",
        f"{facility_id},{carrier_id},SUM,2026-06-01T00:00:00,2026-09-01T00:00:00,60,45.00,720,",
    )

    status, report = import_contracts(site, source)

    assert status == 0
    assert report["accepted"] == 2
    _, listing, _ = bayline_cli.cli(site, "--json", "contract", "list", "--facility", facility_id)
    contracts = json.loads(listing)
    assert {contract["status"] for contract in contracts} == {"draft"}
    summer = next(contract for contract in contracts if contract["code"] == "SUM")
    assert summer["max_per_diem_cents"] is None
    assert summer["free_minutes"] == 60
    assert summer["per_diem_rate_cents"] == 4500
    # The site keeps Cairo time, so a rate sheet's dates are read on its clock:
    # midnight on 1 September is 21:00 UTC the evening before, DST included.
    assert summer["effective_to"] == "2026-08-31T21:00:00+00:00"


def test_a_rate_sheet_row_that_overlaps_a_live_term_is_refused(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    source = contracts_file(
        tmp_path,
        f"{facility_id},{carrier_id},STD,2026-02-01T00:00:00,,120,50.00,1440,",
        f"{facility_id},{carrier_id},SUM,2026-03-01T00:00:00,,60,45.00,720,",
    )

    status, report = import_contracts(site, source)

    assert status == 1
    assert report["accepted"] == 1
    assert "E_CONFLICT" in str(report["errors"])


def test_a_rate_that_is_not_money_is_refused_by_column(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    source = contracts_file(
        tmp_path,
        f"{facility_id},{carrier_id},STD,2026-02-01T00:00:00,,120,fifty,1440,",
        f"{facility_id},{carrier_id},STD,2026-03-01T00:00:00,,120,50.00,1440,",
    )

    status, report = import_contracts(site, source)

    assert status == 1
    assert report["accepted"] == 1
    assert report["rejected"] == 1
    assert "per_diem" in str(report["errors"])
