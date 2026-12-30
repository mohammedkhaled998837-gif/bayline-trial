"""The two imports that carry money: receipts and gate events.

A receipts file is money that arrived and a gate file is the clock the detention is billed
from, so both are read here rather than beside the register imports. A receipt that names a
bill is refused, because its allocations are not in the file and a receipt without them reads
as money the site still holds while the invoice it paid reads unpaid.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import parse_instant
from bayline.domain.exchange import ImportReport, read_rows
from bayline.errors import ConflictError, validation_failure
from bayline.money import parse_cents
from bayline.services import exchange_cells
from bayline.services.clock import utc_now
from bayline.services.gate import record_gate_event
from bayline.services.payments import receive_on_account
from bayline.store.db import Database

RECEIPT_IMPORT_HEADERS = (
    "carrier_id",
    "reference",
    "received_at",
    "amount_cents",
    "applied_cents",
)


def import_receipts(
    database: Database,
    text: str,
    *,
    actor: object,
    moment: datetime | None = None,
    facility_id: str | None = None,
) -> ImportReport:
    """Record money that arrived, from CSV, as money on account.

    A receipt that was applied to a bill is refused rather than imported: its allocations are
    what make it that receipt, they are not in this file, and a receipt imported without them
    would read as money the site is still holding while the invoice it paid reads unpaid. The
    row is rejected by name and the rest of the file lands.
    """

    if facility_id is None:
        raise validation_failure("facility", "give --facility for a receipts import")
    rows = read_rows(text, RECEIPT_IMPORT_HEADERS, entity="receipt")
    occurred_at = moment or utc_now()
    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: _receipt_row(
            database, row, facility_id=facility_id, actor=actor, moment=occurred_at
        ),
    )
    return ImportReport(entity="receipt", accepted=accepted, rejected=len(errors), errors=errors)


def _receipt_row(
    database: Database, row: dict[str, str], *, facility_id: str, actor: object, moment: datetime
) -> object:
    """One row of a receipts file, as a receipt on account or a refusal."""

    applied = exchange_cells.count(row["applied_cents"], "applied_cents")
    if applied:
        raise ConflictError(
            f"receipt {row['reference'] or row['received_at']} carries {applied} cents applied "
            "to a bill; its allocations are not in this file"
        )
    return receive_on_account(
        database,
        facility_id=facility_id,
        carrier_id=row["carrier_id"],
        amount=parse_cents(row["amount_cents"]) // 100,
        reference=row["reference"] or None,
        received_at=parse_instant(row["received_at"]),
        actor=actor,
        moment=moment,
    )


def import_gate_events(
    database: Database,
    text: str,
    *,
    actor: object,
    moment: datetime | None = None,
    facility_id: str | None = None,
) -> ImportReport:
    """Record gate events from CSV, keeping every row that is valid.

    ``facility_id`` re-targets the file at the site being loaded, the same way the doors
    import does, so an events file can rebuild a yard in a database that never had it.
    """

    headers = (
        "facility_id",
        "carrier_id",
        "trailer_number",
        "kind",
        "occurred_at",
        "appointment_id",
    )
    rows = read_rows(text, headers, entity="gate event")
    if facility_id is not None:
        rows = [{**row, "facility_id": facility_id} for row in rows]
    occurred_at = moment or utc_now()
    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: record_gate_event(
            database,
            facility_id=row["facility_id"],
            carrier_id=row["carrier_id"],
            trailer_number=row["trailer_number"],
            kind=row["kind"],
            occurred_at=parse_instant(row["occurred_at"]),
            appointment_id=row["appointment_id"] or None,
            actor=actor,
            moment=occurred_at,
        ),
    )
    return ImportReport(
        entity="gate event",
        accepted=accepted,
        rejected=len(errors),
        errors=errors,
    )
