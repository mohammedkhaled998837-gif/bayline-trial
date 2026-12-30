"""Pricing a period: what a draft invoice would say, before anything is written.

This is the arithmetic half of invoicing - which visits fall in the period, what
each one cost under its contract, the tax on the total and the number the invoice
will carry. `services.invoicing` writes the rows; this module decides what they say.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.carriers import credit_room
from bayline.domain.days import day_text
from bayline.domain.detention import ChargeBreakdown, charge_for
from bayline.domain.facilities import Facility
from bayline.domain.gate import Visit, build_visits
from bayline.domain.invoicing import (
    InvoiceLineDraft,
    detention_lines,
    draft_period,
    invoice_number,
    stands,
    totals,
)
from bayline.errors import ConflictError
from bayline.services.carriers import carrier_outstanding
from bayline.services.contracts import resolve_contract
from bayline.store import repositories
from bayline.store.db import Database


def visit_charge(database: Database, visit: Visit) -> ChargeBreakdown:
    """Price one completed visit against the contract that governed its arrival."""

    if visit.departure_at is None:
        raise ConflictError(
            f"trailer {visit.trailer_number} has not departed, so its detention is still open",
        )
    contract = resolve_contract(database, visit.facility_id, visit.carrier_id, visit.arrival_at)
    return charge_for(contract, dwell_minutes=visit.dwell_minutes(as_of=visit.departure_at))


@dataclass(frozen=True, slots=True)
class InvoicePlan:
    """What a draft invoice would say, before anything is written."""

    facility: Facility
    period_start: datetime
    period_end: datetime
    number: str
    lines: tuple[InvoiceLineDraft, ...]
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    # The ceiling the account carries and what it owes today, so a draft can be priced against
    # the limit before it is written: a bill that would pass it is refused at issue time, and
    # the operator should hear that while the period is still a preview.
    limit_cents: int = 0
    account_owed_cents: int = 0

    @property
    def room_cents(self) -> int | None:
        """What the account could still owe, or ``None`` when no limit was set."""

        return credit_room(self.limit_cents, self.account_owed_cents)

    @property
    def would_pass_limit(self) -> bool:
        """Whether issuing this draft would pass what the site agreed to carry."""

        room = self.room_cents
        return room is not None and self.total_cents > room


def plan(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    period_start: datetime,
    period_end: datetime,
    tax_basis_points: int,
) -> InvoicePlan:
    """Price the period. The caller owns the transaction."""

    start, end = draft_period(period_start, period_end)
    facility = repositories.facilities.get(database, facility_id)
    carrier = repositories.carriers.get(database, carrier_id)
    refuse_overlapping_invoice(database, facility_id, carrier_id, start, end)
    visits = completed_visits(database, facility_id, carrier_id, start, end)
    if not visits:
        raise ConflictError("no completed visits departed inside that period")
    lines: list[InvoiceLineDraft] = []
    for visit in visits:
        charge = visit_charge(database, visit)
        reference = visit.appointment_id or visit.trailer_number
        lines.extend(
            detention_lines(
                appointment_id=visit.appointment_id,
                reference=reference,
                breakdown=charge,
            )
        )
    if not lines:
        raise ConflictError("every visit in that period stayed inside its free time")
    subtotal, tax, total = totals(tuple(lines), tax_basis_points)
    sequence = repositories.invoices.next_sequence(database, facility_id, start.year)
    return InvoicePlan(
        facility=facility,
        period_start=start,
        period_end=end,
        number=invoice_number(facility.code, start.year, sequence),
        lines=tuple(lines),
        subtotal_cents=subtotal,
        tax_cents=tax,
        total_cents=total,
        limit_cents=carrier.credit_limit_cents,
        account_owed_cents=carrier_outstanding(database, carrier_id),
    )


def plan_invoice(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    period_start: datetime,
    period_end: datetime,
    tax_basis_points: int = 0,
) -> InvoicePlan:
    """Show what a draft invoice would contain, without writing anything."""

    with database.transaction():
        return plan(
            database,
            facility_id=facility_id,
            carrier_id=carrier_id,
            period_start=period_start,
            period_end=period_end,
            tax_basis_points=tax_basis_points,
        )


def refuse_overlapping_invoice(
    database: Database,
    facility_id: str,
    carrier_id: str,
    start: datetime,
    end: datetime,
) -> None:
    """Stop a second live invoice from covering a period that already has one."""

    for invoice in repositories.invoices.list_for_facility(
        database, facility_id, carrier_id=carrier_id
    ):
        if not stands(invoice):
            continue
        if invoice.period_start < end and invoice.period_end > start:
            zone = repositories.facilities.get(database, facility_id).timezone
            raise ConflictError(
                f"invoice {invoice.number} already covers "
                f"{day_text(invoice.period_start, zone)} to "
                f"{day_text(invoice.period_end, zone)}; "
                "void it before billing that period again",
            )


def completed_visits(
    database: Database,
    facility_id: str,
    carrier_id: str,
    start: datetime,
    end: datetime,
) -> list[Visit]:
    """Every visit that departed inside the period, in gate order."""

    events_in_period = repositories.gate.list_for_carrier(
        database, facility_id, carrier_id, start, end
    )
    trailers = sorted({event.trailer_number for event in events_in_period})
    events = repositories.gate.list_for_trailers(database, facility_id, trailers)
    visits = build_visits(events)
    return [
        visit
        for visit in visits
        if visit.carrier_id == carrier_id
        and visit.departure_at is not None
        and start <= visit.departure_at < end
    ]
