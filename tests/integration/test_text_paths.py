"""The tables a person reads, and the files a command writes without being asked.

Most command tests check the JSON, because it is easier to assert on. The text
branch is what an operator actually sees, so each family is run once without
`--json` and the line that matters is looked for.
"""

from __future__ import annotations

from pathlib import Path

from tests.integration import cli_support as bayline_cli
from tests.support import payload

START = "2026-03-01T00:00:00"
END = "2026-04-01T00:00:00"


def test_the_invoice_tables_name_their_columns(site: Path) -> None:
    facility_id, _, invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(site, "invoice", "list", "--facility", facility_id)
    assert status == 0, err
    assert "NUMBER" in out
    assert "NORTH-2026-00001" in out

    status, out, err = bayline_cli.cli(site, "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert "DESCRIPTION" in out
    assert "subtotal" in out
    assert "total" in out


def test_the_money_tables_name_the_carrier_by_its_code(site: Path) -> None:
    """A person reading a table knows ACME; a script joins on the id.

    The tables are the human half of the reports, so they carry the code, and the
    JSON keeps the identifier. This is the test that says the two halves stayed
    apart.
    """

    facility_id, _, invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(site, "invoice", "list", "--facility", facility_id)
    assert status == 0, err
    assert "BALANCE" in out, "the list shows what is owed, not only what was billed"

    status, out, err = bayline_cli.cli(
        site, "report", "detention", "--facility", facility_id, "--start", START, "--end", END
    )
    assert status == 0, err
    assert "ACME" in out

    status, out, err = bayline_cli.cli(site, "--json", "invoice", "show", "--id", invoice_id)
    assert status == 0, err
    assert "outstanding_cents" in out


def test_an_invoice_page_goes_to_stdout_when_no_file_is_asked_for(site: Path) -> None:
    _, _, invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(site, "invoice", "document", "--id", invoice_id)

    assert status == 0, err
    assert "INVOICE NORTH-2026-00001" in out


def test_a_payment_says_what_is_left_in_plain_words(site: Path) -> None:
    _, _, invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(
        site, "invoice", "pay", "--id", invoice_id, "--amount", "10.00"
    )

    assert status == 0, err
    assert "outstanding $40.00" in out


def test_a_reminder_run_says_nothing_is_overdue(site: Path, tmp_path: Path) -> None:
    facility_id, _, _ = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(
        site,
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        "2026-03-10T00:00:00",
        "--out",
        str(tmp_path),
    )

    assert status == 0, err
    assert "nothing overdue" in out


def test_a_contract_and_a_shipment_read_as_tables(site: Path) -> None:
    facility_id, carrier_id = bayline_cli.site_ids(site)
    bayline_cli.add_contract(site, facility_id, carrier_id)

    status, out, err = bayline_cli.cli(site, "contract", "list", "--facility", facility_id)
    assert status == 0, err
    assert "STD" in out

    status, out, err = bayline_cli.cli(
        site,
        "shipment",
        "add",
        "--facility",
        facility_id,
        "--carrier",
        carrier_id,
        "--reference",
        "PO-1",
        "--direction",
        "inbound",
        "--trailer",
        "TRL-9",
    )
    assert status == 0, err
    assert "PO-1" in out


def test_the_schedule_and_the_gate_read_as_tables(site: Path) -> None:
    facility_id, _, appointment_id = bayline_cli.arrived_site(site)

    status, out, err = bayline_cli.cli(
        site, "appointment", "list", "--facility", facility_id, "--start", START, "--end", END
    )
    assert status == 0, err
    assert "TRL" in out or appointment_id[:8] in out

    status, out, err = bayline_cli.cli(
        site, "gate", "visits", "--facility", facility_id, "--start", START, "--end", END
    )
    assert status == 0, err
    assert "TRL-1" in out


def test_the_registry_reads_as_tables(site: Path) -> None:
    facility_id, _ = bayline_cli.site_ids(site)
    bayline_cli.add_carrier(site, code="ZZZ")

    for arguments in (
        ("facility", "list"),
        ("carrier", "list"),
        ("door", "list", "--facility", facility_id),
        ("audit", "recent", "--limit", "3"),
        ("health",),
        ("metrics",),
        ("db", "status"),
    ):
        status, out, err = bayline_cli.cli(site, *arguments)
        assert status == 0, (arguments, err)
        assert out


def test_a_reminder_dry_run_says_which_letters_would_go_out(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(
        site,
        "--json",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--dry-run",
    )

    assert status == 0, err
    preview = payload(out)
    assert preview["dry_run"] is True  # type: ignore[index]
    assert len(preview["letters"]) == 1  # type: ignore[index]
    letter = preview["letters"][0]  # type: ignore[index]
    assert letter["invoices"] == 1
    assert letter["total_cents"] > 0
    assert letter["oldest_days_late"] > 0
    assert letter["file"].endswith("-reminder-2027-03-01.txt")
    assert sorted(path.name for path in tmp_path.iterdir()) == ["site.db"]


def test_a_reminder_dry_run_writes_no_letter(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, _invoice_id = bayline_cli.billable_site(site)
    directory = tmp_path / "letters"

    status, out, err = bayline_cli.cli(
        site,
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--out",
        str(directory),
        "--dry-run",
    )

    assert status == 0, err
    assert "would write 1 letter(s); nothing written" in out
    assert not directory.exists()


def test_one_letter_can_be_read_before_it_is_sent(site: Path) -> None:
    facility_id, carrier_id, _invoice_id = bayline_cli.billable_site(site)

    status, out, err = bayline_cli.cli(
        site,
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--carrier",
        carrier_id,
        "--show",
    )

    assert status == 0, err
    assert "OVERDUE BALANCE" in out
    assert "NORTH-2026-00001" in out


def test_showing_a_letter_needs_to_say_whose(site: Path) -> None:
    facility_id, _carrier_id, _invoice_id = bayline_cli.billable_site(site)

    status, _out, err = bayline_cli.cli(
        site,
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        "2027-03-01T00:00:00",
        "--show",
    )

    assert status != 0
    assert "give --carrier with --show" in err
