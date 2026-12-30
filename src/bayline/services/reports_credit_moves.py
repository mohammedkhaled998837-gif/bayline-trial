"""Every decision the site took about a credit ceiling inside a window."""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime

from bayline.domain.reports_credit_moves import CreditMoveRow, move_rows
from bayline.services.carriers import carrier_outstanding
from bayline.store import repositories
from bayline.store.db import Database


def credit_moves(
    database: Database,
    *,
    start: datetime,
    end: datetime,
    carrier_id: str | None = None,
) -> list[CreditMoveRow]:
    """The ceiling decisions taken in ``[start, end)``, newest first.

    The window is half open like every other report, so a move made at exactly the moment the
    next window opens is counted once.
    """

    changes = repositories.carrier_limits.list_in_window(database, start, end)
    named = [
        (
            replace(
                change,
                owed_cents=carrier_outstanding(
                    database, change.carrier_id, as_of=change.changed_at
                ),
            ),
            repositories.carriers.get(database, change.carrier_id).code,
        )
        for change in changes
    ]
    return move_rows(named, carrier_id=carrier_id)
