"""A draft is priced against the ceiling before it is written.

A bill that would pass the account's limit is refused at issue time, and the operator should
hear that while the period is still a preview rather than after writing the draft and pressing
issue. The preview reads the same credit_room rule every other surface uses.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import add_contract, add_door, book_attempt, cli, site_ids


def _unbilled_april_visit(site: Path) -> tuple[str, str]:
    """A facility and carrier with one completed visit in April, left unbilled."""

    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    status, out, err = book_attempt(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        start="2026-04-02T10:00:00",
        end="2026-04-02T11:00:00",
    )
    assert status == 0, err
    appointment_id = json.loads(out)["id"]
    for state in ("confirmed", "checked_in"):
        cli(site, "appointment", "advance", "--id", appointment_id, "--status", state)
    for kind, at in (
        ("arrival", "2026-04-02T10:00:00"),
        ("departure", "2026-04-03T12:00:00"),
    ):
        cli(
            site,
            "gate",
            "record",
            "--facility",
            facility_id,
            "--carrier",
            carrier_id,
            "--trailer",
            "TRL-1",
            "--kind",
            kind,
            "--at",
            at,
            "--appointment",
            appointment_id,
        )
    return facility_id, carrier_id


def _preview(site: Path, facility_id: str, carrier_id: str) -> dict[str, object]:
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
        "2026-04-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
        "--dry-run",
    )
    assert status == 0, err
    return json.loads(out)


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def test_a_preview_says_the_account_carries_no_limit(site: Path) -> None:
    facility_id, carrier_id = _unbilled_april_visit(site)

    plan = _preview(site, facility_id, carrier_id)

    assert plan["room_cents"] is None
    assert plan["would_pass_limit"] is False


def test_a_preview_inside_the_limit_says_so(site: Path) -> None:
    facility_id, carrier_id = _unbilled_april_visit(site)
    _limit(site, carrier_id, "1000.00")

    plan = _preview(site, facility_id, carrier_id)

    assert plan["would_pass_limit"] is False
    assert plan["room_cents"] == 100000


def test_a_preview_that_would_pass_the_limit_says_so(site: Path) -> None:
    facility_id, carrier_id = _unbilled_april_visit(site)
    _limit(site, carrier_id, "10.00")

    plan = _preview(site, facility_id, carrier_id)

    assert plan["would_pass_limit"] is True
    assert plan["room_cents"] == 1000


def test_the_preview_and_the_issue_agree(site: Path) -> None:
    """The preview must not promise an issue the command would then refuse."""

    facility_id, carrier_id = _unbilled_april_visit(site)
    _limit(site, carrier_id, "10.00")
    assert _preview(site, facility_id, carrier_id)["would_pass_limit"] is True

    status, out, _err = cli(
        site,
        "--json",
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2026-04-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
    )
    assert status == 0
    draft_id = json.loads(out)["id"]
    issued, _out, err = cli(site, "invoice", "issue", "--id", draft_id)

    assert issued != 0
    assert "limit" in err.lower()


def test_the_page_says_the_verdict_too(site: Path) -> None:
    facility_id, carrier_id = _unbilled_april_visit(site)
    _limit(site, carrier_id, "10.00")

    status, out, err = cli(
        site,
        "invoice",
        "draft",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--start",
        "2026-04-01T00:00:00",
        "--end",
        "2026-05-01T00:00:00",
        "--dry-run",
    )

    assert status == 0, err
    assert "would pass" in out
