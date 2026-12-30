"""`report credit-moves`: whose ceiling the site changed in a window, and which way.

A credit review reads the decisions, not the balances they left behind: which accounts were
tightened, which were opened up, and which stopped being extended credit at all. The report is
half open like every other one, so a move made at the moment the next window opens is counted
once.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

WINDOW = ("2026-01-01T00:00:00", "2027-01-01T00:00:00")


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def _moves(site: Path, *extra: str) -> list[dict[str, object]]:
    status, out, err = cli(
        site, "--json", "report", "credit-moves", "--start", WINDOW[0], "--end", WINDOW[1], *extra
    )
    assert status == 0, err
    return json.loads(out)


def test_a_window_with_no_decisions_is_empty(site: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)

    assert _moves(site) == []


def test_a_ceiling_set_in_the_window_is_one_move(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    _limit(site, carrier_id, "200.00")

    moves = _moves(site)
    assert len(moves) == 1
    assert moves[0]["direction"] == "set"
    assert moves[0]["new_cents"] == 20000


def test_a_tightening_reads_as_a_negative_delta(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "500.00")

    _limit(site, carrier_id, "200.00")

    newest = _moves(site)[0]
    assert newest["direction"] == "lowered"
    assert newest["delta_cents"] == -30000


def test_a_move_outside_the_window_is_not_in_it(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    status, out, err = cli(
        site,
        "--json",
        "report",
        "credit-moves",
        "--start",
        "2020-01-01T00:00:00",
        "--end",
        "2021-01-01T00:00:00",
    )

    assert status == 0, err
    assert json.loads(out) == []


def test_the_report_narrows_to_one_carrier(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    other = cli(site, "--json", "carrier", "add", "--code", "OTHER", "--name", "Other Line")
    assert other[0] == 0, other[2]
    other_id = json.loads(other[1])["id"]
    _limit(site, carrier_id, "200.00")
    _limit(site, other_id, "300.00")

    moves = _moves(site, "--carrier", other_id)

    assert [move["code"] for move in moves] == ["OTHER"]


def test_the_page_reads_the_decisions_too(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")

    status, out, err = cli(site, "report", "credit-moves", "--start", WINDOW[0], "--end", WINDOW[1])

    assert status == 0, err
    assert "ACME" in out
    assert "set" in out


def test_the_export_writes_one_line_per_move(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "200.00")
    target = tmp_path / "moves.csv"

    status, _out, err = cli(
        site,
        "report",
        "credit-moves",
        "--start",
        WINDOW[0],
        "--end",
        WINDOW[1],
        "--export",
        str(target),
    )

    assert status == 0, err
    lines = target.read_text().splitlines()
    assert lines[0] == ("changed_at,code,direction,previous_cents,new_cents,delta_cents,owed_cents")
    assert len(lines) == 2


def test_a_move_says_what_the_account_owed_when_it_was_taken(site: Path) -> None:
    """A ceiling lowered on an account already over it reads differently from one with room."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)

    _limit(site, carrier_id, "10.00")

    newest = _moves(site)[0]
    assert newest["owed_cents"] == 5000
    assert newest["already_over"] is True
