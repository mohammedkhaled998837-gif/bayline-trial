"""Field validators shared by every entity.

Validators return the normalised value or raise a :class:`ValidationError`
naming the field. They never clamp, default or silently repair input: a caller
that passes ``" 12 "`` gets ``12`` only where trimming is documented, and a
caller that passes ``"12.5"`` for an integer gets a failure.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import TypeVar
from zoneinfo import ZoneInfo

from bayline.errors import ErrorDetail, ValidationError

T = TypeVar("T")

CODE_PATTERN = re.compile(r"^[A-Z][A-Z0-9-]*$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_CODE_LENGTH = 2
MAX_CODE_LENGTH = 16


def _reject(field: str, reason: str) -> ValidationError:
    return ValidationError(f"{field}: {reason}", details=(ErrorDetail(field=field, reason=reason),))


def require_text(value: object, field: str, *, max_length: int = 200) -> str:
    """Require a non-blank string within ``max_length`` after trimming."""

    if not isinstance(value, str):
        raise _reject(field, "must be a string")
    trimmed = value.strip()
    if not trimmed:
        raise _reject(field, "must not be blank")
    if len(trimmed) > max_length:
        raise _reject(field, f"must be at most {max_length} characters")
    return trimmed


def require_code(value: object, field: str = "code") -> str:
    """Require an operator-facing code such as ``DOCK-3``."""

    text = require_text(value, field, max_length=MAX_CODE_LENGTH).upper()
    if len(text) < MIN_CODE_LENGTH:
        raise _reject(field, f"must be at least {MIN_CODE_LENGTH} characters")
    if not CODE_PATTERN.match(text):
        raise _reject(field, "must start with a letter and use letters, digits and dashes only")
    return text


def require_int(
    value: object, field: str, *, minimum: int | None = None, maximum: int | None = None
) -> int:
    """Require an integer inside the inclusive range, refusing booleans and floats."""

    if isinstance(value, bool) or not isinstance(value, int):
        raise _reject(field, "must be an integer")
    if minimum is not None and value < minimum:
        raise _reject(field, f"must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise _reject(field, f"must be at most {maximum}")
    return value


def require_choice(value: object, field: str, choices: Sequence[str]) -> str:
    """Require one of the documented values, case-sensitively."""

    if not isinstance(value, str):
        raise _reject(field, "must be a string")
    if value not in choices:
        raise _reject(field, f"must be one of {', '.join(choices)}")
    return value


def require_email(value: object, field: str = "contact_email") -> str:
    """Require a plausible single email address."""

    text = require_text(value, field, max_length=254)
    if not EMAIL_PATTERN.match(text):
        raise _reject(field, "must be a single email address")
    return text


def require_timezone(value: object, field: str = "timezone") -> str:
    """Require an IANA time zone name known to this host's tz database."""

    text = require_text(value, field, max_length=64)
    try:
        ZoneInfo(text)
    except (KeyError, ValueError) as exc:
        raise _reject(field, "must be an IANA time zone name") from exc
    return text


def optional_text(value: object, field: str, *, max_length: int = 200) -> str | None:
    """Accept ``None`` or a non-blank string."""

    if value is None:
        return None
    return require_text(value, field, max_length=max_length)
