"""Reading the codes an operator uses in place of identifiers.

Every record page shows a site's code and a carrier's code, never the raw ids
the database keeps. The lookup lives here so each page asks the same question
and a change to how codes are resolved reaches all of them.
"""

from __future__ import annotations

from bayline.store import repositories
from bayline.store.db import Database


def facility_and_carrier_codes(
    database: Database, *, facility_id: str, carrier_id: str
) -> tuple[str, str]:
    """The site and carrier codes for one record, refusing an unknown identifier."""

    return (
        repositories.facilities.get(database, facility_id).code,
        repositories.carriers.get(database, carrier_id).code,
    )
