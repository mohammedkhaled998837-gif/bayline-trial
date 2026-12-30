"""The counters one carrier's rows are tallied into.

The peak report and the scorecard both count appointments and arrivals per
carrier, and both started from the same eight zeros written out in full. One
list of names is what keeps them tallying the same things.
"""

from __future__ import annotations

COUNTER_NAMES = (
    "booked",
    "completed",
    "cancelled",
    "no_shows",
    "open",
    "arrivals",
    "late",
    "late_minutes",
)


def blank_counters() -> dict[str, int]:
    """Every counter at zero, ready to be added to."""

    return dict.fromkeys(COUNTER_NAMES, 0)
