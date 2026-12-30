"""The statement against the invoices: one comparison, read by the report and the check.

A carrier's statement and the sum of what its invoices still owe are the same question asked
on two surfaces. `report drift` prints the difference and `check money` raises it as a
problem, and both used to work the comparison out themselves. It is one function here, so the
number on the report and the number in the check are the same number.

All time is the window: the two surfaces are compared where they both claim to be complete,
and a period would compare two different questions and always find a difference.
"""

from __future__ import annotations

from datetime import datetime, timezone

from bayline.domain.invoicing import charged
from bayline.domain.reports_money import (
    DriftRow,
)
from bayline.services.billing import outstanding_for
from bayline.services.statements import carrier_statement
from bayline.store import repositories
from bayline.store.db import Database

ALL_TIME_START = datetime(1970, 1, 1, tzinfo=timezone.utc)
ALL_TIME_END = datetime(2100, 1, 1, tzinfo=timezone.utc)


def drift_rows(database: Database, *, carrier_id: str | None = None) -> list[DriftRow]:
    """Every carrier's statement beside what its invoices still owe, over all time."""

    carriers = (
        [repositories.carriers.get(database, carrier_id)]
        if carrier_id is not None
        else repositories.carriers.list_all(database)
    )
    rows: list[DriftRow] = []
    for carrier in carriers:
        statement = carrier_statement(database, carrier.id, start=ALL_TIME_START, end=ALL_TIME_END)
        owed = sum(
            outstanding_for(database, invoice)
            for facility in repositories.facilities.list_all(database)
            for invoice in repositories.invoices.list_for_facility(
                database, facility.id, carrier_id=carrier.id
            )
            if charged(invoice)
        )
        rows.append(
            DriftRow(
                carrier_id=carrier.id,
                statement_cents=statement.closing_balance_cents,
                invoices_cents=owed,
            )
        )
    return rows
