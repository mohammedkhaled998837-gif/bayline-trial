"""Contract use cases: overlap refusal, activation and rate resolution."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from tests.support import build_site, make_facility

from bayline.domain.contracts import ContractTier
from bayline.errors import ConflictError, NotFoundError, ValidationError
from bayline.services.carriers import create_carrier
from bayline.services.contracts import (
    activate_contract,
    create_contract,
    list_contracts,
    quote_detention,
    resolve_contract,
    void_contract,
)
from bayline.store import repositories
from bayline.store.db import Database

DAY = 1440


@pytest.fixture()
def pair(database: Database, moment: datetime) -> tuple[str, str]:
    facility = make_facility(database, moment)
    carrier = create_carrier(
        database, code="ACME", name="Acme Freight", actor="amira", moment=moment
    )
    return facility.id, carrier.id


def _create(
    database: Database,
    pair: tuple[str, str],
    moment: datetime,
    **changes: object,
) -> object:
    facility_id, carrier_id = pair
    arguments: dict[str, object] = {
        "facility_id": facility_id,
        "carrier_id": carrier_id,
        "code": "STD",
        "effective_from": moment,
        "effective_to": None,
        "free_minutes": 120,
        "per_diem_rate_cents": 5000,
        "per_diem_increment_minutes": DAY,
        "actor": "amira",
        "moment": moment,
    }
    arguments.update(changes)
    return create_contract(database, **arguments)  # type: ignore[arg-type]


def test_create_contract_stores_a_draft_and_audits_it(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    contract = _create(
        database,
        pair,
        moment,
        tiers=(ContractTier(after_minutes=2880, rate_cents=7500),),
    )

    assert contract.status == "draft"
    stored = repositories.contracts.get(database, contract.id)
    assert stored == contract
    assert stored.tiers == (ContractTier(after_minutes=2880, rate_cents=7500),)
    entries = repositories.audit.list_for_entity(database, "contract", contract.id)
    assert entries[0].action == "contract.create"


def test_an_overlapping_live_contract_is_refused(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    _create(database, pair, moment, effective_to=moment + timedelta(days=30))

    with pytest.raises(ConflictError) as raised:
        _create(
            database,
            pair,
            moment,
            code="STD-2",
            effective_from=moment + timedelta(days=29),
            effective_to=moment + timedelta(days=60),
        )

    assert "already covers part of" in raised.value.message


def test_adjacent_effective_ranges_are_allowed(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    first = _create(database, pair, moment, effective_to=moment + timedelta(days=30))
    second = _create(
        database,
        pair,
        moment,
        code="STD-2",
        effective_from=moment + timedelta(days=30),
    )

    assert first.id != second.id


def test_a_void_contract_no_longer_blocks_a_new_range(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    first = _create(database, pair, moment, effective_to=moment + timedelta(days=30))
    void_contract(database, first.id, actor="amira", moment=moment)

    second = _create(
        database,
        pair,
        moment,
        code="STD-2",
        effective_from=moment + timedelta(days=1),
    )

    assert second.status == "draft"


def test_activation_makes_the_contract_resolvable(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    contract = _create(database, pair, moment)

    with pytest.raises(NotFoundError):
        resolve_contract(database, facility_id, carrier_id, moment)

    activated = activate_contract(database, contract.id, actor="amira", moment=moment)

    assert activated.status == "active"
    assert resolve_contract(database, facility_id, carrier_id, moment).id == contract.id


def test_resolution_respects_the_effective_range(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    contract = _create(
        database,
        pair,
        moment,
        effective_to=moment + timedelta(days=30),
    )
    activate_contract(database, contract.id, actor="amira", moment=moment)

    assert resolve_contract(database, facility_id, carrier_id, moment).id == contract.id
    with pytest.raises(NotFoundError):
        resolve_contract(database, facility_id, carrier_id, moment + timedelta(days=30))


def test_a_void_contract_cannot_be_activated(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    contract = _create(database, pair, moment)
    void_contract(database, contract.id, actor="amira", moment=moment)

    with pytest.raises(ConflictError):
        activate_contract(database, contract.id, actor="amira", moment=moment)


def test_activating_twice_is_idempotent(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    contract = _create(database, pair, moment)
    activate_contract(database, contract.id, actor="amira", moment=moment)
    again = activate_contract(database, contract.id, actor="amira", moment=moment)

    assert again.status == "active"
    entries = repositories.audit.list_for_entity(database, "contract", contract.id)
    assert [entry.action for entry in entries] == ["contract.create", "contract.activate"]


def test_contract_requires_a_known_carrier(database: Database, moment: datetime) -> None:
    facility = make_facility(database, moment)

    with pytest.raises(NotFoundError):
        create_contract(
            database,
            facility_id=facility.id,
            carrier_id="car_01J8Z3K4M5N6P7Q8R9S0T1V2W3",
            code="STD",
            effective_from=moment,
            effective_to=None,
            free_minutes=120,
            per_diem_rate_cents=5000,
            per_diem_increment_minutes=DAY,
            actor="amira",
            moment=moment,
        )


def test_contract_requires_an_actor(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    with pytest.raises(ValidationError):
        _create(database, pair, moment, actor="  ")


def test_list_contracts_can_be_narrowed_to_one_carrier(
    database: Database, pair: tuple[str, str], moment: datetime
) -> None:
    facility_id, carrier_id = pair
    other = create_carrier(database, code="BETA", name="Beta Haulage", actor="amira", moment=moment)
    _create(database, pair, moment)
    _create(
        database,
        (facility_id, other.id),
        moment,
        code="STD",
    )

    assert len(list_contracts(database, facility_id)) == 2
    assert [c.carrier_id for c in list_contracts(database, facility_id, carrier_id=carrier_id)] == [
        carrier_id
    ]


def test_a_void_contract_cannot_be_quoted(database: Database, moment: datetime) -> None:
    """A withdrawn contract will never bill a visit, so pricing one is a number nobody charges.

    A draft is quoted on purpose, because the desk prices terms before signing them; a void
    one is the case where the quote and the invoice can never agree.
    """

    site = build_site(database, moment)
    void_contract(database, site["contract"], actor="amira", moment=moment)

    with pytest.raises(ConflictError, match="void"):
        quote_detention(database, site["contract"], dwell_minutes=4320)


def test_the_period_a_bill_already_covers_is_named_in_the_site_clock(
    database: Database, moment: datetime
) -> None:
    """The message an operator reads says the day the site is on, not the stored UTC day."""

    from tests.support import billed_invoice

    from bayline.services.invoice_planning import refuse_overlapping_invoice

    site = build_site(database, moment)
    invoice = billed_invoice(database, site, moment)
    with database.transaction() as connection:
        connection.execute(
            "UPDATE facilities SET timezone = 'Africa/Cairo' WHERE id = ?", (site["facility"],)
        )
        connection.execute(
            "UPDATE invoices SET period_start = '2026-02-28T22:00:00Z', "
            "period_end = '2026-03-31T21:00:00Z' WHERE id = ?",
            (invoice.id,),
        )

    with pytest.raises(ConflictError) as refused:
        refuse_overlapping_invoice(
            database,
            site["facility"],
            site["carrier"],
            start=datetime(2026, 3, 1, tzinfo=timezone.utc),
            end=datetime(2026, 3, 5, tzinfo=timezone.utc),
        )

    assert "2026-03-01" in refused.value.message
    assert "2026-02-28" not in refused.value.message
