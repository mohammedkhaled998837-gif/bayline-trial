"""`invoice write-off`: the command an operator records a dead debt with.

The rule lives in the domain and the balance sum in the service; this walks the command,
because the amount the operator typed has to reach the stored row and the balance the
invoice page shows afterwards.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import billable_site, cli


def test_the_command_writes_off_part_of_a_bill(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "carrier dissolved",
    )

    assert status == 0, err
    written = json.loads(out)
    assert written["amount_cents"] == 2000

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)

    assert status == 0, err
    assert json.loads(out)["outstanding_cents"] == 3000


def test_a_write_off_above_the_balance_is_refused_by_the_command(site: Path) -> None:
    _facility_id, _carrier_id, invoice_id = billable_site(site)

    status, _, err = cli(
        site,
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "90.00",
        "--reason",
        "gone",
    )

    assert status == 1
    assert "left to write off" in err


def test_the_close_says_what_the_month_gave_up_on(site: Path, tmp_path: Path) -> None:
    """The cover of a close is the month's record, so a write-off appears on it."""

    facility_id, _carrier_id, invoice_id = billable_site(site)
    status, _, err = cli(
        site,
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "carrier dissolved",
    )
    assert status == 0, err

    target = tmp_path / "close"
    status, out, err = cli(
        site,
        "--json",
        "report",
        "close",
        "--facility",
        facility_id,
        "--month",
        "2026-12",
        "--out",
        str(target),
    )

    assert status == 0, err
    assert json.loads(out)["written_off_cents"] == 2000
    assert "Written off in the month" in (target / "cover.txt").read_text(encoding="utf-8")


def test_the_group_reads_its_losses_per_site(site: Path) -> None:
    """A group reads what it gave up on the way it reads its tax: one row per site."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    cli(
        site,
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "carrier dissolved",
    )

    status, out, err = cli(
        site,
        "--json",
        "report",
        "write-offs",
        "--all-sites",
        "--start",
        "2026-12-01T00:00:00",
        "--end",
        "2027-01-01T00:00:00",
    )

    assert status == 0, err
    rows = json.loads(out)
    assert len(rows) == 1
    assert rows[0]["write_offs"] == 1
    assert rows[0]["amount_cents"] == 2000


def test_the_command_puts_a_written_off_debt_back(site: Path) -> None:
    """The reversal is a command an operator can reach, not only a service."""

    _facility_id, _carrier_id, invoice_id = billable_site(site)
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "write-off",
        "--id",
        invoice_id,
        "--amount",
        "20.00",
        "--reason",
        "carrier dissolved",
    )
    assert status == 0, err
    write_off_id = json.loads(out)["id"]

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "write-off-reverse",
        "--id",
        write_off_id,
        "--reason",
        "carrier paid after all",
    )

    assert status == 0, err
    assert json.loads(out)["amount_cents"] == 2000

    status, out, err = cli(site, "--json", "invoice", "show", "--id", invoice_id)

    assert status == 0, err
    assert json.loads(out)["outstanding_cents"] == 5000
