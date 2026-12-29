"""The grading run of an exam (Grading step): start it, how far it is, and what it found; and
the recent runs of every exam (the sidebar's run indicator)."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from decimal import Decimal
from typing import cast

from fastapi import APIRouter, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from trace_app.api.answer_sheets import AnswerPartOut, parts_out
from trace_app.api.deps import ProviderDep, SessionDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.jobs import JobOut
from trace_app.db.models.cohort import CohortObservation
from trace_app.db.models.exam import Exam, Exercise
from trace_app.db.models.grading import AIGrade, LLMCall
from trace_app.db.models.job import Job
from trace_app.domain.json import JSONObject
from trace_app.domain.points import Points, PositivePoints
from trace_app.domain.review import OverrideReason
from trace_app.domain.rubric import Rubric
from trace_app.services import calibration, cohort, grading, grading_results, teacher_notes
from trace_app.services.cohort import CohortState, ExerciseCohort
from trace_app.services.exams import get_exam
from trace_app.services.grading import GradingProgress
from trace_app.services.grading_results import AnswerDetail, AnswerResult, AnswerState

router = APIRouter(tags=["grading"], responses=ERROR_RESPONSES)


class GradingOut(BaseModel):
    """Counts of the exam's answers by their current result."""

    answers: int
    graded: int
    """By the AI."""
    blank: int
    """0 points, not sent."""
    by_hand: int
    """No usable result from the AI, or a page missing: the teacher grades them."""
    flagged: int
    """Graded by the AI, with a flag for the review."""
    stale: int
    """Graded on an older rubric or picture: graded again by the next run."""
    open: int
    """Not graded yet."""
    calibration: CalibrationCountsOut
    cohort: CohortCountsOut
    run: JobOut | None
    """The latest run."""


class CalibrationCountsOut(BaseModel):
    """The calibration examples (spec §4.5): a run starts only once every exercise that needs
    them has its examples graded."""

    on: bool
    """The exam's "Calibration examples" setting."""
    needed: int
    """Exercises with enough written answers for examples."""
    ready: int
    """Of those: with their examples chosen and graded."""


class CohortCountsOut(BaseModel):
    """The exam's exercises by the state of their cohort pass (spec §4.5, pass 2)."""

    on: bool
    """The exam's "Cohort pass" setting."""
    to_do: int
    """Ready: every answer is graded, the pass isn't made yet (or is out of date)."""
    waiting: int
    """Made by the next run once its answers are graded."""
    done: int
    failed: int
    """No usable result in two tries: redone only once its grades change."""
    too_few: int
    """Fewer than 5 answers graded by the AI: no pass."""


class RunIn(BaseModel):
    start_at: datetime | None = None
    """Later: the run waits until then. Empty: now."""
    end_at: datetime | None = None
    """The run pauses by itself at this time."""


def _out(
    found: GradingProgress,
    cohorts: dict[int, ExerciseCohort],
    examples: CalibrationCountsOut,
) -> GradingOut:
    states: list[CohortState] = [c.state for c in cohorts.values()]
    return GradingOut(
        calibration=examples,
        cohort=CohortCountsOut(
            on="off" not in states,
            to_do=states.count("to_do"),
            waiting=states.count("waiting"),
            done=states.count("done"),
            failed=states.count("failed"),
            too_few=states.count("too_few"),
        ),
        answers=found.answers,
        graded=found.graded,
        blank=found.blank,
        by_hand=found.by_hand,
        flagged=found.flagged,
        stale=found.stale,
        open=found.open,
        run=JobOut.model_validate(found.job) if found.job is not None else None,
    )


def _progress(session: Session, exam_id: int) -> GradingOut:
    found: GradingProgress = grading.progress(session, exam_id)
    exam: Exam = get_exam(session, exam_id)
    needed: list[calibration.ExerciseCalibration] = (
        [c for c in calibration.overview(session, exam) if c.needed]
        if calibration.is_on(exam)
        else []
    )
    examples = CalibrationCountsOut(
        on=calibration.is_on(exam), needed=len(needed), ready=sum(c.ready for c in needed)
    )
    return _out(found, cohort.states(session, exam), examples)


@router.get(path="/exams/{exam_id}/grading")
def get_grading(exam_id: int, session: SessionDep) -> GradingOut:
    return _progress(session, exam_id)


@router.post(path="/exams/{exam_id}/grading/run", status_code=status.HTTP_201_CREATED)
def start_run(
    exam_id: int,
    body: RunIn,
    session: SessionDep,
    provider: ProviderDep,
) -> GradingOut:
    """Grades every answer without a current result. 409 `exam_not_grading`,
    `grading_running`, `grader_unavailable`, `not_pseudonymized`, `job_end_before_start`."""
    grading.start(
        session,
        exam_id,
        grader_ready=provider is not None and provider.available,
        start_at=body.start_at,
        end_at=body.end_at,
    )
    return _progress(session, exam_id)


class RunExamOut(BaseModel):
    id: int
    code: str
    title: str


class RecentRunOut(BaseModel):
    """A grading run with its exam, for the sidebar and the browser tab's title."""

    job: JobOut
    exam: RunExamOut


@router.get(path="/grading/runs")
def recent_runs(session: SessionDep) -> list[RecentRunOut]:
    """Newest first: every unfinished grading run, and those done or failed in the last 7
    days. Polled by the sidebar (every 2 s while one is unfinished, every 10 s otherwise)."""
    return [
        RecentRunOut(
            job=JobOut.model_validate(obj=job),
            exam=RunExamOut(id=exam.id, code=exam.exam_code, title=exam.title),
        )
        for job, exam in grading.recent_runs(session)
    ]


# ---- Results -------------------------------------------------------------------------------


class ExerciseResultOut(BaseModel):
    exercise_id: int
    form_id: int
    label: str
    title: str | None
    max_points: PositivePoints
    answers: int
    graded: int
    """By the AI, current."""
    flagged: int
    """Graded by the AI, with a flag."""
    by_hand: int
    blank: int
    stale: int
    open: int
    mean_points: Points | None
    """Average of the answers with a current result (blank ones count as 0); None without."""
    cohort: CohortState
    observations: int
    """Of its current cohort pass: observations and consistency warnings."""


@router.get(path="/exams/{exam_id}/grading/results")
def exercise_results(exam_id: int, session: SessionDep) -> list[ExerciseResultOut]:
    """Every exercise, form by form, with how its answers were graded."""
    cohorts: dict[int, ExerciseCohort] = cohort.states(session, get_exam(session, exam_id))
    return [
        ExerciseResultOut(
            exercise_id=found.exercise.id,
            form_id=found.exercise.form_id,
            label=found.exercise.label,
            title=found.exercise.title,
            max_points=found.exercise.max_points,
            answers=found.states.total(),
            graded=found.states["graded"],
            flagged=found.flagged,
            by_hand=found.by_hand,
            blank=found.states["blank"],
            stale=found.states["stale"],
            open=found.states["open"],
            mean_points=found.mean,
            cohort=cohorts[found.exercise.id].state,
            observations=len(cohort.current_observations(cohorts[found.exercise.id])),
        )
        for found in grading_results.exercise_results(session, exam_id)
    ]


class FlagOut(BaseModel):
    type: str
    """The AI's: unreadable, ambiguous, off_rubric, blank; TRACE's: invalid_output, partial."""
    reason: str
    region_hint: str


class StudentNameOut(BaseModel):
    id: int
    last_name: str
    first_name: str


class ObservationOut(BaseModel):
    id: int
    type: str
    """common_mistake, ambiguous_question, rubric_gap; or consistency (a warning)."""
    description: str
    pseudonyms: list[str]
    acknowledged_at: datetime | None


def _observation_out(observation: CohortObservation) -> ObservationOut:
    return ObservationOut(
        id=observation.id,
        type=observation.type,
        description=observation.description,
        pseudonyms=list(observation.pseudonyms),
        acknowledged_at=observation.acknowledged_at,
    )


class AnswerResultOut(BaseModel):
    sheet_id: int
    copy_id: int
    copy_number: int
    pseudonym: str
    student: StudentNameOut | None
    """Shown only when the teacher asks for names."""
    state: AnswerState
    points: Points | None
    """The answer's result: the teacher's own points, else the latest AI grade's (also a stale
    one's); None without points."""
    own: bool
    """The points are the teacher's own."""
    flags: list[FlagOut]
    warnings: list[int]
    """Ids of the current consistency warnings that name this answer."""
    parts: list[AnswerPartOut]
    vetoed: bool
    """The points are from grading it again after a veto."""
    example: bool
    """A calibration example: the teacher graded it too (the AI's points count)."""
    released: bool
    """The student has their report: nothing of the answer changes any more."""


class ExerciseAnswersOut(BaseModel):
    exercise_id: int
    label: str
    title: str | None
    max_points: PositivePoints
    answers: list[AnswerResultOut]
    """By copy number."""
    cohort: CohortState
    observations: list[ObservationOut]
    """Of the newest cohort pass: current if `cohort` is done, else out of date."""


@router.get(path="/exercises/{exercise_id}/results")
def exercise_answers(exercise_id: int, session: SessionDep) -> ExerciseAnswersOut:
    """Every copy's answer to the exercise with its latest result."""
    exercise, results = grading_results.answers_of_exercise(session, exercise_id)
    exam: Exam = get_exam(session, exercise.form.exam_id)
    return exercise_answers_out(exercise, results, cohort.states(session, exam)[exercise.id])


def exercise_answers_out(
    exercise: Exercise, results: list[AnswerResult], found: ExerciseCohort
) -> ExerciseAnswersOut:
    warnings: dict[str, list[CohortObservation]] = cohort.current_warnings(found)
    return ExerciseAnswersOut(
        exercise_id=exercise.id,
        label=exercise.label,
        title=exercise.title,
        max_points=exercise.max_points,
        answers=[answer_out(result, warnings) for result in results],
        cohort=found.state,
        observations=[_observation_out(o) for o in found.latest.observations]
        if found.latest is not None
        else [],
    )


class CriterionOut(BaseModel):
    id: str
    description: str
    max_points: Points


def criteria_out(exercise: Exercise) -> list[CriterionOut]:
    """Of the confirmed rubric, in its order; none without one."""
    version = exercise.confirmed_rubric
    if version is None:
        return []
    return [
        CriterionOut(id=c.id, description=c.description, max_points=c.max_points)
        for c in Rubric.model_validate(obj=version.rubric).criteria
    ]


class CriterionResultOut(BaseModel):
    criterion_id: str
    description: str
    """From the rubric the grade was made with."""
    max_points: Points | None
    points: Points
    comment: str


class GradeOut(BaseModel):
    id: int
    outcome: str
    """"graded", "blank" or "failed" (graded by hand in the review)."""
    points: Points | None
    transcription: str
    breakdown: list[CriterionResultOut]
    feedback: str
    flags: list[FlagOut]
    rubric_version: int | None
    teacher_context: str | None
    """The teacher's note this grade was made with (re-run with context)."""
    created_at: datetime


class OwnGradeOut(BaseModel):
    """The teacher's own points: they count instead of the AI's."""

    id: int
    points: Points
    breakdown: list[CriterionResultOut]
    feedback: str
    reason: OverrideReason | None
    note: str
    created_at: datetime


class CallOut(BaseModel):
    id: int
    attempt: int
    status: str
    """"ok", "invalid" (the checks rejected the result: `error` says why) or "error"."""
    error: str | None
    backend: str
    model: str | None
    prompt_version: str
    input_tokens: int | None
    output_tokens: int | None
    duration_ms: int | None
    response_raw: str | None
    of_grade: bool
    """The call the latest grade comes from."""
    created_at: datetime


class AnswerDetailOut(BaseModel):
    answer: AnswerResultOut
    exercise_id: int
    label: str
    title: str | None
    max_points: PositivePoints
    grade: GradeOut | None
    """The latest AI grade, also a stale one (`answer.state` says which)."""
    own_grade: OwnGradeOut | None
    point_step: PositivePoints
    criteria: list[CriterionOut]
    """Of the confirmed rubric: what own points are given for."""
    calls: list[CallOut]
    """Every AI request about this answer, newest first."""
    warnings: list[ObservationOut]
    """The current consistency warnings that name this answer."""
    example: ExampleResultOut | None
    """A calibration example: the teacher's points beside the AI's grade, which counts."""
    note: str | None
    """The teacher's note on the answer: goes into every grading of it until removed."""
    regrading: JobOut | None
    """The answer's re-run that hasn't finished, or the last one if it failed (`error`)."""


class ExampleResultOut(BaseModel):
    """A calibration example's result: the teacher's points per criterion and comment."""

    graded: bool
    points: Points | None
    breakdown: list[CriterionResultOut]
    comment: str


@router.get(path="/answer-sheets/{sheet_id}/result")
def answer_result(sheet_id: int, session: SessionDep) -> AnswerDetailOut:
    """One answer's result in full, with the AI calls behind it."""
    detail: AnswerDetail = grading_results.answer_detail(session, sheet_id)
    grade: AIGrade | None = detail.result.grade
    exam: Exam = get_exam(session, detail.exercise.form.exam_id)
    warnings: dict[str, list[CohortObservation]] = cohort.current_warnings(
        cohort.states(session, exam)[detail.exercise.id]
    )
    job: Job | None = teacher_notes.regrading(session, exam.id, sheet_id, grade)
    return AnswerDetailOut(
        answer=answer_out(detail.result, warnings),
        exercise_id=detail.exercise.id,
        label=detail.exercise.label,
        title=detail.exercise.title,
        max_points=detail.exercise.max_points,
        grade=None if grade is None else _grade_out(grade, detail),
        own_grade=_own_grade_out(detail),
        point_step=detail.exercise.point_step,
        criteria=criteria_out(detail.exercise),
        calls=[
            _call_out(call, of_grade=grade is not None and call.id == grade.llm_call_id)
            for call in detail.calls
        ],
        warnings=[
            _observation_out(o) for o in warnings.get(detail.result.answer.sheet.pseudonym, [])
        ],
        example=None if detail.result.example is None else _example_out(detail),
        note=detail.result.answer.sheet.teacher_note,
        regrading=None if job is None else JobOut.model_validate(job),
    )


class NoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=teacher_notes.MAX_NOTE)
    """Empty or None: the note goes."""


@router.put(path="/answer-sheets/{sheet_id}/note")
def save_note(sheet_id: int, body: NoteIn, session: SessionDep) -> AnswerDetailOut:
    """Sets or removes the answer's note; its grade is then out of date. 409
    `note_names_student`, `answer_blank`, `exam_not_graded`, `not_pseudonymized`."""
    teacher_notes.save_note(session, sheet_id, body.note)
    return answer_result(sheet_id, session)


@router.post(path="/answer-sheets/{sheet_id}/regrade", status_code=status.HTTP_201_CREATED)
def regrade(sheet_id: int, session: SessionDep, provider: ProviderDep) -> AnswerDetailOut:
    """Grades the answer again right away, with its note. 409 `regrade_running`,
    `grader_unavailable`, `answer_blank`, `exam_not_graded`, `not_pseudonymized`."""
    teacher_notes.regrade(
        session, sheet_id, grader_ready=provider is not None and provider.available
    )
    return answer_result(sheet_id, session)


def _example_out(detail: AnswerDetail) -> ExampleResultOut:
    example = detail.result.example
    assert example is not None
    return ExampleResultOut(
        graded=calibration.is_graded(example, detail.exercise),
        points=calibration.points_of(example) if example.breakdown else None,
        breakdown=_breakdown(example.breakdown, detail.rubric),
        comment=example.comment,
    )


def answer_out(
    result: AnswerResult, warnings: dict[str, list[CohortObservation]] | None = None
) -> AnswerResultOut:
    """An answer's latest result, as the Grading step and the Evaluation step show it;
    `warnings`: the current consistency warnings by pseudonym (none if not given)."""
    grade: AIGrade | None = result.grade
    student = result.student
    return AnswerResultOut(
        sheet_id=result.answer.sheet.id,
        copy_id=result.answer.sheet.submission_id,
        copy_number=result.copy_number,
        pseudonym=result.answer.sheet.pseudonym,
        student=None
        if student is None
        else StudentNameOut(
            id=student.id, last_name=student.last_name, first_name=student.first_name
        ),
        state=result.state,
        points=result.points,
        own=result.own is not None,
        vetoed=result.own is not None and result.own.kind == "veto_regrade",
        flags=_flags(grade.flags) if grade is not None else [],
        example=result.example is not None,
        released=result.answer.released,
        warnings=[o.id for o in (warnings or {}).get(result.answer.sheet.pseudonym, [])],
        parts=parts_out(result.answer),
    )


def _flags(flags: list[JSONObject]) -> list[FlagOut]:
    return [
        FlagOut(
            type=str(flag.get("type", "")),
            reason=str(flag.get("reason", "")),
            region_hint=str(flag.get("region_hint", "")),
        )
        for flag in flags
    ]


def _breakdown(
    items: Sequence[Mapping[str, object]], rubric: Rubric | None
) -> list[CriterionResultOut]:
    """Points per criterion (the AI's or the teacher's), described by the rubric they're for."""
    criteria = {c.id: c for c in rubric.criteria} if rubric is not None else {}
    found: list[CriterionResultOut] = []
    for item in items:
        criterion_id: str = str(item.get("criterion_id", ""))
        criterion = criteria.get(criterion_id)
        found.append(
            CriterionResultOut(
                criterion_id=criterion_id,
                description=criterion.description if criterion is not None else "",
                max_points=criterion.max_points if criterion is not None else None,
                points=Decimal(str(item.get("points", 0))),
                comment=str(item.get("comment", "")),
            )
        )
    return found


def _grade_out(grade: AIGrade, detail: AnswerDetail) -> GradeOut:
    return GradeOut(
        id=grade.id,
        outcome=grade.outcome,
        points=grade.points,
        transcription=grade.transcription,
        breakdown=_breakdown(grade.breakdown, detail.rubric),
        feedback=grade.feedback,
        flags=_flags(grade.flags),
        rubric_version=detail.rubric_version,
        teacher_context=grade.teacher_context,
        created_at=grade.created_at,
    )


def _own_grade_out(detail: AnswerDetail) -> OwnGradeOut | None:
    own = detail.result.own
    if own is None:
        return None
    return OwnGradeOut(
        id=own.id,
        points=own.points,
        breakdown=_breakdown(own.breakdown, detail.own_rubric),
        feedback=own.feedback,
        reason=cast("OverrideReason | None", own.reason),  # one of them (CHECK on the column)
        note=own.note,
        created_at=own.created_at,
    )


def _call_out(call: LLMCall, *, of_grade: bool) -> CallOut:
    usage: JSONObject = call.usage or {}
    tokens = usage.get("input_tokens"), usage.get("output_tokens")
    return CallOut(
        id=call.id,
        attempt=call.attempt,
        status=call.status,
        error=call.error,
        backend=call.backend,
        model=call.model,
        prompt_version=call.prompt_version,
        input_tokens=tokens[0] if isinstance(tokens[0], int) else None,
        output_tokens=tokens[1] if isinstance(tokens[1], int) else None,
        duration_ms=call.duration_ms,
        response_raw=call.response_raw,
        of_grade=of_grade,
        created_at=call.created_at,
    )
