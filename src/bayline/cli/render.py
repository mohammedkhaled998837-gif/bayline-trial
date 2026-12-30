"""Rendering helpers: plain tables for people, JSON for scripts."""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from bayline.cli.context import Context
from bayline.cli.writing import write_new
from bayline.clock import format_local
from bayline.errors import ExitStatus
from bayline.money import format_usd


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    """Render a fixed-width table; columns widen to the widest cell."""

    widths = [len(header) for header in headers]
    for row in rows:
        for index, cell in enumerate(row):
            widths[index] = max(widths[index], len(cell))
    lines = ["  ".join(header.ljust(widths[index]) for index, header in enumerate(headers))]
    lines.append("  ".join("-" * width for width in widths))
    for row in rows:
        lines.append("  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)))
    return "\n".join(lines)


def money(cents: int) -> str:
    """Render cents for a human reader."""

    return format_usd(cents)


def moment(value: object, zone: str) -> str:
    """Render an instant in the operator's zone."""

    return format_local(value, zone)  # type: ignore[arg-type]


def emit_line(out: TextIO, text: str) -> int:
    """Write one line of text and report success."""

    out.write(text + "\n")
    return int(ExitStatus.OK)


def emit(out: TextIO, *, as_json: bool, data: object, text: str) -> int:
    """Write one result as JSON or as the human line, and report success."""

    out.write((dump(data) if as_json else text) + "\n")
    return int(ExitStatus.OK)


def emit_created(context: Context, out: TextIO, *, data: object, text: str) -> int:
    """Answer a command that just wrote one row, as JSON or as the human line."""

    return emit(out, as_json=context.as_json, data=data, text=text)


def write_json(out: TextIO, payload: object) -> int:
    """Write one JSON document and report success, the way every handler ends."""

    out.write(dump(payload) + "\n")
    return int(ExitStatus.OK)


def with_facts(record: dict[str, object], facts: dict[str, object]) -> dict[str, object]:
    """A record's JSON with the extra fields one page adds to it."""

    record.update(facts)
    return record


def detail_page(title: str, facts: Sequence[tuple[str, str]], *, width: int = 12) -> list[str]:
    """A title and its indented label/value facts, the shape every record page has."""

    return [title, *(f"  {name:<{width}}{value}" for name, value in facts)]


def write_page(
    out: TextIO, page: str, target: str | None, sentence: str, *, force: bool = False
) -> int:
    """Print a page, or write it to a file only its owner can read.

    Every page this product produces is printed or handed to one person, so the
    file it lands in is created private, not world-readable.
    """

    if target is None:
        out.write(page)
        return int(ExitStatus.OK)
    path = Path(target)
    write_new(path, page, force=force)
    path.chmod(0o600)
    out.write(f"{sentence} to {path}\n")
    return int(ExitStatus.OK)


def dump(payload: object) -> str:
    """Render a JSON payload with stable key order and no trailing spaces."""

    return json.dumps(payload, indent=2, sort_keys=True)
