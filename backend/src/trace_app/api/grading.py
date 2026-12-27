"""The grading run of an exam (Grading step): start it, how far it is, and what it found; and
the recent runs of every exam (the sidebar's run indicator)."""

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, status
from pydantic import BaseModel

from trace_app.api.answer_sheets import AnswerPartOut, parts_out
from trace_app.api.deps import ClaudeCliDep, SessionDep, SettingsDep
from trace_app.api.errors import ERROR_RESPONSES
from trace_app.api.jobs import JobOut
from trace_app.db.models.grading import AIGrade, LLMCall
from trace_app.domain.json import JSONObject
from trace_app.domain.points import Points, PositivePoints
from trace_app.domain.rubric import Rubric
from trace_app.llm.graders import grader_available
from trace_app.services import grading, grading_results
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
    run: JobOut | None
    """The latest run."""


class RunIn(BaseModel):
    start_at: datetime | None = None
    """Later: the run waits until then. Empty: now."""
    end_at: datetime | None = None
    """The run pauses by itself at this time."""


def _out(found: GradingProgress) -> GradingOut:
    return GradingOut(
        answers=found.answers,
        graded=found.graded,
        blank=found.blank,
        by_hand=found.by_hand,
        flagged=found.flagged,
        stale=found.stale,
        open=found.open,
        run=JobOut.model_validate(found.job) if found.job is not None else None,
    )


@router.get(path="/exams/{exam_id}/grading")
def get_grading(exam_id: int, session: SessionDep) -> GradingOut:
    return _out(grading.progress(session, exam_id))


@router.post(path="/exams/{exam_id}/grading/run", status_code=status.HTTP_201_CREATED)
def start_run(
    exam_id: int,
    body: RunIn,
    session: SessionDep,
    settings: SettingsDep,
    claude_cli: ClaudeCliDep,
) -> GradingOut:
    """Grades every answer without a current result. 409 `exam_not_grading`,
    `grading_running`, `grader_unavailable`, `not_pseudonymized`, `job_end_before_start`."""
    grading.start(
        session,
        exam_id,
        grader_ready=grader_available(settings.grader_backend, claude_cli),
        start_at=body.start_at,
        end_at=body.end_at,
    )
    return _out(grading.progress(session, exam_id))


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


@router.get(path="/exams/{exam_id}/grading/results")
def exercise_results(exam_id: int, session: SessionDep) -> list[ExerciseResultOut]:
    """Every exercise, form by form, with how its answers were graded."""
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
            by_hand=found.states["failed"],
            blank=found.states["blank"],
            stale=found.states["stale"],
            open=found.states["open"],
            mean_points=found.mean,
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


class AnswerResultOut(BaseModel):
    sheet_id: int
    copy_id: int
    copy_number: int
    pseudonym: str
    student: StudentNameOut | None
    """Shown only when the teacher asks for names."""
    state: AnswerState
    points: Points | None
    """The latest grade's (also a stale one's); None without points."""
    flags: list[FlagOut]
    parts: list[AnswerPartOut]


class ExerciseAnswersOut(BaseModel):
    exercise_id: int
    label: str
    title: str | None
    max_points: PositivePoints
    answers: list[AnswerResultOut]
    """By copy number."""


@router.get(path="/exercises/{exercise_id}/results")
def exercise_answers(exercise_id: int, session: SessionDep) -> ExerciseAnswersOut:
    """Every copy's answer to the exercise with its latest result."""
    exercise, results = grading_results.answers_of_exercise(session, exercise_id)
    return ExerciseAnswersOut(
        exercise_id=exercise.id,
        label=exercise.label,
        title=exercise.title,
        max_points=exercise.max_points,
        answers=[_answer_out(result) for result in results],
    )


class CriterionResultOut(BaseModel):
    criterion_id: str
    description: str
    """From the rubric the grade was made with."""
    max_points: Points | None
    points: Points
    comment: str


class GradeOut(BaseModel):
    outcome: str
    """"graded", "blank" or "failed" (graded by hand in the review)."""
    points: Points | None
    transcription: str
    breakdown: list[CriterionResultOut]
    feedback: str
    flags: list[FlagOut]
    rubric_version: int | None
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
    """The latest grade, also a stale one (`answer.state` says which)."""
    calls: list[CallOut]
    """Every AI request about this answer, newest first."""


@router.get(path="/answer-sheets/{sheet_id}/result")
def answer_result(sheet_id: int, session: SessionDep) -> AnswerDetailOut:
    """One answer's result in full, with the AI calls behind it."""
    detail: AnswerDetail = grading_results.answer_detail(session, sheet_id)
    grade: AIGrade | None = detail.result.grade
    return AnswerDetailOut(
        answer=_answer_out(detail.result),
        exercise_id=detail.exercise.id,
        label=detail.exercise.label,
        title=detail.exercise.title,
        max_points=detail.exercise.max_points,
        grade=None if grade is None else _grade_out(grade, detail),
        calls=[
            _call_out(call, of_grade=grade is not None and call.id == grade.llm_call_id)
            for call in detail.calls
        ],
    )


def _answer_out(result: AnswerResult) -> AnswerResultOut:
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
        points=grade.points if grade is not None else None,
        flags=_flags(grade.flags) if grade is not None else [],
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


def _grade_out(grade: AIGrade, detail: AnswerDetail) -> GradeOut:
    rubric: Rubric | None = detail.rubric
    criteria = {c.id: c for c in rubric.criteria} if rubric is not None else {}
    return GradeOut(
        outcome=grade.outcome,
        points=grade.points,
        transcription=grade.transcription,
        breakdown=[
            CriterionResultOut(
                criterion_id=(cid := str(item.get("criterion_id", ""))),
                description=c.description if (c := criteria.get(cid)) is not None else "",
                max_points=c.max_points if c is not None else None,
                points=Decimal(str(item.get("points", 0))),
                comment=str(item.get("comment", "")),
            )
            for item in grade.breakdown
        ],
        feedback=grade.feedback,
        flags=_flags(grade.flags),
        rubric_version=detail.rubric_version,
        created_at=grade.created_at,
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
