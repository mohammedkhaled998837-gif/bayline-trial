"""The Prometheus exposition: a scrape has to be able to read what we write."""

from __future__ import annotations

import re

import pytest

from bayline.domain.metrics import SiteMetrics
from bayline.prometheus import CONTENT_TYPE, exposition, gauges

SAMPLE = SiteMetrics(
    facilities=2,
    doors_active=6,
    doors_out_of_service=1,
    carriers_active=4,
    carriers_inactive=1,
    contracts_active=3,
    appointments_booked=5,
    appointments_completed=11,
    trailers_on_site=2,
    invoices_draft=1,
    invoices_issued=3,
    outstanding_cents=125000,
    disputes_open=1,
)

SAMPLE_LINE = re.compile(r"^[a-zA-Z_:][a-zA-Z0-9_:]* -?\d+(\.\d+)?$")


def _samples(text: str) -> dict[str, str]:
    samples: dict[str, str] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        name, value = line.split(" ")
        samples[name] = value
    return samples


def test_every_family_declares_help_and_type() -> None:
    text = exposition(SAMPLE)
    for gauge in gauges():
        assert f"# HELP {gauge.name} " in text
        assert f"# TYPE {gauge.name} gauge" in text


def test_every_sample_line_is_well_formed() -> None:
    for line in exposition(SAMPLE).splitlines():
        if line.startswith("#"):
            continue
        assert SAMPLE_LINE.match(line), line


def test_the_numbers_come_from_the_snapshot() -> None:
    samples = _samples(exposition(SAMPLE))
    assert samples["bayline_facilities"] == "2"
    assert samples["bayline_doors"] == "6"
    assert samples["bayline_outstanding_cents"] == "125000"
    assert samples["bayline_disputes_open"] == "1"


def test_the_exposition_ends_with_a_newline() -> None:
    assert exposition(SAMPLE).endswith("\n")


def test_an_empty_site_still_exposes_zeroes() -> None:
    empty = SiteMetrics(*([0] * 13))
    samples = _samples(exposition(empty))
    assert set(samples.values()) == {"0"}
    assert len(samples) == len(gauges())


def test_the_declared_content_type_is_the_prometheus_text_format() -> None:
    assert CONTENT_TYPE.startswith("text/plain")


@pytest.mark.parametrize("name", ["bayline_facilities", "bayline_outstanding_cents"])
def test_the_documented_families_exist(name: str) -> None:
    assert name in [gauge.name for gauge in gauges()]
