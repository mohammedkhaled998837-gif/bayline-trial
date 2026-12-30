"""Exchange, read in: the spreadsheets a site loads on its first day.

Each importer reports what it accepted and what it refused, row by row, so a file
with one bad line still loads the rest. The export side lives in
``bayline.services.exchange_export``; the headers both sides agree on are imported
from there rather than written twice.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import parse_instant
from bayline.domain.exchange import ImportReport, read_rows
from bayline.money import parse_cents
from bayline.services import exchange_cells
from bayline.services.appointments import create_appointment
from bayline.services.carriers import create_carrier
from bayline.services.clock import utc_now
from bayline.services.contracts import create_contract
from bayline.services.doors import create_door
from bayline.services.exchange_export import (
    APPOINTMENT_HEADERS,
    CARRIER_HEADERS,
    CONTRACT_HEADERS,
    DOOR_HEADERS,
    SHIPMENT_HEADERS,
)
from bayline.services.shipments import create_shipment
from bayline.store import repositories
from bayline.store.db import Database


def import_carriers(
    database: Database, text: str, *, actor: object, moment: datetime | None = None
) -> ImportReport:
    """Create carriers from CSV, keeping every row that is valid."""

    rows = read_rows(text, CARRIER_HEADERS, entity="carrier")
    occurred_at = moment or utc_now()
    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: create_carrier(
            database,
            code=row["code"],
            name=row["name"],
            scac=row["scac"] or None,
            contact_email=row["contact_email"] or None,
            actor=actor,
            moment=occurred_at,
        ),
    )
    return ImportReport(
        entity="carrier",
        accepted=accepted,
        rejected=len(errors),
        errors=errors,
    )


def import_appointments(
    database: Database, text: str, *, actor: object, moment: datetime | None = None
) -> ImportReport:
    """Book appointments from CSV, keeping every row that is valid."""

    rows = read_rows(text, APPOINTMENT_HEADERS, entity="appointment")
    occurred_at = moment or utc_now()
    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: create_appointment(
            database,
            facility_id=row["facility_id"],
            carrier_id=row["carrier_id"],
            door_id=row["door_id"] or None,
            shipment_id=row["shipment_id"] or None,
            kind=row["kind"],
            window_start=parse_instant(row["window_start"]),
            window_end=parse_instant(row["window_end"]),
            actor=actor,
            moment=occurred_at,
            allow_past=True,
        ),
    )
    return ImportReport(
        entity="appointment",
        accepted=accepted,
        rejected=len(errors),
        errors=errors,
    )


def import_doors(
    database: Database,
    text: str,
    *,
    actor: object,
    moment: datetime | None = None,
    facility_id: str | None = None,
) -> ImportReport:
    """Register a site's doors from CSV, keeping every row that is valid.

    ``facility_id`` re-targets the file at the site being loaded. A doors file exported from
    one site carries that site's identifier, and a new database has no such site, so without
    this the file a site exports is a file no other site can import.
    """

    rows = read_rows(text, DOOR_HEADERS, entity="door")
    if facility_id is not None:
        rows = [{**row, "facility_id": facility_id} for row in rows]
    occurred_at = moment or utc_now()
    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: create_door(
            database,
            facility_id=row["facility_id"],
            code=row["code"],
            kind=row["kind"],
            trailer_limit_ft=exchange_cells.count(row["trailer_limit_ft"], "trailer_limit_ft"),
            hazmat_allowed=exchange_cells.flag(row["hazmat_allowed"]),
            actor=actor,
            moment=occurred_at,
        ),
    )
    return ImportReport(entity="door", accepted=accepted, rejected=len(errors), errors=errors)


def import_shipments(
    database: Database, text: str, *, actor: object, moment: datetime | None = None
) -> ImportReport:
    """Register shipments from CSV, keeping every row that is valid."""

    rows = read_rows(text, SHIPMENT_HEADERS, entity="shipment")
    occurred_at = moment or utc_now()
    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: create_shipment(
            database,
            facility_id=row["facility_id"],
            carrier_id=row["carrier_id"],
            reference=row["reference"],
            direction=row["direction"],
            trailer_number=row["trailer_number"],
            seal_number=row["seal_number"] or None,
            pieces=exchange_cells.count(row["pieces"], "pieces") if row["pieces"] else 0,
            weight_lb=exchange_cells.count(row["weight_lb"], "weight_lb")
            if row["weight_lb"]
            else 0,
            actor=actor,
            moment=occurred_at,
        ),
    )
    return ImportReport(entity="shipment", accepted=accepted, rejected=len(errors), errors=errors)


def import_contracts(
    database: Database, text: str, *, actor: object, moment: datetime | None = None
) -> ImportReport:
    """Draft contracts from CSV, keeping every row that is valid.

    A site's rate sheets arrive as a spreadsheet, one row per carrier and
    period. Every row lands as a draft, so an import never starts billing on its
    own: an operator reads the terms and activates the ones that are right.
    """

    rows = read_rows(text, CONTRACT_HEADERS, entity="contract")
    occurred_at = moment or utc_now()
    zones: dict[str, str] = {}

    def _site_zone(facility_id: str) -> str:
        if facility_id not in zones:
            zones[facility_id] = repositories.facilities.get(database, facility_id).timezone
        return zones[facility_id]

    accepted, errors = exchange_cells.apply_rows(
        database,
        rows,
        lambda row: create_contract(
            database,
            facility_id=row["facility_id"],
            carrier_id=row["carrier_id"],
            code=row["code"],
            effective_from=exchange_cells.instant(
                row["effective_from"], _site_zone(row["facility_id"])
            ),
            effective_to=(
                exchange_cells.instant(row["effective_to"], _site_zone(row["facility_id"]))
                if row["effective_to"]
                else None
            ),
            free_minutes=exchange_cells.count(row["free_minutes"], "free_minutes"),
            per_diem_rate_cents=parse_cents(row["per_diem"], field="per_diem"),
            per_diem_increment_minutes=exchange_cells.count(
                row["increment_minutes"], "increment_minutes"
            ),
            max_per_diem_cents=(
                parse_cents(row["max_per_diem"], field="max_per_diem")
                if row["max_per_diem"]
                else None
            ),
            actor=actor,
            moment=occurred_at,
        ),
    )
    return ImportReport(
        entity="contract",
        accepted=accepted,
        rejected=len(errors),
        errors=errors,
    )
