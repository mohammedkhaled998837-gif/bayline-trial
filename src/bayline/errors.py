"""Typed error taxonomy shared by every Bayline layer.

Each failure carries a stable code and an exit status, so scripts, tests and
operators can react to the kind of failure without parsing message text. Codes
are part of the public contract: they are never reused for a different meaning.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum
from typing import ClassVar


class ExitStatus(IntEnum):
    """Process exit status contract used by every command.

    ``OK`` means the question was answered, ``NEGATIVE`` means the answer is a
    refusal or an incomplete one (conflict, invalid transition, partial import)
    and ``UNUSABLE`` means the input or the environment cannot support an
    answer at all.
    """

    OK = 0
    NEGATIVE = 1
    UNUSABLE = 2


@dataclass(frozen=True, slots=True)
class ErrorDetail:
    """A single field-level reason attached to a failure."""

    field: str
    reason: str


@dataclass(frozen=True, slots=True)
class ErrorReport:
    """Machine-readable form of a failure."""

    code: str
    message: str
    details: tuple[ErrorDetail, ...] = ()

    def to_payload(self) -> dict[str, object]:
        """The JSON shape a ``--json`` caller receives."""

        payload: dict[str, object] = {"code": self.code, "message": self.message}
        if self.details:
            payload["details"] = [
                {"field": detail.field, "reason": detail.reason} for detail in self.details
            ]
        return payload


class BaylineError(Exception):
    """Base class for every failure the product reports deliberately."""

    code: ClassVar[str] = "E_INTERNAL"
    exit_status: ClassVar[ExitStatus] = ExitStatus.UNUSABLE

    def __init__(self, message: str, *, details: tuple[ErrorDetail, ...] = ()) -> None:
        super().__init__(message)
        self.message = message
        self.details = tuple(details)

    def report(self) -> ErrorReport:
        """The failure as the report the CLI prints."""

        return ErrorReport(code=self.code, message=self.message, details=self.details)

    def __str__(self) -> str:
        return f"{self.code}: {self.message}"


class ValidationError(BaylineError):
    """An input value violates a documented rule."""

    code = "E_VALIDATION"
    exit_status = ExitStatus.UNUSABLE


class NotFoundError(BaylineError):
    """A referenced record does not exist."""

    code = "E_NOT_FOUND"
    exit_status = ExitStatus.UNUSABLE


class ConflictError(BaylineError):
    """The request is well formed but cannot be satisfied as asked."""

    code = "E_CONFLICT"
    exit_status = ExitStatus.NEGATIVE


class TransitionError(BaylineError):
    """A state machine refused the requested transition."""

    code = "E_INVALID_TRANSITION"
    exit_status = ExitStatus.NEGATIVE


class MoneyError(ValidationError):
    """A money value is malformed or would lose precision."""

    code = "E_MONEY_INVALID"


class StorageError(BaylineError):
    """The database cannot serve the request as stored."""

    code = "E_STORAGE"


def validation_failure(field: str, reason: str) -> ValidationError:
    """Build a validation failure carrying one field-level reason."""

    return ValidationError(
        f"{field}: {reason}",
        details=(ErrorDetail(field=field, reason=reason),),
    )
