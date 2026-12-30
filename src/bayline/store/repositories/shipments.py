"""SQL for shipments."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.ids import new_id
from bayline.domain.shipments import Shipment, ShipmentDraft
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row


def _to_shipment(row: sqlite3.Row) -> Shipment:
    return Shipment(
        id=row["id"],
        facility_id=row["facility_id"],
        carrier_id=row["carrier_id"],
        reference=row["reference"],
        direction=row["direction"],
        trailer_number=row["trailer_number"],
        seal_number=row["seal_number"],
        pieces=int(row["pieces"]),
        weight_lb=int(row["weight_lb"]),
        status=row["status"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
    )


def insert(database: Database, draft: ShipmentDraft, *, moment: datetime) -> Shipment:
    """Store a validated shipment."""

    identifier = new_id("shp", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO shipments (id, facility_id, carrier_id, reference, direction, "
        "trailer_number, seal_number, pieces, weight_lb, status, created_at, updated_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'planned', ?, ?)",
        (
            identifier,
            draft.facility_id,
            draft.carrier_id,
            draft.reference,
            draft.direction,
            draft.trailer_number,
            draft.seal_number,
            draft.pieces,
            draft.weight_lb,
            stamp,
            stamp,
        ),
    )
    return Shipment(
        id=identifier,
        facility_id=draft.facility_id,
        carrier_id=draft.carrier_id,
        reference=draft.reference,
        direction=draft.direction,
        trailer_number=draft.trailer_number,
        seal_number=draft.seal_number,
        pieces=draft.pieces,
        weight_lb=draft.weight_lb,
        status="planned",
        created_at=moment,
        updated_at=moment,
    )


def get(database: Database, shipment_id: str) -> Shipment:
    """Load one shipment by identifier."""

    row = database.query_one("SELECT * FROM shipments WHERE id = ?", (shipment_id,))
    if row is None:
        raise NotFoundError(f"shipment {shipment_id} does not exist")
    return _to_shipment(row)


def find_by_reference(database: Database, facility_id: str, reference: str) -> Shipment | None:
    """Look a shipment up by the reference the customer quoted."""

    row = database.query_one(
        "SELECT * FROM shipments WHERE facility_id = ? AND reference = ?",
        (facility_id, reference),
    )
    return None if row is None else _to_shipment(row)


def list_for_facility(
    database: Database, facility_id: str, *, status: str | None = None
) -> list[Shipment]:
    """Shipments at a facility, newest reference first."""

    if status is None:
        rows = database.query_all(
            "SELECT * FROM shipments WHERE facility_id = ? ORDER BY reference",
            (facility_id,),
        )
    else:
        rows = database.query_all(
            "SELECT * FROM shipments WHERE facility_id = ? AND status = ? ORDER BY reference",
            (facility_id, status),
        )
    return [_to_shipment(row) for row in rows]


def list_expected_for_carrier(database: Database, carrier_id: str) -> list[Shipment]:
    """The freight one carrier still has coming, in reference order.

    A shipment that is planned, on its way or at the dock is a trailer the site is still
    expecting; closed and cancelled ones are done with. The deactivation guard reads this,
    the same way it reads the live bookings.
    """

    rows = database.query_all(
        "SELECT * FROM shipments WHERE carrier_id = ? AND status IN ('planned', 'in_transit', "
        "'at_dock') ORDER BY reference",
        (carrier_id,),
    )
    return [_to_shipment(row) for row in rows]


def save(database: Database, shipment: Shipment, *, moment: datetime) -> Shipment:
    """Persist a changed shipment status."""

    cursor = database.execute(
        "UPDATE shipments SET status = ?, updated_at = ? WHERE id = ?",
        (shipment.status, format_instant(moment), shipment.id),
    )
    require_row(cursor, entity="shipment", identifier=shipment.id)
    return Shipment(
        id=shipment.id,
        facility_id=shipment.facility_id,
        carrier_id=shipment.carrier_id,
        reference=shipment.reference,
        direction=shipment.direction,
        trailer_number=shipment.trailer_number,
        seal_number=shipment.seal_number,
        pieces=shipment.pieces,
        weight_lb=shipment.weight_lb,
        status=shipment.status,
        created_at=shipment.created_at,
        updated_at=moment,
    )
