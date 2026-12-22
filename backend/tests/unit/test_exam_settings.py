from decimal import Decimal

import pytest
from pydantic import ValidationError

from trace_app.domain.exam_settings import ExamSettings, GradeScaleSettings
from trace_app.domain.points import fits_step


def test_defaults() -> None:
    settings = ExamSettings()
    assert settings.review_sample_percent == 5
    assert not settings.show_sample_solution
    assert settings.cohort_pass
    assert settings.point_step == Decimal("0.5")


def test_points_are_numbers_in_json() -> None:
    assert ExamSettings().model_dump(mode="json")["point_step"] == 0.5
    scale = GradeScaleSettings.model_validate(obj={"points_for_top_mark": 47.5})
    assert scale.points_for_top_mark == Decimal("47.5")


def test_unknown_or_invalid_settings_are_refused() -> None:
    with pytest.raises(expected_exception=ValidationError):
        ExamSettings.model_validate(obj={"sample_rate": 5})  # a typo is not silently ignored
    with pytest.raises(expected_exception=ValidationError):
        ExamSettings.model_validate(obj={"point_step": 0.125})  # more than two places
    with pytest.raises(expected_exception=ValidationError):
        GradeScaleSettings.model_validate(obj={"points_for_top_mark": 0})


def test_fits_step() -> None:
    assert fits_step(points=Decimal("4.5"), step=Decimal("0.5"))
    assert not fits_step(points=Decimal("4.25"), step=Decimal("0.5"))
    assert fits_step(points=Decimal("0.3"), step=Decimal("0.1"))
