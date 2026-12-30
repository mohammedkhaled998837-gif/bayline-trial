"""The issue preview: what issuing a draft would leave due, before it goes out.

Issuing is the moment a bill becomes something the carrier owes, and the credit limit is
checked right there. An operator about to press it wants the two numbers that decide it -
what the bill is and what the carrier already owes - without having to find them by hand,
and without the preview promising an issue the command would then refuse.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration.cli_support import (
    add_door,
    billable_site,
    book_attempt,
    cli,
    record_gate,
)
from tests.support import payload


def _april_visit(site: Path, facility_id: str, carrier_id: str) -> None:
    """A second, completed visit in April, left unbilled."""

    door_id = add_door(site, facility_id, code="DOCK-2")
    status, out, err = book_attempt(
        site,
        facility_id,
        carrier_id,
        door_id=door_id,
        start="2026-04-02T10:00:00",
        end="2026-04-02T11:00:00",
    )
    assert status == 0, err
    appointment_id = str(payload(out)["id"])  # type: ignore[index]
    for status in ("confirmed", "checked_in"):
        cli(site, "appointment", "advance", "--id", appointment_id, "--status", status)
    for kind, at in (
        ("arrival", "2026-04-02T10:00:00"),
        ("departure", "2026-04-03T12:00:00"),
    ):
        record_gate(site, facility_id, carrier_id, kind=kind, at=at, appointment_id=appointment_id)


def _draft(site: Path, facility_id: str, carrier_id: str) -> str:
    _april_visit(site, facility_id, carrier_id)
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
    )
    assert status == 0, err
    return str(payload(out)["id"])  # type: ignore[index]


def _limit(site: Path, carrier_id: str, amount: str) -> None:
    status, _out, err = cli(
        site, "--json", "carrier", "set-limit", "--id", carrier_id, "--limit", amount
    )
    assert status == 0, err


def test_the_preview_says_what_the_bill_is_and_when_it_falls_due(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    draft = _draft(site, facility_id, carrier_id)

    status, out, err = cli(site, "--json", "invoice", "issue", "--id", draft, "--dry-run")

    assert status == 0, err
    plan = payload(out)  # type: ignore[assignment]
    assert plan["dry_run"] is True
    assert plan["total_cents"] > 0
    assert plan["due_at"] is not None


def test_the_preview_leaves_the_draft_a_draft(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    draft = _draft(site, facility_id, carrier_id)

    cli(site, "--json", "invoice", "issue", "--id", draft, "--dry-run")
    status, out, err = cli(site, "--json", "invoice", "show", "--id", draft)

    assert status == 0, err
    assert payload(out)["status"] == "draft"  # type: ignore[index]


def test_the_preview_says_a_bill_would_pass_the_limit(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "60.00")
    draft = _draft(site, facility_id, carrier_id)

    status, out, err = cli(site, "--json", "invoice", "issue", "--id", draft, "--dry-run")

    assert status == 0, err
    plan = payload(out)  # type: ignore[assignment]
    assert plan["over_limit"] is True
    assert plan["owed_cents"] + plan["total_cents"] > plan["limit_cents"]


def test_the_preview_agrees_with_the_refusal_it_predicts(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "60.00")
    draft = _draft(site, facility_id, carrier_id)

    _status, out, _err = cli(site, "--json", "invoice", "issue", "--id", draft, "--dry-run")
    assert payload(out)["over_limit"] is True  # type: ignore[index]
    status, _out, err = cli(site, "invoice", "issue", "--id", draft)

    assert status != 0
    assert "limit" in err.lower()


def test_the_preview_says_a_bill_inside_the_limit_would_go_out(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "1000.00")
    draft = _draft(site, facility_id, carrier_id)

    status, out, err = cli(site, "--json", "invoice", "issue", "--id", draft, "--dry-run")

    assert status == 0, err
    plan = payload(out)  # type: ignore[assignment]
    assert plan["over_limit"] is False
    assert plan["limit_cents"] == 100000


def test_the_preview_honours_the_term_the_issue_would_use(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    draft = _draft(site, facility_id, carrier_id)

    _status, short_out, _err = cli(
        site, "--json", "invoice", "issue", "--id", draft, "--dry-run", "--term", "7"
    )
    _status, long_out, _err = cli(
        site, "--json", "invoice", "issue", "--id", draft, "--dry-run", "--term", "45"
    )

    assert payload(short_out)["due_at"] < payload(long_out)["due_at"]  # type: ignore[index]


def test_the_preview_reads_on_the_page_too(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = billable_site(site)
    _limit(site, carrier_id, "60.00")
    draft = _draft(site, facility_id, carrier_id)

    status, out, err = cli(site, "invoice", "issue", "--id", draft, "--dry-run")

    assert status == 0, err
    assert "would issue" in out
    assert "limit" in out
