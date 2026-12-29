"""Student reports (spec §4.7): what goes into a copy's report, and the teacher's own texts in
it. The HTML itself is made by reports/render.py.

While the exam is in the review a report is a preview, always made from the results as they are
now.
"""

import io
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final

from PIL import Image
from sqlalchemy.orm import Session

from trace_app.db.engine import end_transaction
from trace_app.db.models.exam import Exam, ExamForm, Exercise, RubricVersion
from trace_app.db.models.scan import Submission
from trace_app.domain import markdown
from trace_app.domain.exam_settings import ExamSettings, GradeScaleSettings, as_language
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.json import JSONObject
from trace_app.domain.markdown import FigureImage
from trace_app.domain.rubric import Criterion, Rubric
from trace_app.domain.veto_file import PREVIEW_TOKEN
from trace_app.reports.render import (
    Contest,
    Report,
    ReportCriterion,
    ReportExercise,
    data_address,
    render,
)
from trace_app.reports.texts import texts_for
from trace_app.services import audit
from trace_app.services.answer_sheets import Part, cut_part
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.exams import get_exam
from trace_app.services.grading_results import AnswerResult, answers_by_exercise
from trace_app.services.review import check_in_review
from trace_app.services.totals import CopyTotal, copy_totals
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

PICTURE_SIZE: Final[tuple[int, int]] = (1400, 4200)
"""At most, in pixels: sharp on a high-resolution screen, and a report stays small enough to
send."""


@dataclass(frozen=True)
class ReportCopy:
    result: AnswerResult
    """Any of its answers: they all say whose copy it is."""
    total: CopyTotal
    variant: str | None


def report_copies(session: Session, exam: Exam) -> list[ReportCopy]:
    """Every copy that gets a report, by copy number."""
    answers: dict[int, list[AnswerResult]] = answers_by_exercise(session, exam)
    first: dict[int, AnswerResult] = {}
    for results in answers.values():
        for result in results:
            first.setdefault(result.answer.sheet.submission_id, result)
    variants: dict[int, str | None] = _variants(exam)
    return [
        ReportCopy(
            result=first[total.copy_id],
            total=total,
            variant=variants[first[total.copy_id].answer.sheet.exercise_id],
        )
        for total in copy_totals(exam, answers)
    ]


def default_hand_in(exam: Exam) -> str:
    """Where the veto file goes, unless the teacher words it differently."""
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    return texts_for(as_language(exam.language), settings.address).hand_in


def set_texts(session: Session, exam_id: int, message: str, hand_in: str) -> Exam:
    """The teacher's own texts in every report of the exam: the message (empty: none) and where
    to hand the veto file in (empty: the default). 409 `exam_not_in_review`."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    texts: tuple[str, str] = (message.strip(), hand_in.strip())
    if texts[1] == default_hand_in(exam):
        texts = (texts[0], "")
    if texts != (exam.report_message, exam.hand_in_hint):
        exam.report_message, exam.hand_in_hint = texts
        audit.record(
            session,
            entity=exam,
            action="report_texts_changed",
            payload={"message": texts[0], "hand_in": texts[1]},
        )
        session.commit()
    return exam


def preview(session: Session, data_dir: DataDir, copy_id: int) -> str:
    """The copy's report as HTML, as it would be now. 409 `exam_not_in_review`."""
    copy: Submission | None = session.get(entity=Submission, ident=copy_id)
    if copy is None or copy.form_id is None:
        raise NotFoundError(what="copy", id=copy_id)
    exam: Exam = get_exam(session, copy.exam_id)
    if exam.is_evaluation or ExamStatus(exam.status) != ExamStatus.REVIEW:
        raise ConflictError(
            code="exam_not_in_review",
            message=f"Exam {exam.exam_code} isn't in the review",
            ids=[exam.id],
        )
    return render(_report(session, data_dir, exam, copy.id, copy.form_id))


def _report(session: Session, data_dir: DataDir, exam: Exam, copy_id: int, form_id: int) -> Report:
    answers: dict[int, list[AnswerResult]] = {
        exercise_id: [r for r in results if r.answer.sheet.submission_id == copy_id]
        for exercise_id, results in answers_by_exercise(session, exam).items()
    }
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    scale: GradeScaleSettings = GradeScaleSettings.model_validate(obj=exam.grade_scale)
    form: ExamForm = session.get_one(entity=ExamForm, ident=form_id)
    [total] = copy_totals(exam, answers)
    results: list[tuple[Exercise, AnswerResult]] = [
        (exercise, result) for exercise in form.exercises for result in answers[exercise.id]
    ]
    rubrics: dict[int, Rubric] = _rubrics(session, [r for _, r in results])
    student = results[0][1].student
    course = exam.course
    report = Report(
        language=as_language(exam.language),
        address=settings.address,
        student=f"{student.first_name} {student.last_name}" if student is not None else "",
        exam_title=exam.title,
        exam_date=exam.exam_date,
        exam_code=exam.exam_code,
        course=f"{course.module.code} · {course.school_class.name}",
        variant=_variants(exam)[form.exercises[0].id],
        message=exam.report_message,
        points=total.points,
        max_points=total.max_points,
        top_points=scale.points_for_top_mark or total.max_points,
        mark=total.mark,
        exercises=[
            _exercise(data_dir, exercise, result, rubrics, settings.show_sample_solution)
            for exercise, result in results
        ],
        contest=Contest(
            token=PREVIEW_TOKEN, hand_in=exam.hand_in_hint or default_hand_in(exam), deadline=None
        ),
        preview=True,
    )
    end_transaction(session)  # nothing more to read; making the HTML takes a moment
    return report


def _variants(exam: Exam) -> dict[int, str | None]:
    """Each exercise's variant, once more than one is in use."""
    several: bool = len(exam.forms_in_use) > 1
    return {e.id: form.label if several else None for form in exam.forms for e in form.exercises}


def _rubrics(session: Session, results: list[AnswerResult]) -> dict[int, Rubric]:
    """The rubric versions the points were given on, by id."""
    ids: set[int] = {
        given.rubric_version_id for r in results if (given := r.own or r.grade) is not None
    }
    return {
        id: Rubric.model_validate(obj=session.get_one(entity=RubricVersion, ident=id).rubric)
        for id in ids
    }


def _exercise(
    data_dir: DataDir,
    exercise: Exercise,
    result: AnswerResult,
    rubrics: Mapping[int, Rubric],
    with_solution: bool,
) -> ReportExercise:
    """The teacher's own points, else the AI's; nothing of a result that doesn't count (out of
    date, or to grade by hand)."""
    points: Decimal | None = result.counting_points
    given = (result.own or result.grade) if points is not None else None
    figures: dict[str, FigureImage] = _figures(data_dir, exercise)
    task: str = "\n\n".join(
        [exercise.task, *(f"![](figure:{name})" for name in exercise.unplaced_figure_names)]
    )
    return ReportExercise(
        id=exercise.id,
        label=exercise.label,
        title=exercise.title,
        task=markdown.to_html(text=task, figures=figures) if task.strip() else "",
        solution=markdown.to_html(text=exercise.sample_solution, figures=figures)
        if with_solution and exercise.sample_solution.strip()
        else None,
        pictures=[_picture(data_dir, part) for part in result.answer.parts],
        blank=result.own is None and result.state == "blank",
        transcription=result.grade.transcription
        if result.own is None and result.state == "graded" and result.grade is not None
        else "",
        points=points,
        max_points=exercise.max_points,
        criteria=_criteria(given.breakdown, rubrics[given.rubric_version_id]) if given else [],
        feedback=given.feedback if given else "",
    )


def _criteria(breakdown: list[JSONObject], rubric: Rubric) -> list[ReportCriterion]:
    known: dict[str, Criterion] = {criterion.id: criterion for criterion in rubric.criteria}
    found: list[ReportCriterion] = []
    for item in breakdown:
        id: str = str(item["criterion_id"])
        criterion: Criterion | None = known.get(id)
        found.append(
            ReportCriterion(
                text=(criterion.description if criterion is not None else "") or id,
                points=Decimal(str(item["points"])),
                max_points=criterion.max_points if criterion is not None else None,
                comment=str(item["comment"]),
            )
        )
    return found


def _picture(data_dir: DataDir, part: Part) -> str | None:
    """What the AI got, as a WebP small enough to send."""
    image: Image.Image | None = cut_part(data_dir, part)
    if image is None:
        return None
    image.thumbnail(size=PICTURE_SIZE)
    out = io.BytesIO()
    image.save(fp=out, format="WEBP", quality=75)
    return data_address(out.getvalue(), "image/webp")


def _figures(data_dir: DataDir, exercise: Exercise) -> dict[str, FigureImage]:
    """The exercise's figures, with their pictures inside; a picture deleted by hand is left
    out, so the text shows its name."""
    images: dict[str, FigureImage] = {}
    for figure in exercise.figures:
        path: Path | None = figure_files.find(data_dir, figure.file_name)
        if path is not None:
            images[figure.name] = FigureImage(
                src=data_address(path.read_bytes(), figure.media_type),
                width=max(1, figure.width // figure.pixel_ratio),
                height=max(1, figure.height // figure.pixel_ratio),
            )
    return images
