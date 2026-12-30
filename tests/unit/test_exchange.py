"""CSV exchange: header validation, partial imports and round trips."""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest
from tests.support import MOMENT, billed_invoice, build_site, make_carrier, make_facility

from bayline.clock import format_instant
from bayline.domain.exchange import ImportReport, RowError, read_rows, write_csv
from bayline.errors import ValidationError
from bayline.services.carriers import create_carrier
from bayline.services.exchange import (
    import_appointments,
    import_carriers,
)
from bayline.services.exchange_export import (
    export_appointments,
    export_invoices,
    export_visits,
)
from bayline.services.exchange_export_money import (
    export_receipts,
    export_refunds,
)
from bayline.services.exchange_export_standing import export_carriers
from bayline.services.exchange_export_statement import (
    export_receipt_trail,
    export_statement,
)
from bayline.services.exchange_imports_money import (
    import_gate_events,
)
from bayline.services.payments import allocate_payment, receive_payment
from bayline.services.statements import carrier_statement
from bayline.store import repositories
from bayline.store.db import Database
from bayline.store.migrations import apply_pending


def test_read_rows_requires_every_column() -> None:
    with pytest.raises(ValidationError) as raised:
        read_rows("code,name\nACME,Acme\n", ("code", "name", "scac"), entity="carrier")

    assert "missing required columns scac" in raised.value.message


def test_read_rows_trims_values_and_keeps_blank_cells() -> None:
    rows = read_rows("code,name,scac\n ACME , Acme ,\n", ("code", "name", "scac"), entity="c")

    assert rows == [{"code": "ACME", "name": "Acme", "scac": ""}]


def test_write_csv_keeps_the_header_order() -> None:
    text = write_csv(("a", "b"), [{"b": 2, "a": 1}])

    assert text.splitlines() == ["a,b", "1,2"]


def test_import_report_classifies_its_outcome() -> None:
    clean = ImportReport(entity="carrier", accepted=2, rejected=0, errors=())
    partial = ImportReport(
        entity="carrier",
        accepted=1,
        rejected=1,
        errors=(RowError(row_number=3, message="duplicate code"),),
    )
    failed = ImportReport(
        entity="carrier",
        accepted=0,
        rejected=1,
        errors=(RowError(row_number=2, message="bad"),),
    )

    assert not clean.is_partial and not clean.is_failure
    assert partial.is_partial and not partial.is_failure
    assert failed.is_failure and not failed.is_partial
    assert partial.to_payload()["errors"] == [{"row": 3, "message": "duplicate code"}]


def test_carrier_export_round_trips_through_import(database: Database, moment: datetime) -> None:
    create_carrier(
        database,
        code="ACME",
        name="Acme Freight",
        scac="ACM",
        contact_email="ops@acme.example",
        actor="amira",
        moment=moment,
    )
    text = export_carriers(database)

    other = _empty_database()
    report = import_carriers(other, text, actor="amira", moment=moment)

    assert report.accepted == 1
    assert [carrier.code for carrier in repositories.carriers.list_all(other)] == ["ACME"]
    assert repositories.carriers.find_by_code(other, "ACME").scac == "ACM"


def test_import_keeps_good_rows_and_reports_bad_ones(database: Database, moment: datetime) -> None:
    create_carrier(database, code="ACME", name="Acme", actor="amira", moment=moment)
    text = (
        "code,name,scac,contact_email\n"
        "BETA,Beta Haulage,,ops@beta.example\n"
        "ACME,Acme Again,,\n"
        "GAMMA,Gamma,TOOLONG,\n"
    )

    report = import_carriers(database, text, actor="amira", moment=moment)

    assert report.accepted == 1
    assert report.rejected == 2
    assert [error.row_number for error in report.errors] == [3, 4]
    assert report.is_partial
    assert repositories.carriers.find_by_code(database, "BETA") is not None
    assert repositories.carriers.find_by_code(database, "ACME").name == "Acme"


def test_appointment_import_and_export(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    header = "facility_id,carrier_id,door_id,kind,window_start,window_end,shipment_id\n"
    text = header + (
        f"{facility.id},{carrier.id},,live,"
        f"{(moment + timedelta(hours=2)).isoformat()},"
        f"{(moment + timedelta(hours=3)).isoformat()},\n"
    )

    report = import_appointments(database, text, actor="amira", moment=moment)

    assert report.accepted == 1
    exported = export_appointments(
        database,
        facility.id,
        start=moment,
        end=moment + timedelta(days=1),
    )
    assert exported.splitlines()[0] == (
        "facility_id,carrier_id,door_id,kind,window_start,window_end,shipment_id"
    )
    assert exported.count("\n") == 2


def test_gate_event_import_reports_a_broken_sequence(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    header = "facility_id,carrier_id,trailer_number,kind,occurred_at,appointment_id\n"
    text = header + (
        f"{facility.id},{carrier.id},TRL-1,departure,{(moment + timedelta(hours=5)).isoformat()},\n"
    )

    report = import_gate_events(database, text, actor="amira", moment=moment)

    assert report.accepted == 0
    assert report.rejected == 1
    assert report.is_failure
    assert "without a recorded arrival" in report.errors[0].message


def test_visit_export_reports_open_and_closed_visits(database: Database, moment: datetime) -> None:
    from bayline.services.gate import record_gate_event

    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    record_gate_event(
        database,
        facility_id=facility.id,
        carrier_id=carrier.id,
        trailer_number="TRL-1",
        kind="arrival",
        occurred_at=moment + timedelta(hours=1),
        actor="gate",
        moment=moment,
    )

    text = export_visits(
        database,
        facility.id,
        start=moment,
        end=moment + timedelta(hours=6),
    )

    rows = text.splitlines()
    assert (
        rows[0]
        == "trailer_number,carrier_id,appointment_id,arrival_at,departure_at,dwell_minutes,open"
    )
    assert rows[1].endswith(",300,yes")


def test_invoice_export_lists_each_invoice_once(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)

    assert export_invoices(database, facility.id).splitlines() == [
        "number,carrier_id,status,period_start,period_end,subtotal_cents,tax_cents,"
        "total_cents,credited_cents,paid_cents,refunded_cents,outstanding_cents"
    ]


def test_receipt_export_carries_the_money_each_receipt_settled(database: Database) -> None:
    """The sheet answers the four money questions for every cheque in the window."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_e', ?, ?, ?, 2500, "
            "'CHQ-9', ?, ?)",
            (
                invoice.facility_id,
                invoice.id,
                invoice.carrier_id,
                format_instant(MOMENT),
                format_instant(MOMENT),
            ),
        )

    rows = export_receipts(
        database,
        invoice.facility_id,
        start=MOMENT - timedelta(days=1),
        end=MOMENT + timedelta(days=1),
    ).splitlines()

    assert rows[0] == (
        "id,carrier_id,invoice_id,reference,received_at,amount_cents,applied_cents,"
        "refunded_cents,unapplied_cents"
    )
    assert rows[1].endswith(",2500,0,0,2500")
    assert "CHQ-9" in rows[1]


def test_refund_export_names_the_receipt_a_refund_came_out_of(database: Database) -> None:
    """Money on account that went back is traced to the cheque it arrived on."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    with database.transaction() as connection:
        connection.execute(
            "INSERT INTO payments (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reference, received_at, created_at) VALUES ('pay_f', ?, ?, ?, 2500, "
            "NULL, ?, ?)",
            (
                invoice.facility_id,
                invoice.id,
                invoice.carrier_id,
                format_instant(MOMENT),
                format_instant(MOMENT),
            ),
        )
        connection.execute(
            "INSERT INTO refunds (id, facility_id, invoice_id, carrier_id, amount_cents, "
            "reason, refunded_at, created_at, payment_id) VALUES ('ref_e', ?, ?, ?, "
            "500, 'overpaid', ?, ?, 'pay_f')",
            (
                invoice.facility_id,
                invoice.id,
                invoice.carrier_id,
                format_instant(MOMENT),
                format_instant(MOMENT),
            ),
        )

    rows = export_refunds(
        database,
        invoice.facility_id,
        start=MOMENT - timedelta(days=1),
        end=MOMENT + timedelta(days=1),
    ).splitlines()

    assert rows[0] == "id,carrier_id,invoice_id,receipt_id,refunded_at,amount_cents,reason"
    assert rows[1].startswith("ref_e,")
    assert ",pay_f," in rows[1]
    assert rows[1].endswith(",500,overpaid")


def _empty_database() -> Database:
    database = Database.in_memory()
    apply_pending(database)
    return database


def test_the_statement_export_is_the_statements_own_lines(database: Database) -> None:
    """A sheet built from the file says what the page says, row for row."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    statement = carrier_statement(
        database,
        invoice.carrier_id,
        start=MOMENT - timedelta(days=1),
        end=MOMENT + timedelta(days=1),
    )

    rows = export_statement(
        database,
        invoice.carrier_id,
        start=MOMENT - timedelta(days=1),
        end=MOMENT + timedelta(days=1),
    ).splitlines()

    assert rows[0] == (
        "carrier_id,occurred_at,kind,reference,invoice_id,amount_cents,balance_cents"
    )
    assert len(rows) == len(statement.lines) + 1
    assert rows[1].split(",")[2] == "invoice"
    assert rows[1].endswith(f",{invoice.total_cents},{invoice.total_cents}")


def test_the_receipt_trail_export_walks_one_cheque(database: Database) -> None:
    """The file and the page cannot disagree: both read the same trail."""

    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    receipt = receive_payment(
        database, invoice.id, amount=invoice.total_cents, actor="amira", moment=MOMENT
    )
    allocate_payment(
        database,
        receipt.id,
        invoice.id,
        amount=invoice.total_cents,
        actor="amira",
        moment=MOMENT,
    )

    rows = export_receipt_trail(database, receipt.id).splitlines()

    assert rows[0] == "receipt_id,occurred_at,kind,reference,amount_cents,held_cents"
    assert len(rows) == 3
    assert rows[1].split(",")[2] == "received"
    assert rows[2].split(",")[2] == "applied"
