"""Rebuilds data-dev/ with made-up test data, for trying TRACE during development.

Run it with: uv run python -m trace_app.dev_data   (in backend/)

It only ever touches data-dev/ at the project root, never real data, and refuses while a
TRACE (native or compose.dev.yaml) is using data-dev/. Every milestone adds its part of the
test data to `add_test_data()`.
"""

import json
import shutil
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path
from random import Random
from typing import Final, override

from sqlalchemy import select
from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import Session, sessionmaker

from trace_app.config import DEV_DATA_DIR
from trace_app.db.engine import create_db_engine, create_session_factory
from trace_app.db.migrate import upgrade_database
from trace_app.db.models.course import Course, Module
from trace_app.db.models.exam import Exam, ExamForm, Exercise
from trace_app.db.models.school_class import SchoolClass, Student
from trace_app.dev_classes import INF21A, INF23A, INF23A_LEFT, INF23B
from trace_app.dev_exams import (
    TEST_1,
    TEST_2,
    VARIANT_B_SOLUTION_1,
    VARIANT_B_TASK_1,
    add_exercises,
)
from trace_app.dev_scans import CLASS_EXAM, GENERATED_DIR, layout, make_sets
from trace_app.domain.exam_settings import ExamSettings, GradeScaleSettings, as_language
from trace_app.jobs.handler import JobContext
from trace_app.jobs.registry import HANDLERS
from trace_app.jobs.worker import JobWorker
from trace_app.llm.backend import GradeReply, GradeRequest
from trace_app.llm.fake import FakeBackend, FakeSettings
from trace_app.services import (
    blanks,
    classes,
    courses,
    exams,
    exercises,
    grading,
    matching,
    modules,
    pseudonymization,
    reference_points,
    regions,
    scans,
    students,
)
from trace_app.services.answer_sheets import answers_of_exam
from trace_app.services.grading_results import answer_results
from trace_app.services.matching import Match
from trace_app.services.regions import TemplateRegion
from trace_app.services.scans import ScanFile
from trace_app.storage.data_dir import DataDir
from trace_app.storage.layout import tidy
from trace_app.storage.lock import DataDirInUseError, DataDirLock


def rebuild(data_dir: DataDir, scan_sets: Path = GENERATED_DIR) -> str | None:
    """Delete everything in `data_dir` and fill it with fresh test data; downloaded models
    stay (the name reader is 88 MB), as does launcher.json. `scan_sets`: where the test scans are
    (trace_app.dev_scans); missing ones are generated there.

    Raises DataDirInUseError (and deletes nothing) if a TRACE is using it.
    Returns the database revision.
    """
    data_dir.root.mkdir(parents=True, exist_ok=True)
    lock = DataDirLock(path=data_dir.lock_file)
    lock.acquire()
    try:
        tidy(data_dir)
        kept: set[Path] = {
            data_dir.lock_file,
            data_dir.launcher,
            data_dir.internal,
            data_dir.models,
        }
        inside = data_dir.internal.iterdir() if data_dir.internal.is_dir() else ()
        for child in [*data_dir.root.iterdir(), *inside]:
            if child in kept:
                continue
            if child.is_dir():
                shutil.rmtree(path=child)
            else:
                child.unlink()
        engine: Engine = create_db_engine(path=data_dir.database)
        try:
            revision: str | None = upgrade_database(data_dir=data_dir)
            session_factory: sessionmaker[Session] = create_session_factory(engine=engine)
            with session_factory() as session:
                add_test_data(session, data_dir, scan_sets)
                session.commit()
            # The uploads' rendering jobs, here instead of at TRACE's next start.
            worker = JobWorker(
                context=JobContext(session_factory=session_factory, data_dir=data_dir),
                handlers=HANDLERS,
            )
            while worker.run_next():
                pass
            _grade_with_fake(session_factory, data_dir, scan_sets)
            _add_teacher_points(session_factory)
        finally:
            engine.dispose()
    finally:
        lock.release()
    return revision


def add_test_data(session: Session, data_dir: DataDir, scan_sets: Path) -> None:
    """Made-up test data, created through the services just like real data.

    Grows with each milestone. Now: three classes (one empty), students with umlauts and
    accents, one student who left, one class pasted as Excel columns; four modules (one
    without a name, one unused) and courses in school years and semesters; one archived
    class with two old courses, one of them in an archived module. Exams: two class exams,
    one with variants A and B, one in the archived class, and a copy of that one in INF23a.
    Test 1 has three exercises with confirmed rubrics; Test 2 two unfinished rubric drafts and
    two figures (one placed in 2a's task, a Retina screenshot with a transparent background;
    one not placed, in 2b); variant B is a copy of A with another number in exercise 1,
    rubrics confirmed. The old final exam has Test 1's exercises; its copy, this year's final
    exam, has them with rubrics as drafts again. Scans: Test 1 has the messy test stack (a
    missing student, an extra sheet, upside-down pages); a copy of it, "Test 1: Grundlagen
    (sauberer Scan)", the clean one. Their rendering jobs run in `rebuild`. Both have regions
    drawn around the printed answer boxes and masks over name and class; the messy stack's
    extra sheet has none, to try fixing one copy. "Test 1: Grundlagen (Auswertung)" is an
    evaluation exam with the clean stack, graded by the fake AI after the rendering jobs, with
    made-up points of the teacher (one answer without; the AI too generous in exercise 2).
    "Test 1: Grundlagen (Durchsicht)" is the same stack in the review: some answers flagged,
    failed or marked as blank.
    """
    inf23a: SchoolClass = classes.create_class(session, name="INF23a")
    students.import_students(session, class_id=inf23a.id, text=INF23A, dry_run=False)
    left: Student = next(
        s
        for s in classes.get_class(session, class_id=inf23a.id).students
        if s.last_name == INF23A_LEFT
    )
    students.set_left(session, student_ids=[left.id], left=True)

    inf23b: SchoolClass = classes.create_class(session, name="INF23b")
    students.import_students(session, class_id=inf23b.id, text=INF23B, dry_run=False)

    classes.create_class(session, name="INF24a")  # an empty class

    m319: Module = modules.create_module(
        session, code="m319", name="Applikationen entwerfen und entwickeln"
    )
    m320: Module = modules.create_module(
        session, code="m320", name="Objektorientiert programmieren"
    )
    m164: Module = modules.create_module(session, code="m164", name=None)  # a module without a name
    modules.create_module(session, code="m431", name="Aufträge im IT-Umfeld")  # unused
    created: list[Course] = [
        courses.create_course(session, class_id=school_class.id, module_id=module.id, term=term)
        for school_class, module, term in [
            (inf23a, m319, "2026/27"),
            (inf23a, m320, "HS26"),
            (inf23a, m164, "2025/26"),
            (inf23b, m319, "2026/27"),
            (inf23b, m164, "FS27"),
            (inf23b, m319, "2025/26"),
        ]
    ]
    inf23a_m319, inf23b_m319 = created[0], created[3]
    test_exams: list[Exam] = []
    for title, held_on, specs in [
        ("Test 1: Grundlagen", date(2026, 10, 20), TEST_1),
        ("Test 2: Schleifen und Arrays", date(2026, 12, 15), TEST_2),
    ]:
        exam: Exam = exams.create_exam(
            session, course_id=inf23a_m319.id, title=title, exam_date=held_on, exam_code=None
        )
        add_exercises(session, data_dir, form_id=exam.forms[0].id, specs=specs)
        test_exams.append(exam)
    clean: Exam = exams.copy_exam(
        session,
        exam_id=test_exams[0].id,
        course_id=inf23a_m319.id,
        title="Test 1: Grundlagen (sauberer Scan)",
        exam_date=date(2026, 10, 27),
        exam_code=None,
    )
    for exercise in clean.forms[0].exercises:  # the copied rubrics are drafts
        exercises.confirm_rubric(session, exercise.id)
    evaluation: Exam = _add_graded_exam(session, clean.id, EVALUATION_TITLE, is_evaluation=True)
    review: Exam = _add_graded_exam(session, clean.id, REVIEW_TITLE, is_evaluation=False)
    for exam, stack in [
        (test_exams[0], "messy"),
        (clean, "clean"),
        (evaluation, "clean"),
        (review, "clean"),
    ]:
        exams.start_scans(session, exam_id=exam.id)
        _upload_stack(session, data_dir, exam_id=exam.id, path=_scan_set(scan_sets, stack))
        _draw_regions(session, form=exam.forms[0])
    _add_variant_exam(session, data_dir, course_id=inf23b_m319.id)

    inf21a: SchoolClass = classes.create_class(session, name="INF21a")  # finished: archived
    students.import_students(session, class_id=inf21a.id, text=INF21A, dry_run=False)
    old: Course = courses.create_course(
        session, class_id=inf21a.id, module_id=m319.id, term="2023/24"
    )
    final: Exam = exams.create_exam(
        session,
        course_id=old.id,
        title="Schlussprüfung",
        exam_date=date(2024, 6, 18),
        exam_code=None,
    )
    add_exercises(session, data_dir, form_id=final.forms[0].id, specs=TEST_1)
    m226: Module = modules.create_module(  # replaced by a newer module plan: archived
        session, code="m226", name="Objektorientiert implementieren"
    )
    courses.create_course(session, class_id=inf21a.id, module_id=m226.id, term="2022/23")
    modules.set_archived(session, module_ids=[m226.id], archived=True)
    classes.set_archived(session, class_ids=[inf21a.id], archived=True)
    exams.copy_exam(  # reused this year, from the archived class
        session,
        exam_id=final.id,
        course_id=inf23a_m319.id,
        title="Schlussprüfung",
        exam_date=date(2027, 6, 15),
        exam_code=None,
    )


EVALUATION_TITLE: Final[str] = "Test 1: Grundlagen (Auswertung)"
REVIEW_TITLE: Final[str] = "Test 1: Grundlagen (Durchsicht)"


def _add_graded_exam(session: Session, exam_id: int, title: str, is_evaluation: bool) -> Exam:
    """A copy of the clean Test 1, scanned the same; `rebuild` grades it (`_grade_with_fake`)."""
    copy: Exam = exams.copy_exam(
        session,
        exam_id=exam_id,
        course_id=exams.get_exam(session, exam_id).course_id,
        title=title,
        exam_date=date(2026, 10, 27),
        exam_code=None,
    )
    for exercise in copy.forms[0].exercises:  # the copied rubrics are drafts
        exercises.confirm_rubric(session, exercise.id)
    return exams.edit_exam(
        session,
        exam_id=copy.id,
        title=copy.title,
        exam_date=copy.exam_date,
        language=as_language(copy.language),
        exam_code=copy.exam_code,
        settings=ExamSettings.model_validate(obj=copy.settings),
        grade_scale=GradeScaleSettings.model_validate(obj=copy.grade_scale),
        is_evaluation=is_evaluation,
    )


GENEROUS_LABEL: Final[str] = "2"
"""The exercise where the AI gives more than the teacher, so the evaluation has a bias to find."""


def _grade_with_fake(
    session_factory: sessionmaker[Session], data_dir: DataDir, scan_sets: Path
) -> None:
    """Matches the evaluation and the review exam's copies to their students (from the scan
    set's manifest), confirms the pseudonymization and grades them with the fake AI. In the
    review exam some answers are marked as blank, though they aren't, and one gets no usable
    result."""
    manifest = json.loads((scan_sets / "clean" / "manifest.json").read_text(encoding="utf-8"))
    written: list[tuple[str, str]] = [
        (copy["student"]["last_name"], copy["student"]["first_name"])
        for copy in manifest["uploads"][0]["copies"]
    ]
    broken: set[str] = set()
    """Pseudonyms of the answers without a usable result."""
    for title in (EVALUATION_TITLE, REVIEW_TITLE):
        with session_factory() as session:
            exam: Exam = _exam_titled(session, title)
            class_students: dict[tuple[str, str], int] = {
                (s.last_name, s.first_name): s.id
                for s in classes.get_class(session, class_id=exam.course.class_id).students
            }
            copies = scans.copies_in_strip_order(session, exam)
            matching.match_copies(
                session,
                exam.id,
                [
                    Match(copy_id=copy.id, student_id=class_students[name])
                    for copy, name in zip(copies, written, strict=True)
                ],
            )
            if title == REVIEW_TITLE:
                broken.add(_prepare_review(session, data_dir, exam))
            pseudonymization.confirm(session, exam.id)
            grading.start(session, exam.id, grader_ready=True)
        worker = JobWorker(
            context=JobContext(
                session_factory=session_factory, data_dir=data_dir, grader=_Grader(broken)
            ),
            handlers=HANDLERS,
        )
        while worker.run_next():
            pass


class _Grader(FakeBackend):
    """The fake AI, with no usable result for the answers in `broken`."""

    def __init__(self, broken: set[str]) -> None:
        super().__init__(lambda: FakeSettings(flag_percent=10, invalid_percent=0))
        self._broken: set[str] = broken
        self._breaking = FakeBackend(lambda: FakeSettings(invalid_percent=100))

    @override
    def grade(self, request: GradeRequest) -> GradeReply:
        if request.pseudonym in self._broken:
            return self._breaking.grade(request)
        return super().grade(request)


MARKED_BLANK: Final[tuple[int, ...]] = (2, 5, 9)
"""Copies whose exercise 3 is marked as blank in the review exam."""
TO_GRADE_BY_HAND: Final[int] = 4
"""The copy whose exercise 1 gets no usable result there."""


def _prepare_review(session: Session, data_dir: DataDir, exam: Exam) -> str:
    """Marks answers as blank; the pseudonym of the one to grade by hand."""
    numbers: dict[int, int] = {
        copy.id: n for n, copy in enumerate(scans.copies_in_strip_order(session, exam), start=1)
    }
    first, *_others, last = exam.forms[0].exercises
    by_hand: str = ""
    for answer in answers_of_exam(session, exam):
        sheet = answer.sheet
        number: int = numbers[sheet.submission_id]
        if sheet.exercise_id == last.id and number in MARKED_BLANK:
            blanks.set_blank(session, data_dir, sheet.id, blank=True)
        elif sheet.exercise_id == first.id and number == TO_GRADE_BY_HAND:
            by_hand = sheet.pseudonym
    return by_hand


def _exam_titled(session: Session, title: str) -> Exam:
    return session.scalars(select(Exam).where(Exam.title == title)).one()


def _add_teacher_points(session_factory: sessionmaker[Session]) -> None:
    """Made-up points of the teacher for the evaluation exam: mostly the AI's, some a point step
    off, a few far off, and the AI too generous in exercise 2."""
    with session_factory() as session:
        exam: Exam = _exam_titled(session, EVALUATION_TITLE)
        teacher: dict[int, dict[int, Decimal]] = {}
        for result in answer_results(session, exam, answers_of_exam(session, exam)):
            if result.student is None or result.grade is None or result.grade.points is None:
                continue
            exercise: Exercise = session.get_one(Exercise, result.answer.sheet.exercise_id)
            if result.copy_number == 1 and exercise.label == "3":
                continue  # the teacher missed one answer
            teacher.setdefault(result.student.id, {})[exercise.id] = _teacher_points(
                exercise, ai=result.grade.points, seed=f"{result.student.id}:{exercise.label}"
            )
        reference_points.save_points(session, exam.id, teacher)


def _teacher_points(exercise: Exercise, ai: Decimal, seed: str) -> Decimal:
    rng = Random(f"teacher:{seed}")
    step: Decimal = exercise.point_step
    roll: float = rng.random()
    if exercise.label == GENEROUS_LABEL and roll < 0.6:
        off: Decimal = -2 * step
    elif roll < 0.65:
        off = Decimal(0)
    elif roll < 0.9:
        off = step if rng.random() < 0.5 else -step
    else:
        off = rng.choice([-3, 3, 4]) * step
    return min(max(ai + off, Decimal(0)), exercise.max_points)


def _scan_set(scan_sets: Path, name: str) -> Path:
    """The stack of a test scan set, generated first if it isn't there."""
    path: Path = scan_sets / name / f"{name}.pdf"
    if not path.exists():
        make_sets(out_dir=scan_sets, only=[name])
    return path


def _upload_stack(session: Session, data_dir: DataDir, exam_id: int, path: Path) -> None:
    with path.open(mode="rb") as content:
        scans.upload_scans(
            session,
            data_dir,
            exam_id,
            files=[ScanFile(name=path.name, content=content)],
            kind="stack",
            form_id=None,
            pages_per_copy=3,
        )


AROUND_ANSWER: float = 3.0
"""mm drawn around a printed answer box, as a teacher would: the box's border is inside."""
AROUND_NAME: float = 1.0


def _draw_regions(session: Session, form: ExamForm) -> None:
    """The template a teacher draws on the test exam: each answer box, the name box, and a
    mask over the class (the boxes' places from the layout LaTeX wrote with the exam)."""
    exercise_ids: dict[str, int] = {e.label: e.id for e in form.exercises}
    drawn: list[TemplateRegion] = [
        TemplateRegion(
            id=None,
            kind="name" if box.kind == "name" else "mask",
            exercise_id=None,
            page=box.page,
            rect=box.rect(AROUND_NAME),
        )
        if box.kind in {"name", "class"}
        else TemplateRegion(
            id=None,
            kind="answer",
            exercise_id=exercise_ids[box.label],
            page=box.page,
            rect=box.rect(AROUND_ANSWER),
        )
        for box in layout(CLASS_EXAM)
    ]
    regions.save_template(session, form_id=form.id, regions=drawn)


def _add_variant_exam(session: Session, data_dir: DataDir, course_id: int) -> None:
    """Test 1 with variants: A as in INF23a, B a copy with another number in exercise 1."""
    exam: Exam = exams.create_exam(
        session, course_id=course_id, title="Test 1", exam_date=date(2026, 10, 22), exam_code=None
    )
    add_exercises(session, data_dir, form_id=exam.forms[0].id, specs=TEST_1)
    exam = exams.add_variant(session, exam_id=exam.id, copy_from=None)  # A and B
    copies: list[Exercise] = exam.forms[1].exercises
    first: Exercise = copies[0]
    exercises.edit_exercise(
        session,
        first.id,
        label=first.label,
        title=first.title,
        task=VARIANT_B_TASK_1,
        max_points=first.max_points,
        point_step=first.point_step,
        sample_solution=VARIANT_B_SOLUTION_1,
    )
    for copy in copies:  # the copied rubrics are drafts
        exercises.confirm_rubric(session, copy.id)


def main() -> None:
    try:
        revision: str | None = rebuild(data_dir=DataDir(root=DEV_DATA_DIR))
    except DataDirInUseError:
        sys.exit("data-dev/ is in use: stop the dev backend (native or compose.dev.yaml) first.")
    print(f"Rebuilt {DEV_DATA_DIR} with fresh test data (database revision {revision}).")


if __name__ == "__main__":
    main()
