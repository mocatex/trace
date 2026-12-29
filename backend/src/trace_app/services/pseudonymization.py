"""Confirming the pseudonymization (spec §4.4): the hard gate between the scans and grading.

Before it, nothing with answer content may go to the AI (`exams.check_pseudonymized`). It needs
everything ready for grading: every copy with its student and variant, every student of the
class with a copy or marked absent, regions and name box drawn, rubrics confirmed and variant
totals equal (`unmet`). Answers on a missing page and pages no region covers are only warned
about (`answer_sheets.cut_problems`). Random samples show answers exactly as the AI gets them.

Confirming moves the exam from ingest to grading, which locks the scans, regions, students
and the exercises' content. Going back to the scans (a late scan) stays possible.
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.exam import Exam
from trace_app.db.models.scan import Submission
from trace_app.domain.exam_status import ExamStatus
from trace_app.services import answer_sheets, blanks, grading
from trace_app.services.answer_sheets import Answer
from trace_app.services.errors import ConflictError
from trace_app.services.exams import (
    IngestProgress,
    check_course_active,
    check_not_final,
    check_status_change,
    get_exam,
    ingest_progress,
    set_status,
)
from trace_app.storage.data_dir import DataDir

TRIES: int = 8
"""Answers measured at most per sample, looking for one that isn't blank."""


def unmet(session: Session, exam: Exam) -> list[str]:
    """What still stops the confirmation, most basic first; empty when it can go ahead."""
    progress: IngestProgress = ingest_progress(session, exam)
    checks: list[tuple[str, bool]] = [
        ("no_copies", progress.copies == 0),
        ("no_new_copies", 0 < progress.copies == progress.copies_released),
        ("uploads_not_ready", progress.uploads_not_ready > 0),
        ("copies_without_variant", progress.copies_without_variant > 0),
        ("copies_without_student", progress.copies_without_student > 0),
        ("students_missing", progress.students_missing > 0),
        ("name_box_missing", progress.forms_without_name_box > 0),
        ("regions_missing", progress.exercises_without_region > 0),
        ("rubrics_open", exam.open_rubrics > 0),
        ("totals_differ", exam.totals_differ),
    ]
    return [code for code, failed in checks if failed]


def _new_copies(session: Session, exam: Exam) -> list[Submission]:
    """The copies without a report; once reports are out, those of a late exam."""
    copies = session.scalars(
        select(Submission).where(Submission.exam_id == exam.id).order_by(Submission.id)
    )
    return [copy for copy in copies if not copy.released]


def confirm(session: Session, exam_id: int) -> Exam:
    """ingest → grading. 409 `not_ready` (the message names what's missing) unless `unmet` is
    empty; `exam_status_change`, `class_archived`, `module_archived`."""
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    check_status_change(exam, new=ExamStatus.GRADING)
    missing: list[str] = unmet(session, exam)
    if missing:
        raise ConflictError(
            code="not_ready",
            message=f"Exam {exam.exam_code} isn't ready for grading: {', '.join(missing)}",
            ids=[exam.id],
        )
    return set_status(session, exam, new=ExamStatus.GRADING)


def back_to_scans(session: Session, exam_id: int) -> Exam:
    """grading, review or released → ingest, for a late scan: scans, regions, students and the
    exercises' content can change again, and grading needs a new confirmation. A grading run
    on its way is cancelled (calls already sent finish and are stored). Grades made stay;
    changed answers and rubrics make theirs stale. What's released stays as it is
    (services/released.py)."""
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    check_status_change(exam, new=ExamStatus.INGEST)
    grading.stop_runs(session, exam.id)
    return set_status(session, exam, new=ExamStatus.INGEST)


def back_to_released(session: Session, exam_id: int) -> Exam:
    """ingest → released: the late exam doesn't take place after all. 409 `exam_not_released`
    without reports, `late_scans_there` while a scan of it is still there (delete it first)."""
    exam: Exam = get_exam(session, exam_id)
    check_course_active(session, exam)
    if not exam.released:
        raise ConflictError(
            code="exam_not_released",
            message=f"The reports of exam {exam.exam_code} aren't out",
            ids=[exam.id],
        )
    check_not_final(exam)  # that one is opened again (services/final.py)
    check_status_change(exam, new=ExamStatus.RELEASED)
    late: list[Submission] = _new_copies(session, exam)
    if late or ingest_progress(session, exam).uploads_not_ready > 0:
        raise ConflictError(
            code="late_scans_there",
            message="Delete the late exam's scans first",
            ids=[copy.id for copy in late],
        )
    return set_status(session, exam, new=ExamStatus.RELEASED)


@dataclass(frozen=True)
class Sample:
    """One answer, exactly as the AI would get it."""

    copy_id: int
    answer: Answer


def samples(session: Session, data_dir: DataDir, exam_id: int, seed: int) -> list[Sample]:
    """One answer per exercise of every form with copies, picked at random (the same for the
    same `seed`), in the forms' and exercises' order. Preferably one that would be sent: all
    its parts on the copy, and not blank (up to `TRIES` answers are measured to find one).
    None for an exercise without a region yet. For a late exam after the release, only answers
    that will be sent: the late ones."""
    exam: Exam = get_exam(session, exam_id)
    new: list[int] = [copy.id for copy in _new_copies(session, exam)]
    found: list[Sample] = []
    for form in exam.forms:
        for exercise in form.exercises:
            sheets: list[AnswerSheet] = list(
                session.scalars(
                    select(AnswerSheet)
                    .join(Submission, Submission.id == AnswerSheet.submission_id)
                    .where(AnswerSheet.exercise_id == exercise.id, Submission.id.in_(new))
                    .order_by(AnswerSheet.id)
                )
            )
            random.Random(f"{seed}-{exercise.id}").shuffle(sheets)
            picked: Answer | None = _pick(session, data_dir, sheets)
            if picked is not None:
                found.append(Sample(copy_id=picked.sheet.submission_id, answer=picked))
    return found


def _pick(session: Session, data_dir: DataDir, sheets: Sequence[AnswerSheet]) -> Answer | None:
    """The first answer that would be sent; else the first that can be cut at all."""
    fallback: Answer | None = None
    tried: int = 0
    for sheet in sheets:
        answer: Answer = answer_sheets.answer_of(session, sheet.id)
        if not answer.parts or any(part.version is None for part in answer.parts):
            continue  # no region yet, or a part on a page the copy lacks
        fallback = fallback or answer
        blanks.measure(session, data_dir, [answer])
        if not answer.sheet.is_blank:
            return answer
        tried += 1
        if tried >= TRIES:
            break
    return fallback
