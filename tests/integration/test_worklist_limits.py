"""An account past its credit limit on the morning list.

The limit is a decision the site took, so an account that has passed it is not a chase call:
the money is not late because nobody asked, it is late because the site kept billing past what
it said it would carry. The row names the oldest bill still waiting on that decision, and it
sits before the plain late bills because a decision is owed before a reminder is sent.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli

AS_OF = "2027-06-01T00:00:00"


def _list(site: Path, facility_id: str, *extra: str) -> list[dict[str, object]]:
    status, out, err = cli(
        site, "--json", "report", "worklist", "--facility", facility_id, "--as-of", AS_OF, *extra
    )
    assert status == 0, err
    return json.loads(out)


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(site, "carrier", "set-limit", "--id", carrier_id, "--limit", amount)
    assert status == 0, err


def test_an_account_over_its_limit_is_a_row_of_its_own(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    items = _list(site, facility_id)

    kinds = [item["kind"] for item in items]
    assert kinds[0] == "limit"
    assert "chase" not in kinds
    assert items[0]["note"] == "$40.00 past its $10.00 limit"
    assert items[0]["amount_cents"] == 5000


def test_a_limit_that_covers_the_balance_leaves_the_plain_late_bill(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "500.00")

    items = _list(site, facility_id)

    assert [item["kind"] for item in items] == ["chase"]


def test_the_limit_row_can_be_asked_for_on_its_own(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")

    assert [item["kind"] for item in _list(site, facility_id, "--kind", "limit")] == ["limit"]
    assert _list(site, facility_id, "--kind", "chase") == []


def test_the_page_gives_the_limit_rows_their_own_block(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "10.00")
    target = tmp_path / "calls.txt"

    status, _out, err = cli(
        site,
        "report",
        "worklist",
        "--facility",
        facility_id,
        "--as-of",
        AS_OF,
        "--out",
        str(target),
    )

    assert status == 0, err
    page = target.read_text()
    assert "Accounts past their limit" in page
    assert "Bills that are late" not in page
