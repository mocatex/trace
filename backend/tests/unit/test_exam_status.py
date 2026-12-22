from itertools import pairwise

import pytest

from trace_app.domain.exam_status import ExamStatus, StatusChangeError, check_change


def test_the_normal_way_through() -> None:
    for current, new in pairwise(ExamStatus):
        check_change(current=current, new=new)


def test_back_to_grading_after_a_rubric_change() -> None:
    check_change(current=ExamStatus.REVIEW, new=ExamStatus.GRADING)


@pytest.mark.parametrize(
    argnames=("current", "new"),
    argvalues=[
        (ExamStatus.SETUP, ExamStatus.GRADING),  # no skipping
        (ExamStatus.RELEASED, ExamStatus.REVIEW),  # reports are out: no way back
        (ExamStatus.FINAL, ExamStatus.RELEASED),
    ],
)
def test_refused_changes(current: ExamStatus, new: ExamStatus) -> None:
    with pytest.raises(expected_exception=StatusChangeError):
        check_change(current=current, new=new)
