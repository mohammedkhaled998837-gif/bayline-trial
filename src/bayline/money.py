"""Exact money arithmetic.

Money is integer USD cents everywhere in the product: in the database, in the
domain layer and in JSON output. Text forms are parsed once, at the edge, and
any value that cannot be represented exactly is refused instead of rounded.
"""

from __future__ import annotations

from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal, InvalidOperation
from enum import Enum
from typing import Final

from bayline.errors import ErrorDetail, MoneyError

MAX_CENTS: Final[int] = 10**15
BASIS_POINTS_PER_UNIT: Final[int] = 10_000
PERCENT_PER_UNIT: Final[int] = 100


class Rounding(Enum):
    """How a fractional cent is resolved when a rate is applied."""

    HALF_UP = "half-up"
    DOWN = "down"
    UP = "up"

    def to_decimal(self) -> str:
        """The ``decimal`` rounding mode this choice means."""

        return {
            Rounding.HALF_UP: ROUND_HALF_UP,
            Rounding.DOWN: ROUND_DOWN,
            Rounding.UP: ROUND_UP,
        }[self]


def _reject(field: str, reason: str) -> MoneyError:
    return MoneyError(f"{field}: {reason}", details=(ErrorDetail(field=field, reason=reason),))


def _strip_grouping(digits: str, field: str) -> str:
    """Remove thousands separators, refusing malformed grouping."""

    if "," not in digits:
        return digits
    groups = digits.split(",")
    head, tail = groups[0], groups[1:]
    if not head or len(head) > 3 or not head.isdigit():
        raise _reject(field, "thousands separators must group digits in threes")
    for group in tail:
        if len(group) != 3 or not group.isdigit():
            raise _reject(field, "thousands separators must group digits in threes")
    return head + "".join(tail)


def _sign_and_body(text: str, field: str) -> tuple[int, str]:
    """Split a money string into its sign and the digits after it."""

    if not isinstance(text, str):
        raise _reject(field, "must be a string")
    body = text.strip()
    if not body:
        raise _reject(field, "must not be blank")
    sign = 1
    if body[0] in "+-":
        sign = -1 if body[0] == "-" else 1
        body = body[1:]
    if not body:
        raise _reject(field, "must contain digits")
    return sign, body


def _units_and_fraction(body: str, field: str) -> tuple[str, str]:
    """Split the digits into the whole-unit part and the fraction, refusing both dots."""

    if body.count(".") > 1:
        raise _reject(field, "must contain at most one decimal point")
    units_text, _, fraction_text = body.partition(".")
    if "." in body and not fraction_text:
        raise _reject(field, "must not end with a decimal point")
    if not units_text:
        raise _reject(field, "must contain a whole-unit part")
    return units_text, fraction_text


def _cents_from_parts(units_text: str, fraction_text: str, field: str) -> int:
    """Turn validated parts into whole cents, refusing anything finer than a cent."""

    units_digits = _strip_grouping(units_text, field)
    if not units_digits.isdigit():
        raise _reject(field, "must contain digits only")
    if len(fraction_text) > 2:
        raise _reject(field, "must not carry a fraction of a cent")
    if fraction_text and not fraction_text.isdigit():
        raise _reject(field, "must contain digits only after the decimal point")
    units = int(units_digits)
    fraction = int(fraction_text.ljust(2, "0")) if fraction_text else 0
    return units * 100 + fraction


def parse_cents(text: str, *, field: str = "amount", allow_negative: bool = True) -> int:
    """Parse a decimal money string into integer cents.

    Accepted: an optional sign, digits with optional well-formed thousands
    separators, and an optional fraction of one or two digits. Anything finer
    than a cent is refused because silently rounding it would change the
    amount the operator quoted.
    """

    sign, body = _sign_and_body(text, field)
    units_text, fraction_text = _units_and_fraction(body, field)
    cents = _cents_from_parts(units_text, fraction_text, field)
    if cents > MAX_CENTS:
        raise _reject(field, "is larger than the supported range")
    if sign < 0:
        if cents == 0:
            raise _reject(field, "must not be a negative zero")
        if not allow_negative:
            raise _reject(field, "must not be negative")
        return -cents
    return cents


def format_cents(cents: int) -> str:
    """Render integer cents as a plain decimal string with two fraction digits."""

    sign = "-" if cents < 0 else ""
    units, fraction = divmod(abs(cents), 100)
    return f"{sign}{units}.{fraction:02d}"


def format_usd(cents: int) -> str:
    """Render integer cents with a currency symbol and thousands separators."""

    sign = "-" if cents < 0 else ""
    units, fraction = divmod(abs(cents), 100)
    return f"{sign}${units:,}.{fraction:02d}"


def percent_of(cents: int, basis_points: int, *, rounding: Rounding = Rounding.HALF_UP) -> int:
    """Apply a rate expressed in basis points, resolving any fraction as asked."""

    if not isinstance(basis_points, int):
        raise _reject("basis_points", "must be an integer")
    if basis_points < 0:
        raise _reject("basis_points", "must not be negative")
    try:
        exact = Decimal(cents) * Decimal(basis_points) / Decimal(BASIS_POINTS_PER_UNIT)
    except InvalidOperation as exc:  # pragma: no cover - defensive, Decimal is total here
        raise _reject("amount", "cannot be scaled") from exc
    quantized = exact.quantize(Decimal(1), rounding=rounding.to_decimal())
    return int(quantized)


def _share_of(part: int, whole: int, scale: int) -> int:
    """``part`` as a share of ``whole`` in units of ``1 / scale``, resolved half-up.

    A whole of zero has no share to report, so it answers zero instead of
    raising: every caller asks about a window that may not have opened.
    """

    if not isinstance(part, int) or not isinstance(whole, int):
        raise _reject("share", "must be integers")
    if whole < 0:
        raise _reject("whole", "must not be negative")
    if whole == 0:
        return 0
    exact = Decimal(part) * Decimal(scale) / Decimal(whole)
    return int(exact.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def basis_points_of(part: int, whole: int) -> int:
    """``part`` as hundredths of a percent of ``whole``.

    Used wherever a report shows a rate: a rate in a float cannot be compared
    across two runs, and rounding it at the edge leaves two places free to round
    the same figure differently.
    """

    return _share_of(part, whole, BASIS_POINTS_PER_UNIT)


def whole_percent_of(part: int, whole: int) -> int:
    """``part`` as a whole percentage of ``whole``, resolved half-up."""

    return _share_of(part, whole, PERCENT_PER_UNIT)
