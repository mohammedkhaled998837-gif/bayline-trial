"""`report credit-limits`: the limit, the balance and the room, one row per account.

The limit is one decision about one account, so the row is the account: what the site agreed
to carry, what it is carrying today across every yard, and how much room is left. A carrier
past its limit is the row that starts the conversation.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_carrier, billable_site, cli


def _rows(site: Path, *extra: str) -> list[dict[str, object]]:
    status, out, err = cli(site, "--json", "report", "credit-limits", *extra)
    assert status == 0, err
    return json.loads(out)


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(site, "carrier", "set-limit", "--id", carrier_id, "--limit", amount)
    assert status == 0, err


def test_a_carrier_with_no_limit_still_shows_what_it_owes(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    rows = _rows(site)

    assert rows[0]["carrier_id"] == carrier_id
    assert rows[0]["credit_limit_cents"] == 0
    assert rows[0]["outstanding_cents"] == 5000
    assert rows[0]["room_cents"] is None


def test_the_room_is_what_the_limit_leaves(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "100.00")

    rows = _rows(site)

    assert rows[0]["credit_limit_cents"] == 10000
    assert rows[0]["room_cents"] == 5000
    assert rows[0]["over"] is False


def test_a_limit_under_the_balance_is_named_as_over(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    rows = _rows(site)
    over = _rows(site, "--over-only")

    assert rows[0]["over"] is True
    assert [row["carrier_id"] for row in over] == [carrier_id]


def test_a_carrier_with_neither_a_limit_nor_a_bill_is_not_a_row(site: Path) -> None:
    _facility_id, _carrier_id, _invoice_id = billable_site(site)
    add_carrier(site, code="QUIET")

    rows = _rows(site)

    assert [row["code"] for row in rows] == ["ACME"]


def test_the_reading_can_be_exported(site: Path, tmp_path: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "100.00")
    target = tmp_path / "credit.csv"

    status, _out, err = cli(site, "report", "credit-limits", "--export", str(target))

    assert status == 0, err
    lines = target.read_text().splitlines()
    assert lines[0] == "code,credit_limit_cents,outstanding_cents,room_cents,over"
    assert lines[1] == "ACME,10000,5000,5000,no"


def test_the_report_and_the_account_page_agree_on_a_carrier_past_its_limit(site: Path) -> None:
    """Both surfaces answer the same question, so a carrier cannot read as full on one."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    cli(site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", "10.00")

    _status, report_out, _err = cli(site, "--json", "report", "credit-limits")
    _status, account_out, _err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    row = json.loads(report_out)[0]
    account = json.loads(account_out)
    assert row["room_cents"] == account["credit_room_cents"]
    assert row["over"] is True
