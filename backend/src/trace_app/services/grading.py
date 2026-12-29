"""Grading, pass 1 (spec §4.5): every answer gets a result, one AI call each.

A result is an AI grade (db/models/grading.py): the AI's points, 0 points for a blank answer
(no call), or no points and a flag when the AI gave no usable result twice, or part of the
answer's picture is missing (graded by hand in the review). A grade is current while its
rubric version is the exercise's confirmed one and the answer is what was graded
(`input_version`: its pictures, whether it's blank); else it's stale, and the next run grades
the answer again.

A run is a job (jobs/grade_answers.py), one answer per item, a few at a time. Each item
checks the pseudonymization first, cuts the answer's pictures and sends them named only by
the pseudonym, checks the result against the rubric (domain/grading.py) and asks once more
with the problems. Every call is stored as soon as it returns, usable or not. When every
answer has a current result (and every cohort pass is done, services/cohort.py), the exam moves
on to the review.
"""

import hashlib
import io
import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Final

from PIL import Image
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from trace_app.db.base import utc_now
from trace_app.db.engine import end_transaction
from trace_app.db.models.answer_sheet import AnswerSheet
from trace_app.db.models.calibration import CalibrationExample
from trace_app.db.models.exam import Exam, Exercise, RubricVersion
from trace_app.db.models.exam import Figure as ExerciseFigure
from trace_app.db.models.grading import AIGrade
from trace_app.db.models.job import Job
from trace_app.db.models.review import HumanGrade
from trace_app.db.models.veto import VetoItem
from trace_app.domain.exam_settings import ExamSettings, as_language
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.grading import (
    Checked,
    GradeOutput,
    GradeProblem,
    check_grade,
    problems_note,
)
from trace_app.domain.jobs import FINISHED, JobStatus
from trace_app.domain.json import JSONObject, JSONValue
from trace_app.domain.rubric import Rubric
from trace_app.llm.backend import GraderBackend
from trace_app.llm.prompting import (
    AnswerForGrading,
    ExampleForGrading,
    ExerciseForGrading,
    Figure,
    grade_request,
)
from trace_app.services import blanks, calibration
from trace_app.services.answer_sheets import Answer, answer_of, answers_of_exam, cut_part
from trace_app.services.errors import ConflictError
from trace_app.services.exams import check_active, check_pseudonymized, get_exam
from trace_app.services.jobs import (
    GRADE_JOB,
    REGRADE_EXERCISE_JOB,
    REGRADE_JOB,
    cancel_job,
    create_job,
    exam_jobs,
    unfinished_jobs,
)
from trace_app.services.llm_calls import Asked, CallAbout, Verdict, ask_twice
from trace_app.storage import figure_files
from trace_app.storage.data_dir import DataDir

logger: logging.Logger = logging.getLogger(name=__name__)

OPEN: Final[tuple[ExamStatus, ...]] = (ExamStatus.GRADING, ExamStatus.REVIEW)
"""While the AI may grade: in the review too, for what went out of date there (a changed note, a
cohort pass after an answer was graded again); the exam then stays in the review."""


# ---- Which answers need a result ---------------------------------------------------------


def input_version(answer: Answer) -> str:
    """What a grade of the answer is about: its pictures (or typed text), whether it's blank,
    the exercise's calibration examples and the teacher's note (if any). A grade made on another
    version is stale."""
    sheet: AnswerSheet = answer.sheet
    inputs: list[object] = [
        [part.version for part in answer.parts],
        sheet.content_type,
        sheet.text,
        sheet.is_blank,
    ]
    examples: str | None = calibration.fingerprint(sheet.exercise)
    if examples is not None:  # without: the same version as before examples existed
        inputs.append(examples)
    if sheet.teacher_note is not None:  # without: the same version as before notes existed
        inputs.append(["note", sheet.teacher_note])
    return hashlib.sha256(json.dumps(inputs).encode()).hexdigest()[:12]


def latest_grades(session: Session, sheet_ids: Sequence[int]) -> dict[int, AIGrade]:
    """Each answer's latest grade (current or stale)."""
    latest: dict[int, AIGrade] = {}
    for grade in session.scalars(
        select(AIGrade).where(AIGrade.answer_sheet_id.in_(sheet_ids)).order_by(AIGrade.id)
    ):
        latest[grade.answer_sheet_id] = grade
    return latest


def confirmed_rubrics(exam: Exam) -> dict[int, int | None]:
    """Each exercise's confirmed rubric version: what grading uses. (Without a variant still
    prepared for a late exam: it has no answers yet.)"""
    return {
        exercise.id: rubric.id if (rubric := exercise.confirmed_rubric) is not None else None
        for form in exam.forms_in_use
        for exercise in form.exercises
    }


def own_grades(
    session: Session, sheet_ids: Sequence[int], *, vetoes: bool = False
) -> dict[int, HumanGrade]:
    """The teacher's own points from the review, by answer sheet: the latest of each. With
    `vetoes`, those given again after a veto count instead, once they were compared with the old
    ones: before that nobody sees them beside each other (spec §4.8)."""
    of_sheets = select(HumanGrade).where(HumanGrade.answer_sheet_id.in_(sheet_ids))
    found: list[HumanGrade] = list(
        session.scalars(
            of_sheets.where(HumanGrade.kind == "review_override").order_by(HumanGrade.id)
        )
    )
    if vetoes:
        found += session.scalars(
            of_sheets.join(HumanGrade.answer_sheet)
            .join(
                VetoItem,
                and_(
                    VetoItem.submission_id == AnswerSheet.submission_id,
                    VetoItem.exercise_id == AnswerSheet.exercise_id,
                ),
            )
            .where(HumanGrade.kind == "veto_regrade", VetoItem.compared_at.is_not(None))
            .order_by(HumanGrade.id)
        )
    return {grade.answer_sheet_id: grade for grade in found}  # a later one replaces an earlier


def is_current(grade: AIGrade | None, answer: Answer, rubric_ids: dict[int, int | None]) -> bool:
    """A released copy's grade always is: the student has it."""
    if grade is None:
        return False
    return answer.released or (
        grade.rubric_version_id == rubric_ids.get(answer.sheet.exercise_id)
        and grade.input_version == input_version(answer)
    )


def to_grade(session: Session, exam: Exam) -> list[int]:
    """The answer sheets without a current result, by copy and exercise."""
    answers: list[Answer] = answers_of_exam(session, exam)
    latest: dict[int, AIGrade] = latest_grades(session, [a.sheet.id for a in answers])
    rubric_ids: dict[int, int | None] = confirmed_rubrics(exam)
    return [a.sheet.id for a in answers if not is_current(latest.get(a.sheet.id), a, rubric_ids)]


# ---- Progress -------------------------------------------------------------------------------


@dataclass(frozen=True)
class GradingProgress:
    answers: int
    graded: int
    """By the AI (current results)."""
    blank: int
    by_hand: int
    """No usable result, and no points of the teacher yet: graded by hand in the review."""
    flagged: int
    """Graded by the AI, with a flag."""
    stale: int
    """Graded on another rubric version or another picture: graded again by the next run."""
    open: int
    """Not graded yet."""
    job: Job | None
    """The latest run."""


def progress(session: Session, exam_id: int) -> GradingProgress:
    exam: Exam = get_exam(session, exam_id)
    answers: list[Answer] = answers_of_exam(session, exam)
    latest: dict[int, AIGrade] = latest_grades(session, [a.sheet.id for a in answers])
    rubric_ids: dict[int, int | None] = confirmed_rubrics(exam)
    own: dict[int, HumanGrade] = own_grades(session, [a.sheet.id for a in answers])
    current: list[AIGrade] = []
    stale: int = 0
    for answer in answers:
        grade: AIGrade | None = latest.get(answer.sheet.id)
        if grade is not None and is_current(grade, answer, rubric_ids):
            current.append(grade)
        elif grade is not None:
            stale += 1
    graded: list[AIGrade] = [g for g in current if g.outcome == "graded"]
    return GradingProgress(
        answers=len(answers),
        graded=len(graded),
        blank=sum(g.outcome == "blank" for g in current),
        by_hand=sum(g.outcome == "failed" and g.answer_sheet_id not in own for g in current),
        flagged=sum(bool(g.flags) for g in graded),
        stale=stale,
        open=len(answers) - len(current) - stale,
        job=next(iter(exam_jobs(session, exam.id, GRADE_JOB)), None),
    )


RECENT: Final[timedelta] = timedelta(days=7)
"""How long a run that has ended stays in the sidebar's list."""


def recent_runs(session: Session) -> list[tuple[Job, Exam]]:
    """The grading runs for the sidebar, newest first: every unfinished one, and those done or
    failed in the last 7 days (whether the teacher has looked is kept in the browser). A
    cancelled run was stopped by the teacher, so it isn't listed."""
    ended: list[str] = [JobStatus.DONE.value, JobStatus.FAILED.value]
    rows = session.execute(
        select(Job, Exam)
        .join(Exam, Exam.id == Job.exam_id)
        .where(
            Job.type == GRADE_JOB,
            or_(
                Job.status.not_in([s.value for s in FINISHED]),
                and_(Job.status.in_(ended), Job.finished_at >= utc_now() - RECENT),
            ),
        )
        .order_by(Job.id.desc())
    ).all()
    return [(job, exam) for job, exam in rows]


# ---- Starting and stopping a run -------------------------------------------------------------


def start(
    session: Session,
    exam_id: int,
    grader_ready: bool,
    start_at: datetime | None = None,
    end_at: datetime | None = None,
) -> Job:
    """A run that grades every answer without a current result, now or at `start_at`. 409
    `not_pseudonymized`, `exam_not_grading` (only while the exam is graded or reviewed),
    `grading_running` (a run is on its way), `grader_unavailable`, `job_end_before_start`,
    `class_archived`, `module_archived`. Commits."""
    exam: Exam = get_exam(session, exam_id)
    check_active(session, exam)
    check_pseudonymized(exam)
    if ExamStatus(exam.status) not in OPEN:
        raise ConflictError(
            code="exam_not_grading",
            message=f"Exam {exam.exam_code} is in {exam.status}: it can't be graded now",
            ids=[exam.id],
        )
    unfinished: list[int] = [run.id for run in unfinished_jobs(session, exam.id, GRADE_JOB)]
    if unfinished:
        raise ConflictError(
            code="grading_running",
            message="A grading run of this exam is on its way already",
            ids=unfinished,
        )
    not_ready: list[int] = calibration.not_ready(session, exam)
    if not_ready:
        raise ConflictError(
            code="calibration_not_ready",
            message="Grade the calibration examples of every exercise first",
            ids=not_ready,
        )
    if not grader_ready:
        raise ConflictError(
            code="grader_unavailable",
            message="The grader set for TRACE isn't available yet",
            ids=[exam.id],
        )
    job: Job = create_job(
        session, type=GRADE_JOB, payload={}, exam_id=exam.id, start_at=start_at, end_at=end_at
    )
    session.commit()
    return job


def stop_runs(session: Session, exam_id: int) -> None:
    """Cancels the exam's unfinished runs and re-grades (going back to the scans): calls already
    sent finish and are stored, no new one starts."""
    for kind in (GRADE_JOB, REGRADE_JOB, REGRADE_EXERCISE_JOB):
        for job in unfinished_jobs(session, exam_id, kind):
            cancel_job(session, job.id)


# ---- Grading one answer ----------------------------------------------------------------------


@dataclass(frozen=True)
class _Result:
    outcome: str
    """"graded", "blank" or "failed"."""
    points: Decimal | None = None
    llm_call_id: int | None = None
    transcription: str = ""
    breakdown: tuple[JSONObject, ...] = ()
    """In the rubric's order."""
    feedback: str = ""
    flags: tuple[JSONObject, ...] = ()


@dataclass(frozen=True)
class _Graded:
    """An answer's result, and what it's about."""

    rubric_version_id: int
    version: str
    result: _Result
    note: str | None = None
    """The teacher's note the call got: kept with the grade."""


@dataclass(frozen=True)
class _Task:
    """Everything one answer's call needs, gathered before it (a call can take a minute: no
    database session stays open meanwhile)."""

    exam_id: int
    exercise_id: int
    rubric_version_id: int
    version: str
    rubric: Rubric
    exercise: ExerciseForGrading
    answer: AnswerForGrading


def grade_answer(
    sessions: sessionmaker[Session],
    data_dir: DataDir,
    grader: GraderBackend,
    sheet_id: int,
    *,
    again: bool = False,
) -> None:
    """Grades one answer, unless it has a current result already (or is gone); `again`: also
    then (the teacher asked to grade it again). 409
    `not_pseudonymized` if the exam isn't confirmed (the run fails). UsageLimitReachedError:
    the run pauses, the answer stays open. GraderUnavailableError: the run fails."""
    with sessions() as session:
        prepared: _Task | _Graded | None = _prepare(session, data_dir, sheet_id, again=again)
        if isinstance(prepared, _Graded):  # blank, or a picture missing: no call
            _store_grade(session, sheet_id, prepared)
        if not isinstance(prepared, _Task):
            return
    result: _Result = _ask(sessions, grader, prepared)
    with sessions() as session:
        _store_grade(
            session,
            sheet_id,
            _Graded(prepared.rubric_version_id, prepared.version, result, prepared.answer.note),
        )


def _prepare(
    session: Session, data_dir: DataDir, sheet_id: int, *, again: bool = False
) -> _Task | _Graded | None:
    """The call to make; or the result without one (blank, a picture missing); or None if
    there's nothing to do (a current result, unless `again`)."""
    sheet: AnswerSheet | None = session.get(entity=AnswerSheet, ident=sheet_id)
    if sheet is None:
        return None  # its copy was changed meanwhile
    exam: Exam = get_exam(session, sheet.submission.exam_id)
    check_pseudonymized(exam)
    blanks.measure(session, data_dir, [answer_of(session, sheet_id)])
    answer: Answer = answer_of(session, sheet_id)
    exercise: Exercise = answer.sheet.exercise
    rubric_version: RubricVersion | None = exercise.confirmed_rubric
    if rubric_version is None or not answer.parts:
        raise ConflictError(
            code="not_ready",
            message=f"Exercise {exercise.label} has no confirmed rubric or no region",
            ids=[exercise.id],
        )
    if not again and is_current(
        latest_grades(session, [sheet_id]).get(sheet_id), answer, {exercise.id: rubric_version.id}
    ):
        return None
    rubric: Rubric = Rubric.model_validate(obj=rubric_version.rubric)
    version: str = input_version(answer)
    note: str | None = answer.sheet.teacher_note  # as in `version`: it may change while cutting
    if answer.sheet.is_blank:
        return _Graded(
            rubric_version.id,
            version,
            _Result(
                outcome="blank",
                points=Decimal(0),
                breakdown=tuple(
                    {"criterion_id": c.id, "points": 0.0, "comment": ""} for c in rubric.criteria
                ),
                flags=(_flag("blank"),),
            ),
        )
    examples: list[tuple[Answer, CalibrationExample]] = [
        (answer_of(session, example.answer_sheet_id), example)
        for example in calibration.sent_examples(exercise)
        if example.answer_sheet_id != sheet_id  # an example is graded without itself
    ]
    end_transaction(session)  # cutting takes a moment: others may write meanwhile
    pictures: list[Image.Image | None] = [cut_part(data_dir, part) for part in answer.parts]
    missing: list[int] = sorted(
        {
            part.area.page
            for part, picture in zip(answer.parts, pictures, strict=True)
            if picture is None
        }
    )
    if missing:
        pages: str = ", ".join(str(page) for page in missing)
        return _Graded(
            rubric_version.id,
            version,
            _Result(
                outcome="failed",
                flags=(
                    _flag("partial", reason=f"Page {pages} of this copy is missing", hint=pages),
                ),
            ),
        )
    return _Task(
        exam_id=exam.id,
        exercise_id=exercise.id,
        rubric_version_id=rubric_version.id,
        version=version,
        rubric=rubric,
        exercise=replace(
            exercise_for_grading(data_dir, exam, exercise, rubric),
            examples=tuple(_example(data_dir, *pair) for pair in examples),
        ),
        answer=AnswerForGrading(
            pseudonym=sheet.pseudonym,
            pictures=[_png(picture) for picture in pictures if picture is not None],
            note=note,
        ),
    )


def exercise_for_grading(
    data_dir: DataDir, exam: Exam, exercise: Exercise, rubric: Rubric
) -> ExerciseForGrading:
    """What the AI gets to know about the exercise, with its figures (read from the data
    folder): the same for every answer, and for the cohort pass."""
    settings: ExamSettings = ExamSettings.model_validate(obj=exam.settings)
    return ExerciseForGrading(
        label=exercise.label,
        title=exercise.title,
        task=exercise.task,
        sample_solution=exercise.sample_solution,
        max_points=exercise.max_points,
        point_step=exercise.point_step,
        rubric=rubric,
        figures={
            figure.name: Figure(
                media_type=figure.media_type,
                data=_figure_data(data_dir, exercise, figure),
            )
            for figure in exercise.figures
        },
        language=as_language(exam.language),
        address=settings.address,
    )


def _figure_data(data_dir: DataDir, exercise: Exercise, figure: ExerciseFigure) -> bytes:
    """Without its figure an exercise can't be graded fairly, so a missing file stops the run."""
    path: Path | None = figure_files.find(data_dir, figure.file_name)
    if path is None:
        raise ConflictError(
            code="figure_file_missing",
            message=f"The file of figure '{figure.name}' in exercise {exercise.label} is missing: "
            "put it back into the figures folder",
            ids=[exercise.id],
        )
    return path.read_bytes()


def _example(data_dir: DataDir, answer: Answer, example: CalibrationExample) -> ExampleForGrading:
    """A calibration example as the grading calls get it: its pictures (cut like the answers)
    and the teacher's points."""
    cut: list[Image.Image | None] = [cut_part(data_dir, part) for part in answer.parts]
    return ExampleForGrading(
        pictures=tuple(_png(picture) for picture in cut if picture is not None),
        points=tuple(
            (str(item["criterion_id"]), Decimal(str(item["points"]))) for item in example.breakdown
        ),
        comment=example.comment,
    )


def _png(picture: Image.Image) -> bytes:
    buffer = io.BytesIO()
    picture.save(buffer, format="PNG")
    return buffer.getvalue()


def _flag(kind: str, reason: str = "", hint: str = "") -> JSONObject:
    return {"type": kind, "reason": reason, "region_hint": hint}


def _ask(sessions: sessionmaker[Session], grader: GraderBackend, task: _Task) -> _Result:
    """The AI's result, checked; failed if neither of two tries gives a usable one."""

    def check(output: JSONValue) -> Verdict[GradeOutput, GradeProblem]:
        found: Checked = check_grade(
            output, task.rubric, task.exercise.point_step, task.answer.pseudonym
        )
        return Verdict(found.output, found.problems, note=problems_note(found.problems))

    asked: Asked[GradeOutput] = ask_twice(
        sessions,
        grader,
        CallAbout(
            exam_id=task.exam_id,
            exercise_id=task.exercise_id,
            rubric_version_id=task.rubric_version_id,
            pseudonyms=(task.answer.pseudonym,),
        ),
        send=grader.grade,
        build=lambda problems: grade_request(task.exercise, task.answer, problems),
        check=check,
    )
    if asked.value is not None:
        return _graded(asked.value, task.rubric, asked.call_id)
    return _Result(
        outcome="failed",
        llm_call_id=asked.call_id,
        flags=(_flag("invalid_output", reason=asked.trouble),),
    )


def _graded(output: GradeOutput, rubric: Rubric, call_id: int) -> _Result:
    order: dict[str, int] = {criterion.id: i for i, criterion in enumerate(rubric.criteria)}
    return _Result(
        outcome="graded",
        points=output.points,
        llm_call_id=call_id,
        transcription=output.transcription,
        breakdown=tuple(
            {
                "criterion_id": item.criterion_id,
                "points": float(item.points),
                "comment": item.comment,
            }
            for item in sorted(output.breakdown, key=lambda item: order[item.criterion_id])
        ),
        feedback=output.feedback,
        flags=tuple(flag.model_dump() for flag in output.flags),
    )


def _store_grade(session: Session, sheet_id: int, graded: _Graded) -> None:
    """The answer's new result; dropped if its copy was changed meanwhile."""
    result: _Result = graded.result
    session.add(
        instance=AIGrade(
            answer_sheet_id=sheet_id,
            llm_call_id=result.llm_call_id,
            rubric_version_id=graded.rubric_version_id,
            input_version=graded.version,
            outcome=result.outcome,
            points=result.points,
            transcription=result.transcription,
            breakdown=list(result.breakdown),
            feedback=result.feedback,
            flags=list(result.flags),
            teacher_context=graded.note,
        )
    )
    try:
        session.commit()
    except IntegrityError:  # the answer sheet went with its copy meanwhile
        session.rollback()
        logger.info("Answer sheet %d is gone: its grade isn't stored", sheet_id)
