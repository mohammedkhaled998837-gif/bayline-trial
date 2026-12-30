"""CSV exchange: the shape of an import file and the report it produces.

Imports are row-by-row on purpose. One bad row must not discard the rows the
operator already trusted, so each row gets its own savepoint and the report
says exactly which rows were accepted and why the others were refused.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass

from bayline.errors import ValidationError

MAX_IMPORT_ROWS = 20_000


@dataclass(frozen=True, slots=True)
class RowError:
    """Why one row of an import file was refused."""

    row_number: int
    message: str


@dataclass(frozen=True, slots=True)
class ImportReport:
    """What an import accepted, refused, and why."""

    entity: str
    accepted: int
    rejected: int
    errors: tuple[RowError, ...]

    @property
    def is_partial(self) -> bool:
        """Report whether some rows landed and some were refused."""

        return self.accepted > 0 and self.rejected > 0

    @property
    def is_failure(self) -> bool:
        """Report whether every row was refused."""

        return self.accepted == 0 and self.rejected > 0

    def to_payload(self) -> dict[str, object]:
        """The JSON shape the importer prints."""

        return {
            "entity": self.entity,
            "accepted": self.accepted,
            "rejected": self.rejected,
            "partial": self.is_partial,
            "errors": [
                {"row": error.row_number, "message": error.message} for error in self.errors
            ],
        }


def read_rows(text: str, required_headers: tuple[str, ...], *, entity: str) -> list[dict[str, str]]:
    """Parse CSV text, refusing a file whose header does not carry every column."""

    reader = csv.DictReader(io.StringIO(text))
    headers = tuple(reader.fieldnames or ())
    missing = [header for header in required_headers if header not in headers]
    if missing:
        raise ValidationError(
            f"{entity} import: missing required columns {', '.join(missing)}",
        )
    rows: list[dict[str, str]] = []
    for row in reader:
        if len(rows) >= MAX_IMPORT_ROWS:
            raise ValidationError(
                f"{entity} import: more than {MAX_IMPORT_ROWS} rows, split the file",
            )
        rows.append({key: (value or "").strip() for key, value in row.items() if key})
    return rows


def write_csv(headers: tuple[str, ...], rows: list[dict[str, object]]) -> str:
    """Render rows as CSV text with a fixed header order."""

    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(headers), extrasaction="raise")
    writer.writeheader()
    for row in rows:
        writer.writerow({header: row.get(header, "") for header in headers})
    return buffer.getvalue()
