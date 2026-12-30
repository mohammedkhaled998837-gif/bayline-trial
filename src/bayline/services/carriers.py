"""Carrier use cases."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone

from bayline.domain.appointments import Appointment
from bayline.domain.carrier_limits import LimitChange
from bayline.domain.carriers import (
    Carrier,
    credit_room,
    deactivate,
    draft_carrier,
    draft_credit_limit,
    reactivate,
    rename_carrier,
    set_contact_email,
)
from bayline.domain.contracts import Contract, standing
from bayline.domain.promises import OPEN, Promise
from bayline.errors import ConflictError, NotFoundError, validation_failure
from bayline.services.audit import record as record_audit
from bayline.services.billing import outstanding_for
from bayline.services.clock import utc_now
from bayline.store import repositories
from bayline.store.db import Database

LOOKAHEAD_DAYS = 30


def create_carrier(
    database: Database,
    *,
    code: object,
    name: object,
    scac: object = None,
    contact_email: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Carrier:
    """Register a carrier, refusing a duplicate code."""

    draft = draft_carrier(code=code, name=name, scac=scac, contact_email=contact_email)
    occurred_at = moment or utc_now()
    with database.transaction():
        existing = repositories.carriers.find_by_code(database, draft.code)
        if existing is not None:
            raise ConflictError(f"carrier code {draft.code} is already used by {existing.id}")
        carrier = repositories.carriers.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="carrier.create",
            entity_type="carrier",
            entity_id=carrier.id,
            detail={
                "code": carrier.code,
                "name": carrier.name,
                "scac": carrier.scac,
                "contact_email": carrier.contact_email,
            },
            occurred_at=occurred_at,
        )
    return carrier


def update_carrier(
    database: Database,
    carrier_id: str,
    *,
    name: object,
    contact_email: object = None,
    actor: object,
    moment: datetime | None = None,
) -> Carrier:
    """Rename a carrier and refresh the address invoices are sent to."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.carriers.get(database, carrier_id)
        changed = set_contact_email(rename_carrier(current, name), contact_email)
        saved = repositories.carriers.save(database, changed, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="carrier.update",
            entity_type="carrier",
            entity_id=saved.id,
            detail={
                "before": {"name": current.name, "contact_email": current.contact_email},
                "after": {"name": saved.name, "contact_email": saved.contact_email},
            },
            occurred_at=occurred_at,
        )
    return saved


def change_carrier_status(
    database: Database,
    carrier_id: str,
    *,
    status: object,
    actor: object,
    moment: datetime | None = None,
) -> Carrier:
    """Deactivate a carrier or bring it back into service."""

    if status not in ("active", "inactive"):
        raise validation_failure("status", "must be active or inactive")
    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.carriers.get(database, carrier_id)
        if current.status == status:
            return current
        if status == "inactive":
            _refuse_while_expected(database, current, occurred_at)
        changed = reactivate(current) if status == "active" else deactivate(current)
        saved = repositories.carriers.save(database, changed, moment=occurred_at)
        _record_status_change(database, saved, current.status, actor=actor, occurred_at=occurred_at)
    return saved


def _refuse_while_expected(database: Database, carrier: Carrier, moment: datetime) -> None:
    """A carrier with a truck still expected cannot be turned off.

    Deactivating the account under a live window leaves the booking standing with a
    carrier nobody can bill or answer, and the trailer still turns up. The bookings are
    named instead, so the desk cancels or moves them before the account closes. Freight
    that is still coming is the same expectation, and it is refused the same way: the
    shipment register no longer takes a new one for a closed account, so a shipment left
    open would be the one way a closed carrier still turns up at the dock.
    """

    upcoming = [
        appointment
        for appointment in repositories.appointments.list_for_carrier(
            database, carrier.id, moment, datetime(9999, 1, 1, tzinfo=timezone.utc)
        )
        if appointment.is_live
    ]
    if upcoming:
        raise ConflictError(
            f"carrier {carrier.code} still has {len(upcoming)} live booking(s), the first opening "
            f"{upcoming[0].window_start.isoformat()}; move or cancel them before deactivating",
        )
    expected = repositories.shipments.list_expected_for_carrier(database, carrier.id)
    if expected:
        raise ConflictError(
            f"carrier {carrier.code} still has {len(expected)} shipment(s) coming, the first "
            f"{expected[0].reference}; close or cancel them before deactivating",
        )


@dataclass(frozen=True, slots=True)
class CarrierAccount:
    """One carrier as the desk reads them: terms, what is coming, what is owed."""

    carrier: Carrier
    contracts: list[tuple[Contract, str]]
    upcoming: list[Appointment]
    open_invoices: int
    outstanding_cents: int
    open_promises: list[Promise]
    limit_moves: list[LimitChange] = field(default_factory=list)

    @property
    def credit_room_cents(self) -> int | None:
        """What the carrier could still owe before it passes its limit.

        None means no limit was set, which is not the same as no room: a carrier with no
        limit can be billed anything, and reporting zero would read as the opposite.
        """

        return credit_room(self.carrier.credit_limit_cents, self.outstanding_cents)


def carrier_account(database: Database, carrier_id: str, *, as_of: datetime) -> CarrierAccount:
    """Everything a carrier call needs, gathered from the records that own it."""

    carrier = repositories.carriers.get(database, carrier_id)
    contracts = [
        (contract, standing(contract, as_of))
        for contract in repositories.contracts.list_for_carrier(database, carrier_id)
    ]
    upcoming = [
        appointment
        for appointment in repositories.appointments.list_for_carrier(
            database, carrier_id, as_of, as_of + timedelta(days=LOOKAHEAD_DAYS)
        )
        if appointment.is_live
    ]
    issued = repositories.invoices.list_for_carrier(database, carrier_id, status="issued")
    outstanding = carrier_outstanding(database, carrier_id, as_of=as_of)
    carrier = replace(carrier, credit_limit_cents=ceiling_in_force(database, carrier, as_of=as_of))
    open_promises = [
        promise
        for promise in repositories.promises.list_for_carrier(database, carrier_id)
        if promise.state == OPEN
    ]
    return CarrierAccount(
        carrier=carrier,
        contracts=contracts,
        upcoming=upcoming,
        open_invoices=len(issued),
        outstanding_cents=outstanding,
        open_promises=open_promises,
        limit_moves=repositories.carrier_limits.list_for_carrier(database, carrier_id),
    )


def list_carriers(database: Database) -> list[Carrier]:
    """Every registered carrier."""

    return repositories.carriers.list_all(database)


def _record_status_change(
    database: Database, carrier: Carrier, before: str, *, actor: object, occurred_at: datetime
) -> None:
    """Write the audit entry a status move leaves behind."""

    record_audit(
        database,
        actor=actor,
        action="carrier.status",
        entity_type="carrier",
        entity_id=carrier.id,
        detail={"before": before, "after": carrier.status},
        occurred_at=occurred_at,
    )


def set_credit_limit(
    database: Database,
    carrier_id: str,
    *,
    limit: object,
    actor: object,
    moment: datetime | None = None,
) -> Carrier:
    """Set what the site is willing to have outstanding for one carrier.

    The limit is a decision, so it is written to the audit trail with the figure it replaced:
    a site that stops extending credit to an account should be able to say when it decided
    that, and what the limit was before.
    """

    occurred_at = moment or utc_now()
    cents = draft_credit_limit(limit)
    with database.transaction():
        carrier = repositories.carriers.get(database, carrier_id)
        saved = repositories.carriers.save(
            database, replace(carrier, credit_limit_cents=cents), moment=occurred_at
        )
        if carrier.credit_limit_cents != cents:
            repositories.carrier_limits.insert(
                database,
                carrier.id,
                previous_cents=carrier.credit_limit_cents,
                new_cents=cents,
                moment=occurred_at,
            )
        record_audit(
            database,
            actor=actor,
            action="carrier.credit_limit",
            entity_type="carrier",
            entity_id=carrier.id,
            detail={
                "code": carrier.code,
                "credit_limit_cents": cents,
                "previous_cents": carrier.credit_limit_cents,
            },
            occurred_at=occurred_at,
        )
    return saved


def named_carrier(database: Database, value: str) -> Carrier:
    """The carrier a report filter names, by identifier or by code, or a refusal.

    A filter that matches nothing must say so: a report that quietly returns every carrier when
    the name is wrong reads as if that carrier owed the whole site's money.
    """

    try:
        return repositories.carriers.get(database, value)
    except NotFoundError:
        found = repositories.carriers.find_by_code(database, value.strip().upper())
        if found is None:
            raise NotFoundError(f"no carrier matches {value!r}") from None
        return found


def ceiling_in_force(database: Database, carrier: Carrier, *, as_of: datetime) -> int:
    """The ceiling the account carried at a moment, for a surface reading that moment.

    Every page that answers a question about a past moment has to judge it against the limit
    that was in force then: a ceiling lowered last week did not hold in March. An account the
    history cannot speak for keeps the figure it carries today.
    """

    recorded = repositories.carrier_limits.limit_in_force(database, carrier.id, as_of=as_of)
    return carrier.credit_limit_cents if recorded is None else recorded


def credit_limit_history(database: Database, carrier_id: str) -> list[LimitChange]:
    """Every move on one carrier's limit, newest first, with what it owed at the time.

    The balance is read at the moment of the decision, through the same rule every other
    surface uses, so the history can say whether the site tightened a ceiling on an account
    that was already past it.
    """

    repositories.carriers.get(database, carrier_id)
    return [
        replace(
            change,
            owed_cents=carrier_outstanding(database, carrier_id, as_of=change.changed_at),
        )
        for change in repositories.carrier_limits.list_for_carrier(database, carrier_id)
    ]


def carrier_outstanding(
    database: Database, carrier_id: str, *, as_of: datetime | None = None
) -> int:
    """What one carrier owes across every site it is billed at.

    The credit limit is one decision about one account, so the money it is measured against is
    the account's whole balance and not one site's share of it. ``as_of`` answers the same
    question about an earlier moment, which is what a credit review asks when it wants to know
    whether an account was already past its ceiling at the month end: a bill issued after that
    moment is not part of the balance then, and the money that arrived after it still counts as
    owing.
    """

    owed = 0
    for invoice in repositories.invoices.list_for_carrier(database, carrier_id):
        if as_of is None:
            if invoice.status != "issued":
                continue
        elif invoice.status == "void" or invoice.issued_at is None or invoice.issued_at > as_of:
            continue
        owed += outstanding_for(database, invoice, as_of=as_of)
    return owed


def room_left(database: Database, carrier: Carrier) -> int | None:
    """How much more the site will bill this carrier, or ``None`` when no limit was set."""

    if carrier.credit_limit_cents <= 0:
        return None
    return max(0, carrier.credit_limit_cents - carrier_outstanding(database, carrier.id))
