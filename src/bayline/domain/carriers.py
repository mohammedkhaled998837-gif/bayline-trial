"""Carriers: the trucking companies whose trailers arrive at the gate.

A carrier code is the operator's short name for the company and is unique
across the whole database. The SCAC is the standard four-letter identifier some
carriers use; it is optional because not every regional carrier has one.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from datetime import datetime

from bayline.domain.validation import require_code, require_email, require_text
from bayline.errors import validation_failure
from bayline.money import parse_cents

CARRIER_STATUSES = ("active", "inactive")


def credit_room(limit_cents: int, owed_cents: int) -> int | None:
    """What a carrier could still owe before it passes the limit it was given.

    ``None`` means no limit was set, which is not the same as no room: an account with no
    ceiling can be billed anything, and reporting zero would read as the opposite. The figure
    is not clamped at zero either - a carrier already past its limit has negative room, and
    the surfaces that read this say how far past it is rather than pretending it is full.
    """

    if limit_cents <= 0:
        return None
    return limit_cents - owed_cents


SCAC_PATTERN = re.compile(r"^[A-Z]{2,4}$")


@dataclass(frozen=True, slots=True)
class Carrier:
    """One trucking company."""

    id: str
    code: str
    name: str
    scac: str | None
    contact_email: str | None
    status: str
    created_at: datetime
    updated_at: datetime
    # What the site is willing to have outstanding for this carrier. Zero means no limit was
    # set, which is how every carrier starts: a limit is a decision somebody takes.
    credit_limit_cents: int = 0


@dataclass(frozen=True, slots=True)
class CarrierDraft:
    """Validated values for a carrier that does not exist yet."""

    code: str
    name: str
    scac: str | None
    contact_email: str | None


def draft_carrier(
    *,
    code: object,
    name: object,
    scac: object = None,
    contact_email: object = None,
) -> CarrierDraft:
    """Validate operator input for a new carrier."""

    return CarrierDraft(
        code=require_code(code),
        name=require_text(name, "name", max_length=120),
        scac=_scac(scac),
        contact_email=None if contact_email is None else require_email(contact_email),
    )


def _scac(value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise validation_failure("scac", "must be a string")
    text = value.strip().upper()
    if not text:
        return None
    if not SCAC_PATTERN.match(text):
        raise validation_failure("scac", "must be 2 to 4 letters")
    return text


def rename_carrier(carrier: Carrier, name: object) -> Carrier:
    """Return a copy of ``carrier`` carrying a validated new name."""

    return replace(carrier, name=require_text(name, "name", max_length=120))


def set_contact_email(carrier: Carrier, contact_email: object) -> Carrier:
    """Return a copy of ``carrier`` carrying a validated contact address."""

    address = None if contact_email is None else require_email(contact_email)
    return replace(carrier, contact_email=address)


def deactivate(carrier: Carrier) -> Carrier:
    """Return a copy marked inactive; existing records keep their history."""

    return replace(carrier, status="inactive")


def reactivate(carrier: Carrier) -> Carrier:
    """Return a copy marked active again."""

    return replace(carrier, status="active")


def draft_credit_limit(limit: object) -> int:
    """Validate a credit limit: money, and zero when the site wants no limit."""

    if isinstance(limit, int) and not isinstance(limit, bool):
        cents = limit
    elif isinstance(limit, str):
        text = limit.strip()
        if text in ("", "0", "0.00"):
            return 0
        cents = parse_cents(text)
    else:
        raise validation_failure("limit", "must be a money value")
    if cents < 0:
        raise validation_failure("limit", "cannot be below zero")
    return cents


def over_the_limit(carrier: Carrier, *, outstanding_cents: int, new_total_cents: int) -> bool:
    """Whether issuing one more bill would pass what the site agreed to carry.

    The test is the money the carrier would owe after the bill, not the bill alone: a site
    with a 10,000 limit and 9,000 outstanding has 1,000 of room left, and a 1,500 bill is the
    one that passes it. A carrier with no limit set is never over one.
    """

    room = credit_room(carrier.credit_limit_cents, outstanding_cents)
    return room is not None and new_total_cents > room
