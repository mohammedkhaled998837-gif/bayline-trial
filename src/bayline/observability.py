"""Structured logging built on structlog.

Log records are JSON objects on stderr, so an operator can pipe them into any
collector without a parser, and the command's answer stays on stdout where
`--json` output belongs. Bound context (actor, command) is attached once per run
instead of repeated in every message.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any

import structlog

LOGGER_NAME = "bayline"
DEFAULT_LEVEL = "WARNING"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")


def resolve_level(level: str | None = None, *, environ: dict[str, str] | None = None) -> str:
    """Pick the effective level from the argument, the environment, or the default."""

    chosen_environ = os.environ if environ is None else environ
    source = level or chosen_environ.get("BAYLINE_LOG_LEVEL") or DEFAULT_LEVEL
    chosen = source.upper()
    return chosen if chosen in LEVELS else DEFAULT_LEVEL


def configure_logging(
    level: str | None = None, *, stream: Any | None = None
) -> structlog.stdlib.BoundLogger:
    """Configure JSON logging once and return the logger the CLI should use."""

    chosen = resolve_level(level)
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, chosen, logging.WARNING)
        ),
        logger_factory=structlog.PrintLoggerFactory(file=stream or sys.stderr),
        cache_logger_on_first_use=False,
    )
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(LOGGER_NAME)
    return logger


def bind_context(**fields: object) -> None:
    """Attach fields to every record written for the rest of this run."""

    structlog.contextvars.bind_contextvars(**fields)


def clear_context() -> None:
    """Drop the bound fields, used when a process handles more than one command."""

    structlog.contextvars.clear_contextvars()
