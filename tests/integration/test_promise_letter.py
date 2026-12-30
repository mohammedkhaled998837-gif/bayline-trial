"""A promise holds the letter back, until the day it named has passed.

The site said it would wait, so the letter must not say otherwise: this walks the command
that writes the letters, with a promise in front of one bill and then behind it.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from tests.integration.cli_support import billable_site, cli, remind

LATE = "2027-06-01T00:00:00"


def _promise(site: Path, invoice_id: str, *, promised_for: str) -> str:
    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "promise",
        "--id",
        invoice_id,
        "--amount",
        "50.00",
        "--for",
        promised_for,
    )
    assert status == 0, err
    return str(json.loads(out)["id"])


def test_a_promise_for_a_day_ahead_holds_the_letter_back(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id, promised_for="2027-06-20")

    letters_dir = tmp_path / "letters"

    status, out, err = remind(site, facility_id, LATE, out=letters_dir, as_json=True)

    assert status == 0, err
    assert json.loads(out)["letters"] == []
    assert not letters_dir.exists() or list(letters_dir.iterdir()) == []


def test_the_letter_goes_out_once_the_promised_day_has_passed(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id, promised_for="2027-05-20")

    status, out, err = remind(site, facility_id, LATE, out=tmp_path, as_json=True)

    assert status == 0, err
    letters = json.loads(out)["letters"]
    assert len(letters) == 1
    assert letters[0]["total_cents"] == 5000


def test_a_broken_promise_does_not_hold_the_letter_back(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    promise_id = _promise(site, invoice_id, promised_for="2027-06-20")
    status, _out, err = cli(
        site, "invoice", "promise-break", "--id", promise_id, "--reason", "paid half instead"
    )
    assert status == 0, err

    status, out, err = remind(site, facility_id, LATE, out=tmp_path, as_json=True)

    assert status == 0, err
    assert len(json.loads(out)["letters"]) == 1


def test_ignore_promises_chases_the_bill_anyway(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id, promised_for="2027-06-20")

    status, out, err = cli(
        site,
        "--json",
        "invoice",
        "remind",
        "--facility",
        facility_id,
        "--as-of",
        LATE,
        "--out",
        str(tmp_path),
        "--ignore-promises",
    )

    assert status == 0, err
    assert len(json.loads(out)["letters"]) == 1


def test_a_promise_for_the_letter_day_itself_still_holds(site: Path, tmp_path: Path) -> None:
    facility_id, _carrier_id, invoice_id = billable_site(site)
    _promise(site, invoice_id, promised_for=date(2027, 6, 1).isoformat())

    status, out, err = remind(site, facility_id, LATE, out=tmp_path, as_json=True)

    assert status == 0, err
    assert json.loads(out)["letters"] == []
