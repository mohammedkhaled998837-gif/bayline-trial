"""Writing a file the operator asked for, without quietly replacing one that is there.

A report, an export or a letter is written to a path the operator names. If that path already
holds a file, replacing it destroys whatever the site had - a last month's export, a signed
copy, a letter already sent - and no undo puts it back. So a write refuses a file that exists
unless the operator says ``--force``, and the refusal names the file it would have replaced.
"""

from __future__ import annotations

from pathlib import Path

from bayline.errors import ValidationError


def write_new(target: Path, text: str, *, force: bool = False) -> None:
    """Write ``text`` to ``target``, refusing to replace a file that is already there."""

    if target.exists() and not force:
        raise ValidationError(f"{target} already exists; pass --force to replace it")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
