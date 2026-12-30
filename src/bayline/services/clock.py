"""The single source of 'now' for the service layer.

Services accept an explicit moment so tests and imports can replay history;
this helper is only the default when no moment is supplied.
"""

from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    """Current instant in UTC, truncated to the second for stable output."""

    return datetime.now(tz=timezone.utc).replace(microsecond=0)
