"""`money check` reads the ceiling a carrier carries against the moves behind it.

The carrier row keeps the limit the issue check reads; the history keeps every move that
produced it. They are written together, so they can only disagree if something wrote the row
without the history - and a ceiling nobody decided is a figure the site would judge a carrier
by.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def _codes(site: Path) -> list[str]:
    status, out, err = cli(site, "--json", "money", "check")
    assert status in (0, 2), err
    return [row["code"] for row in json.loads(out)["findings"]]


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def test_a_carrier_with_no_limit_and_no_moves_is_clean(site: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)

    assert "credit_limit_history_drift" not in _codes(site)


def test_a_limit_with_its_move_recorded_is_clean(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    _limit(site, carrier_id, "200.00")

    assert "credit_limit_history_drift" not in _codes(site)


def test_a_limit_with_no_move_behind_it_is_reported(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    with sqlite3.connect(site) as connection:
        connection.execute(
            "UPDATE carriers SET credit_limit_cents = 9000 WHERE id = ?", (carrier_id,)
        )

    assert "credit_limit_history_drift" in _codes(site)


def test_a_limit_that_disagrees_with_its_last_move_is_reported(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")
    with sqlite3.connect(site) as connection:
        connection.execute(
            "UPDATE carriers SET credit_limit_cents = 500 WHERE id = ?", (carrier_id,)
        )

    assert "credit_limit_history_drift" in _codes(site)


def test_the_finding_names_the_figure_and_the_move(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")
    with sqlite3.connect(site) as connection:
        connection.execute(
            "UPDATE carriers SET credit_limit_cents = 500 WHERE id = ?", (carrier_id,)
        )

    status, out, _err = cli(site, "--json", "money", "check")

    assert status != 0
    findings = [
        row for row in json.loads(out)["findings"] if row["code"] == "credit_limit_history_drift"
    ]
    assert findings
    assert "20000" in findings[0]["detail"]
