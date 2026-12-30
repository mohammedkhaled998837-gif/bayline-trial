"""End-to-end command tests: real parser, real database, real exit codes."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from tests.integration.cli_support import (
    add_carrier,
    add_contract,
    add_credit,
    add_door,
    add_facility,
    aging_total,
    allocate,
    billable_site,
    book,
    book_attempt,
    cli,
    draft_invoice,
    facility_arguments,
    gate,
    receive,
    record_gate,
    remind,
    run,
    site_ids,
    slots_arguments,
    statement_for,
)

from bayline.store.migrations import load_migrations

SCHEMA = len(load_migrations())


def test_the_slot_search_skips_what_is_already_booked(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    book(site, facility_id, carrier_id, door_id=door_id)

    arguments = slots_arguments(facility_id, day="2026-03-02", as_of="2026-03-02T00:00:00")
    status, out, _ = cli(site, "--json", *arguments, "--merge")

    assert status == 0
    slots = json.loads(out)
    starts = [slot["start"] for slot in slots]
    # The booking is 10:00 on the site's clock, which is 08:00Z; the search answers in UTC.
    assert "2026-03-02T08:00:00Z" not in starts
    assert "2026-03-02T09:00:00Z" in starts
    assert slots[0]["free_doors"] == [door_id]


def test_metrics_can_be_written_for_a_scrape(site: Path) -> None:
    facility_id = add_facility(site)
    add_carrier(site)

    status, out, _ = cli(site, "metrics", "--prometheus")

    assert status == 0
    assert "# TYPE bayline_facilities gauge" in out
    assert "bayline_facilities 1" in out
    assert "bayline_carriers_active 1" in out
    assert "METRIC" not in out
    assert facility_id


def test_db_init_creates_a_private_database(site: Path) -> None:
    assert site.exists()
    assert site.stat().st_mode & 0o777 == 0o600


def test_db_init_refuses_to_overwrite_an_existing_database(site: Path) -> None:
    status, _, err = run(["db", "init", "--path", str(site)])

    assert status == 2
    assert "already exists" in err


def test_db_status_reports_the_schema_version(site: Path) -> None:
    status, out, _ = cli(site, "db", "status")

    assert status == 0
    assert f"schema version {SCHEMA} of {SCHEMA}" in out
    assert "pending migrations: none" in out


def test_missing_database_is_reported_as_unusable(tmp_path: Path) -> None:
    status, _, err = run(["--db", str(tmp_path / "absent.db"), "facility", "list"])

    assert status == 2
    assert "does not exist" in err


def test_facility_add_and_list_round_trip(site: Path) -> None:
    status, out, _ = cli(site, "--json", *facility_arguments("north"))

    assert status == 0
    created = json.loads(out)
    assert created["code"] == "NORTH"

    status, out, _ = cli(site, "--json", "facility", "list")
    listed = json.loads(out)
    assert [facility["code"] for facility in listed] == ["NORTH"]
    assert listed[0]["id"] == created["id"]


def test_duplicate_facility_code_exits_one(site: Path) -> None:
    for _ in range(2):
        status, _, err = cli(site, *facility_arguments("NORTH"))

    assert status == 1
    assert "E_CONFLICT" in err


def test_invalid_timezone_exits_two(site: Path) -> None:
    status, _, err = cli(
        site, "facility", "add", "--code", "NORTH", "--name", "North Yard", "--timezone", "Cairo"
    )

    assert status == 2
    assert "E_VALIDATION" in err
    assert "timezone" in err


def test_json_failure_payload_is_machine_readable(site: Path) -> None:
    status, out, _ = cli(
        site,
        "--json",
        "facility",
        "add",
        "--code",
        "NORTH",
        "--name",
        "North Yard",
        "--timezone",
        "Cairo",
    )

    assert status == 2
    payload = json.loads(out)
    assert payload["code"] == "E_VALIDATION"
    assert payload["details"][0]["field"] == "timezone"


def test_the_whole_detention_flow_through_the_cli(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)

    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)
    status, _, _ = cli(
        site, "appointment", "advance", "--id", appointment_id, "--status", "confirmed"
    )
    assert status == 0

    record_gate(
        site,
        facility_id,
        carrier_id,
        kind="arrival",
        at="2026-03-02T10:00:00",
        appointment_id=appointment_id,
    )
    cli(site, "appointment", "advance", "--id", appointment_id, "--status", "checked_in")
    status, _, err = gate(
        site,
        facility_id,
        carrier_id,
        "departure",
        "2026-03-03T12:00:00",
        appointment_id=appointment_id,
    )
    assert status == 0, err

    status, out = draft_invoice(site, facility_id, carrier_id)

    assert status == 0
    invoice = json.loads(out)
    assert invoice["number"] == "NORTH-2026-00001"
    assert invoice["subtotal_cents"] == 5000
    assert invoice["total_cents"] == 5000
    assert invoice["lines"][0]["quantity_minutes"] == 1440


def test_draft_dry_run_shows_the_invoice_without_writing_it(site: Path) -> None:
    facility_id, carrier_id, invoice_id = billable_site(site)
    cli(site, "invoice", "void", "--id", invoice_id)

    status, out = draft_invoice(site, facility_id, carrier_id, dry_run=True)

    assert status == 0
    plan = json.loads(out)
    assert plan["dry_run"] is True
    assert plan["total_cents"] == 5000
    assert len(plan["lines"]) == 1
    listed = json.loads(cli(site, "--json", "invoice", "list", "--facility", facility_id)[1])
    assert len(listed) == 1


def test_statement_can_be_written_as_a_page_to_send(site: Path, tmp_path: Path) -> None:
    _, carrier_id, _ = billable_site(site)
    target = tmp_path / "statement.txt"

    status, out, err = statement_for(site, carrier_id, out=target)

    assert status == 0, err
    assert "wrote the statement" in out
    page = target.read_text(encoding="utf-8")
    assert "STATEMENT ACME" in page
    assert "NORTH-2026-00001" in page
    assert target.stat().st_mode & 0o777 == 0o600


def test_digest_reports_the_week_as_json(site: Path) -> None:
    billable_site(site)

    status, out, err = cli(site, "--json", "report", "digest", "--as-of", "2027-06-01T00:00:00")

    assert status == 0, err
    payload = json.loads(out)
    assert payload["outstanding_cents"] == 5000
    assert payload["overdue_cents"] == 5000
    assert [carrier["code"] for carrier in payload["late_carriers"]] == ["ACME"]
    assert payload["movement"]["invoices_issued"] == 0


def test_digest_writes_a_private_page_when_asked(site: Path, tmp_path: Path) -> None:
    billable_site(site)
    target = tmp_path / "digest.txt"

    status, out, err = cli(
        site,
        "report",
        "digest",
        "--as-of",
        "2027-06-01T00:00:00",
        "--out",
        str(target),
    )

    assert status == 0, err
    assert "wrote the digest" in out
    assert "WEEKLY DIGEST" in target.read_text(encoding="utf-8")
    assert target.stat().st_mode & 0o777 == 0o600


def test_portfolio_puts_every_site_in_one_table(site: Path) -> None:
    billable_site(site)

    status, out, err = cli(site, "--json", "report", "portfolio", "--as-of", "2027-06-01T00:00:00")

    assert status == 0, err
    rows = json.loads(out)
    assert [row["code"] for row in rows] == ["NORTH"]
    assert rows[0]["open_invoices"] == 1
    assert rows[0]["outstanding_cents"] == 5000
    assert rows[0]["overdue_cents"] == 5000
    assert rows[0]["oldest_days_late"] > 0


def test_remind_writes_one_letter_per_carrier_that_owes(
    site: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    facility_id, _, _ = billable_site(site)
    letters = tmp_path / "letters"
    monkeypatch.setenv("BAYLINE_REMINDER_DIR", str(letters))

    status, out, err = remind(site, facility_id, "2027-06-01T00:00:00", as_json=True)

    assert status == 0, err
    written = json.loads(out)["letters"]
    assert [letter["carrier"] for letter in written] == ["ACME"]
    assert written[0]["total_cents"] == 5000
    page = Path(written[0]["path"]).read_text(encoding="utf-8")
    assert "NORTH-2026-00001" in page
    assert "Total overdue" in page
    assert Path(written[0]["path"]).stat().st_mode & 0o777 == 0o600


def test_remind_refuses_to_replace_a_letter_that_is_already_there(
    site: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A letter already in the folder may have been sent; replacing it loses that record."""

    facility_id, _, _ = billable_site(site)
    letters = tmp_path / "letters"
    monkeypatch.setenv("BAYLINE_REMINDER_DIR", str(letters))
    status, out, err = remind(site, facility_id, "2027-06-01T00:00:00", as_json=True)
    assert status == 0, err
    path = Path(json.loads(out)["letters"][0]["path"])
    before = path.read_text(encoding="utf-8")

    status, out, err = remind(site, facility_id, "2027-06-01T00:00:00")

    assert status == 2
    assert "already exists" in err + out
    assert "--force" in err + out
    assert path.read_text(encoding="utf-8") == before


def test_a_letter_written_after_midnight_is_named_for_the_site_day(
    site: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Half past midnight in Cairo is still the evening before in UTC, one day behind."""

    facility_id, _, _ = billable_site(site)
    monkeypatch.setenv("BAYLINE_REMINDER_DIR", str(tmp_path / "letters"))

    status, out, err = cli(
        site,
        "--json",
        "--timezone",
        "Africa/Cairo",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        "2027-06-02T00:30:00",
    )

    assert status == 0, err
    payload = json.loads(out)
    assert payload["letters"], out
    path = Path(payload["letters"][0]["path"])
    assert path.name.endswith("-2027-06-02.txt")
    assert "-2027-06-01" not in path.name


def test_remind_needs_a_directory_when_none_is_configured(
    site: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    facility_id, _, _ = billable_site(site)
    monkeypatch.delenv("BAYLINE_REMINDER_DIR", raising=False)

    status, _, err = cli(
        site, "invoice", "remind", "--facility", facility_id, "--as-of", "2027-06-01T00:00:00"
    )

    assert status == 2
    assert "BAYLINE_REMINDER_DIR" in err


def test_remind_says_so_when_nothing_is_late(site: Path, tmp_path: Path) -> None:
    facility_id, _, _ = billable_site(site)

    status, out, err = remind(site, facility_id, "2026-12-28T00:00:00", out=tmp_path)

    assert status == 0, err
    assert "nothing overdue" in out


def test_payment_unapplied_lists_cash_no_invoice_has_been_charged(site: Path) -> None:
    _, _, invoice_id = billable_site(site)
    receipt = receive(site, invoice_id, "30.00", reference="CHQ-77")
    status, _ = allocate(site, receipt["id"], invoice_id, "20.00")
    assert status == 0

    status, out, err = cli(site, "--json", "payment", "unapplied")
    assert status == 0, err
    payload = json.loads(out)
    assert payload["total_cents"] == 1000
    assert [item["id"] for item in payload["receipts"]] == [receipt["id"]]
    assert payload["receipts"][0]["unallocated_cents"] == 1000

    status, _, body = cli(
        site,
        "--json",
        "payment",
        "allocate",
        "--id",
        receipt["id"],
        "--invoice",
        invoice_id,
        "--amount",
        "10.00",
    )
    assert status == 0, body
    status, out, err = cli(site, "payment", "unapplied")
    assert status == 0, err
    assert "every receipt is fully applied" in out


def test_a_credit_note_reduces_the_aging_report(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    note = add_credit(site, invoice_id, "12.50", reason="door closed late")
    assert note["amount_cents"] == 1250
    assert note["number"] == "CN-NORTH-2026-00001"

    assert aging_total(site, facility_id) == 5000 - 1250


def test_a_receipt_reduces_the_aging_report_as_well(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)
    status, _, err = cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "20.00")
    assert status == 0, err

    assert aging_total(site, facility_id) == 5000 - 2000


def test_a_credit_note_cannot_exceed_the_invoice(site: Path) -> None:
    _, _, invoice_id = billable_site(site)

    status, out, _ = cli(
        site,
        "--json",
        "credit",
        "add",
        "--invoice",
        invoice_id,
        "--amount",
        "999.00",
        "--reason",
        "too much",
    )

    assert status == 1
    assert json.loads(out)["code"] == "E_CONFLICT"


def test_schedule_listing_shows_local_times(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    book(site, facility_id, carrier_id, zone="Africa/Cairo")

    status, out, _ = cli(
        site,
        "--timezone",
        "Africa/Cairo",
        "appointment",
        "list",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-12-28T00:00:00",
    )

    assert status == 0
    assert "2026-03-02T10:00:00+02:00" in out


def test_help_is_printed_without_a_command(site: Path) -> None:
    status, out, _ = run(["--db", str(site)])

    assert status == 0
    assert "usage: bayline" in out


def test_backup_verify_and_restore_through_the_cli(site: Path, tmp_path: Path) -> None:
    add_facility(site)
    backup = tmp_path / "backup.db"

    status, out, _ = cli(site, "db", "backup", "--to", str(backup))
    assert status == 0
    assert "wrote backup" in out

    status, out, _ = run(["db", "verify", "--file", str(backup)])
    assert status == 0
    assert f"is intact, schema {SCHEMA}" in out

    restored = tmp_path / "restored.db"
    status, _, _ = run(["db", "restore", "--from", str(backup), "--to", str(restored)])
    assert status == 0
    assert restored.exists()

    status, out, _ = run(["--db", str(restored), "--json", "facility", "list"])
    assert status == 0
    assert [facility["code"] for facility in json.loads(out)] == ["NORTH"]


def test_verifying_a_broken_backup_exits_two(tmp_path: Path) -> None:
    broken = tmp_path / "broken.db"
    broken.write_text("not a database")

    status, _, err = run(["db", "verify", "--file", str(broken)])

    assert status == 2
    assert "E_STORAGE" in err


def test_report_utilization_through_the_cli(site: Path) -> None:
    facility_id = add_facility(site)
    cli(
        site,
        "door",
        "add",
        "--facility",
        facility_id,
        "--code",
        "DOCK-1",
        "--kind",
        "dock",
        "--trailer-limit-ft",
        "53",
    )

    status, out, _ = cli(
        site,
        "--json",
        "report",
        "utilization",
        "--facility",
        facility_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-03-01T08:00:00",
    )

    assert status == 0
    rows = json.loads(out)
    assert rows[0]["door_code"] == "DOCK-1"
    assert rows[0]["available_minutes"] == 480


def test_import_reports_a_partial_file_with_exit_one(site: Path, tmp_path: Path) -> None:
    cli(site, "carrier", "add", "--code", "ACME", "--name", "Acme")
    source = tmp_path / "carriers.csv"
    source.write_text(
        "code,name,scac,contact_email\nBETA,Beta Haulage,,\nACME,Acme Again,,\n",
        encoding="utf-8",
    )

    status, out, _ = cli(site, "--json", "import", "carriers", "--file", str(source))

    assert status == 1
    report = json.loads(out)
    assert report["accepted"] == 1
    assert report["rejected"] == 1
    assert report["partial"] is True


def test_export_then_import_carriers_into_a_fresh_database(site: Path, tmp_path: Path) -> None:
    cli(site, "carrier", "add", "--code", "ACME", "--name", "Acme")
    target = tmp_path / "carriers.csv"

    status, _, _ = cli(site, "export", "carriers", "--out", str(target))
    assert status == 0

    other = tmp_path / "other.db"
    run(["db", "init", "--path", str(other)])
    status, out, _ = run(
        ["--db", str(other), "--json", "import", "carriers", "--file", str(target)]
    )

    assert status == 0
    assert json.loads(out)["accepted"] == 1


def test_facility_hours_round_trip_through_the_cli(site: Path) -> None:
    facility_id = add_facility(site)

    status, _, _ = cli(
        site, "facility", "hours", "set", "--id", facility_id, "--window", "Monday=06:00-14:00"
    )
    assert status == 0

    status, out, _ = cli(site, "--json", "facility", "hours", "show", "--id", facility_id)
    assert status == 0
    assert json.loads(out) == [
        {"weekday": 1, "weekday_name": "Monday", "opens": "06:00", "closes": "14:00"}
    ]


def test_a_booking_outside_opening_hours_is_refused(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    cli(site, "facility", "hours", "set", "--id", facility_id, "--window", "Monday=06:00-14:00")

    status, out, _ = book_attempt(
        site,
        facility_id,
        carrier_id,
        start="2026-03-02T20:00:00",
        end="2026-03-02T21:00:00",
        zone="Africa/Cairo",
    )

    assert status == 1
    assert json.loads(out)["code"] == "E_CONFLICT"


def test_metrics_through_the_cli(site: Path) -> None:
    add_facility(site)

    status, out, _ = cli(site, "--json", "metrics")

    assert status == 0
    payload = json.loads(out)
    assert payload["facilities"] == 1
    assert payload["doors"] == {"active": 0, "out_of_service": 0}


def test_exposure_report_lists_a_trailer_still_on_site(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    add_contract(site, facility_id, carrier_id)
    record_gate(site, facility_id, carrier_id, kind="arrival", at="2026-03-02T00:00:00")

    status, out, _ = cli(
        site,
        "--json",
        "report",
        "exposure",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-03T02:00:00",
    )

    assert status == 0
    rows = json.loads(out)
    assert rows[0]["trailer_number"] == "TRL-1"
    assert rows[0]["accrued_cents"] == 5000


def test_audit_recent_shows_the_changes_a_command_made(site: Path) -> None:
    facility_id = add_facility(site)

    status, out, _ = cli(site, "--json", "audit", "recent", "--limit", "5")

    assert status == 0
    entries = json.loads(out)
    assert entries[0]["action"] == "facility.create"
    assert entries[0]["entity_id"] == facility_id
    assert entries[0]["actor"] == "operator"


def test_audit_entity_is_scoped_to_one_record(site: Path) -> None:
    facility_id = add_facility(site)
    add_facility(site, code="SOUTH")

    status, out, _ = cli(
        site, "--json", "audit", "entity", "--type", "facility", "--id", facility_id
    )

    assert status == 0
    entries = json.loads(out)
    assert [entry["action"] for entry in entries] == ["facility.create"]
    assert {entry["entity_id"] for entry in entries} == {facility_id}
