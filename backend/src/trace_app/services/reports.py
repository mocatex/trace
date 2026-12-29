"""Student reports (spec §4.7): what goes into a copy's report, and the teacher's own texts in
it. The HTML itself is made by reports/render.py.

While the exam is in the review a report is a preview, always made from the results as they are
now; the release makes the files (services/release.py). What is graded again after a veto isn't in
these reports, also when a file is made again later.
"""

import io
from collections.abc import Collection, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Final

from PIL import Image
from sqlalchemy.orm import Session

from trace_app.db.engine import end_transaction
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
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
    Regraded,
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
from trace_app.services.released import check_exam_open
from trace_app.services.review import check_in_review
from trace_app.services.totals import CopyTotal, copy_totals
from trace_app.services.veto_items import items_of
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


def report_copies(session: Session, exam: Exam, *, vetoes: bool = False) -> list[ReportCopy]:
    """Every copy that gets a report, by copy number; `vetoes`: with the final results."""
    answers: dict[int, list[AnswerResult]] = answers_by_exercise(session, exam, vetoes=vetoes)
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


def hand_in_of(exam: Exam) -> str:
    return exam.hand_in_hint or default_hand_in(exam)


def default_hand_in(exam: Exam) -> str:
    """Where the veto file goes, unless the teacher words it differently."""
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    return texts_for(as_language(exam.language), settings.address).hand_in


def set_texts(session: Session, exam_id: int, message: str, hand_in: str) -> Exam:
    """The teacher's own texts in every report of the exam: the message (empty: none) and where
    to hand the veto file in (empty: the default). 409 `exam_not_in_review`, and `exam_released`
    during a late exam: the texts are the same for everyone."""
    exam: Exam = get_exam(session, exam_id)
    check_in_review(session, exam)
    check_exam_open(exam)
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


def exam_of_copy(session: Session, copy_id: int) -> Exam:
    """404 also for a copy whose variant isn't chosen yet: it has no answers."""
    copy: Submission | None = session.get(entity=Submission, ident=copy_id)
    if copy is None or copy.form_id is None:
        raise NotFoundError(what="copy", id=copy_id)
    return get_exam(session, copy.exam_id)


def preview(session: Session, data_dir: DataDir, copy_id: int) -> str:
    """The copy's report as HTML, as it would be now. 409 `exam_not_in_review`."""
    exam: Exam = exam_of_copy(session, copy_id)
    if exam.is_evaluation or ExamStatus(exam.status) != ExamStatus.REVIEW:
        raise ConflictError(
            code="exam_not_in_review",
            message=f"Exam {exam.exam_code} isn't in the review",
            ids=[exam.id],
        )
    [(_, html)] = make_reports(session, data_dir, exam, {copy_id: None})
    return html


@dataclass(frozen=True)
class _Draft:
    """A report whose answer pictures aren't cut yet: that takes a moment and needs no
    database."""

    copy_id: int
    report: Report
    parts: list[Sequence[Part]]
    """By exercise, as in the report."""


def make_reports(
    session: Session, data_dir: DataDir, exam: Exam, contests: Mapping[int, Contest | None]
) -> Iterator[tuple[int, str]]:
    """The HTML of these copies' first reports, with their copy ids; None instead of a contest
    form: a preview. Reads everything first and ends the session's transaction."""
    return _finished(session, data_dir, _drafts(session, data_dir, exam, contests))


def make_final_reports(
    session: Session, data_dir: DataDir, exam: Exam, copy_ids: Collection[int]
) -> Iterator[tuple[int, str]]:
    """`make_reports` for the final ones: with what was graded again after a veto, without the
    form, and without the message that came with the first report."""
    drafts: list[_Draft] = _drafts(
        session, data_dir, exam, dict.fromkeys(copy_ids), vetoes=_vetoes(session, exam)
    )
    return _finished(session, data_dir, drafts)


type _Vetoes = Mapping[tuple[int, int], Regraded]
"""By copy and exercise."""


def _vetoes(session: Session, exam: Exam) -> _Vetoes:
    before: dict[tuple[int, int], Decimal | None] = {
        (result.answer.sheet.submission_id, exercise_id): result.counting_points
        for exercise_id, results in answers_by_exercise(session, exam, vetoes=False).items()
        for result in results
    }
    return {
        (key := (item.submission_id, item.exercise_id)): Regraded(item.reason, before[key])
        for item in items_of(session, exam.id)
    }


def _finished(
    session: Session, data_dir: DataDir, drafts: list[_Draft]
) -> Iterator[tuple[int, str]]:
    end_transaction(session)

    def finish(draft: _Draft) -> tuple[int, str]:
        exercises: list[ReportExercise] = [
            replace(exercise, pictures=[_picture(data_dir, part) for part in parts])
            for exercise, parts in zip(draft.report.exercises, draft.parts, strict=True)
        ]
        return draft.copy_id, render(replace(draft.report, exercises=exercises))

    with ThreadPoolExecutor(max_workers=min(4, len(drafts) or 1)) as pool:
        yield from pool.map(finish, drafts)


def _drafts(
    session: Session,
    data_dir: DataDir,
    exam: Exam,
    contests: Mapping[int, Contest | None],
    vetoes: _Vetoes | None = None,
) -> list[_Draft]:
    """`vetoes`: for the final reports; None for the first ones."""
    final: bool = vetoes is not None
    answers: dict[int, list[AnswerResult]] = answers_by_exercise(session, exam, vetoes=final)
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    scale: GradeScaleSettings = GradeScaleSettings.model_validate(obj=exam.grade_scale)
    variants: dict[int, str | None] = _variants(exam)
    course = exam.course
    exercises: list[Exercise] = [e for form in exam.forms for e in form.exercises]
    by_copy: dict[int, list[tuple[Exercise, AnswerResult]]] = {}
    for exercise in exercises:
        for result in answers.get(exercise.id, []):
            by_copy.setdefault(result.answer.sheet.submission_id, []).append((exercise, result))
    rubrics: dict[int, Rubric] = _rubrics(session, [r for c in contests for _, r in by_copy[c]])
    texts: dict[int, _Texts] = {
        exercise.id: _texts(data_dir, exercise, settings.show_sample_solution)
        for exercise in {e.id: e for c in contests for e, _ in by_copy[c]}.values()
    }
    drafts: list[_Draft] = []
    for total in copy_totals(exam, answers):
        if total.copy_id not in contests:
            continue
        contest: Contest | None = contests[total.copy_id]
        results: list[tuple[Exercise, AnswerResult]] = by_copy[total.copy_id]
        student = results[0][1].student
        report = Report(
            language=as_language(exam.language),
            address=settings.address,
            student=f"{student.first_name} {student.last_name}" if student is not None else "",
            exam_title=exam.title,
            exam_date=exam.exam_date,
            exam_code=exam.exam_code,
            course=f"{course.module.code} · {course.school_class.name}",
            variant=variants[results[0][0].id],
            message="" if final else exam.report_message,
            points=total.points,
            max_points=total.max_points,
            top_points=scale.points_for_top_mark or total.max_points,
            mark=total.mark,
            exercises=[
                replace(
                    _exercise(e, r, rubrics, texts[e.id]),
                    regraded=(vetoes or {}).get((total.copy_id, e.id)),
                )
                for e, r in results
            ],
            contest=None
            if final
            else contest or Contest(PREVIEW_TOKEN, hand_in_of(exam), deadline=None),
            preview=contest is None and not final,
        )
        parts: list[Sequence[Part]] = [result.answer.parts for _, result in results]
        drafts.append(_Draft(total.copy_id, report, parts))
    return drafts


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


@dataclass(frozen=True)
class _Texts:
    """An exercise's texts as HTML, the same in every report."""

    task: str
    solution: str | None


def _texts(data_dir: DataDir, exercise: Exercise, with_solution: bool) -> _Texts:
    figures: dict[str, FigureImage] = _figures(data_dir, exercise)
    task: str = "\n\n".join(
        [exercise.task, *(f"![](figure:{name})" for name in exercise.unplaced_figure_names)]
    )
    return _Texts(
        task=markdown.to_html(text=task, figures=figures) if task.strip() else "",
        solution=markdown.to_html(text=exercise.sample_solution, figures=figures)
        if with_solution and exercise.sample_solution.strip()
        else None,
    )


def _exercise(
    exercise: Exercise, result: AnswerResult, rubrics: Mapping[int, Rubric], texts: _Texts
) -> ReportExercise:
    """The teacher's own points, else the AI's; nothing of a result that doesn't count (out of
    date, or to grade by hand). Its pictures come later (`make_reports`)."""
    points: Decimal | None = result.counting_points
    given = (result.own or result.grade) if points is not None else None
    return ReportExercise(
        id=exercise.id,
        label=exercise.label,
        title=exercise.title,
        task=texts.task,
        solution=texts.solution,
        pictures=[],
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
