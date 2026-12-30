"""The credit reading: what each carrier may owe, and what it owes today.

The balance is the one the invoice page prints, added up per account across every site it is
billed at, because the limit is one decision about one account and not one per yard.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from bayline.domain.carriers import Carrier
from bayline.domain.reports_credit import CarrierCredit, credit_rows
from bayline.services.carriers import carrier_outstanding, ceiling_in_force, named_carrier
from bayline.store import repositories
from bayline.store.db import Database


def credit_report(
    database: Database, *, carrier_id: str | None = None, as_of: datetime | None = None
) -> list[CarrierCredit]:
    """Every carrier that has a limit or owes money, nearest its ceiling first.

    ``as_of`` reads the ceiling against the balance the account carried at that moment, which
    is the question a month-end review asks: was this carrier already over what we agreed to
    carry, before the bills that went out afterwards.
    """

    named = None if carrier_id is None else named_carrier(database, carrier_id).id
    carriers: list[Carrier] = repositories.carriers.list_all(database)
    rows = [
        (
            _ceiling_then(database, carrier, as_of),
            carrier_outstanding(database, carrier.id, as_of=as_of),
        )
        for carrier in carriers
        if named is None or carrier.id == named
    ]
    return credit_rows(rows)


def _ceiling_then(database: Database, carrier: Carrier, as_of: datetime | None) -> Carrier:
    """The carrier with the ceiling it carried at the moment asked about.

    A review of a past month has to judge the balance against the limit that was in force
    then: a ceiling lowered last week did not hold in March. The history answers that, and an
    account the history cannot speak for keeps the figure it has today.
    """

    if as_of is None:
        return carrier
    return replace(carrier, credit_limit_cents=ceiling_in_force(database, carrier, as_of=as_of))


def over_the_limit(database: Database) -> list[CarrierCredit]:
    """Only the accounts already past what the site agreed to carry."""

    return [row for row in credit_report(database) if row.over]
