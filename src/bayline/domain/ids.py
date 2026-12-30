"""Sortable record identifiers.

Identifiers are ULIDs: 48 bits of millisecond timestamp followed by 80 bits of
randomness, rendered in Crockford base32. They sort by creation time as plain
strings, which keeps audit and report ordering stable without a second column.
A short lowercase prefix names the entity type so an id is self-describing in
logs and imports.
"""

from __future__ import annotations

import os
from datetime import datetime, timezone
from typing import Final

from bayline.errors import ValidationError

CROCKFORD: Final[str] = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ID_LENGTH: Final[int] = 26
RANDOM_BYTES: Final[int] = 10
MAX_PREFIX_LENGTH: Final[int] = 6


def _encode(value: int, length: int) -> str:
    characters = []
    for _ in range(length):
        characters.append(CROCKFORD[value & 0x1F])
        value >>= 5
    return "".join(reversed(characters))


def new_id(
    prefix: str,
    *,
    moment: datetime | None = None,
    random_bytes: bytes | None = None,
) -> str:
    """Mint an identifier such as ``fac_01J8Z3K4M5N6P7Q8R9S0T1V2W3``."""

    if not prefix or len(prefix) > MAX_PREFIX_LENGTH or not prefix.isalpha():
        raise ValidationError(
            "prefix: must be 1 to 6 letters",
            details=(),
        )
    when = moment or datetime.now(tz=timezone.utc)
    if when.tzinfo is None:
        raise ValidationError("moment: must carry a UTC offset")
    milliseconds = int(when.timestamp() * 1000)
    if milliseconds < 0 or milliseconds >= 1 << 48:
        raise ValidationError("moment: is outside the representable range")
    entropy = random_bytes if random_bytes is not None else os.urandom(RANDOM_BYTES)
    if len(entropy) != RANDOM_BYTES:
        raise ValidationError("random_bytes: must be exactly 10 bytes")
    body = _encode(milliseconds, 10) + _encode(int.from_bytes(entropy, "big"), 16)
    return f"{prefix.lower()}_{body}"


def is_valid_id(text: str, prefix: str) -> bool:
    """Report whether ``text`` is a well-formed identifier for ``prefix``."""

    head, separator, body = text.partition("_")
    if not separator or head != prefix.lower() or len(body) != ID_LENGTH:
        return False
    return all(character in CROCKFORD for character in body)


def id_timestamp(text: str, prefix: str) -> datetime:
    """Recover the creation instant encoded in an identifier."""

    if not is_valid_id(text, prefix):
        raise ValidationError(
            f"id: is not a valid {prefix} identifier",
            details=(),
        )
    body = text.split("_", 1)[1]
    milliseconds = 0
    for character in body[:10]:
        milliseconds = milliseconds * 32 + CROCKFORD.index(character)
    return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc)
