"""What is accruing on the yard today, and how long trailers stayed.

Exposure is the money a site is owed for trailers that are still on site: it is read forward
from the clock rather than back from an invoice, which is why it sits apart from the reports
that add up bills already raised.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from bayline.domain.gate import Visit
from bayline.domain.reports import CarrierDwell, carrier_dwell
from bayline.domain.reports_money_dates import month_start_of

MINUTES_PER_HOUR = 60


@dataclass(frozen=True, slots=True)
class ExposureRow:
    """Detention a trailer is accruing right now, priced as if it left at ``as_of``."""

    trailer_number: str
    carrier_id: str
    appointment_id: str | None
    arrival_at: datetime
    dwell_minutes: int
    billable_minutes: int
    accrued_cents: int
    free_minutes: int = 0

    @property
    def minutes_over_free(self) -> int:
        """How far past the contract's free time the trailer has already run."""

        return max(0, self.dwell_minutes - self.free_minutes)


@dataclass(frozen=True, slots=True)
class ExposureByCarrier:
    """What one carrier's trailers are accruing on site right now."""

    carrier_id: str
    trailers: int
    billable_minutes: int
    accrued_cents: int
    oldest_dwell_minutes: int


def exposure_by_carrier(*, rows: list[ExposureRow]) -> list[ExposureByCarrier]:
    """Exposure rolled up per carrier, the biggest bill first.

    A site deciding who to ring about a trailer that has not left wants the carrier and the
    money, not the trailer list; the rows are the same rows the detail table prints, so the
    two views cannot total differently.
    """

    grouped: dict[str, list[ExposureRow]] = {}
    for row in rows:
        grouped.setdefault(row.carrier_id, []).append(row)
    rolled = [
        ExposureByCarrier(
            carrier_id=carrier_id,
            trailers=len(carrier_rows),
            billable_minutes=sum(row.billable_minutes for row in carrier_rows),
            accrued_cents=sum(row.accrued_cents for row in carrier_rows),
            oldest_dwell_minutes=max(row.dwell_minutes for row in carrier_rows),
        )
        for carrier_id, carrier_rows in grouped.items()
    ]
    return sorted(rolled, key=lambda carrier: (-carrier.accrued_cents, carrier.carrier_id))


def exposure_rows(
    *,
    visits: list[Visit],
    as_of: datetime,
    price: Callable[[Visit, int], tuple[int, int]],
    free_minutes: Callable[[Visit], int] | None = None,
) -> list[ExposureRow]:
    """Price every open visit at ``as_of`` using a caller-supplied pricing function.

    ``price`` takes a visit and the dwell minutes measured to ``as_of`` and
    returns ``(billable_minutes, accrued_cents)``; keeping it a parameter lets the
    domain stay free of database access while the service supplies contracts.
    ``free_minutes`` supplies the same contract's free time, so the report can say how
    far past it a trailer has run without pricing the stay a second way.
    """

    rows: list[ExposureRow] = []
    for visit in visits:
        if not visit.is_open:
            continue
        dwell = visit.dwell_minutes(as_of=as_of)
        billable, cents = price(visit, dwell)
        rows.append(
            ExposureRow(
                trailer_number=visit.trailer_number,
                carrier_id=visit.carrier_id,
                appointment_id=visit.appointment_id,
                arrival_at=visit.arrival_at,
                dwell_minutes=dwell,
                billable_minutes=int(billable),
                accrued_cents=int(cents),
                free_minutes=0 if free_minutes is None else int(free_minutes(visit)),
            )
        )
    rows.sort(key=lambda row: row.accrued_cents, reverse=True)
    return rows


def dwell_months(
    *, visits: list[Visit], as_of: datetime, zone: str
) -> list[tuple[date, CarrierDwell]]:
    """Dwell per carrier per calendar month the trailer arrived in, oldest month first.

    A site arguing about dwell with a carrier needs to say whether last month was worse than
    this one, which one window cannot answer. The months are cut from the same visits the
    window reads and scored by the same function, so a month is part of the window's total
    rather than a second count. A trailer still on site is measured to ``as_of``.
    """

    months: dict[date, list[Visit]] = {}
    for visit in visits:
        months.setdefault(month_start_of(visit.arrival_at, zone), []).append(visit)
    rows: list[tuple[date, CarrierDwell]] = []
    for month in sorted(months):
        for row in carrier_dwell(visits=months[month], as_of=as_of):
            rows.append((month, row))
    return rows
