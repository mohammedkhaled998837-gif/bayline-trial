"""Exchange, written out: the CSV a site hands to a spreadsheet.

Every export answers with the text of a CSV file. They live apart from the import
side because the two change for different reasons: an export changes when a reader
needs another column, an import changes when a spreadsheet arrives in a new shape.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_instant
from bayline.domain.appointments import Appointment
from bayline.domain.exchange import write_csv
from bayline.domain.gate import Visit
from bayline.domain.invoicing import Invoice
from bayline.services.billing import outstanding_for
from bayline.services.gate import list_visits
from bayline.services.invoicing import list_invoices
from bayline.store import repositories
from bayline.store.db import Database

CARRIER_HEADERS = ("code", "name", "scac", "contact_email")
APPOINTMENT_HEADERS = (
    "facility_id",
    "carrier_id",
    "door_id",
    "kind",
    "window_start",
    "window_end",
    "shipment_id",
)
CONTRACT_HEADERS = (
    "facility_id",
    "carrier_id",
    "code",
    "effective_from",
    "effective_to",
    "free_minutes",
    "per_diem",
    "increment_minutes",
    "max_per_diem",
)
DOOR_HEADERS = ("facility_id", "code", "kind", "trailer_limit_ft", "hazmat_allowed")
SHIPMENT_HEADERS = (
    "facility_id",
    "carrier_id",
    "reference",
    "direction",
    "trailer_number",
    "seal_number",
    "pieces",
    "weight_lb",
)
VISIT_HEADERS = (
    "trailer_number",
    "carrier_id",
    "appointment_id",
    "arrival_at",
    "departure_at",
    "dwell_minutes",
    "open",
)
INVOICE_HEADERS = (
    "number",
    "carrier_id",
    "status",
    "period_start",
    "period_end",
    "subtotal_cents",
    "tax_cents",
    "total_cents",
    "credited_cents",
    "paid_cents",
    "refunded_cents",
    "outstanding_cents",
)


def export_appointments(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> str:
    """Appointments at a facility as CSV."""

    appointments = repositories.appointments.list_for_facility(database, facility_id, start, end)
    return write_csv(APPOINTMENT_HEADERS, [_appointment_row(row) for row in appointments])


def export_shipments(database: Database, facility_id: str) -> str:
    """A site's freight as CSV, in the columns ``import shipments`` reads.

    The import side has existed since the first week a site arrives with its freight in a
    spreadsheet; the export side did not, so the file could only go one way.
    """

    shipments = repositories.shipments.list_for_facility(database, facility_id)
    return write_csv(
        SHIPMENT_HEADERS,
        [
            {
                "facility_id": shipment.facility_id,
                "carrier_id": shipment.carrier_id,
                "reference": shipment.reference,
                "direction": shipment.direction,
                "trailer_number": shipment.trailer_number,
                "seal_number": shipment.seal_number or "",
                "pieces": shipment.pieces,
                "weight_lb": shipment.weight_lb,
            }
            for shipment in shipments
        ],
    )


def export_visits(database: Database, facility_id: str, *, start: datetime, end: datetime) -> str:
    """Trailer visits at a facility as CSV."""

    visits = list_visits(database, facility_id, start=start, end=end)
    return write_csv(VISIT_HEADERS, [_visit_row(visit, end) for visit in visits])


GATE_EVENT_HEADERS = (
    "facility_id",
    "carrier_id",
    "trailer_number",
    "kind",
    "occurred_at",
    "appointment_id",
)


def export_gate_events(
    database: Database, facility_id: str, *, start: datetime, end: datetime
) -> str:
    """Gate events at a facility as CSV, one row per event.

    A visit is a pairing of two events, so a visits file cannot be imported back: the
    importer records events. This writes the events themselves, in the columns
    ``import gate-events`` reads, so the file a site exports is the file another site loads.
    """

    events = repositories.gate.list_for_facility(database, facility_id, start, end)
    return write_csv(
        GATE_EVENT_HEADERS,
        [
            {
                "facility_id": event.facility_id,
                "carrier_id": event.carrier_id,
                "trailer_number": event.trailer_number,
                "kind": event.kind,
                "occurred_at": event.occurred_at.isoformat(),
                "appointment_id": event.appointment_id or "",
            }
            for event in events
        ],
    )


def export_invoices(database: Database, facility_id: str) -> str:
    """Invoices at a facility as CSV, without their lines.

    The money columns are the accountant's first question, so they travel with the
    invoice and come from the one place that answers it rather than being worked
    out again here.
    """

    invoices = repositories.invoices.list_for_facility(database, facility_id)
    return write_csv(INVOICE_HEADERS, [_invoice_row(database, invoice) for invoice in invoices])


def export_invoice_list(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    status: str | None = None,
    due_after: datetime | None = None,
    due_before: datetime | None = None,
) -> str:
    """A filtered invoice list as CSV, with the same columns `export invoices` writes.

    The invoices are the ones `invoice list` prints for the same filters, and the money
    columns come from `_invoice_row`, the row `export invoices` writes, so the sheet, the
    table and the whole-facility export cannot disagree about an invoice.
    """

    invoices = list_invoices(
        database,
        facility_id,
        carrier_id=carrier_id,
        status=status,
        due_after=due_after,
        due_before=due_before,
    )
    return write_csv(INVOICE_HEADERS, [_invoice_row(database, invoice) for invoice in invoices])


def _appointment_row(appointment: Appointment) -> dict[str, object]:
    return {
        "facility_id": appointment.facility_id,
        "carrier_id": appointment.carrier_id,
        "door_id": appointment.door_id or "",
        "kind": appointment.kind,
        "window_start": format_instant(appointment.window_start),
        "window_end": format_instant(appointment.window_end),
        "shipment_id": appointment.shipment_id or "",
    }


def _visit_row(visit: Visit, as_of: datetime) -> dict[str, object]:
    return {
        "trailer_number": visit.trailer_number,
        "carrier_id": visit.carrier_id,
        "appointment_id": visit.appointment_id or "",
        "arrival_at": format_instant(visit.arrival_at),
        "departure_at": "" if visit.departure_at is None else format_instant(visit.departure_at),
        "dwell_minutes": visit.dwell_minutes(as_of=as_of),
        "open": "yes" if visit.is_open else "no",
    }


def _invoice_row(database: Database, invoice: Invoice) -> dict[str, object]:
    return {
        "number": invoice.number,
        "carrier_id": invoice.carrier_id,
        "status": invoice.status,
        "period_start": format_instant(invoice.period_start),
        "period_end": format_instant(invoice.period_end),
        "subtotal_cents": invoice.subtotal_cents,
        "tax_cents": invoice.tax_cents,
        "total_cents": invoice.total_cents,
        "credited_cents": repositories.credit_notes.credited_total_cents(database, invoice.id),
        "paid_cents": repositories.payments.paid_total_cents(database, invoice.id),
        "refunded_cents": repositories.refunds.refunded_total_cents(database, invoice.id),
        "outstanding_cents": outstanding_for(database, invoice),
    }
