"""`carrier limits`: the moves a carrier's credit limit has been through.

The carrier row holds one number, and one number cannot say whether the site tightened an
account or loosened it. Each move is kept with the figure it replaced, so a credit review can
read the decision rather than diff snapshots. Removing a limit and lowering it to zero read
the same on the carrier row; the history is the only place that keeps them apart.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def _set(site: Path, carrier_id: str, limit: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", limit
    )
    assert status == 0, err


def _history(site: Path, carrier_id: str) -> list[dict[str, object]]:
    status, out, err = cli(site, "--json", "carrier", "limits", "--id", carrier_id)
    assert status == 0, err
    return json.loads(out)


def test_a_carrier_with_no_limit_has_no_history(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    assert _history(site, carrier_id) == []


def test_setting_a_limit_for_the_first_time_is_one_move(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    _set(site, carrier_id, "200.00")

    moves = _history(site, carrier_id)
    assert len(moves) == 1
    assert moves[0]["previous_cents"] == 0
    assert moves[0]["new_cents"] == 20000
    assert moves[0]["direction"] == "set"


def test_raising_a_limit_says_how_much_room_it_added(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "200.00")

    _set(site, carrier_id, "500.00")

    moves = _history(site, carrier_id)
    assert moves[0]["direction"] == "raised"
    assert moves[0]["delta_cents"] == 30000


def test_lowering_a_limit_says_how_much_room_it_took_away(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "500.00")

    _set(site, carrier_id, "200.00")

    moves = _history(site, carrier_id)
    assert moves[0]["direction"] == "lowered"
    assert moves[0]["delta_cents"] == -30000


def test_removing_a_limit_is_not_the_same_move_as_lowering_it_to_zero(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "200.00")

    _set(site, carrier_id, "0")

    moves = _history(site, carrier_id)
    assert moves[0]["direction"] == "removed"
    assert moves[0]["new_cents"] == 0


def test_setting_the_same_limit_again_is_not_a_move(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "200.00")

    _set(site, carrier_id, "200.00")

    assert len(_history(site, carrier_id)) == 1


def test_the_history_reads_newest_first(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "100.00")
    _set(site, carrier_id, "200.00")
    _set(site, carrier_id, "300.00")

    moves = _history(site, carrier_id)

    assert [move["new_cents"] for move in moves] == [30000, 20000, 10000]


def test_the_carrier_row_still_carries_the_latest_limit(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "100.00")
    _set(site, carrier_id, "300.00")

    _status, out, _err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert json.loads(out)["credit_limit_cents"] == 30000


def test_the_history_reads_on_the_page_too(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "100.00")
    _set(site, carrier_id, "0")

    status, out, err = cli(site, "carrier", "limits", "--id", carrier_id)

    assert status == 0, err
    assert "removed" in out
    assert "none" in out


def test_a_carrier_that_does_not_exist_is_refused(site: Path) -> None:
    status, _out, err = cli(site, "carrier", "limits", "--id", "car-nope")

    assert status != 0
    assert "does not exist" in err


def test_the_account_page_says_when_the_ceiling_it_prints_was_decided(site: Path) -> None:
    """A limit with no date beside it reads as if it had always been there."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "200.00")

    status, out, err = cli(site, "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert "limit since" in out
    assert "(set)" in out


def test_an_account_with_no_ceiling_says_nothing_about_when_it_was_decided(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(site, "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert "no change recorded" not in out


def test_a_move_says_what_the_account_owed_when_it_was_taken(site: Path) -> None:
    """A ceiling lowered on an account already over it is a different decision from one
    taken on an account with room."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "200.00")

    moves = _history(site, carrier_id)

    assert moves[0]["owed_cents"] == 5000
    assert moves[0]["already_over"] is False


def test_a_ceiling_set_below_the_balance_reads_as_already_over(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    _set(site, carrier_id, "10.00")

    moves = _history(site, carrier_id)
    assert moves[0]["owed_cents"] == 5000
    assert moves[0]["already_over"] is True


def test_the_page_marks_a_decision_taken_on_an_account_already_over(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _set(site, carrier_id, "10.00")

    status, out, err = cli(site, "carrier", "limits", "--id", carrier_id)

    assert status == 0, err
    assert "over" in out
    assert "50.00" in out
