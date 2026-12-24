"""The region table's own rules (model + migration 0017), before regions have services (M5
step 2)."""

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.helpers import create_class, create_course, create_exam, create_exercise, create_module
from trace_app.db.models.region import Region
from trace_app.db.models.scan import Submission
from trace_app.domain.regions import Area, Rect


class Exam:
    """An exam with one exercise and one copy, made through the API."""

    def __init__(self, client: TestClient) -> None:
        course_id: int = create_course(
            client, class_id=create_class(client), module_id=create_module(client), term="HS26"
        )
        exam_id: int = create_exam(client, course_id=course_id)
        exam: Any = client.get(url=f"/api/exams/{exam_id}").json()
        self.id: int = exam_id
        self.form_id: int = exam["forms"][0]["id"]
        self.exercise_id: int = create_exercise(client, form_id=self.form_id)["id"]


@pytest.fixture
def exam(client: TestClient) -> Exam:
    return Exam(client)


def copy_of(session: Session, exam: Exam) -> int:
    submission = Submission(exam_id=exam.id, form_id=exam.form_id)
    session.add(instance=submission)
    session.commit()
    return submission.id


def region(exam: Exam, **fields: Any) -> Region:  # noqa: ANN401 -- column values
    values: dict[str, Any] = {
        "form_id": exam.form_id,
        "exercise_id": exam.exercise_id,
        "kind": "answer",
        "page": 1,
        "x": 0.1,
        "y": 0.3,
        "width": 0.8,
        "height": 0.4,
    }
    return Region(**(values | fields))


def refused(session: Session, row: Region) -> bool:
    session.add(instance=row)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return True
    return False


def test_an_answer_names_its_exercise_and_a_mask_none(session: Session, exam: Exam) -> None:
    assert refused(session, region(exam, exercise_id=None))
    assert refused(session, region(exam, kind="mask"))  # a mask belongs to no exercise
    assert refused(session, region(exam, kind="crop"))
    assert not refused(session, region(exam, kind="mask", exercise_id=None, y=0.1, height=0.05))


@pytest.mark.parametrize(
    "fields",
    [
        {"page": 0},
        {"x": -0.1},
        {"x": 0.5, "width": 0.6},
        {"y": 0.9, "height": 0.2},
        {"width": 0},
    ],
)
def test_a_region_lies_on_a_page(session: Session, exam: Exam, fields: dict[str, Any]) -> None:
    assert refused(session, region(exam, **fields))


def test_only_a_copy_replaces_a_template_region_and_only_once(session: Session, exam: Exam) -> None:
    template: Region = region(exam)
    session.add(instance=template)
    session.commit()
    assert refused(session, region(exam, replaces_id=template.id))  # a template region

    copy_id: int = copy_of(session, exam)
    assert not refused(session, region(exam, submission_id=copy_id, replaces_id=template.id))
    assert refused(session, region(exam, submission_id=copy_id, replaces_id=template.id))
    # Extra regions: as many as needed (an answer on two extra sheets).
    assert not refused(session, region(exam, submission_id=copy_id, page=4))
    assert not refused(session, region(exam, submission_id=copy_id, page=5))


def test_replacements_go_with_their_template_region_and_own_regions_with_their_copy(
    session: Session, exam: Exam
) -> None:
    template: Region = region(exam)
    other: Region = region(exam, kind="mask", exercise_id=None, y=0.05, height=0.05)
    session.add_all(instances=[template, other])
    session.commit()
    first, second = copy_of(session, exam), copy_of(session, exam)
    session.add_all(
        instances=[
            region(exam, submission_id=first, replaces_id=template.id, y=0.35),
            region(exam, submission_id=first, page=4),
            region(exam, submission_id=second, replaces_id=template.id, y=0.32),
        ]
    )
    session.commit()

    session.execute(statement=delete(Submission).where(Submission.id == first))
    session.commit()
    left: list[Region] = list(session.scalars(statement=select(Region).order_by(Region.id)))
    assert [(r.submission_id, r.replaces_id) for r in left] == [
        (None, None),
        (None, None),
        (second, template.id),
    ]

    session.execute(statement=delete(Region).where(Region.id == template.id))
    session.commit()
    assert list(session.scalars(statement=select(Region.id))) == [other.id]


def test_a_row_gives_its_area(session: Session, exam: Exam) -> None:
    mask: Region = region(exam, kind="mask", exercise_id=None, page=1, y=0.1, height=0.05)
    session.add(instance=mask)
    session.commit()
    assert mask.area() == Area(
        id=mask.id,
        kind="mask",
        exercise_id=None,
        page=1,
        rect=Rect(x=0.1, y=0.1, width=0.8, height=0.05),
    )
