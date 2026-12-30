"""Shared builders for tests that need a whole billing scenario.

The invoicing and dispute suites both need a facility, a carrier, a door, an
active contract, a confirmed appointment and one completed stay. Building that
once here keeps the tests about behaviour instead of setup, and keeps the setup
from drifting between suites.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import TypedDict

from bayline.domain.appointments import Appointment
from bayline.domain.carriers import Carrier
from bayline.domain.credits import CreditNote
from bayline.domain.facilities import Facility
from bayline.domain.invoicing import Invoice, InvoiceLine
from bayline.domain.payments import Payment
from bayline.domain.refunds import Refund
from bayline.services.appointments import advance_appointment, create_appointment
from bayline.services.carriers import create_carrier
from bayline.services.contracts import activate_contract, create_contract
from bayline.services.doors import create_door
from bayline.services.facilities import create_facility
from bayline.services.gate import record_gate_event
from bayline.services.invoicing import draft_invoice, issue_invoice
from bayline.services.refunds import create_refund
from bayline.services.shipments import create_shipment
from bayline.store.db import Database

DAY_MINUTES = 1440


class Site(TypedDict):
    """Identifiers of the records a scenario created."""

    facility: str
    carrier: str
    door: str
    appointment: str
    contract: str


def build_site(
    database: Database,
    moment: datetime,
    *,
    free_minutes: int = 120,
    rate_cents: int = 5000,
    increment_minutes: int = DAY_MINUTES,
) -> Site:
    """Create a facility, carrier, dock and active contract."""

    facility = make_facility(database, moment)
    carrier = make_carrier(database, moment)
    dock = make_door(database, facility.id, moment)
    contract = create_contract(
        database,
        facility_id=facility.id,
        carrier_id=carrier.id,
        code="STD",
        effective_from=moment - timedelta(days=30),
        effective_to=None,
        free_minutes=free_minutes,
        per_diem_rate_cents=rate_cents,
        per_diem_increment_minutes=increment_minutes,
        actor="amira",
        moment=moment,
    )
    activate_contract(database, contract.id, actor="amira", moment=moment)
    return {
        "facility": facility.id,
        "carrier": carrier.id,
        "door": dock,
        "appointment": "",
        "contract": contract.id,
    }


def book_live_visit(database: Database, site: Site, moment: datetime, *, hours: int = 26) -> Site:
    """Book a live appointment and record a completed stay on it."""

    appointment = confirmed_appointment(database, site, moment)
    for kind, offset in (("arrival", 1), ("departure", 1 + hours)):
        if kind == "departure":
            advance_appointment(
                database, appointment.id, status="checked_in", actor="amira", moment=moment
            )
        record_gate_event(
            database,
            facility_id=site["facility"],
            carrier_id=site["carrier"],
            trailer_number="TRL-1",
            kind=kind,
            occurred_at=moment + timedelta(hours=offset),
            appointment_id=appointment.id,
            actor="gate",
            moment=moment,
        )
    return {**site, "appointment": appointment.id}


def draft_for_site(database: Database, site: Site, moment: datetime, **kwargs: object) -> str:
    """Draft an invoice for the scenario and return its identifier."""

    invoice = draft_invoice(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        period_start=moment,
        period_end=moment + timedelta(days=30),
        actor="amira",
        moment=moment,
        **kwargs,  # type: ignore[arg-type]
    )
    return invoice.id


def make_facility(
    database: Database,
    moment: datetime,
    *,
    code: str = "NORTH",
    name: str = "North Yard",
    zone: str = "Africa/Cairo",
) -> Facility:
    """Create a facility with the defaults every test uses."""

    return create_facility(
        database,
        code=code,
        name=name,
        timezone_name=zone,
        actor="amira",
        moment=moment,
    )


def make_carrier(
    database: Database, moment: datetime, *, code: str = "ACME", name: str = "Acme"
) -> Carrier:
    """Create a carrier with the defaults every test uses."""

    return create_carrier(database, code=code, name=name, actor="amira", moment=moment)


def arrive(
    database: Database,
    site: Site,
    moment: datetime,
    *,
    trailer: str = "TRL-1",
    offset_hours: int = 0,
    appointment_id: str | None = None,
) -> None:
    """Record an arrival for a trailer at a scenario site."""

    record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number=trailer,
        kind="arrival",
        occurred_at=moment + timedelta(hours=offset_hours),
        appointment_id=appointment_id,
        actor="gate",
        moment=moment,
    )


def depart(
    database: Database,
    site: Site,
    moment: datetime,
    *,
    trailer: str = "TRL-1",
    offset_hours: int = 0,
    appointment_id: str | None = None,
) -> None:
    """Record a departure for a trailer at a scenario site."""

    record_gate_event(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        trailer_number=trailer,
        kind="departure",
        occurred_at=moment + timedelta(hours=offset_hours),
        appointment_id=appointment_id,
        actor="gate",
        moment=moment,
    )


def make_door(
    database: Database,
    facility_id: str,
    moment: datetime,
    *,
    code: str = "DOCK-1",
    kind: str = "dock",
) -> str:
    """Create a door at a facility and return its identifier."""

    return create_door(
        database,
        facility_id=facility_id,
        code=code,
        kind=kind,
        trailer_limit_ft=53,
        actor="amira",
        moment=moment,
    ).id


def make_shipment(
    database: Database,
    facility_id: str,
    carrier_id: str,
    moment: datetime,
    *,
    reference: str = "PO-1",
    direction: str = "inbound",
    trailer: str = "TRL-1",
) -> str:
    """Create a shipment and return its identifier."""

    return create_shipment(
        database,
        facility_id=facility_id,
        carrier_id=carrier_id,
        reference=reference,
        direction=direction,
        trailer_number=trailer,
        actor="amira",
        moment=moment,
    ).id


def billed_invoice(database: Database, site: Site, moment: datetime) -> Invoice:
    """Book a completed visit, then draft and issue the invoice for it."""

    book_live_visit(database, site, moment, hours=26)
    drafted = draft_for_site(database, site, moment - timedelta(days=1))
    return issue_invoice(database, drafted, actor="amira", moment=moment)


def confirmed_appointment(database: Database, site: Site, moment: datetime) -> Appointment:
    """Book the standard live appointment one hour out and confirm it."""

    appointment = create_appointment(
        database,
        facility_id=site["facility"],
        carrier_id=site["carrier"],
        kind="live",
        door_id=site["door"],
        window_start=moment + timedelta(hours=1),
        window_end=moment + timedelta(hours=2),
        actor="amira",
        moment=moment,
    )
    advance_appointment(database, appointment.id, status="confirmed", actor="amira", moment=moment)
    return appointment


MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def sample_facility(**changes: object) -> Facility:
    """A facility record with the values the money tests assume."""

    base: dict[str, object] = {
        "id": "fac_1",
        "code": "NORTH",
        "name": "North Yard",
        "timezone": "Africa/Cairo",
        "created_at": MOMENT,
        "updated_at": MOMENT,
    }
    base.update(changes)
    return Facility(**base)  # type: ignore[arg-type]


def sample_carrier(**changes: object) -> Carrier:
    """A carrier record with the values the money tests assume."""

    base: dict[str, object] = {
        "id": "car_1",
        "code": "ACME",
        "name": "Acme Haulage",
        "scac": "ACMEX",
        "contact_email": "billing@acme.example",
        "status": "active",
        "created_at": MOMENT,
        "updated_at": MOMENT,
    }
    base.update(changes)
    return Carrier(**base)  # type: ignore[arg-type]


def sample_line(
    description: str = "Detention beyond free time", minutes: int = 1440, amount_cents: int = 5000
) -> InvoiceLine:
    """One invoice line with the shape the money tests assert on."""

    return InvoiceLine(
        id="lin_1",
        invoice_id="inv_1",
        appointment_id=None,
        kind="detention",
        description=description,
        quantity_minutes=minutes,
        unit_rate_cents=amount_cents,
        amount_cents=amount_cents,
        position=1,
    )


def sample_invoice(**changes: object) -> Invoice:
    """An issued invoice for the money tests, with one detention line."""

    base: dict[str, object] = {
        "id": "inv_1",
        "facility_id": "fac_1",
        "carrier_id": "car_1",
        "number": "NORTH-2026-00001",
        "period_start": MOMENT,
        "period_end": MOMENT + timedelta(days=30),
        "status": "issued",
        "issued_at": MOMENT,
        "due_at": MOMENT + timedelta(days=30),
        "subtotal_cents": 5000,
        "tax_cents": 0,
        "total_cents": 5000,
        "created_at": MOMENT,
        "updated_at": MOMENT,
        "lines": (sample_line(),),
    }
    base.update(changes)
    return Invoice(**base)  # type: ignore[arg-type]


def sample_credit(*, amount_cents: int = 1000, created_at: datetime = MOMENT) -> CreditNote:
    """One credit note against the sample invoice."""

    return CreditNote(
        id="crd_1",
        facility_id="fac_1",
        invoice_id="inv_1",
        carrier_id="car_1",
        number="CN-NORTH-2026-00001",
        amount_cents=amount_cents,
        reason="door closed late",
        created_at=created_at,
    )


def refund_for(
    database: Database,
    invoice_id: str,
    amount: str = "10.00",
    *,
    reason: str = "overcharged",
    moment: datetime = MOMENT,
) -> Refund:
    """Send money back against an invoice with the defaults these tests share."""

    return create_refund(
        database, invoice_id, amount=amount, reason=reason, actor="amira", moment=moment
    )


def sample_refund(*, amount_cents: int = 1000, refunded_at: datetime = MOMENT) -> Refund:
    """One refund against the sample invoice."""

    return Refund(
        id="ref_1",
        facility_id="fac_1",
        invoice_id="inv_1",
        carrier_id="car_1",
        amount_cents=amount_cents,
        reason="goodwill",
        refunded_at=refunded_at,
        created_at=refunded_at,
    )


def sample_payment(
    *,
    id: str = "pay_1",
    invoice_id: str | None = "inv_1",
    amount_cents: int = 1500,
    received_at: datetime = MOMENT,
    reference: str = "TRX-9",
) -> Payment:
    """One receipt against the sample invoice, or on account when it names none."""

    return Payment(
        id=id,
        facility_id="fac_1",
        invoice_id=invoice_id,
        carrier_id="car_1",
        amount_cents=amount_cents,
        reference=reference,
        received_at=received_at,
        created_at=received_at,
    )


def payload(out: str) -> object:
    """One command's stdout, read as the JSON it is."""

    return json.loads(out)
