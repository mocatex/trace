"""/api/exams and /api/courses/{course_id}/exams: exams, their forms (variants), and
/api/forms for removing variants."""

from datetime import date, datetime
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, StringConstraints
from sqlalchemy.orm import Session

from trace_app.api.common import IdsIn
from trace_app.api.courses import CourseOut
from trace_app.api.deps import DataDirDep, SessionDep, SessionsDep, WritingSessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.exercises import ExerciseSummaryOut
from trace_app.db.models.exam import Exam
from trace_app.domain.exam_file import MAX_FILE_BYTES
from trace_app.domain.exam_settings import ExamSettings, GradeScaleSettings, Language
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.points import Points
from trace_app.services import exam_files, exams, import_drafts, release, trash

router = APIRouter(tags=["exams"], responses=ERROR_RESPONSES)

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
ExamCode = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
"""Letters, digits and single hyphens; stored in capitals (409 `exam_code_invalid` otherwise).
With variants at most 18 characters, leaving room for "-A"."""


class NewExamIn(BaseModel):
    title: Title
    exam_date: date
    exam_code: ExamCode | None = None
    """None: TRACE's suggestion (see exam-code-suggestion)."""
    is_evaluation: bool = False


class ExamIn(BaseModel):
    title: Title
    exam_date: date
    language: Language
    exam_code: ExamCode
    settings: ExamSettings
    grade_scale: GradeScaleSettings
    is_evaluation: bool
    """A past exam graded by hand, to measure the AI (no reports); changes until grading."""


class ExamCopyIn(BaseModel):
    course_id: int
    title: Title
    exam_date: date
    exam_code: ExamCode | None = None


class VariantIn(BaseModel):
    copy_from: int | None = None
    """The form to copy; None: the first form."""


class FormOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: Literal["class", "variant"]
    label: str | None
    """"A", "B", … for variants; None for a class exam's form."""
    marker_code: str
    total: Points
    """Sum of the exercises' maximum points. Variants must have equal totals before grading."""
    added_late: bool
    """Added for a late exam, after the scans had started."""
    in_preparation: bool
    """A late variant without any scan yet: its exercises, rubrics and the variant itself can
    still change, whatever the exam's state; the gate and the results leave it out."""
    released: bool
    """A student has their report on it: nothing of it changes any more."""
    exercises: list[ExerciseSummaryOut]


class ExamSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    exam_date: date
    language: Language
    exam_code: str
    mode: Literal["class", "variants"]
    status: ExamStatus
    is_evaluation: bool
    """A past exam the teacher graded by hand, to measure how well the AI grades: it has an
    Evaluation step instead of Review and Reports."""
    course: CourseOut
    exercise_count: int
    """Of all forms together."""
    empty_forms: int
    """Forms without exercises: the scans can't start yet."""
    open_rubrics: int
    """Exercises whose rubric isn't confirmed or doesn't fit their points yet: grading can't
    start yet."""
    totals_differ: bool
    """Variants with different totals: grading can't start yet."""
    released: bool
    """Reports are out: also while the exam is back in an earlier step for a late exam."""
    archived_at: datetime | None
    """Set if archived: read-only (changes get 409 `exam_archived`) until unarchived."""


class ExamSourceOut(BaseModel):
    """The exam a copy was made from."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    exam_code: str


class _ExamDetails(ExamSummaryOut):
    settings: ExamSettings
    grade_scale: GradeScaleSettings
    forms: list[FormOut]
    copied_from: ExamSourceOut | None
    """None also when the source was deleted since, or is in the trash."""


class IngestProgressOut(BaseModel):
    """How far the work between "Start scans" and grading is, for the step bar."""

    model_config = ConfigDict(from_attributes=True)

    copies: int
    uploads_not_ready: int
    """Still being prepared, or stopped (to delete and upload again)."""
    exercises_without_region: int
    """Exercises no template region shows, of the forms with copies (of every form while a
    copy's variant is open or there are no copies)."""
    forms_without_name_box: int
    """Of the same forms: those without a name box."""
    copies_without_student: int
    copies_without_variant: int
    """From a mixed stack, its variant not chosen yet."""
    students_missing: int
    """Students of the class (who haven't left) with no copy and not marked absent."""
    absent: int
    """Students marked absent from this exam."""
    copies_released: int
    """Copies whose report is out; once there are any, the others are a late exam's."""
    reports_to_send: int
    """Of those, the ones not ticked as sent yet."""


class ExamOut(_ExamDetails):
    progress: IngestProgressOut
    review_done: bool
    """Everything in the review is checked: the reports can go out (or are out)."""


def exam_out(session: Session, exam: Exam) -> ExamOut:
    """The exam with its progress, which needs a few counts the exam row doesn't hold."""
    details: _ExamDetails = _ExamDetails.model_validate(obj=exam)
    if exam.copied_from is not None and exam.copied_from.trash_id is not None:
        details.copied_from = None  # nothing to open until it's restored
    progress = IngestProgressOut.model_validate(obj=exams.ingest_progress(session, exam))
    return ExamOut(
        **dict(details), progress=progress, review_done=release.review_done(session, exam)
    )


class ExamCodeSuggestionOut(BaseModel):
    code: str


@router.get(path="/exams")
def list_exams(session: SessionDep, archived: bool = False) -> list[ExamSummaryOut]:
    """The active exams, or with `?archived=true` the archived ones and those of archived
    classes; newest first."""
    return [ExamSummaryOut.model_validate(obj=e) for e in exams.list_exams(session, archived)]


@router.get(path="/courses/{course_id}/exams")
def list_exams_of_course(course_id: int, session: SessionDep) -> list[ExamSummaryOut]:
    rows: list[Exam] = exams.list_exams_of_course(session, course_id)
    return [ExamSummaryOut.model_validate(obj=e) for e in rows]


@router.get(path="/courses/{course_id}/exam-code-suggestion")
def suggest_exam_code(course_id: int, session: SessionDep) -> ExamCodeSuggestionOut:
    """Module, class and the course's next number, e.g. "M319-INF23A-02"; never taken."""
    return ExamCodeSuggestionOut(code=exams.suggest_exam_code(session, course_id))


@router.post(path="/courses/{course_id}/exams", status_code=status.HTTP_201_CREATED)
def create_exam(course_id: int, body: NewExamIn, session: SessionDep) -> ExamOut:
    """A class exam with one empty form; settings from the defaults for new exams, the
    language from the exam created last. 409 while the course's class or module is archived."""
    exam: Exam = exams.create_exam(
        session,
        course_id,
        title=body.title,
        exam_date=body.exam_date,
        exam_code=body.exam_code,
        is_evaluation=body.is_evaluation,
    )
    return exam_out(session, exam)


@router.post(path="/exams/{exam_id}/copy", status_code=status.HTTP_201_CREATED)
def copy_exam(exam_id: int, body: ExamCopyIn, session: SessionDep) -> ExamOut:
    """A new exam in setup in the course `course_id`, made from any exam (archived ones too):
    forms, exercises, figures, language, settings and grade scale; rubrics as drafts. 409
    while the target course's class or module is archived."""
    exam: Exam = exams.copy_exam(
        session,
        exam_id,
        course_id=body.course_id,
        title=body.title,
        exam_date=body.exam_date,
        exam_code=body.exam_code,
    )
    return exam_out(session, exam)


@router.get(
    path="/exams/{exam_id}/file",
    response_class=Response,
    responses={200: {"content": {"application/zip": {}}}},
)
def export_exam_file(exam_id: int, session: WritingSessionDep, data_dir: DataDirDep) -> Response:
    """The exam as a TRACE exam file (`<exam code>.trace.zip`): any exam, in any state; never
    student data. The history records it."""
    name, data = exam_files.export_exam(session, data_dir, exam_id)
    return Response(
        content=data,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"},
    )


@router.post(path="/courses/{course_id}/exam-file", status_code=status.HTTP_201_CREATED)
def import_exam_file(
    course_id: int, file: UploadFile, session: SessionDep, data_dir: DataDirDep
) -> ExamOut:
    """A new exam in setup in the course from a TRACE exam file (rubrics as drafts, a code
    suggested for the course). 409 `exam_file_invalid`, `exam_file_newer` or
    `exam_file_too_large`."""
    data: bytes = file.file.read(MAX_FILE_BYTES + 1)  # one byte more: enough to tell
    return exam_out(session, exam_files.import_exam(session, data_dir, course_id, data))


@router.get(path="/exams/{exam_id}")
def get_exam(exam_id: int, session: SessionDep, sessions: SessionsDep) -> ExamOut:
    """Exercises whose rubric draft will never come (its job failed) are marked failed first."""
    import_drafts.settle_before_reading(session, sessions, exam_id)
    return exam_out(session, exams.get_exam(session, exam_id))


@router.put(path="/exams/{exam_id}")
def edit_exam(exam_id: int, body: ExamIn, session: SessionDep) -> ExamOut:
    """In setup and while the scans come in (409 `exam_locked` later); a new code only in setup
    (409 `exam_structure_locked`). A new code renames the forms' marker codes."""
    exam: Exam = exams.edit_exam(
        session,
        exam_id,
        title=body.title,
        exam_date=body.exam_date,
        language=body.language,
        exam_code=body.exam_code,
        settings=body.settings,
        grade_scale=body.grade_scale,
        is_evaluation=body.is_evaluation,
    )
    return exam_out(session, exam)


@router.post(path="/exams/archive", status_code=status.HTTP_204_NO_CONTENT)
def archive_exams(body: IdsIn, session: SessionDep) -> None:
    """Read-only and out of the normal list; their marks still count. All or none (409
    `exam_busy` while there is work to do on one)."""
    exams.set_archived(session, exam_ids=body.ids, archived=True)


@router.post(path="/exams/unarchive", status_code=status.HTTP_204_NO_CONTENT)
def unarchive_exams(body: IdsIn, session: SessionDep) -> None:
    exams.set_archived(session, exam_ids=body.ids, archived=False)


@router.post(path="/exams/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_exams(body: IdsIn, session: SessionDep, data_dir: DataDirDep) -> None:
    """To the trash; all or none (409 `exam_busy` while TRACE is working on one)."""
    trash.trash_exams(session, data_dir, exam_ids=body.ids)


@router.post(path="/exams/{exam_id}/start-scans")
def start_scans(exam_id: int, session: SessionDep) -> ExamOut:
    """setup → ingest, once every form has an exercise (409 `exam_form_empty`). The exam code,
    variants and the list of exercises are locked from then on."""
    return exam_out(session, exams.start_scans(session, exam_id))


@router.post(path="/exams/{exam_id}/back-to-setup")
def back_to_setup(exam_id: int, session: SessionDep) -> ExamOut:
    """ingest → setup, which unlocks the code, variants and exercises again."""
    return exam_out(session, exams.back_to_setup(session, exam_id))


@router.post(path="/exams/{exam_id}/variants", status_code=status.HTTP_201_CREATED)
def add_variant(exam_id: int, body: VariantIn, session: SessionDep) -> ExamOut:
    """A copy of a form as the next variant; a class exam's form becomes variant A first."""
    return exam_out(session, exams.add_variant(session, exam_id, body.copy_from))


@router.post(path="/forms/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_forms(body: IdsIn, session: SessionDep) -> None:
    """Remove variants with their exercises; an exam keeps at least one form (409
    `exam_needs_a_form`). With one left, it becomes a class exam again."""
    exams.delete_forms(session, form_ids=body.ids)
