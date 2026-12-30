"""The paths an operator reaches for monthly: files, shipments, sweeps, refusals.

The last uncovered quarter of the CLI is the second output mode of a command and
the refusal it raises when the sequence is wrong. Each test here runs the real
command and looks for the sentence a person would read.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration import cli_support as bayline_cli
from tests.support import payload

START = "2026-03-01T00:00:00"
END = "2026-04-01T00:00:00"


def test_every_export_writes_a_file(site: Path, tmp_path: Path) -> None:
    facility_id, _, _ = bayline_cli.billable_site(site)
    window = ("--facility", facility_id, "--start", START, "--end", END)

    for kind, arguments in (
        ("carriers", ()),
        ("appointments", window),
        ("visits", window),
        ("invoices", ("--facility", facility_id)),
    ):
        target = tmp_path / f"{kind}.csv"
        status, out, err = bayline_cli.cli(site, "export", kind, *arguments, "--out", str(target))
        assert status == 0, (kind, err)
        assert target.exists()
        assert str(target) in out
    assert "ACME" in (tmp_path / "carriers.csv").read_text(encoding="utf-8")


def test_a_carrier_import_reports_what_it_took(site: Path, tmp_path: Path) -> None:
    source = tmp_path / "carriers.csv"
    source.write_text(
        "code,name,scac,contact_email\nZZZ,Zed,ZZZE,ops@zed.example\n", encoding="utf-8"
    )

    status, out, err = bayline_cli.run(
        ["--db", str(site), "import", "carriers", "--file", str(source)]
    )

    assert status == 0, err
    assert "accepted 1" in out


def test_an_appointment_import_and_a_gate_import_land(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.add_contract(site, facility_id, carrier_id)
    appointments = tmp_path / "appointments.csv"
    appointments.write_text(
        "facility_id,carrier_id,door_id,kind,window_start,window_end,shipment_id\n"
        f"{facility_id},{carrier_id},{door_id},live,2026-03-02T10:00:00Z,2026-03-02T11:00:00Z,\n",
        encoding="utf-8",
    )
    status, out, err = bayline_cli.run(
        ["--db", str(site), "import", "appointments", "--file", str(appointments)]
    )
    assert status == 0, err
    assert "accepted" in out

    events = tmp_path / "events.csv"
    events.write_text(
        "facility_id,carrier_id,trailer_number,kind,occurred_at,appointment_id\n"
        f"{facility_id},{carrier_id},TRL-1,arrival,2026-03-02T10:00:00Z,\n",
        encoding="utf-8",
    )
    status, out, err = bayline_cli.run(
        ["--db", str(site), "import", "gate-events", "--file", str(events)]
    )
    assert status == 0, err
    assert "accepted 1" in out


def test_a_sweep_previews_and_then_writes(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    door_id = bayline_cli.add_door(site, facility_id)
    bayline_cli.add_contract(site, facility_id, carrier_id)
    appointment_id = bayline_cli.book(site, facility_id, carrier_id, door_id=door_id)
    bayline_cli.cli(site, "appointment", "advance", "--id", appointment_id, "--status", "confirmed")

    status, out, err = bayline_cli.cli(
        site,
        "--json",
        "appointment",
        "sweep",
        "--facility",
        facility_id,
        "--as-of",
        END,
        "--dry-run",
    )
    assert status == 0, err
    assert payload(out)[0]["id"] == appointment_id

    status, out, err = bayline_cli.cli(
        site, "appointment", "sweep", "--facility", facility_id, "--as-of", END
    )
    assert status == 0, err
    assert "no-show" in out


def test_the_gate_refuses_a_sequence_it_cannot_pair(site: Path) -> None:
    facility_id, carrier_id, _ = bayline_cli.arrived_site(site)

    status, _, err = bayline_cli.record_gate(
        site, facility_id, carrier_id, kind="arrival", at="2026-03-02T12:00:00", trailer="TRL-1"
    )
    assert status == 1
    assert "already on site" in err

    status, _, err = bayline_cli.record_gate(
        site, facility_id, carrier_id, kind="departure", at="2026-03-02T12:00:00", trailer="TRL-2"
    )
    assert status == 1
    assert "without a recorded arrival" in err


def test_a_bad_number_is_a_refusal_and_not_a_traceback(site: Path) -> None:
    facility_id, carrier_id, _ = bayline_cli.billable_site(site)

    status, _, err = bayline_cli.add_template(
        site, facility_id, carrier_id, start="480", duration="0"
    )

    assert status == 2
    assert "E_VALIDATION" in err


def test_a_standing_booking_can_start_at_midnight(site: Path) -> None:
    facility_id, carrier_id, _ = bayline_cli.billable_site(site)

    status, _, err = bayline_cli.add_template(
        site, facility_id, carrier_id, start="0", duration="60"
    )

    assert status == 0, err
