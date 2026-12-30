"""The credit notes read back: the list, the per-carrier roll-up and the month cut.

The three readers answer the same list of notes at three distances, so they live together
here and the writes that raise and reverse a note stay in `services/credits.py`.
"""

from __future__ import annotations

from datetime import datetime

from bayline.domain.credits import (
    CreditCarrier,
    CreditMonth,
    CreditNote,
    credit_months,
    raised_within,
)
from bayline.domain.credits import credits_by_carrier as credits_by_carrier_rows
from bayline.services.credits import _carrier_of
from bayline.store import repositories
from bayline.store.db import Database


def list_credits(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    raised_after: datetime | None = None,
    raised_before: datetime | None = None,
    reversed_only: bool = False,
) -> list[CreditNote]:
    """Every credit note raised at one facility, or at one account on it.

    ``carrier_id`` narrows the list to one carrier's notes, which is what a carrier asking
    what it was credited this month is asking for. ``raised_after`` and ``raised_before``
    narrow it to a window of the notes' own dates, and the boundary rule lives in
    ``domain.credits.raised_within`` so the list and any report built on it agree.
    ``reversed_only`` answers the other question a bookkeeper asks: which of these credits did
    the site take back, and when.
    """

    repositories.facilities.get(database, facility_id)
    notes = repositories.credit_notes.list_for_facility(database, facility_id)
    if reversed_only:
        notes = [note for note in notes if note.reversed_at is not None]
    if raised_after is not None or raised_before is not None:
        notes = [
            note for note in notes if raised_within(note, after=raised_after, before=raised_before)
        ]
    if carrier_id is None:
        return notes
    return [note for note in notes if _carrier_of(database, note) == carrier_id]


def credits_by_carrier(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    raised_after: datetime | None = None,
    raised_before: datetime | None = None,
) -> list[CreditCarrier]:
    """The credit notes a site raised, added up per carrier.

    The notes are the ones ``list_credits`` returns for the same filters, so the roll-up
    and the list cannot hold different credits.
    """

    repositories.facilities.get(database, facility_id)
    notes = list_credits(
        database,
        facility_id,
        carrier_id=carrier_id,
        raised_after=raised_after,
        raised_before=raised_before,
    )
    names = {carrier.id: carrier.name for carrier in repositories.carriers.list_all(database)}
    return credits_by_carrier_rows(notes=notes, names=names)


def credits_by_month(
    database: Database,
    facility_id: str,
    *,
    carrier_id: str | None = None,
    raised_after: datetime | None = None,
    raised_before: datetime | None = None,
) -> list[CreditMonth]:
    """The credit notes a site raised, added up by the month each was agreed in.

    The notes are the ones ``list_credits`` returns for the same filters, so the roll-up
    and the list cannot hold different credits, and the month is cut in the site's clock
    by ``domain.credits.credit_months``.
    """

    facility = repositories.facilities.get(database, facility_id)
    notes = list_credits(
        database,
        facility_id,
        carrier_id=carrier_id,
        raised_after=raised_after,
        raised_before=raised_before,
    )
    return credit_months(notes=notes, zone=facility.timezone)
