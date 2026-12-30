"""Building the gate sheet for one day out of the records that already exist."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from bayline.domain.appointments import Appointment
from bayline.domain.availability import day_bounds
from bayline.domain.closures import Closure
from bayline.domain.facilities import Facility
from bayline.domain.sheets import Booking, SheetRow
from bayline.store import repositories
from bayline.store.db import Database


@dataclass(frozen=True, slots=True)
class DaySheet:
    """One day at one site, ready to render."""

    facility: Facility
    day: date
    rows: list[SheetRow]
    closure: Closure | None


def booking(database: Database, appointment_id: str) -> Booking:
    """One appointment, ready to render as the confirmation a carrier is sent."""

    appointment = repositories.appointments.get(database, appointment_id)
    carrier = repositories.carriers.get(database, appointment.carrier_id)
    door = (
        None
        if appointment.door_id is None
        else repositories.doors.get(database, appointment.door_id)
    )
    return Booking(
        facility=repositories.facilities.get(database, appointment.facility_id),
        carrier_name=carrier.name,
        carrier_code=carrier.code,
        door="-" if door is None else door.code,
        kind=appointment.kind,
        status=appointment.status,
        window_start=appointment.window_start,
        window_end=appointment.window_end,
        reference=_reference(database, appointment),
    )


def day_sheet(database: Database, facility_id: str, day: date) -> DaySheet:
    """Every booking on one local day, in the order the gate will see them.

    Cancelled bookings are left off: the gate acts on what is still coming, and
    a sheet full of struck-out rows is how a trailer gets turned away twice.
    """

    facility = repositories.facilities.get(database, facility_id)
    bounds = day_bounds(day, facility.timezone)
    appointments = repositories.appointments.list_for_facility(
        database, facility_id, bounds.start, bounds.end
    )
    doors = {
        door.id: door.code for door in repositories.doors.list_for_facility(database, facility_id)
    }
    carriers = {carrier.id: carrier.code for carrier in repositories.carriers.list_all(database)}
    rows = [
        _row(database, appointment, doors, carriers)
        for appointment in appointments
        if appointment.status != "cancelled"
    ]
    rows.sort(key=lambda row: (row.start, row.door))
    return DaySheet(
        facility=facility,
        day=day,
        rows=rows,
        closure=repositories.closures.find_day(database, facility_id, day),
    )


def _row(
    database: Database,
    appointment: Appointment,
    doors: dict[str, str],
    carriers: dict[str, str],
) -> SheetRow:
    return SheetRow(
        start=appointment.window_start,
        end=appointment.window_end,
        door=doors.get(appointment.door_id or "", "-"),
        carrier=carriers.get(appointment.carrier_id, appointment.carrier_id),
        kind=appointment.kind,
        status=appointment.status,
        reference=_reference(database, appointment),
    )


def _reference(database: Database, appointment: Appointment) -> str:
    """What the trailer is carrying, or a dash when the booking carries nothing."""

    if appointment.shipment_id is None:
        return "-"
    shipment = repositories.shipments.get(database, appointment.shipment_id)
    return f"{shipment.reference} {shipment.trailer_number}"
