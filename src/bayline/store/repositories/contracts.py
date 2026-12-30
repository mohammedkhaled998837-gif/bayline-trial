"""SQL for carrier contracts and their rate tiers."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from datetime import datetime

from bayline.clock import format_instant, parse_instant
from bayline.domain.contracts import Contract, ContractDraft, ContractTier
from bayline.domain.ids import new_id
from bayline.errors import NotFoundError
from bayline.store.db import Database
from bayline.store.repositories._support import require_row


def _to_contract(row: sqlite3.Row, tiers: tuple[ContractTier, ...]) -> Contract:
    effective_to = row["effective_to"]
    return Contract(
        id=row["id"],
        facility_id=row["facility_id"],
        carrier_id=row["carrier_id"],
        code=row["code"],
        effective_from=parse_instant(row["effective_from"]),
        effective_to=None if effective_to is None else parse_instant(effective_to),
        free_minutes=int(row["free_minutes"]),
        per_diem_rate_cents=int(row["per_diem_rate_cents"]),
        per_diem_increment_minutes=int(row["per_diem_increment_minutes"]),
        max_per_diem_cents=(
            None if row["max_per_diem_cents"] is None else int(row["max_per_diem_cents"])
        ),
        status=row["status"],
        created_at=parse_instant(row["created_at"]),
        updated_at=parse_instant(row["updated_at"]),
        tiers=tiers,
    )


def _tiers_by_contract(
    database: Database, contract_ids: list[str]
) -> dict[str, tuple[ContractTier, ...]]:
    """Load every tier for the given contracts in one query."""

    if not contract_ids:
        return {}
    placeholders = ",".join("?" for _ in contract_ids)
    rows = database.query_all(
        # Only the '?' placeholders are assembled here; every value is bound.
        "SELECT contract_id, after_minutes, rate_cents FROM contract_tiers "
        f"WHERE contract_id IN ({placeholders}) ORDER BY contract_id, position",
        contract_ids,
    )
    grouped: dict[str, list[ContractTier]] = defaultdict(list)
    for row in rows:
        grouped[row["contract_id"]].append(
            ContractTier(after_minutes=int(row["after_minutes"]), rate_cents=int(row["rate_cents"]))
        )
    return {contract_id: tuple(tiers) for contract_id, tiers in grouped.items()}


def insert(database: Database, draft: ContractDraft, *, moment: datetime) -> Contract:
    """Store a validated contract with its tiers and return it."""

    identifier = new_id("con", moment=moment)
    stamp = format_instant(moment)
    database.execute(
        "INSERT INTO contracts (id, facility_id, carrier_id, code, effective_from, effective_to, "
        "free_minutes, per_diem_rate_cents, per_diem_increment_minutes, max_per_diem_cents, "
        "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
        (
            identifier,
            draft.facility_id,
            draft.carrier_id,
            draft.code,
            format_instant(draft.effective_from),
            None if draft.effective_to is None else format_instant(draft.effective_to),
            draft.free_minutes,
            draft.per_diem_rate_cents,
            draft.per_diem_increment_minutes,
            draft.max_per_diem_cents,
            stamp,
            stamp,
        ),
    )
    for position, tier in enumerate(draft.tiers, start=1):
        database.execute(
            "INSERT INTO contract_tiers (contract_id, position, after_minutes, rate_cents) "
            "VALUES (?, ?, ?, ?)",
            (identifier, position, tier.after_minutes, tier.rate_cents),
        )
    return Contract(
        id=identifier,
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


def get(database: Database, contract_id: str) -> Contract:
    """Load one contract with its tiers."""

    row = database.query_one("SELECT * FROM contracts WHERE id = ?", (contract_id,))
    if row is None:
        raise NotFoundError(f"contract {contract_id} does not exist")
    tiers = _tiers_by_contract(database, [contract_id]).get(contract_id, ())
    return _to_contract(row, tiers)


def list_for_facility(
    database: Database, facility_id: str, *, carrier_id: str | None = None
) -> list[Contract]:
    """Contracts at a facility, optionally narrowed to one carrier."""

    if carrier_id is None:
        rows = database.query_all(
            "SELECT * FROM contracts WHERE facility_id = ? ORDER BY carrier_id, effective_from",
            (facility_id,),
        )
    else:
        rows = database.query_all(
            "SELECT * FROM contracts WHERE facility_id = ? AND carrier_id = ? "
            "ORDER BY effective_from",
            (facility_id, carrier_id),
        )
    tiers = _tiers_by_contract(database, [row["id"] for row in rows])
    return [_to_contract(row, tiers.get(row["id"], ())) for row in rows]


def find_covering(
    database: Database, facility_id: str, carrier_id: str, moment: datetime
) -> Contract | None:
    """The active contract that governs a carrier at a facility at one instant."""

    row = database.query_one(
        "SELECT * FROM contracts WHERE facility_id = ? AND carrier_id = ? AND status = 'active' "
        "AND effective_from <= ? AND (effective_to IS NULL OR effective_to > ?) "
        "ORDER BY effective_from DESC LIMIT 1",
        (facility_id, carrier_id, format_instant(moment), format_instant(moment)),
    )
    if row is None:
        return None
    tiers = _tiers_by_contract(database, [row["id"]]).get(row["id"], ())
    return _to_contract(row, tiers)


def list_for_carrier(database: Database, carrier_id: str) -> list[Contract]:
    """Every contract for one carrier, across facilities, oldest first."""

    rows = database.query_all(
        "SELECT * FROM contracts WHERE carrier_id = ? ORDER BY effective_from",
        (carrier_id,),
    )
    tiers = _tiers_by_contract(database, [row["id"] for row in rows])
    return [_to_contract(row, tiers.get(row["id"], ())) for row in rows]


def find_live_for_pair(database: Database, facility_id: str, carrier_id: str) -> list[Contract]:
    """Draft and active contracts for one facility and carrier."""

    rows = database.query_all(
        "SELECT * FROM contracts WHERE facility_id = ? AND carrier_id = ? "
        "AND status IN ('draft', 'active') ORDER BY effective_from",
        (facility_id, carrier_id),
    )
    tiers = _tiers_by_contract(database, [row["id"] for row in rows])
    return [_to_contract(row, tiers.get(row["id"], ())) for row in rows]


def save(database: Database, contract: Contract, *, moment: datetime) -> Contract:
    """Persist a changed contract's status and stamp the update instant."""

    cursor = database.execute(
        "UPDATE contracts SET status = ?, updated_at = ? WHERE id = ?",
        (contract.status, format_instant(moment), contract.id),
    )
    require_row(cursor, entity="contract", identifier=contract.id)
    return Contract(
        id=contract.id,
        facility_id=contract.facility_id,
        carrier_id=contract.carrier_id,
        code=contract.code,
        effective_from=contract.effective_from,
        effective_to=contract.effective_to,
        free_minutes=contract.free_minutes,
        per_diem_rate_cents=contract.per_diem_rate_cents,
        per_diem_increment_minutes=contract.per_diem_increment_minutes,
        max_per_diem_cents=contract.max_per_diem_cents,
        status=contract.status,
        created_at=contract.created_at,
        updated_at=moment,
        tiers=contract.tiers,
    )
