"""Contract use cases."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from bayline.domain.contracts import (
    Contract,
    ContractDraft,
    ContractTier,
    activate,
    draft_contract,
    standing,
    void,
)
from bayline.domain.days import day_text
from bayline.domain.detention import ChargeBreakdown, charge_for
from bayline.domain.invoicing import stands
from bayline.errors import ConflictError, NotFoundError
from bayline.services.audit import record as record_audit
from bayline.services.clock import utc_now
from bayline.services.labels import facility_and_carrier_codes
from bayline.store import repositories
from bayline.store.db import Database


def create_contract(
    database: Database,
    *,
    facility_id: str,
    carrier_id: str,
    code: object,
    effective_from: datetime,
    effective_to: datetime | None,
    free_minutes: object,
    per_diem_rate_cents: object,
    per_diem_increment_minutes: object,
    max_per_diem_cents: object = None,
    tiers: tuple[ContractTier, ...] = (),
    actor: object,
    moment: datetime | None = None,
) -> Contract:
    """Draft a contract, refusing an effective range that overlaps a live one."""

    draft = draft_contract(
        facility_id=facility_id,
        carrier_id=carrier_id,
        code=code,
        effective_from=effective_from,
        effective_to=effective_to,
        free_minutes=free_minutes,
        per_diem_rate_cents=per_diem_rate_cents,
        per_diem_increment_minutes=per_diem_increment_minutes,
        max_per_diem_cents=max_per_diem_cents,
        tiers=tiers,
    )
    occurred_at = moment or utc_now()
    with database.transaction():
        repositories.facilities.get(database, facility_id)
        repositories.carriers.get(database, carrier_id)
        candidate = _candidate(draft, occurred_at)
        for existing in repositories.contracts.find_live_for_pair(
            database, facility_id, carrier_id
        ):
            if candidate.overlaps(existing):
                raise ConflictError(
                    f"contract {existing.code} ({existing.id}) already covers part of "
                    f"{draft.effective_from.isoformat()} onwards for this carrier",
                )
        contract = repositories.contracts.insert(database, draft, moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="contract.create",
            entity_type="contract",
            entity_id=contract.id,
            detail={
                "facility_id": contract.facility_id,
                "carrier_id": contract.carrier_id,
                "code": contract.code,
                "effective_from": contract.effective_from.isoformat(),
                "effective_to": (
                    None if contract.effective_to is None else contract.effective_to.isoformat()
                ),
                "free_minutes": contract.free_minutes,
                "per_diem_rate_cents": contract.per_diem_rate_cents,
            },
            occurred_at=occurred_at,
        )
    return contract


def activate_contract(
    database: Database, contract_id: str, *, actor: object, moment: datetime | None = None
) -> Contract:
    """Make a draft contract the terms detention is billed against."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.contracts.get(database, contract_id)
        if current.status == "active":
            return current
        if current.status != "draft":
            raise ConflictError(
                f"contract {current.code} is {current.status} and cannot be activated"
            )
        saved = repositories.contracts.save(database, activate(current), moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="contract.activate",
            entity_type="contract",
            entity_id=saved.id,
            detail={"code": saved.code},
            occurred_at=occurred_at,
        )
    return saved


def void_contract(
    database: Database, contract_id: str, *, actor: object, moment: datetime | None = None
) -> Contract:
    """Withdraw a contract from billing without deleting its history."""

    occurred_at = moment or utc_now()
    with database.transaction():
        current = repositories.contracts.get(database, contract_id)
        if current.status == "void":
            return current
        _refuse_when_already_billed(database, current)
        saved = repositories.contracts.save(database, void(current), moment=occurred_at)
        record_audit(
            database,
            actor=actor,
            action="contract.void",
            entity_type="contract",
            entity_id=saved.id,
            detail={"code": saved.code, "previous_status": current.status},
            occurred_at=occurred_at,
        )
    return saved


def _refuse_when_already_billed(database: Database, contract: Contract) -> None:
    """A contract that has already priced an issued month cannot be withdrawn.

    Voiding terms that an invoice was built from would leave the bill and the terms
    behind it disagreeing, with nothing to point at when the carrier asks. The terms
    are kept; a new contract covers what comes next.
    """

    billed = [
        invoice
        for invoice in repositories.invoices.list_for_facility(
            database, contract.facility_id, carrier_id=contract.carrier_id
        )
        if stands(invoice)
        and invoice.period_start < (contract.effective_to or invoice.period_end)
        and invoice.period_end > contract.effective_from
    ]
    if not billed:
        return
    first = billed[0]
    zone = repositories.facilities.get(database, contract.facility_id).timezone
    raise ConflictError(
        f"contract {contract.code} has already priced invoice {first.number} "
        f"for {day_text(first.period_start, zone)}; "
        "leave it in place and add a contract for the terms that follow",
    )


def resolve_contract(
    database: Database, facility_id: str, carrier_id: str, at: datetime
) -> Contract:
    """The active contract governing one arrival instant, or a loud failure."""

    contract = repositories.contracts.find_covering(database, facility_id, carrier_id, at)
    if contract is None:
        raise NotFoundError(
            f"no active contract covers carrier {carrier_id} at this facility from {at.isoformat()}"
        )
    return contract


def list_contracts(
    database: Database, facility_id: str, *, carrier_id: str | None = None
) -> list[Contract]:
    """Contracts at a facility, optionally for one carrier."""

    return repositories.contracts.list_for_facility(database, facility_id, carrier_id=carrier_id)


@dataclass(frozen=True, slots=True)
class ContractView:
    """A contract with the codes an operator reads and where it stands today."""

    contract: Contract
    facility_code: str
    carrier_code: str
    standing: str


def quote_detention(
    database: Database, contract_id: str, *, dwell_minutes: int, moment: datetime | None = None
) -> tuple[Contract, ChargeBreakdown]:
    """Price one hypothetical visit under a contract's terms.

    The desk is asked "what would three days cost?" on the phone, and the answer
    has to be the arithmetic the invoice will use, not a second estimate that
    drifts from it. Nothing is written: a quote is a question, not a charge.

    A withdrawn contract is refused: its terms will never be billed, so a quote against it
    prices a visit nobody charges for. A draft is priced on purpose, because the desk quotes
    the terms before it signs them.
    """

    contract = repositories.contracts.get(database, contract_id)
    if contract.status == "void":
        raise ConflictError(
            f"contract {contract.code} is void; its terms will never be billed, so a quote "
            "against it would price a visit nobody charges for",
        )
    breakdown = charge_for(contract, dwell_minutes=dwell_minutes)
    return contract, breakdown


def contract_terms(
    database: Database, contract_id: str, *, moment: datetime | None = None
) -> ContractView:
    """One contract as the page an operator reads to a carrier on the phone."""

    contract = repositories.contracts.get(database, contract_id)
    facility_code, carrier_code = facility_and_carrier_codes(
        database, facility_id=contract.facility_id, carrier_id=contract.carrier_id
    )
    return ContractView(
        contract=contract,
        facility_code=facility_code,
        carrier_code=carrier_code,
        standing=standing(contract, moment or utc_now()),
    )


def _candidate(draft: ContractDraft, moment: datetime) -> Contract:
    """A transient contract used only to ask the overlap question."""

    return Contract(
        id="con_candidate",
        facility_id=draft.facility_id,
        carrier_id=draft.carrier_id,
        code=draft.code,
        effective_from=draft.effective_from,
        effective_to=draft.effective_to,
        free_minutes=draft.free_minutes,
        per_diem_rate_cents=draft.per_diem_rate_cents,
        per_diem_increment_minutes=draft.per_diem_increment_minutes,
        max_per_diem_cents=draft.max_per_diem_cents,
        status="draft",
        created_at=moment,
        updated_at=moment,
        tiers=draft.tiers,
    )
