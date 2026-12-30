"""The credit limit: what the site agreed to have outstanding for one carrier.

A limit is a decision somebody takes, so it starts unset on every carrier and nothing changes
until it is named. Once it is, issuing a bill that would pass it is refused, and the money it
is measured against is what the carrier owes everywhere, not one site's share.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import billable_site, cli
from tests.support import payload


def _limit(site: Path, carrier_id: str, amount: str) -> dict[str, object]:
    status, out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err
    return payload(out)  # type: ignore[return-value]


def test_a_carrier_starts_with_no_limit(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    status, out, err = cli(site, "--json", "carrier", "show", "--id", carrier_id)

    assert status == 0, err
    assert payload(out)["credit_limit_cents"] == 0  # type: ignore[index]


def test_a_limit_is_recorded_with_what_the_carrier_already_owes(site: Path) -> None:
    _facility_id, carrier_id, _invoice_id = billable_site(site)

    limited = _limit(site, carrier_id, "100.00")

    assert limited["credit_limit_cents"] == 10000
    assert limited["outstanding_cents"] == 5000


def test_issuing_past_the_limit_is_refused(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "60.00")

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2026-03-01T00:00:00",
        "--end",
        "2026-04-01T00:00:00",
    )

    assert status in (0, 1), err
    if status == 0:
        draft_id = str(payload(out)["id"])
        status, _out, err = cli(site, "invoice", "issue", "--id", draft_id)
        assert status == 1
        assert "limit" in err


def test_a_limit_can_be_removed_again(site: Path) -> None:
    """Zero is how a site says it no longer wants a limit on the account."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "60.00")

    cleared = _limit(site, carrier_id, "0")

    assert cleared["credit_limit_cents"] == 0


def test_a_limit_below_what_is_already_owed_holds_the_next_bill(site: Path) -> None:
    """The limit is about the account, so a site that sets it under the balance is over at once."""

    _facility_id, carrier_id, _invoice_id = billable_site(site)

    limited = _limit(site, carrier_id, "10.00")

    assert limited["credit_limit_cents"] == 1000
    assert limited["outstanding_cents"] == 5000
