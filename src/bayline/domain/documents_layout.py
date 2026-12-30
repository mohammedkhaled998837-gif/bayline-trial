"""The small pieces a page is built from: aligned pairs, amount rows and wrapped text.

Every page the site prints - an invoice, a statement, a close pack - is laid out with the same
few helpers, and they change for typographic reasons rather than for money ones. They live
here so the document module stays about what each page says.
"""

from __future__ import annotations

from datetime import datetime

from bayline.clock import format_local
from bayline.domain.invoicing import Invoice
from bayline.money import format_usd

WIDTH = 78
LABEL_WIDTH = 46


def pair(left: str, right: str, *, left_width: int = LABEL_WIDTH) -> str:
    """Put one value on the left and one on the right of a fixed-width line."""

    room = WIDTH - len(right) - 1
    return f"{left[:room].ljust(room)} {right}".rstrip()


def amount_rows(label: str, amount_cents: int) -> list[str]:
    """One labelled amount, wrapping a label too long for its column.

    A wrapped label keeps its amount on the last line, so the numbers stay in one
    column however long the description runs.
    """

    room = WIDTH - len(format_usd(amount_cents)) - 1
    chunks = _wrap(label, room)
    rows = [chunk.ljust(room).rstrip() for chunk in chunks[:-1]]
    rows.append(f"{chunks[-1].ljust(room)} {format_usd(amount_cents)}")
    return rows


def _wrap(text: str, width: int) -> list[str]:
    """Break a label into whole words that fit ``width``."""

    words = text.split()
    chunks: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if len(candidate) <= width or not current:
            current = candidate
            continue
        chunks.append(current)
        current = word
    chunks.append(current)
    return chunks


def stamp(moment: datetime, zone: str) -> str:
    """A date and time a reader can act on, without the ISO noise."""

    return format_local(moment, zone)[:16].replace("T", " ")


def _period(invoice: Invoice, zone: str) -> str:
    return f"{stamp(invoice.period_start, zone)} to {stamp(invoice.period_end, zone)}"


def _describe(description: str, minutes: int) -> str:
    if not minutes:
        return description
    hours, remainder = divmod(minutes, 60)
    return f"{description} ({hours}h{remainder:02d})"
