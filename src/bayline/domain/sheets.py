"""The gate sheet: one day's bookings as the page the gate works from.

The gate does not want JSON. It wants the day in order, with the time, the door,
who is coming and what they are bringing, printed and pinned up. The layout is
fixed width for the same reason the invoice is: it survives a plain-text email
and a monospaced print.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo

from bayline.clock import format_local
from bayline.domain.closures import Closure, describe
from bayline.domain.facilities import Facility

WIDTH = 78
HEADERS = ("TIME", "DOOR", "CARRIER", "KIND", "STATUS", "REFERENCE")
DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


@dataclass(frozen=True, slots=True)
class SheetRow:
    """One booking as the gate reads it."""

    start: datetime
    end: datetime
    door: str
    carrier: str
    kind: str
    status: str
    reference: str


@dataclass(frozen=True, slots=True)
class Booking:
    """One booking with the codes a carrier reads in a confirmation."""

    facility: Facility
    carrier_name: str
    carrier_code: str
    door: str
    kind: str
    status: str
    window_start: datetime
    window_end: datetime
    reference: str


def render_confirmation(booking: Booking, *, zone: str) -> str:
    """One booking as the page a carrier is sent when the window is agreed."""

    lines = _heading(f"APPOINTMENT CONFIRMATION  {booking.status.upper()}", booking.facility)
    lines += [
        _fact("Booked to", f"{booking.carrier_name} ({booking.carrier_code})"),
        _fact("Window", _window(booking.window_start, booking.window_end, zone)),
        _fact("Day", booking.window_start.astimezone(ZoneInfo(zone)).date().isoformat()),
        _fact("Door", booking.door),
        _fact("Visit", booking.kind),
        _fact("Load", booking.reference),
        "-" * WIDTH,
        "Please arrive within the booked window: the door is held for it and",
        "released afterwards, and a trailer that misses it may wait for the next",
        "free slot.",
    ]
    return "\n".join(lines) + "\n"


def _heading(title: str, facility: Facility) -> list[str]:
    """The banner both pages open with: what it is, and where it is."""

    return ["=" * WIDTH, title, f"{facility.name} ({facility.code})", "=" * WIDTH]


def _fact(name: str, value: str) -> str:
    return f"{name:<12}{value}"


def render_day_sheet(
    *,
    facility: Facility,
    day: date,
    rows: list[SheetRow],
    closure: Closure | None,
) -> str:
    """Render one day's bookings, in order, as the page the gate keeps."""

    zone = facility.timezone
    lines = _heading(f"GATE SHEET  {DAY_NAMES[day.weekday()]} {day.isoformat()}", facility)
    if closure is not None:
        lines.append(f"SITE CLOSED: {describe(closure)}")
        lines.append("-" * WIDTH)
    if not rows:
        lines.append("nothing booked")
        return "\n".join(lines) + "\n"
    widths = _widths(rows, zone)
    lines.append(_row(HEADERS, widths))
    lines.append("-" * WIDTH)
    for row in rows:
        lines.append(_row(_cells(row, zone), widths))
    lines.append("-" * WIDTH)
    doors = len({row.door for row in rows})
    lines.append(f"{len(rows)} booking(s) on {doors} door(s)")
    return "\n".join(lines) + "\n"


def _window(start: datetime, end: datetime, zone: str) -> str:
    """The booked window as the wall clock the gate reads."""

    opens = format_local(start, zone)[11:16]
    closes = format_local(end, zone)[11:16]
    return f"{opens}-{closes}"


def _cells(row: SheetRow, zone: str) -> tuple[str, ...]:
    return (
        _window(row.start, row.end, zone),
        row.door,
        row.carrier,
        row.kind,
        row.status,
        row.reference,
    )


def _widths(rows: list[SheetRow], zone: str) -> tuple[int, ...]:
    """One width per column, wide enough for the header and every value."""

    cells = [_cells(row, zone) for row in rows]
    return tuple(
        max(len(HEADERS[index]), *(len(cell[index]) for cell in cells))
        for index in range(len(HEADERS))
    )


def _row(values: tuple[str, ...], widths: tuple[int, ...]) -> str:
    """One line of the sheet, with the last column left unpadded."""

    cells = [value.ljust(widths[index]) for index, value in enumerate(values[:-1])]
    cells.append(values[-1])
    return "  ".join(cells).rstrip()
