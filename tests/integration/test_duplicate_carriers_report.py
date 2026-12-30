"""Carrier accounts that share an email or an SCAC are usually one company entered twice.

The cost is quiet: the money splits across two statements, and the detention on one
account never meets the terms on the other. The report names the shared detail and the
accounts behind it.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import cli


def carrier(site: Path, code: str, *, email: str | None = None, scac: str | None = None) -> None:
    """Register a carrier with the contact details the report reads."""

    arguments = ["carrier", "add", "--code", code, "--name", code]
    if email is not None:
        arguments += ["--email", email]
    if scac is not None:
        arguments += ["--scac", scac]
    status, _, err = cli(site, *arguments)
    assert status == 0, err


def duplicates(site: Path) -> list[dict[str, object]]:
    """The duplicates report as JSON."""

    status, out, err = cli(site, "--json", "report", "duplicates")
    assert status == 0, err
    return json.loads(out)


def test_two_accounts_sharing_an_email_are_listed(site: Path) -> None:
    carrier(site, "ACME", email="desk@acme.example")
    carrier(site, "ACME-LOG", email="Desk@Acme.Example")

    (row,) = duplicates(site)

    assert row["field"] == "email"
    assert row["value"] == "desk@acme.example"
    assert row["carrier_codes"] == ["ACME", "ACME-LOG"]


def test_accounts_with_nothing_in_common_are_left_off(site: Path) -> None:
    carrier(site, "ACME", email="desk@acme.example")
    carrier(site, "OTHER", email="desk@other.example")

    assert duplicates(site) == []


def test_two_accounts_sharing_an_scac_are_listed(site: Path) -> None:
    carrier(site, "ACME", scac="ACME")
    carrier(site, "ACME-2", scac="acme")

    rows = duplicates(site)

    assert [(row["field"], row["carrier_codes"]) for row in rows] == [("scac", ["ACME", "ACME-2"])]
