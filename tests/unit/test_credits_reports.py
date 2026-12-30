"""The credit readers, in their own module.

The list, the per-carrier roll-up and the month cut used to share a module with the writes.
These tests check the three still read one set of notes: the roll-up totals the list, and a
reversed note is counted and shown as a take-back rather than dropped.
"""

from __future__ import annotations

from datetime import datetime, timezone

from tests.support import billed_invoice, build_site

from bayline.services.credits import issue_credit_note, reverse_credit_note
from bayline.services.credits_reports import credits_by_carrier, credits_by_month, list_credits
from bayline.store.db import Database

MOMENT = datetime(2026, 3, 2, 9, 0, tzinfo=timezone.utc)


def _credited(database: Database) -> tuple[str, str]:
    site = build_site(database, MOMENT)
    invoice = billed_invoice(database, site, MOMENT)
    note = issue_credit_note(
        database, invoice.id, amount="10.00", reason="goodwill", actor="amira", moment=MOMENT
    )
    return site["facility"], note.id


def test_the_rollup_totals_the_list_it_reads(database: Database) -> None:
    facility_id, _note_id = _credited(database)

    notes = list_credits(database, facility_id)
    (carrier,) = credits_by_carrier(database, facility_id)

    assert carrier.notes == len(notes) == 1
    assert carrier.credited_cents == sum(note.amount_cents for note in notes)


def test_the_month_cut_holds_the_note_in_its_month(database: Database) -> None:
    facility_id, _note_id = _credited(database)

    (month,) = credits_by_month(database, facility_id)

    assert month.month_start.isoformat() == "2026-03-01"
    assert month.credited_cents == 1000


def test_a_reversed_note_is_counted_and_shown_as_a_take_back(database: Database) -> None:
    facility_id, note_id = _credited(database)
    reverse_credit_note(database, note_id, reason="raised twice", actor="amira", moment=MOMENT)

    (carrier,) = credits_by_carrier(database, facility_id)

    assert (carrier.notes, carrier.reversed_notes) == (1, 1)
    assert carrier.reversed_cents == carrier.credited_cents
