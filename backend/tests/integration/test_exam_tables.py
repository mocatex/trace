"""The exam tables' own rules (models + migration 0008), before exams have services (M2.2)."""

from collections.abc import Iterator
from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from httpx2 import Response
from sqlalchemy import Engine, select, update
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from tests.helpers import create_class, create_course, create_module
from trace_app.db.base import utc_now
from trace_app.db.engine import create_session_factory
from trace_app.db.models.audit import AuditEvent
from trace_app.db.models.exam import Exam, ExamForm, Exercise, RubricVersion
from trace_app.services import audit


@pytest.fixture
def session(client: TestClient, engine: Engine) -> Iterator[Session]:
    """A session on the app's (migrated) database; `client` has created it."""
    with create_session_factory(engine=engine)() as session:
        yield session


@pytest.fixture
def course_id(client: TestClient) -> int:
    return create_course(
        client,
        class_id=create_class(client),
        module_id=create_module(client),
        term="2026/27",
    )


def add_exam(session: Session, course_id: int, code: str = "M319-INF23A-01") -> Exam:
    """A class exam with one form and one exercise."""
    exam = Exam(
        course_id=course_id,
        title="Test 1",
        exam_date=date(year=2026, month=11, day=3),
        language="de",
        exam_code=code,
        mode="class",
        settings={},
        grade_scale={},
    )
    form = ExamForm(kind="class", label=None, marker_code=code)
    form.exercises.append(
        Exercise(position=1, label="1", max_points=Decimal(4), point_step=Decimal("0.5"))
    )
    exam.forms.append(form)
    session.add(instance=exam)
    session.commit()
    return exam


def test_a_course_with_exams_keeps_its_class_and_module(
    client: TestClient, session: Session, course_id: int
) -> None:
    add_exam(session, course_id)
    course: Any = client.get(url=f"/api/courses/{course_id}").json()
    same: dict[str, int] = {"class_id": course["school_class"]["id"]}
    moved: Response = client.put(
        url=f"/api/courses/{course_id}",
        json=same | {"module_id": create_module(client, code="m320"), "term": "2026/27"},
    )
    assert moved.status_code == 409
    assert moved.json()["code"] == "course_locked_by_exams"

    renamed: Response = client.put(
        url=f"/api/courses/{course_id}",
        json=same | {"module_id": course["module"]["id"], "term": "HS26"},
    )
    assert renamed.status_code == 200


def test_a_course_with_exams_cant_be_deleted(
    client: TestClient, session: Session, course_id: int
) -> None:
    add_exam(session, course_id)
    response: Response = client.post(url="/api/courses/delete", json={"ids": [course_id]})
    assert response.status_code == 409
    assert response.json()["code"] == "course_has_exams"


def test_points_come_back_exact(session: Session, course_id: int) -> None:
    exercise: Exercise = add_exam(session, course_id).forms[0].exercises[0]
    exercise.max_points, exercise.point_step = Decimal("10.1"), Decimal("0.1")
    session.commit()
    session.expire_all()
    assert (exercise.max_points, exercise.point_step) == (Decimal("10.1"), Decimal("0.1"))

    exercise.max_points = Decimal("1.125")  # three decimal places
    with pytest.raises(expected_exception=StatementError, match="more than two decimal places"):
        session.commit()


def test_confirmed_rubric_versions_cannot_be_changed(session: Session, course_id: int) -> None:
    exercise: Exercise = add_exam(session, course_id).forms[0].exercises[0]
    draft = RubricVersion(version=1, rubric={"criteria": []}, origin="structured")
    exercise.rubric_versions.append(draft)
    session.commit()

    draft.rubric = {"criteria": [], "notes": "edited"}  # a draft can change ...
    draft.confirmed_at = utc_now()  # ... and be confirmed
    session.commit()

    with pytest.raises(expected_exception=IntegrityError, match="never changed"):
        session.execute(statement=update(table=RubricVersion).values(rubric={}))


def test_an_exercise_has_at_most_one_draft(session: Session, course_id: int) -> None:
    exercise: Exercise = add_exam(session, course_id).forms[0].exercises[0]
    for version in (1, 2):
        exercise.rubric_versions.append(
            RubricVersion(version=version, rubric={}, origin="structured")
        )
    with pytest.raises(expected_exception=IntegrityError, match="UNIQUE"):
        session.commit()


def test_marker_codes_are_unique_across_exams(session: Session, course_id: int) -> None:
    variants: Exam = add_exam(session, course_id, code="M319-X")
    variants.forms[0].kind, variants.forms[0].label = "variant", "A"
    variants.forms[0].marker_code = "M319-X-A"
    session.commit()
    with pytest.raises(expected_exception=IntegrityError, match="UNIQUE"):
        add_exam(session, course_id, code="M319-X-A")  # a class exam whose code is taken


def test_audit_events_name_class_and_exam_and_go_with_the_exam(
    session: Session, course_id: int
) -> None:
    exam: Exam = add_exam(session, course_id)
    exercise: Exercise = exam.forms[0].exercises[0]
    audit.record(session, entity=exercise, action="edited")
    session.commit()
    event: AuditEvent = session.scalars(
        statement=select(AuditEvent).where(AuditEvent.entity_type == "exercise")
    ).one()
    assert (event.class_id, event.exam_id) == (exam.course.class_id, exam.id)

    session.delete(instance=exam)  # permanent deletion (M14): its events go with it
    session.commit()
    remaining: list[AuditEvent] = list(
        session.scalars(statement=select(AuditEvent).where(AuditEvent.entity_type == "exercise"))
    )
    assert remaining == []
