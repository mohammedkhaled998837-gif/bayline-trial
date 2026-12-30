"""The site's standing setup, written out: its carriers, its rates and its doors.

These three are the records a site keeps for years and copies to the next yard, and
they are the only exports an importer reads back rather than a spreadsheet. They live
together because the two sides of that round trip change for the same reason: a column
here is a column `import` has to accept.
"""

from __future__ import annotations

from bayline.clock import format_instant
from bayline.domain.contracts import Contract
from bayline.domain.doors import Door
from bayline.domain.exchange import write_csv
from bayline.money import format_cents
from bayline.services.contracts import list_contracts
from bayline.services.doors import list_doors
from bayline.services.exchange_export import (
    CARRIER_HEADERS,
    CONTRACT_HEADERS,
    DOOR_HEADERS,
)
from bayline.store import repositories
from bayline.store.db import Database


def export_carriers(database: Database) -> str:
    """Every carrier as CSV."""

    carriers = repositories.carriers.list_all(database)
    return write_csv(
        CARRIER_HEADERS,
        [
            {
                "code": carrier.code,
                "name": carrier.name,
                "scac": carrier.scac or "",
                "contact_email": carrier.contact_email or "",
            }
            for carrier in carriers
        ],
    )


def export_contracts(database: Database, facility_id: str, *, carrier_id: str | None = None) -> str:
    """A facility's rate cards as the file a second site loads on its first day.

    The columns are the ones `import contracts` reads, so a site opening a second
    yard can take the first one's rates out and load them without retyping a rate
    and getting a digit wrong. The rows land as drafts, exactly as any imported
    rate sheet does: an import never starts billing on its own.
    """

    contracts = list_contracts(database, facility_id, carrier_id=carrier_id)
    return write_csv(CONTRACT_HEADERS, [_contract_row(contract) for contract in contracts])


def export_doors(database: Database, facility_id: str) -> str:
    """A facility's doors as CSV, in the shape `import doors` reads.

    Door codes are painted on the wall and quoted on the phone, so they are copied
    between sites rather than typed again, and the limit and hazmat flag travel with
    them.
    """

    doors = list_doors(database, facility_id)
    return write_csv(DOOR_HEADERS, [_door_row(door) for door in doors])


def _contract_row(contract: Contract) -> dict[str, object]:
    return {
        "facility_id": contract.facility_id,
        "carrier_id": contract.carrier_id,
        "code": contract.code,
        "effective_from": format_instant(contract.effective_from),
        "effective_to": ""
        if contract.effective_to is None
        else format_instant(contract.effective_to),
        "free_minutes": contract.free_minutes,
        "per_diem": format_cents(contract.per_diem_rate_cents),
        "increment_minutes": contract.per_diem_increment_minutes,
        "max_per_diem": ""
        if contract.max_per_diem_cents is None
        else format_cents(contract.max_per_diem_cents),
    }


def _door_row(door: Door) -> dict[str, object]:
    return {
        "facility_id": door.facility_id,
        "code": door.code,
        "kind": door.kind,
        "trailer_limit_ft": door.trailer_limit_ft,
        "hazmat_allowed": "yes" if door.hazmat_allowed else "no",
    }
