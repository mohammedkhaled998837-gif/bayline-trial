"""Every documented command, run once with the least it needs, and asked for an answer.

The other CLI tests call the commands they know about. This one reads the parser
itself, builds the smallest legal argument list for every command it finds, runs
them all against one seeded site, and requires an answer: an exit status and
something said, either a result or a refusal. An internal error is a failure here,
because it means a documented command cannot answer at all - which is exactly the
kind of breakage a hand-written list of tests stops noticing.
"""

from __future__ import annotations

import argparse
import io
import json
from pathlib import Path

import pytest
from tests.support import MOMENT, billed_invoice, build_site

from bayline.cli.app import build_parser, main
from bayline.services.credits import (
    issue_credit_note,
)
from bayline.services.payments import allocate_payment, receive_payment
from bayline.store.db import Database
from bayline.store.migrations import apply_pending

# What a required option is given when the sweep builds its argument list. The
# values only have to be well formed: a refusal is an answer, a crash is not.
PLACEHOLDERS: dict[str, str] = {
    "amount": "1.00",
    "as_of": "2026-03-31T00:00:00",
    "code": "SWEEP",
    "credit": "1.00",
    "days": "7",
    "duration": "60",
    "end": "2026-03-31T00:00:00",
    "file": "sweep.csv",
    "keep": "1",
    "kind": "live",
    "trailer_limit_ft": "53",
    "limit": "5",
    "name": "Sweep",
    "note": "sweep",
    "out": "sweep.txt",
    "path": "sweep.db",
    "reason": "sweep",
    "reference": "SWEEP-1",
    "scac": "SWEP",
    "start": "2026-03-01T00:00:00",
    "timezone": "Africa/Cairo",
    "trailer": "TRL-1",
    "weekday": "1",
}


def command_paths(
    parser: argparse.ArgumentParser, prefix: tuple[str, ...] = ()
) -> list[tuple[tuple[str, ...], argparse.ArgumentParser]]:
    """Every command the parser offers, with the subparser that defines it."""

    found: list[tuple[tuple[str, ...], argparse.ArgumentParser]] = []
    for action in parser._actions:
        if not isinstance(action, argparse._SubParsersAction):
            continue
        for name, subparser in action.choices.items():
            path = (*prefix, name)
            found.append((path, subparser))
            found.extend(command_paths(subparser, path))
    return found


def required_actions(parser: argparse.ArgumentParser) -> list[argparse.Action]:
    """The options this subparser insists on, with the rules the parser gives them."""

    return [action for action in parser._actions if action.required and action.option_strings]


PATH_DESTS = {"out", "file", "dir", "path", "to", "directory", "target", "source"}


def value_for(action: argparse.Action, ids: dict[str, str], directory: Path | None = None) -> str:
    """The least a required option can be given: a real id, or a well-formed guess.

    An option that names a place to write goes inside ``directory``. Without that
    rule the fallback value - the string "1" - becomes a file in whatever
    directory the test happens to be running from, which is how a CSV of invoices
    called "1" once landed in the repository root.
    """

    dest = (action.dest or "").replace("-", "_")
    if action.choices:
        return str(sorted(str(choice) for choice in action.choices)[0])
    if dest in ids:
        return ids[dest]
    if directory is not None and (dest in PATH_DESTS or dest.endswith(("_path", "_file", "_dir"))):
        return str(directory / dest)
    return PLACEHOLDERS.get(dest, "1")


def argv_for(
    path: tuple[str, ...],
    parser: argparse.ArgumentParser,
    ids: dict[str, str],
    directory: Path | None = None,
) -> list[str]:
    """The least a command can be given and still run."""

    words = list(path)
    for action in required_actions(parser):
        words += [action.option_strings[0], value_for(action, ids, directory)]
    return words


@pytest.fixture()
def seeded(tmp_path: Path) -> tuple[Path, dict[str, str]]:
    """A site on disk with an invoice, a credit note and a receipt, and its ids.

    The site is a file rather than an in-memory database because the sweep starts
    the program the way an operator does, with `--db`, and an in-memory database is
    invisible to that.
    """

    database_path = tmp_path / "site.db"
    with Database.open(database_path) as database:
        apply_pending(database)
        site = build_site(database, MOMENT)
        invoice = billed_invoice(database, site, MOMENT)
        issue_credit_note(
            database, invoice.id, amount="5.00", reason="sweep", actor="amira", moment=MOMENT
        )
        receipt = receive_payment(
            database,
            invoice.id,
            amount="20.00",
            reference="SWEEP-1",
            actor="amira",
            moment=MOMENT,
        )
        allocate_payment(
            database, receipt.id, invoice.id, amount="10.00", actor="amira", moment=MOMENT
        )
        ids = {
            "facility": site["facility"],
            "carrier": site["carrier"],
            "door": site["door"],
            "invoice": invoice.id,
            "id": invoice.id,
        }
    return database_path, ids


def sweep_argv(
    path: tuple[str, ...],
    subparser: argparse.ArgumentParser,
    ids: dict[str, str],
    database_path: Path,
    tmp_path: Path,
    **overrides: str,
) -> list[str]:
    """The words one swept command is run with: the database, then its options."""

    values = {**ids, "path": str(tmp_path / "sweep.db"), **overrides}
    return ["--db", str(database_path), *argv_for(path, subparser, values, tmp_path)]


def test_every_command_answers_instead_of_crashing(
    seeded: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    database_path, ids = seeded
    parser = build_parser()
    commands = command_paths(parser)
    assert len(commands) > 40, "the parser lost commands; the sweep would prove nothing"

    reached = 0
    succeeded = 0
    for path, subparser in commands:
        argv = sweep_argv(path, subparser, ids, database_path, tmp_path)
        out, err = io.StringIO(), io.StringIO()
        refused_by_parser = False
        try:
            status = main(argv, out=out, err=err)
        except SystemExit as stopped:  # argparse refusing the words is an answer too
            status = int(stopped.code or 0)
            refused_by_parser = True
        spoken = out.getvalue() + err.getvalue()

        assert "E_INTERNAL" not in spoken, f"{' '.join(path)} crashed:\n{spoken}"
        assert "Traceback" not in spoken, f"{' '.join(path)} crashed:\n{spoken}"
        assert status in (0, 1, 2), f"{' '.join(path)} returned {status}, which is not a status"
        if refused_by_parser:
            continue
        reached += 1
        assert spoken.strip(), f"{' '.join(path)} said nothing at all"
        if status == 0:
            succeeded += 1
        else:
            # A refusal explains itself with a code, so a caller can branch on it.
            assert "E_" in spoken, f"{' '.join(path)} failed without a code:\n{spoken}"

    # A sweep where the program never opened the site would still "answer" every
    # time, with the same complaint, and prove nothing. These two bars are what
    # makes the sweep mean something.
    assert reached >= len(commands) - 5, (
        f"only {reached} of {len(commands)} commands ran; the placeholders are wrong"
    )
    assert succeeded > 30, f"only {succeeded} commands worked against the seeded site"


def test_every_command_answers_in_json_when_asked(
    seeded: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    """The same sweep with `--json`: the answer has to be JSON, not a table.

    A monitor reads these, so a command that prints a table when it was asked for
    JSON is a broken command even though nothing raised.
    """

    database_path, ids = seeded
    parser = build_parser()
    checked = 0

    for path, subparser in command_paths(parser):
        if any(isinstance(action, argparse._SubParsersAction) for action in subparser._actions):
            # A group run without one of its commands prints its help, not JSON.
            continue
        argv = [
            "--json",
            "--db",
            str(database_path),
            *argv_for(
                path,
                subparser,
                {**ids, "path": str(tmp_path / "sweep.db")},
                tmp_path,
            ),
        ]
        out, err = io.StringIO(), io.StringIO()
        try:
            status = main(argv, out=out, err=err)
        except SystemExit:
            # argparse spoke for itself; there is no JSON contract to check here.
            continue
        spoken = out.getvalue().strip()
        if not spoken:
            continue
        checked += 1
        try:
            payload = json.loads(spoken)
        except json.JSONDecodeError as broken:
            raise AssertionError(
                f"{' '.join(path)} did not answer in JSON: {spoken[:200]}"
            ) from broken
        if status != 0:
            # A refusal in JSON names its code, so a script can branch on it.
            assert isinstance(payload, dict) and "code" in payload, (
                f"{' '.join(path)} refused in JSON without a code: {spoken[:200]}"
            )

    assert checked > 80, f"only {checked} commands answered in JSON; the sweep proved little"


def test_every_command_answers_on_a_site_with_nothing_in_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    """The same sweep with no data at all: an empty site is a site, not a crash.

    Every id here names a row that does not exist, so most commands refuse. The
    point is that they refuse with a code instead of falling over, which is what a
    first-day install looks like.
    """

    parser = build_parser()
    missing = dict(PLACEHOLDERS) | {
        "facility": "fac_missing",
        "carrier": "car_missing",
        "door": "dor_missing",
        "invoice": "inv_missing",
        "id": "inv_missing",
    }
    database_path = tmp_path / "empty.db"
    with Database.open(database_path) as fresh:
        apply_pending(fresh)

    looked_for_a_row = 0
    for path, subparser in command_paths(parser):
        argv = sweep_argv(
            path,
            subparser,
            missing,
            database_path,
            tmp_path,
            out=str(tmp_path / "sweep.txt"),
            file=str(tmp_path / "sweep.csv"),
        )
        out, err = io.StringIO(), io.StringIO()
        try:
            main(argv, out=out, err=err)
        except SystemExit:
            continue
        spoken = out.getvalue() + err.getvalue()
        assert "E_INTERNAL" not in spoken, f"{' '.join(path)} crashed on an empty site:\n{spoken}"
        assert "Traceback" not in spoken, f"{' '.join(path)} crashed on an empty site:\n{spoken}"
        if "E_NOT_FOUND" in spoken:
            looked_for_a_row += 1

    assert looked_for_a_row > 10, (
        f"only {looked_for_a_row} commands looked for a row; they never reached the handlers"
    )


def _checkout_files(root: Path) -> set[str]:
    """Every file in the checkout, ignoring the parts git and pytest own."""

    ignored = {".git", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}
    return {
        str(path.relative_to(root))
        for path in root.rglob("*")
        if path.is_file() and not ignored & set(path.relative_to(root).parts)
    }


def test_a_sweep_writes_nothing_into_the_checkout(
    seeded: tuple[Path, dict[str, str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A relative --out or --file belongs to the test's directory, not the repository.

    The sweep hands every command a relative path now and then. When it ran from
    the checkout, one of those paths became a file in the repository root - a CSV
    of invoices called ``1`` - and it was committed by accident. This is the test
    that would have caught it.
    """

    root = Path(__file__).resolve().parents[2]
    monkeypatch.chdir(root)
    before = _checkout_files(root)

    database_path, ids = seeded
    writers = [
        (path, subparser)
        for path, subparser in command_paths(build_parser())
        if any(
            (action.dest or "") in PATH_DESTS
            or (action.dest or "").endswith(("_path", "_file", "_dir"))
            for action in required_actions(subparser)
        )
    ]
    assert writers, "no command takes a place to write, so the sweep would prove nothing"
    for path, subparser in writers:
        argv = sweep_argv(path, subparser, ids, database_path, tmp_path)
        try:
            main(argv, out=io.StringIO(), err=io.StringIO())
        except SystemExit:
            continue
        added = _checkout_files(root) - before
        assert not added, f"{' '.join(path)} wrote {sorted(added)} into the repository"
        before = _checkout_files(root)
