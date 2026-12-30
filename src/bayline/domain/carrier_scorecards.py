"""Carrier scorecards: how each carrier used the windows it booked.

Kept apart from the utilisation and exposure reports because it is the one
report that answers a question about the carrier rather than about the site.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from bayline.domain.appointments import Appointment
from bayline.domain.counters import blank_counters
from bayline.domain.gate import Visit
from bayline.domain.reports_money_dates import month_start_of
from bayline.money import basis_points_of


@dataclass(frozen=True, slots=True)
class CarrierScorecard:
    """How a carrier used its booked windows over a period."""

    carrier_id: str
    booked: int
    completed: int
    cancelled: int
    no_shows: int
    open_bookings: int
    arrivals: int
    late_arrivals: int
    lateness_minutes: int

    @property
    def settled(self) -> int:
        """Bookings that reached an outcome somebody can be judged on."""

        return self.completed + self.cancelled + self.no_shows

    @property
    def completion_basis_points(self) -> int:
        """Share of settled bookings that were kept, in hundredths of a percent."""

        return basis_points_of(self.completed, self.settled)

    @property
    def average_lateness_minutes(self) -> float:
        """Mean lateness across the late arrivals only."""

        if self.late_arrivals == 0:
            return 0.0
        return self.lateness_minutes / self.late_arrivals


def carrier_scorecards(
    *,
    appointments: list[Appointment],
    visits: list[Visit],
    grace_minutes: int = 0,
) -> list[CarrierScorecard]:
    """Per-carrier booking outcomes and arrival punctuality.

    An arrival is late when it lands more than ``grace_minutes`` after the
    window it was booked into opened. A visit with no appointment attached
    counts as an arrival but says nothing about punctuality, because there is
    no promised time to compare it with.
    """

    counted: dict[str, dict[str, int]] = {}
    for appointment in appointments:
        entry = counted.setdefault(appointment.carrier_id, blank_counters())
        entry["booked"] += 1
        if appointment.status == "completed":
            entry["completed"] += 1
        elif appointment.status == "cancelled":
            entry["cancelled"] += 1
        elif appointment.status == "no_show":
            entry["no_shows"] += 1
        elif appointment.is_live:
            entry["open"] += 1

    starts = {appointment.id: appointment.window_start for appointment in appointments}
    for visit in visits:
        entry = counted.setdefault(visit.carrier_id, blank_counters())
        entry["arrivals"] += 1
        promised = starts.get(visit.appointment_id or "")
        if promised is None:
            continue
        minutes = int((visit.arrival_at - promised).total_seconds() // 60)
        if minutes > grace_minutes:
            entry["late"] += 1
            entry["late_minutes"] += minutes

    return [
        CarrierScorecard(
            carrier_id=carrier_id,
            booked=values["booked"],
            completed=values["completed"],
            cancelled=values["cancelled"],
            no_shows=values["no_shows"],
            open_bookings=values["open"],
            arrivals=values["arrivals"],
            late_arrivals=values["late"],
            lateness_minutes=values["late_minutes"],
        )
        for carrier_id, values in sorted(counted.items())
    ]


def scorecard_months(
    *,
    appointments: list[Appointment],
    visits: list[Visit],
    grace_minutes: int = 0,
    zone: str,
) -> list[tuple[date, CarrierScorecard]]:
    """The same scorecard cut by the calendar month the booking fell in, oldest first.

    A site asking whether a carrier is getting better cannot answer it from one window, so the
    months are cut from the same rows the single window reads and scored by the same function:
    the months add up to the window exactly, and a month nobody booked or arrived in does not
    appear at all rather than showing a row of zeroes.
    """

    booked: dict[date, list[Appointment]] = {}
    for appointment in appointments:
        booked.setdefault(month_start_of(appointment.window_start, zone), []).append(appointment)
    arrived: dict[date, list[Visit]] = {}
    for visit in visits:
        arrived.setdefault(month_start_of(visit.arrival_at, zone), []).append(visit)
    rows: list[tuple[date, CarrierScorecard]] = []
    for month in sorted(set(booked) | set(arrived)):
        for card in carrier_scorecards(
            appointments=booked.get(month, []),
            visits=arrived.get(month, []),
            grace_minutes=grace_minutes,
        ):
            rows.append((month, card))
    return rows
