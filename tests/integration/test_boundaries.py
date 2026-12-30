"""The edges: a path that is not a database, a file that is not there, a mode too open.

Each of these is something an operator can actually type. The answer has to be a
typed refusal with a code and a sentence, never a traceback, and the files the
tool writes have to stay owner-only.
"""

from __future__ import annotations

import json
from pathlib import Path

from tests.integration.cli_support import run

NO_TRACEBACK = "Traceback"


def test_a_database_other_users_can_read_is_tightened(tmp_path: Path) -> None:
    """A file whose directory handed it loose permissions is put right, not refused.

    Refusing it made the documented first two commands a dead end on a machine whose folders
    inherit an access control list: `db init` made the file, and the next command refused it.
    """

    database = tmp_path / "site.db"
    assert run(["db", "init", "--path", str(database)])[0] == 0
    database.chmod(0o644)

    status, out, err = run(["--db", str(database), "facility", "list"])

    assert status == 0, err
    assert "CODE" in out
    assert database.stat().st_mode & 0o777 == 0o600
    assert NO_TRACEBACK not in err


def test_a_directory_is_not_a_database(tmp_path: Path) -> None:
    status, _, err = run(["--db", str(tmp_path), "facility", "list"])

    assert status == 2
    assert "E_STORAGE" in err
    assert "is a directory" in err
    assert "E_INTERNAL" not in err


def test_a_text_file_is_not_a_database(tmp_path: Path) -> None:
    impostor = tmp_path / "notes.db"
    impostor.write_text("not a database")
    impostor.chmod(0o600)

    status, _, err = run(["--db", str(impostor), "facility", "list"])

    assert status == 2
    assert "E_STORAGE" in err
    assert "not a database" in err
    assert "E_INTERNAL" not in err


def test_an_import_file_that_is_not_there_is_refused(site: Path, tmp_path: Path) -> None:
    status, _, err = run(
        ["--db", str(site), "import", "carriers", "--file", str(tmp_path / "missing.csv")]
    )

    assert status == 2
    assert "E_VALIDATION" in err
    assert "does not exist" in err


def test_a_restore_never_overwrites_an_existing_file(site: Path, tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    assert run(["--db", str(site), "db", "backup", "--to", str(backup)])[0] == 0
    before = backup.read_bytes()

    status, _, err = run(
        ["--db", str(site), "db", "restore", "--from", str(backup), "--to", str(backup)]
    )

    assert status == 2
    assert "E_STORAGE" in err
    assert "refusing to overwrite" in err
    assert backup.read_bytes() == before


def test_a_backup_and_a_document_stay_owner_only(site: Path, tmp_path: Path) -> None:
    backup = tmp_path / "backup.db"
    run(["--db", str(site), "db", "backup", "--to", str(backup)])
    page = tmp_path / "digest.txt"
    run(
        [
            "--db",
            str(site),
            "report",
            "digest",
            "--as-of",
            "2026-03-02T09:00:00",
            "--out",
            str(page),
        ]
    )

    assert backup.stat().st_mode & 0o777 == 0o600
    assert page.stat().st_mode & 0o777 == 0o600


def test_a_refusal_is_json_when_json_was_asked_for(tmp_path: Path) -> None:
    status, out, err = run(["--db", str(tmp_path), "--json", "facility", "list"])

    assert status == 2
    assert err == ""
    assert json.loads(out)["code"] == "E_STORAGE"


def test_a_database_with_no_tables_names_the_command_that_fixes_it(tmp_path: Path) -> None:
    """A file that exists and was never migrated is the first wrong path a new operator meets."""

    database = tmp_path / "empty.db"
    database.write_text("")
    database.chmod(0o600)

    status, out, err = run(["--db", str(database), "facility", "list"])

    assert status == 2
    assert "E_STORAGE" in err
    assert "bayline db init" in err
    assert "no such table" not in out + err
    assert NO_TRACEBACK not in err
