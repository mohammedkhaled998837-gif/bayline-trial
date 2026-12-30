"""The one place that says whether a carrier's account can be used today.

Two writers bring work into a site for a carrier: a booking and a shipment. Both used to
carry their own copy of "the account must be open", with the rule spelled once per caller
and a third copy waiting for the next caller to arrive. It lives here instead, so every
path that puts work on a closed account is refused by the same function.

The wording still names the thing that was refused, because the desk reads the message: the
rule is one, the sentence is the caller's.
"""

from __future__ import annotations

from bayline.domain.carriers import Carrier
from bayline.errors import ConflictError
from bayline.store import repositories
from bayline.store.db import Database


def require_active_carrier(
    database: Database, carrier_id: str, *, action: str = "be booked"
) -> Carrier:
    """The carrier, if its account is open; a conflict naming it if it is not."""

    carrier = repositories.carriers.get(database, carrier_id)
    if carrier.status != "active":
        raise ConflictError(f"carrier {carrier.code} is inactive and cannot {action}")
    return carrier
