"""A file the operator named is never replaced by accident.

Losing a file is the one mistake no later report can repair, so a write refuses a path that
already holds one unless the operator asked for it to be replaced.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from bayline.cli.writing import write_new
from bayline.errors import ValidationError


def test_a_new_path_is_written(tmp_path: Path) -> None:
    target = tmp_path / "nested" / "report.csv"

    write_new(target, "a,b\n")

    assert target.read_text(encoding="utf-8") == "a,b\n"


def test_an_existing_file_is_refused_and_left_alone(tmp_path: Path) -> None:
    target = tmp_path / "report.csv"
    target.write_text("the file that was here\n", encoding="utf-8")

    with pytest.raises(ValidationError, match="already exists"):
        write_new(target, "a,b\n")

    assert target.read_text(encoding="utf-8") == "the file that was here\n"


def test_the_refusal_names_the_file_and_the_flag(tmp_path: Path) -> None:
    target = tmp_path / "report.csv"
    target.write_text("old\n", encoding="utf-8")

    with pytest.raises(ValidationError) as refused:
        write_new(target, "new\n")

    assert str(target) in refused.value.message
    assert "--force" in refused.value.message


def test_force_replaces_it(tmp_path: Path) -> None:
    target = tmp_path / "report.csv"
    target.write_text("old\n", encoding="utf-8")

    write_new(target, "new\n", force=True)

    assert target.read_text(encoding="utf-8") == "new\n"
