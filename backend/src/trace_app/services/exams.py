"""Use cases for exams: create, copy, edit, variants, start the scans; the defaults for new
exams. Deleting: services/trash.py.

Every exam starts as a class exam with one form. "Add variant" turns that form into variant
A and adds a copy as B; removing variants until one is left makes it a class exam again.

What can change depends on the exam's status (spec §5), and nothing changes while its class
or module is archived:

- **Structure** (exam code, variants, the list of exercises): only in `setup`. Starting the
  scans locks it, since scans and regions refer to it.
- **Content** (title, date, settings; tasks, sample solutions, points, rubrics, figures): in
  `setup` and `ingest`, until grading starts.
- A **variant for a late exam** (services/late_exams.py) can change in both ways until its first
  scan arrives, also while the others are graded or reviewed.

Any exam can be copied into an active course (to reuse it, e.g. next year); copied rubrics
are drafts.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.sql.elements import ColumnElement

from trace_app.db.base import WITH_TRASH
from trace_app.db.models.absence import Absence
from trace_app.db.models.course import Course
from trace_app.db.models.exam import Exam, ExamForm, Exercise, Figure, RubricVersion
from trace_app.db.models.region import Region
from trace_app.db.models.report import Report
from trace_app.db.models.scan import Submission, Upload
from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.db.models.setting import Setting
from trace_app.domain.exam_codes import (
    ExamCodeError,
    check_code,
    marker_code,
    next_variant,
    suggest_code,
)
from trace_app.domain.exam_settings import ExamSettings, GradeScaleSettings, Language, as_language
from trace_app.domain.exam_status import ExamStatus, StatusChangeError, check_change
from trace_app.domain.json import JSONObject, json_of
from trace_app.domain.names import clean
from trace_app.services import audit, batch
from trace_app.services.batch import get_all
from trace_app.services.classes import get_active_class
from trace_app.services.courses import get_course
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.jobs import list_jobs
from trace_app.services.modules import get_active_module
from trace_app.services.released import check_exam_open, check_form_open

EXAM_DEFAULTS_KEY: str = "exam_defaults"


# ---- Reading ----------------------------------------------------------------------------


def list_exams(session: Session, archived: bool = False) -> list[Exam]:
    """The active exams, or with `archived` the archived ones and those of archived classes;
    newest first."""
    is_archived: ColumnElement[bool] = or_(
        Exam.archived_at.is_not(other=None), SchoolClass.archived_at.is_not(other=None)
    )
    return _sorted(
        session,
        statement=select(Exam)
        .join(target=Exam.course)
        .join(target=Course.school_class)
        .where(is_archived if archived else ~is_archived),
    )


def list_exams_of_course(session: Session, course_id: int) -> list[Exam]:
    get_course(session, course_id)  # 404s for an unknown course
    return _sorted(session, statement=select(Exam).where(Exam.course_id == course_id))


def get_exam(session: Session, exam_id: int) -> Exam:
    """The exam with its forms, their exercises and the exercises' rubric versions."""
    exam: Exam | None = session.scalars(
        statement=select(Exam)
        .where(Exam.id == exam_id)
        .options(
            joinedload(Exam.course).joinedload(Course.school_class),
            joinedload(Exam.course).joinedload(Course.module),
            joinedload(Exam.copied_from),
            selectinload(Exam.forms)
            .selectinload(ExamForm.exercises)
            .selectinload(Exercise.rubric_versions),
        )
        .execution_options(populate_existing=True)  # fresh, even if loaded before
    ).one_or_none()
    if exam is None:
        raise NotFoundError(what="exam", id=exam_id)
    return exam


def suggest_exam_code(session: Session, course_id: int) -> str:
    """Module, class and the course's next number, e.g. "M319-INF23A-02"; never taken."""
    course: Course = get_course(session, course_id)
    count: int = (
        session.scalar(statement=select(func.count(Exam.id)).where(Exam.course_id == course_id))
        or 0
    )
    return suggest_code(
        module_code=course.module.code,
        class_name=course.school_class.name,
        start=count + 1,
        taken=_taken_codes(session),
    )


# ---- Exams ------------------------------------------------------------------------------


def create_exam(
    session: Session,
    course_id: int,
    title: str,
    exam_date: date,
    exam_code: str | None,
    is_evaluation: bool = False,
) -> Exam:
    """A class exam with one empty form. Settings come from the defaults for new exams, the
    language from the exam created last (German the first time); no code: the suggestion."""
    course: Course = _active_course(session, course_id)
    code: str = (
        _valid_code(exam_code, variants=False)
        if exam_code is not None
        else suggest_exam_code(session, course_id)
    )
    _check_codes_free(session, codes=[code])
    exam = Exam(
        course=course,
        title=clean(text=title),
        exam_date=exam_date,
        language=_last_language(session),
        exam_code=code,
        mode="class",
        is_evaluation=is_evaluation,
        settings=json_of(model=get_exam_defaults(session)),
        grade_scale=json_of(model=GradeScaleSettings()),
    )
    exam.forms.append(ExamForm(kind="class", label=None, marker_code=code))
    session.add(instance=exam)
    audit.record(
        session, entity=exam, action="created", payload={"title": exam.title, "code": code}
    )
    session.commit()
    return get_exam(session, exam.id)


def copy_exam(
    session: Session,
    exam_id: int,
    course_id: int,
    title: str,
    exam_date: date,
    exam_code: str | None,
) -> Exam:
    """A new exam in setup in `course_id`, made from `exam_id`: any exam, also one past setup
    or of an archived class (last year's exams are the ones reused). Copied: its forms (a class
    exam or variants), their exercises with titles, tasks, sample solutions, points and
    figures, its language, settings and grade scale. Every rubric arrives as draft 1, to be
    looked at and confirmed again before grading. The copy remembers its source. No code: the
    suggestion for the course."""
    source: Exam = get_exam(session, exam_id)
    forms: list[ExamForm] = []
    for form in source.forms:
        copy = ExamForm(kind=form.kind, label=form.label)
        copy.exercises = [_copy(exercise) for exercise in form.exercises]
        forms.append(copy)
    return create_exam_from(
        session,
        course_id,
        exam=Exam(
            title=clean(text=title),
            exam_date=exam_date,
            language=source.language,
            mode=source.mode,
            settings=source.settings,
            grade_scale=source.grade_scale,
        ),
        forms=forms,
        exam_code=exam_code,
        payload={"copied_from": source.exam_code},
        copied_from=source,
    )


def create_exam_from(
    session: Session,
    course_id: int,
    exam: Exam,
    forms: Sequence[ExamForm],
    exam_code: str | None,
    payload: JSONObject,
    copied_from: Exam | None = None,
) -> Exam:
    """A new exam in setup in `course_id` from parts made elsewhere (a copy, an exam file):
    `exam` with its title, date, language, mode, settings and grade scale; `forms` with kind,
    label and exercises. Settings and grade scale are checked again (an old exam's JSON gets
    today's defaults for new fields); the code is `exam_code` or the course's suggestion, the
    marker codes follow from it. Nothing touches the session before the checks passed."""
    course: Course = _active_course(session, course_id)
    code: str = _valid_code(
        exam_code if exam_code is not None else suggest_exam_code(session, course_id),
        variants=exam.mode == "variants",  # room for "-A"
    )
    _check_codes_free(session, codes=[code, *(_marker(code, form) for form in forms)])
    exam.exam_code = code
    exam.settings = json_of(model=ExamSettings.model_validate(obj=exam.settings))
    exam.grade_scale = json_of(model=GradeScaleSettings.model_validate(obj=exam.grade_scale))
    for form in forms:
        form.marker_code = _marker(code, form)
        exam.forms.append(form)
    exam.course = course
    exam.copied_from = copied_from
    session.add(instance=exam)
    audit.record(
        session,
        entity=exam,
        action="created",
        payload={"title": exam.title, "code": code} | payload,
    )
    session.commit()
    return get_exam(session, exam.id)


def edit_exam(
    session: Session,
    exam_id: int,
    title: str,
    exam_date: date,
    language: Language,
    exam_code: str,
    settings: ExamSettings,
    grade_scale: GradeScaleSettings,
    is_evaluation: bool,
) -> Exam:
    """A change to whether it's an evaluation exam keeps any points the teacher imported;
    they show again if it's switched back."""
    exam: Exam = get_exam(session, exam_id)
    check_content_changeable(session, exam)
    code: str = _valid_code(exam_code, variants=exam.mode == "variants")
    old: JSONObject = _fields(exam)
    new: JSONObject = {
        "title": clean(text=title),
        "exam_date": exam_date.isoformat(),
        "language": language,
        "exam_code": code,
        "settings": json_of(model=settings),
        "grade_scale": json_of(model=grade_scale),
        "is_evaluation": is_evaluation,
    }
    changes: JSONObject = audit.changes(old=old, new=new)
    if not changes:
        return exam
    if code != exam.exam_code:
        check_structure_changeable(session, exam)  # scans and markers know the old code
        _check_codes_free(
            session, codes=[code, *(_marker(code, f) for f in exam.forms)], exam_id=exam_id
        )
        exam.exam_code = code
        for form in exam.forms:
            form.marker_code = _marker(code, form)
    exam.title, exam.exam_date, exam.language = clean(text=title), exam_date, language
    exam.settings, exam.grade_scale = json_of(model=settings), json_of(model=grade_scale)
    exam.is_evaluation = is_evaluation
    audit.record(session, entity=exam, action="edited", payload=changes)
    session.commit()
    return get_exam(session, exam_id)


def check_structure_changeable(session: Session, exam: Exam) -> None:
    """For the exam code, variants and the list of exercises: 409 unless the exam is in setup
    and its class and module are active."""
    if exam.status != ExamStatus.SETUP:
        raise ConflictError(
            code="exam_structure_locked",
            message=(
                f"The scans of exam {exam.exam_code} have started: its code, variants and "
                "exercises are locked"
            ),
            ids=[exam.id],
        )
    check_active(session, exam)


def check_content_changeable(session: Session, exam: Exam) -> None:
    """For the settings: 409 once grading has started, once reports are out, and while the
    class or module is archived."""
    check_before_grading(session, exam)
    check_exam_open(exam)  # 409 exam_released


def check_before_grading(session: Session, exam: Exam) -> None:
    """409 `exam_locked` once grading has started; `class_archived`, `module_archived`."""
    if exam.status not in {ExamStatus.SETUP, ExamStatus.INGEST}:
        raise ConflictError(
            code="exam_locked",
            message=f"Grading of exam {exam.exam_code} has started: it can't change here",
            ids=[exam.id],
        )
    check_active(session, exam)


LATE_POSSIBLE: frozenset[ExamStatus] = frozenset(
    {ExamStatus.INGEST, ExamStatus.GRADING, ExamStatus.REVIEW, ExamStatus.RELEASED}
)
"""While a student can still write the exam later: the scans have started, the exam isn't final."""


def check_form_structure_changeable(session: Session, form: ExamForm) -> None:
    """For a form's list of exercises, and removing the form: as `check_structure_changeable`,
    or while it's a late variant in preparation."""
    if _prepared_late(form):
        check_active(session, form.exam)
    else:
        check_structure_changeable(session, form.exam)


def check_form_content_changeable(session: Session, form: ExamForm) -> None:
    """For a form's texts, points, rubrics and figures: until grading starts and while no report
    on it is out (409 `form_released`), or while it's a late variant in preparation."""
    if _prepared_late(form):
        check_active(session, form.exam)
    else:
        check_before_grading(session, form.exam)
        check_form_open(form)


def _prepared_late(form: ExamForm) -> bool:
    return ExamStatus(form.exam.status) in LATE_POSSIBLE and form.in_preparation


CONFIRMED: frozenset[ExamStatus] = frozenset(
    {ExamStatus.GRADING, ExamStatus.REVIEW, ExamStatus.RELEASED, ExamStatus.FINAL}
)
"""The statuses after the pseudonymization is confirmed (services/pseudonymization.py)."""


def check_pseudonymized(exam: Exam) -> None:
    """Every AI request with answer content calls this first: 409 `not_pseudonymized`
    before the teacher has confirmed the pseudonymization."""
    if ExamStatus(exam.status) not in CONFIRMED:
        raise ConflictError(
            code="not_pseudonymized",
            message=f"Confirm the pseudonymization of exam {exam.exam_code} before grading",
            ids=[exam.id],
        )


def check_active(session: Session, exam: Exam) -> None:
    """Every change of an exam: archived ones are read-only (409 `exam_archived`), as is
    everything of an archived class or module."""
    if exam.archived_at is not None:
        raise ConflictError(
            code="exam_archived",
            message=f"Exam {exam.exam_code} is archived: unarchive it first",
            ids=[exam.id],
        )
    check_course_active(session, exam)


def check_course_active(session: Session, exam: Exam) -> None:
    get_active_class(session, exam.course.class_id)  # 409 class_archived
    get_active_module(session, exam.course.module_id)  # 409 module_archived


def set_archived(session: Session, exam_ids: Sequence[int], archived: bool) -> None:
    """Archive exams, or unarchive them; those in that state already stay as they are. Their
    marks still count in the gradebook. 409 `exam_busy` while there is work to do on one: its
    results would change an exam that is read-only."""
    exams: list[Exam] = get_all(session, model=Exam, ids=exam_ids, what="exam")
    if archived and (busy := [e.id for e in exams if list_jobs(session, e.id, active=True)]):
        raise ConflictError(
            code="exam_busy", message="TRACE is still working on this exam", ids=busy
        )
    batch.set_archived(session, rows=exams, archived=archived)


# ---- Status -------------------------------------------------------------------------------


def start_scans(session: Session, exam_id: int) -> Exam:
    """setup → ingest, once every form has an exercise (409 `exam_form_empty` with the empty
    forms). Rubrics may still be drafts: they must be confirmed before grading."""
    exam: Exam = get_exam(session, exam_id)
    check_active(session, exam)
    check_status_change(exam, new=ExamStatus.INGEST)
    empty: list[ExamForm] = [form for form in exam.forms if not form.exercises]
    if empty:
        raise ConflictError(
            code="exam_form_empty",
            message="Every form needs at least one exercise before the scans",
            ids=[form.id for form in empty],
        )
    return set_status(session, exam, new=ExamStatus.INGEST)


def back_to_setup(session: Session, exam_id: int) -> Exam:
    """ingest → setup, which unlocks the structure again; not once scans are uploaded (their
    pages belong to the exam's forms)."""
    exam: Exam = get_exam(session, exam_id)
    check_active(session, exam)
    check_status_change(exam, new=ExamStatus.SETUP)
    if (
        session.scalar(statement=select(Upload.id).where(Upload.exam_id == exam.id).limit(1))
        is not None
    ):
        raise ConflictError(
            code="exam_has_scans",
            message=f"Exam {exam.exam_code} has scans: delete them to go back to setup",
            ids=[exam.id],
        )
    for form in exam.forms:
        form.added_late = False  # in setup, every variant is an ordinary one
    return set_status(session, exam, new=ExamStatus.SETUP)


@dataclass(frozen=True)
class IngestProgress:
    """How far the work between "Start scans" and grading is, for the step bar: the Scans step
    is done once there are copies and every upload is ready, the Regions step once every
    exercise and every form has its region and name box, the Students step once every copy has
    its student and variant and every student of the class has a copy or is marked absent.

    Regions are counted only on the forms that need them: those with copies. Regions are drawn
    on a copy, so a variant nobody wrote couldn't get any. While a copy's variant is still
    open (or there are no copies yet), every form needs them, but for a late variant still in
    preparation."""

    copies: int
    uploads_not_ready: int
    """Still being prepared, or stopped (to delete and upload again)."""
    exercises_without_region: int
    """Exercises no template region shows, of the forms that need regions."""
    forms_without_name_box: int
    """Forms that need regions but have no name box: the name the AI must not see, and the
    picture the Students step matches by."""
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


def ingest_progress(session: Session, exam: Exam) -> IngestProgress:
    copies: Sequence[tuple[int | None, int | None]] = session.execute(
        select(Submission.student_id, Submission.form_id).where(Submission.exam_id == exam.id)
    ).all()
    sent: Sequence[datetime | None] = session.scalars(
        select(Report.sent_at)
        .join(Submission, Submission.id == Report.submission_id)
        .where(Submission.exam_id == exam.id, Report.kind == "provisional")
    ).all()
    written: set[int | None] = {form for _, form in copies}
    forms: list[ExamForm] = [
        form for form in exam.forms_in_use if not copies or None in written or form.id in written
    ]
    exercise_ids: list[int] = [e.id for form in forms for e in form.exercises]
    template: Sequence[tuple[int, str, int | None]] = session.execute(
        select(Region.form_id, Region.kind, Region.exercise_id).where(
            Region.form_id.in_([form.id for form in forms]),
            Region.submission_id.is_(None),
            Region.kind.in_(["answer", "name"]),
        )
    ).all()
    drawn: set[int | None] = {exercise for _, kind, exercise in template if kind == "answer"}
    named: set[int] = {form for form, kind, _ in template if kind == "name"}
    absent: set[int] = set(
        session.scalars(select(Absence.student_id).where(Absence.exam_id == exam.id))
    )
    return IngestProgress(
        copies=len(copies),
        copies_released=len(sent),
        reports_to_send=sum(at is None for at in sent),
        uploads_not_ready=session.scalar(
            select(func.count())
            .select_from(Upload)
            .where(Upload.exam_id == exam.id, Upload.split_method.is_(None))
        )
        or 0,
        exercises_without_region=sum(i not in drawn for i in exercise_ids),
        forms_without_name_box=sum(form.id not in named for form in forms),
        copies_without_student=sum(student is None for student, _ in copies),
        copies_without_variant=sum(form is None for _, form in copies),
        students_missing=session.scalar(
            select(func.count())
            .select_from(Student)
            .where(
                Student.class_id == exam.course.class_id,
                Student.left_at.is_(None),
                Student.id.not_in({student for student, _ in copies if student is not None}),
                Student.id.not_in(absent),
            )
        )
        or 0,
        absent=len(absent),
    )


def check_status_change(exam: Exam, new: ExamStatus) -> None:
    try:
        check_change(current=ExamStatus(exam.status), new=new)
    except StatusChangeError as error:
        raise ConflictError(code="exam_status_change", message=str(error), ids=[exam.id]) from error


def check_not_final(exam: Exam) -> None:
    """409 `exam_final`: a finished exam is read-only until it's opened again."""
    if ExamStatus(exam.status) == ExamStatus.FINAL:
        raise ConflictError(
            code="exam_final", message=f"Exam {exam.exam_code} is finished", ids=[exam.id]
        )


def set_status(session: Session, exam: Exam, new: ExamStatus) -> Exam:
    audit.record(
        session,
        entity=exam,
        action="status_changed",
        payload={"from": exam.status, "to": new.value},
    )
    exam.status = new
    session.commit()
    return get_exam(session, exam.id)


# ---- Variants ---------------------------------------------------------------------------


def add_variant(session: Session, exam_id: int, copy_from: int | None) -> Exam:
    """A new variant, copied from the form `copy_from` (default: the first form): exercises
    with task, sample solution and points, their latest rubric as a draft. A class exam
    becomes a variant exam first: its form turns into variant A."""
    exam: Exam = get_exam(session, exam_id)
    check_structure_changeable(session, exam)
    insert_variant(session, exam, copy_from)
    session.commit()
    return get_exam(session, exam_id)


def insert_variant(
    session: Session, exam: Exam, copy_from: int | None, late: bool = False
) -> ExamForm:
    """`add_variant` without its check and commit, flushed (the form has its id)."""
    source: ExamForm = _source_form(exam, copy_from)
    _valid_code(exam.exam_code, variants=True)  # room for "-A"
    becomes_variants: bool = exam.mode == "class"
    label: str = "B" if becomes_variants else _next_label(exam)
    # Checked before anything changes, so a clash is a clear 409, not the unique index's error.
    _check_codes_free(
        session,
        codes=[marker_code(exam_code=exam.exam_code, variant=v) for v in ("A", label)]
        if becomes_variants
        else [marker_code(exam_code=exam.exam_code, variant=label)],
        exam_id=exam.id,
    )
    if becomes_variants:
        first: ExamForm = exam.forms[0]
        first.kind, first.label = "variant", "A"
        first.marker_code = _marker(exam.exam_code, first)
        exam.mode = "variants"
        audit.record(session, entity=first, action="became_variant", payload={"label": "A"})
    form = ExamForm(
        kind="variant",
        label=label,
        marker_code=marker_code(exam_code=exam.exam_code, variant=label),
        added_late=late,
    )
    form.exercises = [_copy(exercise) for exercise in source.exercises]
    exam.forms.append(form)
    audit.record(
        session,
        entity=form,
        action="created",
        payload={"label": label, "copied_from": source.label, "late": late},
    )
    session.flush()
    return form


def delete_forms(session: Session, form_ids: Sequence[int]) -> None:
    """Remove variants, with their exercises; all of them or none. An exam keeps at least
    one form; with one left it becomes a class exam again (its marker code: the exam code)."""
    forms: list[ExamForm] = get_all(session, model=ExamForm, ids=form_ids, what="form")
    exams: dict[int, Exam] = {
        exam_id: get_exam(session, exam_id) for exam_id in dict.fromkeys(f.exam_id for f in forms)
    }
    for form in forms:
        check_form_structure_changeable(session, form)
    for exam in exams.values():
        if all(form in forms for form in exam.forms):
            raise ConflictError(
                code="exam_needs_a_form",
                message=f"Exam {exam.exam_code} keeps at least one form",
                ids=[f.id for f in forms if f.exam_id == exam.id],
            )
    for form in forms:
        audit.record(session, entity=form, action="deleted", payload={"label": form.label})
        exams[form.exam_id].forms.remove(form)  # delete-orphan: deleted at the flush
    session.flush()
    for exam in exams.values():
        if len(exam.forms) == 1:
            last: ExamForm = exam.forms[0]
            audit.record(
                session, entity=last, action="became_class_form", payload={"label": last.label}
            )
            last.kind, last.label, last.marker_code = "class", None, exam.exam_code
            exam.mode = "class"
    session.commit()


# ---- Defaults for new exams -------------------------------------------------------------


def get_exam_defaults(session: Session) -> ExamSettings:
    """The Settings page's "Defaults for new exams"; TRACE's own until changed there."""
    setting: Setting | None = _defaults_row(session)
    return ExamSettings() if setting is None else ExamSettings.model_validate(obj=setting.value)


def set_exam_defaults(session: Session, defaults: ExamSettings) -> ExamSettings:
    """Only new exams use them; existing exams keep their settings."""
    setting: Setting | None = _defaults_row(session)
    old: JSONObject = json_of(model=get_exam_defaults(session))
    new: JSONObject = json_of(model=defaults)
    changes: JSONObject = audit.changes(old=old, new=new)
    if changes:
        if setting is None:
            setting = Setting(key=EXAM_DEFAULTS_KEY, value=new)
            session.add(instance=setting)
        else:
            setting.value = new
        audit.record(session, entity=setting, action="edited", payload=changes)
        session.commit()
    return defaults


# ---- Helpers ----------------------------------------------------------------------------


def _active_course(session: Session, course_id: int) -> Course:
    """The course, to put a new exam into: 409 while its class or module is archived."""
    course: Course = get_course(session, course_id)
    get_active_class(session, course.class_id)
    get_active_module(session, course.module_id)
    return course


def _sorted(session: Session, statement: Select[Exam]) -> list[Exam]:
    """Newest exam first, with course, class and module loaded for lists."""
    return list(
        session.scalars(
            statement=statement.options(
                joinedload(Exam.course).joinedload(Course.school_class),
                joinedload(Exam.course).joinedload(Course.module),
                selectinload(Exam.forms)  # for the readiness: exercises and their rubrics
                .selectinload(ExamForm.exercises)
                .selectinload(Exercise.rubric_versions),
                selectinload(Exam.forms).selectinload(ExamForm.submissions),  # for `released`
            ).order_by(Exam.exam_date.desc(), Exam.id.desc())
        )
    )


def _valid_code(code: str, variants: bool) -> str:
    try:
        return check_code(code=code, variants=variants)
    except ExamCodeError as error:
        raise ConflictError(code="exam_code_invalid", message=str(error)) from error


def _taken_codes(session: Session, exam_id: int | None = None) -> set[str]:
    """Every exam code and marker code of the other exams (all of them: archived ones and those
    in the trash too)."""
    exam_codes = select(Exam.exam_code).where(Exam.id != exam_id)
    markers = select(ExamForm.marker_code).where(ExamForm.exam_id != exam_id)
    codes = session.scalars(statement=exam_codes, execution_options=WITH_TRASH)
    return set(codes) | set(session.scalars(statement=markers))


def _check_codes_free(session: Session, codes: Sequence[str], exam_id: int | None = None) -> None:
    """None of `codes` may be another exam's code or marker code: a scan must find exactly
    one form."""
    taken: set[str] = _taken_codes(session, exam_id)
    clashes: list[str] = [code for code in codes if code in taken]
    if clashes:
        in_trash: bool = clashes[0] in _codes_in_trash(session)
        raise ConflictError(
            code="exam_code_in_trash" if in_trash else "exam_code_taken",
            message=f"The code {clashes[0]} is taken",
        )


def _codes_in_trash(session: Session) -> set[str]:
    rows = session.execute(
        select(Exam.exam_code, ExamForm.marker_code)
        .join(ExamForm, ExamForm.exam_id == Exam.id)
        .where(Exam.trash_id.is_not(None)),
        execution_options=WITH_TRASH,
    )
    return {code for row in rows for code in row}


def _marker(exam_code: str, form: ExamForm) -> str:
    return marker_code(exam_code=exam_code, variant=form.label if form.kind == "variant" else None)


def _next_label(exam: Exam) -> str:
    try:
        return next_variant(existing=[f.label for f in exam.forms if f.label is not None])
    except ExamCodeError as error:
        raise ConflictError(code="too_many_variants", message=str(error)) from error


def _source_form(exam: Exam, copy_from: int | None) -> ExamForm:
    if copy_from is None:
        return exam.forms[0]
    source: ExamForm | None = next((f for f in exam.forms if f.id == copy_from), None)
    if source is None:
        raise NotFoundError(what="form", id=copy_from)
    return source


def _copy(exercise: Exercise) -> Exercise:
    """The exercise for a new variant or a copied exam, with its figures; its latest rubric
    (draft or confirmed) as draft 1."""
    copy = Exercise(
        position=exercise.position,
        label=exercise.label,
        title=exercise.title,
        task=exercise.task,
        max_points=exercise.max_points,
        point_step=exercise.point_step,
        sample_solution=exercise.sample_solution,
    )
    if exercise.rubric_versions:
        latest: RubricVersion = exercise.rubric_versions[-1]
        copy.rubric_versions.append(
            RubricVersion(version=1, rubric=latest.rubric, origin=latest.origin)
        )
    copy.figures = [  # the same pictures: the files are shared
        Figure(
            name=figure.name,
            sha256=figure.sha256,
            media_type=figure.media_type,
            width=figure.width,
            height=figure.height,
            pixel_ratio=figure.pixel_ratio,
            origin=figure.origin,
        )
        for figure in exercise.figures
    ]
    return copy


def _last_language(session: Session) -> Language:
    language: str | None = session.scalar(
        statement=select(Exam.language).order_by(Exam.created_at.desc(), Exam.id.desc()).limit(1)
    )
    return as_language(language or "de")


def _defaults_row(session: Session) -> Setting | None:
    return session.scalar(statement=select(Setting).where(Setting.key == EXAM_DEFAULTS_KEY))


def _fields(exam: Exam) -> JSONObject:
    return {
        "title": exam.title,
        "exam_date": exam.exam_date.isoformat(),
        "language": exam.language,
        "exam_code": exam.exam_code,
        "settings": exam.settings,
        "grade_scale": exam.grade_scale,
        "is_evaluation": exam.is_evaluation,
    }
