"""What a released report fixes (spec §4.7): the student has their result, so nothing of their
copy may change any more, whatever happens to the exam afterwards.

A late exam after the release brings the exam back to the scans, the grading and the review, but
only for the new copy. `Submission.released` decides: a released copy's grades count as current,
nothing of it is graded or checked again, and every change to it is refused here.
"""

from collections.abc import Iterable

from trace_app.db.models.exam import Exam, ExamForm
from trace_app.db.models.scan import Submission
from trace_app.services.errors import ConflictError


def check_copies_open(copies: Iterable[Submission]) -> None:
    """409 `copies_released` (their ids) if one of these copies has its report."""
    released: list[int] = sorted({copy.id for copy in copies if copy.released})
    if released:
        raise ConflictError(
            code="copies_released",
            message="The reports of these copies are out: they can't change any more",
            ids=released,
        )


def check_form_open(form: ExamForm) -> None:
    """For what a whole version shares (exercises, rubrics, regions): 409 `form_released` if a
    student has their report on it."""
    if form.released:
        raise ConflictError(
            code="form_released",
            message="Reports on this version are out: it can't change any more",
            ids=[form.id],
        )


def check_exam_open(exam: Exam) -> None:
    """For what the whole exam shares (settings, texts of the reports): 409 `exam_released`."""
    if exam.released:
        raise ConflictError(
            code="exam_released",
            message=f"Reports of exam {exam.exam_code} are out: this can't change any more",
            ids=[exam.id],
        )
