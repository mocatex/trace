"""Use cases for exams: create, copy, edit, variants, delete; the defaults for new exams.

Every exam starts as a class exam with one form. "Add variant" turns that form into variant
A and adds a copy as B; removing variants until one is left makes it a class exam again.
Exams change only in `setup` and only while their class and module are active. Any exam can
be copied into an active course (to reuse it, e.g. next year); copied rubrics are drafts.
"""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy.sql.elements import BinaryExpression

from trace_app.db.models.course import Course
from trace_app.db.models.exam import Exam, ExamForm, Exercise, Figure, RubricVersion
from trace_app.db.models.school_class import SchoolClass
from trace_app.db.models.setting import Setting
from trace_app.domain.exam_codes import (
    ExamCodeError,
    check_code,
    marker_code,
    next_variant,
    suggest_code,
)
from trace_app.domain.exam_settings import ExamSettings, GradeScaleSettings, Language, as_language
from trace_app.domain.exam_status import ExamStatus
from trace_app.domain.json import JSONObject, json_of
from trace_app.domain.names import clean
from trace_app.services import audit
from trace_app.services.batch import delete_all_or_nothing, get_all
from trace_app.services.classes import get_active_class
from trace_app.services.courses import get_course
from trace_app.services.errors import ConflictError, NotFoundError
from trace_app.services.modules import get_active_module

EXAM_DEFAULTS_KEY: str = "exam_defaults"


# ---- Reading ----------------------------------------------------------------------------


def list_exams(session: Session, archived: bool = False) -> list[Exam]:
    """The exams of the active classes, or with `archived` those of the archived classes;
    newest first."""
    is_archived: BinaryExpression[bool] = SchoolClass.archived_at.is_not(other=None)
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
    session: Session, course_id: int, title: str, exam_date: date, exam_code: str | None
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
    course: Course = _active_course(session, course_id)
    code: str = _valid_code(
        exam_code if exam_code is not None else suggest_exam_code(session, course_id),
        variants=source.mode == "variants",  # room for "-A"
    )
    _check_codes_free(session, codes=[code, *(_marker(code, form) for form in source.forms)])
    exam = Exam(
        course=course,
        title=clean(text=title),
        exam_date=exam_date,
        language=source.language,
        exam_code=code,
        mode=source.mode,
        # Checked again on the way: an old exam's JSON gets today's defaults for new fields.
        settings=json_of(model=ExamSettings.model_validate(obj=source.settings)),
        grade_scale=json_of(model=GradeScaleSettings.model_validate(obj=source.grade_scale)),
        copied_from=source,
    )
    for form in source.forms:
        copy = ExamForm(kind=form.kind, label=form.label, marker_code=_marker(code, form))
        copy.exercises = [_copy(exercise) for exercise in form.exercises]
        exam.forms.append(copy)
    session.add(instance=exam)
    audit.record(
        session,
        entity=exam,
        action="created",
        payload={"title": exam.title, "code": code, "copied_from": source.exam_code},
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
) -> Exam:
    exam: Exam = get_changeable_exam(session, exam_id)
    code: str = _valid_code(exam_code, variants=exam.mode == "variants")
    old: JSONObject = _fields(exam)
    new: JSONObject = {
        "title": clean(text=title),
        "exam_date": exam_date.isoformat(),
        "language": language,
        "exam_code": code,
        "settings": json_of(model=settings),
        "grade_scale": json_of(model=grade_scale),
    }
    changes: JSONObject = audit.changes(old=old, new=new)
    if not changes:
        return exam
    if code != exam.exam_code:
        _check_codes_free(
            session, codes=[code, *(_marker(code, f) for f in exam.forms)], exam_id=exam_id
        )
        exam.exam_code = code
        for form in exam.forms:
            form.marker_code = _marker(code, form)
    exam.title, exam.exam_date, exam.language = clean(text=title), exam_date, language
    exam.settings, exam.grade_scale = json_of(model=settings), json_of(model=grade_scale)
    audit.record(session, entity=exam, action="edited", payload=changes)
    session.commit()
    return get_exam(session, exam_id)


def delete_exams(session: Session, exam_ids: Sequence[int]) -> None:
    """All of them, or none. Only exams in setup: they hold no student data yet. Later
    states go through the trash (M14)."""
    exams: list[Exam] = get_all(session, model=Exam, ids=exam_ids, what="exam")
    for exam in exams:
        check_changeable(session, exam)
    delete_all_or_nothing(
        session,
        rows=exams,
        payload=lambda exam: {"title": exam.title, "code": exam.exam_code},
        blocked=lambda ids: ConflictError(  # not expected: nothing refers to a setup exam
            code="exam_in_use", message="These exams can't be deleted", ids=ids
        ),
    )


def get_changeable_exam(session: Session, exam_id: int) -> Exam:
    """The exam, for a change: 409 unless it is in setup and its class and module are
    active."""
    exam: Exam = get_exam(session, exam_id)
    check_changeable(session, exam)
    return exam


def check_changeable(session: Session, exam: Exam) -> None:
    """409 unless the exam is in setup and its class and module are active."""
    if exam.status != ExamStatus.SETUP:
        raise ConflictError(
            code="exam_not_in_setup",
            message=f"Exam {exam.exam_code} is past setup and can't change here",
            ids=[exam.id],
        )
    get_active_class(session, exam.course.class_id)  # 409 class_archived
    get_active_module(session, exam.course.module_id)  # 409 module_archived


# ---- Variants ---------------------------------------------------------------------------


def add_variant(session: Session, exam_id: int, copy_from: int | None) -> Exam:
    """A new variant, copied from the form `copy_from` (default: the first form): exercises
    with task, sample solution and points, their latest rubric as a draft. A class exam
    becomes a variant exam first: its form turns into variant A."""
    exam: Exam = get_changeable_exam(session, exam_id)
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
        exam_id=exam_id,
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
    )
    form.exercises = [_copy(exercise) for exercise in source.exercises]
    exam.forms.append(form)
    audit.record(
        session,
        entity=form,
        action="created",
        payload={"label": label, "copied_from": source.label},
    )
    session.commit()
    return get_exam(session, exam_id)


def delete_forms(session: Session, form_ids: Sequence[int]) -> None:
    """Remove variants, with their exercises; all of them or none. An exam keeps at least
    one form; with one left it becomes a class exam again (its marker code: the exam code)."""
    forms: list[ExamForm] = get_all(session, model=ExamForm, ids=form_ids, what="form")
    exams: dict[int, Exam] = {
        exam_id: get_changeable_exam(session, exam_id)
        for exam_id in dict.fromkeys(f.exam_id for f in forms)
    }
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
            ).order_by(Exam.exam_date.desc(), Exam.id.desc())
        )
    )


def _valid_code(code: str, variants: bool) -> str:
    try:
        return check_code(code=code, variants=variants)
    except ExamCodeError as error:
        raise ConflictError(code="exam_code_invalid", message=str(error)) from error


def _taken_codes(session: Session, exam_id: int | None = None) -> set[str]:
    """Every exam code and marker code of the other exams (all of them: archived too)."""
    exam_codes = select(Exam.exam_code).where(Exam.id != exam_id)
    markers = select(ExamForm.marker_code).where(ExamForm.exam_id != exam_id)
    return set(session.scalars(statement=exam_codes)) | set(session.scalars(statement=markers))


def _check_codes_free(session: Session, codes: Sequence[str], exam_id: int | None = None) -> None:
    """None of `codes` may be another exam's code or marker code: a scan must find exactly
    one form."""
    taken: set[str] = _taken_codes(session, exam_id)
    clashes: list[str] = [code for code in codes if code in taken]
    if clashes:
        raise ConflictError(code="exam_code_taken", message=f"The code {clashes[0]} is taken")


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
    }
