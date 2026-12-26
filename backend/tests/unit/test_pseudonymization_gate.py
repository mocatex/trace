"""No answer content goes to the AI before the teacher confirmed the pseudonymization."""

import pytest

from trace_app.db.models.exam import Exam
from trace_app.domain.exam_status import ExamStatus
from trace_app.services.errors import ConflictError
from trace_app.services.pseudonymization import check_pseudonymized


@pytest.mark.parametrize(argnames="status", argvalues=[ExamStatus.SETUP, ExamStatus.INGEST])
def test_before_the_confirmation_nothing_may_go_to_the_ai(status: ExamStatus) -> None:
    exam = Exam(id=1, exam_code="M319-INF23A-01", status=status)

    with pytest.raises(ConflictError) as refused:
        check_pseudonymized(exam)

    assert refused.value.code == "not_pseudonymized"


@pytest.mark.parametrize(
    argnames="status",
    argvalues=[ExamStatus.GRADING, ExamStatus.REVIEW, ExamStatus.RELEASED, ExamStatus.FINAL],
)
def test_after_the_confirmation_it_may(status: ExamStatus) -> None:
    check_pseudonymized(Exam(id=1, exam_code="M319-INF23A-01", status=status))
