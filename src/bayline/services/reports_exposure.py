"""What the yard is costing right now: the trailers still standing on it.

Every trailer in the yard is priced by the same ``charge_for`` the invoices use, so the
figure an operator reads on the exposure page is the figure the month will bill. The
overstay list is the same rows with the free-time question asked of them.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timedelta

from bayline.domain.contracts import Contract
from bayline.domain.detention import charge_for
from bayline.domain.gate import Visit
from bayline.domain.reports_exposure import (
    ExposureRow,
    exposure_rows,
)
from bayline.services.gate import visits_in_window
from bayline.store import repositories
from bayline.store.db import Database

MAX_OPEN_DAYS = 90


def exposure_report(
    database: Database, facility_id: str, *, as_of: datetime, carrier_id: str | None = None
) -> list[ExposureRow]:
    """Price every trailer still on site as if it left at ``as_of``.

    A trailer whose contract cannot be resolved is priced at zero rather than
    hiding the trailers that can be priced. ``carrier_id`` narrows the report to
    one account's trailers.
    """

    visits = [
        visit
        for visit in visits_in_window(
            database,
            facility_id,
            start=as_of - timedelta(days=MAX_OPEN_DAYS),
            end=as_of + timedelta(days=1),
        )
        if carrier_id is None or visit.carrier_id == carrier_id
    ]

    covering = _covering_contracts(database, facility_id, visits)

    def price(visit: Visit, dwell_minutes: int) -> tuple[int, int]:
        contract = covering(visit)
        if contract is None:
            return 0, 0
        charge = charge_for(contract, dwell_minutes=dwell_minutes)
        return charge.billable_minutes, charge.total_cents

    return exposure_rows(
        visits=visits,
        as_of=as_of,
        price=price,
        free_minutes=_free_minutes_of(covering),
    )


def overstay_report(
    database: Database, facility_id: str, *, as_of: datetime, carrier_id: str | None = None
) -> list[ExposureRow]:
    """Trailers still on site whose stay has already passed their free time.

    The exposure report prices every trailer in the yard, including the ones inside
    their free time and therefore worth nothing yet. This is the chase list: the ones
    already costing their carrier money, the furthest past free time first, with the
    contract's free time beside the dwell so the figure can be argued with.
    """

    rows = [
        row
        for row in exposure_report(database, facility_id, as_of=as_of, carrier_id=carrier_id)
        if row.minutes_over_free > 0
    ]
    rows.sort(key=lambda row: (-row.minutes_over_free, row.trailer_number))
    return rows


def _free_minutes_of(covering: Callable[[Visit], Contract | None]) -> Callable[[Visit], int]:
    """The contract's free time for one visit, or nothing when there is no contract."""

    def free_minutes(visit: Visit) -> int:
        contract = covering(visit)
        return 0 if contract is None else contract.free_minutes

    return free_minutes


def _covering_contracts(
    database: Database, facility_id: str, visits: list[Visit]
) -> Callable[[Visit], Contract | None]:
    """Look up each trailer's contract once, remembering it for the second question.

    Exposure asks the same visit for its price and for its free time; resolving the
    contract per call would put two lookups behind every trailer.
    """

    found: dict[tuple[str, datetime], Contract | None] = {}

    def covering(visit: Visit) -> Contract | None:
        key = (visit.carrier_id, visit.arrival_at)
        if key not in found:
            found[key] = repositories.contracts.find_covering(
                database, facility_id, visit.carrier_id, visit.arrival_at
            )
        return found[key]

    return covering
