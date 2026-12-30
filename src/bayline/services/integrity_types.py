"""The shapes the money check reports in."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class MoneyProblem:
    """One stored row that breaks a money rule."""

    code: str
    subject: str
    detail: str

    def to_payload(self) -> dict[str, str]:
        """The problem as the JSON an operator can grep."""

        return {"code": self.code, "subject": self.subject, "detail": self.detail}
