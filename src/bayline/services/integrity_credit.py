"""The credit limit a carrier carries against the moves the history says it went through.

The carrier row keeps the limit the issue check reads, and the history keeps every move that
produced it. The two are written in the same transaction, so they can only disagree if
something wrote the row without the history: a carrier whose ceiling does not match the last
move it went through would be judged against a figure nobody decided.
"""

from __future__ import annotations

from bayline.services.integrity_codes import CREDIT_LIMIT_HISTORY_DRIFT
from bayline.services.integrity_types import MoneyProblem
from bayline.store import repositories
from bayline.store.db import Database


def credit_limit_drift(database: Database) -> list[MoneyProblem]:
    """Every carrier whose stored ceiling is not the last one the history records."""

    problems: list[MoneyProblem] = []
    for carrier in repositories.carriers.list_all(database):
        moves = repositories.carrier_limits.list_for_carrier(database, carrier.id)
        if not moves:
            if carrier.credit_limit_cents:
                problems.append(
                    MoneyProblem(
                        code=CREDIT_LIMIT_HISTORY_DRIFT,
                        subject=carrier.id,
                        detail=(
                            f"carrier {carrier.code} carries a limit of "
                            f"{carrier.credit_limit_cents} cents with no move recorded"
                        ),
                    )
                )
            continue
        if moves[0].new_cents != carrier.credit_limit_cents:
            problems.append(
                MoneyProblem(
                    code=CREDIT_LIMIT_HISTORY_DRIFT,
                    subject=carrier.id,
                    detail=(
                        f"carrier {carrier.code} carries {carrier.credit_limit_cents} cents, "
                        f"but its last move left {moves[0].new_cents}"
                    ),
                )
            )
    return problems
