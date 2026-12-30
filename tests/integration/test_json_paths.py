"""The machine-readable side of the commands.

Every command can print JSON for a script, and most of those branches were only
ever exercised by hand. Each test here runs a family of commands in `--json` mode
and checks that the payload parses and carries the field the caller would read.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration import cli_support as bayline_cli
from tests.integration.cli_support import (
    add_carrier,
    add_contract,
    add_credit,
    add_door,
    arrived_site,
    billable_site,
    book,
    cli,
    site_ids,
)
from tests.support import payload

START = "2026-03-01T00:00:00"
END = "2026-04-01T00:00:00"


def json_cli(site: Path, *arguments: str) -> object:
    status, out, err = cli(site, "--json", *arguments)
    assert status == 0, err
    return payload(out)


def test_the_registry_answers_in_json(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)

    assert json_cli(site, "facility", "show", "--id", facility_id)["code"] == "NORTH"
    assert (
        json_cli(site, "facility", "update", "--id", facility_id, "--name", "North Two")["name"]
        == "North Two"
    )
    assert (
        json_cli(site, "carrier", "update", "--id", carrier_id, "--name", "Acme Two")["name"]
        == "Acme Two"
    )
    assert json_cli(site, "carrier", "deactivate", "--id", carrier_id)["status"] == "inactive"
    assert json_cli(site, "carrier", "activate", "--id", carrier_id)["status"] == "active"
    assert json_cli(site, "door", "close", "--id", door_id)["status"] == "out_of_service"
    assert json_cli(site, "door", "open", "--id", door_id)["status"] == "active"
    assert [door["code"] for door in json_cli(site, "door", "list", "--facility", facility_id)] == [
        "DOCK-1"
    ]
    assert json_cli(site, "facility", "hours", "show", "--id", facility_id) == []
    assert json_cli(
        site, "facility", "hours", "set", "--id", facility_id, "--window", "1=06:00-18:00"
    )


def test_the_booking_family_answers_in_json(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)
    add_contract(site, facility_id, carrier_id)
    appointment_id = book(site, facility_id, carrier_id, door_id=door_id)

    moved = json_cli(
        site,
        "appointment",
        "move",
        "--id",
        appointment_id,
        "--start",
        "2026-03-02T13:00:00",
        "--end",
        "2026-03-02T14:00:00",
    )
    assert moved["id"] == appointment_id
    assert (
        json_cli(site, "appointment", "advance", "--id", appointment_id, "--status", "confirmed")[
            "status"
        ]
        == "confirmed"
    )
    assert json_cli(
        site, "appointment", "list", "--facility", facility_id, "--start", START, "--end", END
    )
    assert json_cli(
        site,
        "appointment",
        "slots",
        "--facility",
        facility_id,
        "--date",
        "2026-03-03",
        "--duration",
        "60",
        "--as-of",
        START,
    )


def test_templates_answer_in_json(site: Path) -> None:
    facility_id, carrier_id = site_ids(site)
    door_id = add_door(site, facility_id)

    template = json.loads(
        bayline_cli.add_template(site, facility_id, carrier_id, door_id=door_id, as_json=True)[1]
    )
    assert template["weekday"] == 1
    assert [row["id"] for row in json_cli(site, "template", "list", "--facility", facility_id)] == [
        template["id"]
    ]
    assert json_cli(
        site, "template", "apply", "--facility", facility_id, "--week-start", "2026-03-02"
    )
    assert json_cli(site, "template", "retire", "--id", template["id"])["status"] == "retired"


def test_the_money_family_answers_in_json(site: Path) -> None:
    facility_id, _, invoice_id = billable_site(site)

    assert json_cli(site, "invoice", "show", "--id", invoice_id)["lines"]
    assert json_cli(site, "invoice", "list", "--facility", facility_id)
    credit = add_credit(site, invoice_id, "5.00", reason="late door")
    assert credit["amount_cents"] == 500
    assert json_cli(site, "credit", "list", "--facility", facility_id)
    assert json_cli(site, "credit", "for-invoice", "--invoice", invoice_id)

    dispute = json_cli(site, "dispute", "open", "--invoice", invoice_id, "--reason", "wrong rate")
    assert json_cli(site, "dispute", "list", "--invoice", invoice_id)
    assert json_cli(site, "dispute", "pending")
    assert json_cli(site, "dispute", "reject", "--id", dispute["id"], "--note", "rate is right")
    paid = json_cli(site, "invoice", "pay", "--id", invoice_id, "--amount", "1.00")
    assert paid["status"] == "issued"
    assert paid["outstanding_cents"] == 4400
    status, out, _ = cli(site, "--json", "invoice", "void", "--id", invoice_id)
    assert status == 1
    assert json.loads(out)["code"] == "E_CONFLICT"


def test_the_reports_answer_in_json(site: Path) -> None:
    """Every report over a period answers with a list or an object, never with prose."""

    facility_id, carrier_id, _ = billable_site(site)
    window = ("--facility", facility_id, "--start", START, "--end", END)

    for report in ("utilization", "dwell", "detention", "scorecard"):
        rows = json_cli(site, "report", report, *window)
        assert isinstance(rows, list)
    assert [row["carrier_id"] for row in json_cli(site, "report", "dwell", *window)] == [carrier_id]
    assert json_cli(site, "report", "aging", "--facility", facility_id, "--as-of", END)
    assert json_cli(
        site, "report", "statement", "--carrier", carrier_id, "--start", START, "--end", END
    )
    assert json_cli(site, "report", "portfolio", "--as-of", END)[0]["code"] == "NORTH"
    assert json_cli(site, "report", "digest", "--as-of", END)["sites"]


def test_the_machine_readable_commands_answer_in_json(site: Path, tmp_path: Path) -> None:
    """Metrics, the audit trail, an export and a listing: the non-report half."""

    facility_id, _, _ = billable_site(site)
    target = tmp_path / "carriers.csv"

    assert json_cli(site, "metrics")
    status, prometheus, err = cli(site, "metrics", "--prometheus")
    assert status == 0, err
    assert "bayline_" in prometheus
    assert json_cli(site, "audit", "recent", "--limit", "5")
    status, _, err = cli(site, "export", "carriers", "--out", str(target))
    assert status == 0, err
    assert "ACME" in target.read_text(encoding="utf-8")
    assert json_cli(site, "carrier", "list")
    assert facility_id


def test_the_gate_answers_in_json(site: Path) -> None:
    facility_id, _, _ = arrived_site(site)

    exposure = json_cli(site, "report", "exposure", "--facility", facility_id, "--as-of", END)
    assert exposure[0]["trailer_number"] == "TRL-1"
    assert json_cli(
        site, "gate", "events", "--facility", facility_id, "--start", START, "--end", END
    )
    assert json_cli(
        site, "gate", "visits", "--facility", facility_id, "--start", START, "--end", END
    )
    assert json_cli(site, "health")
    assert json_cli(site, "db", "status")
    assert json_cli(site, "audit", "entity", "--type", "facility", "--id", facility_id)
    assert add_carrier(site, code="ZZZ")


def test_the_scorecard_table_shows_the_kept_share_the_json_reports(site: Path) -> None:
    """The table carries the share as well, and it is the same number as the JSON."""

    facility_id, _, _ = billable_site(site)
    window = ("--facility", facility_id, "--start", START, "--end", END)

    rows = json_cli(site, "report", "scorecard", *window)
    status, out, err = cli(site, "report", "scorecard", *window)
    assert status == 0, err
    assert out.splitlines()[0].split() == [
        "CARRIER",
        "BOOKED",
        "KEPT",
        "KEPT",
        "%",
        "CANCELLED",
        "NO-SHOW",
        "LATE",
        "AVG",
        "LATE",
        "MIN",
    ]
    share = rows[0]["completion_basis_points"]
    assert isinstance(share, int)
    tenths = (share + 5) // 10
    assert f"{tenths // 10}.{tenths % 10}%" in out.splitlines()[2]


def test_the_scorecard_page_carries_the_grace_it_measured_with(site: Path, tmp_path: Path) -> None:
    facility_id, carrier_id, _ = billable_site(site)
    target = tmp_path / "scorecard.txt"

    status, out, err = cli(
        site,
        "report",
        "scorecard",
        "--facility",
        facility_id,
        "--start",
        START,
        "--end",
        END,
        "--grace",
        "10",
        "--out",
        str(target),
    )
    assert status == 0, err
    page = target.read_text(encoding="utf-8")
    assert "CARRIER SCORECARD" in page
    assert "On time within" in page
    assert "10 minutes of the booked start" in page
    assert carrier_id in page
    assert "wrote the scorecard" in out
