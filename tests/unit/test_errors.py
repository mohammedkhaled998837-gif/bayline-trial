"""Contract tests for the error taxonomy and exit statuses."""

from __future__ import annotations

import pytest

from bayline.errors import (
    BaylineError,
    ConflictError,
    ErrorDetail,
    ExitStatus,
    MoneyError,
    NotFoundError,
    TransitionError,
    ValidationError,
    validation_failure,
)


def test_exit_status_values_are_the_documented_contract() -> None:
    assert int(ExitStatus.OK) == 0
    assert int(ExitStatus.NEGATIVE) == 1
    assert int(ExitStatus.UNUSABLE) == 2


@pytest.mark.parametrize(
    ("error", "code", "status"),
    [
        (BaylineError("boom"), "E_INTERNAL", ExitStatus.UNUSABLE),
        (ValidationError("bad field"), "E_VALIDATION", ExitStatus.UNUSABLE),
        (NotFoundError("no such door"), "E_NOT_FOUND", ExitStatus.UNUSABLE),
        (ConflictError("door busy"), "E_CONFLICT", ExitStatus.NEGATIVE),
        (TransitionError("cannot cancel"), "E_INVALID_TRANSITION", ExitStatus.NEGATIVE),
        (MoneyError("fractional cent"), "E_MONEY_INVALID", ExitStatus.UNUSABLE),
    ],
)
def test_each_error_kind_has_a_stable_code_and_status(
    error: BaylineError, code: str, status: ExitStatus
) -> None:
    assert error.code == code
    assert error.exit_status is status
    assert str(error) == f"{code}: {error.message}"


def test_report_without_details_omits_the_details_key() -> None:
    report = ConflictError("door 3 is taken").report()

    assert report.to_payload() == {
        "code": "E_CONFLICT",
        "message": "door 3 is taken",
    }


def test_report_carries_field_details_in_order() -> None:
    error = ValidationError(
        "two problems",
        details=(
            ErrorDetail(field="window.start", reason="must be before window.end"),
            ErrorDetail(field="carrier_id", reason="must not be blank"),
        ),
    )

    assert error.report().to_payload()["details"] == [
        {"field": "window.start", "reason": "must be before window.end"},
        {"field": "carrier_id", "reason": "must not be blank"},
    ]


def test_validation_failure_names_the_field_it_blames() -> None:
    error = validation_failure("duration_minutes", "must be a whole number of minutes")

    assert error.message == "duration_minutes: must be a whole number of minutes"
    assert error.details == (
        ErrorDetail(field="duration_minutes", reason="must be a whole number of minutes"),
    )
