from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.engine.base import Engine
from sqlalchemy.orm import Session

from tests.conftest import ScanSets
from trace_app.db.engine import create_db_engine
from trace_app.db.models.exam import Exercise
from trace_app.db.models.region import Region
from trace_app.dev_data import rebuild
from trace_app.services import (
    answer_sheets,
    blanks,
    classes,
    courses,
    evaluation,
    exams,
    modules,
    review,
    scans,
)
from trace_app.services.answer_sheets import Answer
from trace_app.storage.data_dir import DataDir
from trace_app.storage.lock import DataDirInUseError, DataDirLock


def test_rebuild_replaces_everything_with_a_fresh_database(
    tmp_path: Path, scan_sets: ScanSets
) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "scans" / "9").mkdir(parents=True)
    (tmp_path / "scans" / "9" / "old.pdf").write_text(data="old")
    data_dir.database.write_text(data="not a database")
    model: Path = data_dir.models / "reader" / "model.onnx"
    model.parent.mkdir(parents=True)
    model.write_text(data="downloaded once")
    for name in ("messy", "clean"):
        scan_sets(name)  # generated once for all tests, not in every rebuild

    revision: str | None = rebuild(data_dir, scan_sets=scan_sets.root)

    assert revision is not None
    assert not (tmp_path / "scans" / "9").exists()
    assert model.read_text() == "downloaded once"  # not downloaded again after every reset
    engine: Engine = create_db_engine(path=data_dir.database)
    with Session(bind=engine) as session:
        assert len(classes.list_classes(session)) == 3
        assert len(classes.list_classes(session, archived=True)) == 1
        assert len(modules.list_modules(session)) == 4
        assert len(courses.list_courses_of_class(session, class_id=1)) == 3
        listed: dict[str, int] = {e.title: e.id for e in exams.list_exams(session)}
        for title, copies, warnings, blank in [
            # The messy stack leaves exercise 2 blank once and exercise 3 twice.
            ("Test 1: Grundlagen", 10, ["copy_page_count", "fewer_copies"], [0, 1, 2]),
            ("Test 1: Grundlagen (sauberer Scan)", 11, [], [0, 0, 0]),
        ]:
            found: scans.Scans = scans.get_scans(session, exam_id=listed[title])
            assert found.exam.status == "ingest"
            assert [upload.status for upload in found.uploads] == ["ready"]  # jobs have run
            assert len(found.copies) == copies
            assert [warning.code for warning in found.warnings] == warnings
            drawn: list[tuple[str, int]] = sorted(
                (region.kind, region.page)
                for region in session.scalars(
                    statement=select(Region).where(Region.form_id == found.exam.forms[0].id)
                )
            )
            # Each exercise's answer box, the mask over the class, the name box.
            assert drawn == [("answer", 1), ("answer", 2), ("answer", 3), ("mask", 1), ("name", 1)]
            assert _blank_answers(session, data_dir, found.exam.forms[0].exercises) == blank
        # The evaluation exam is graded by the fake AI, with points of the teacher to compare.
        found_evaluation: evaluation.Evaluation = evaluation.evaluate(
            session, exam_id=listed["Test 1: Grundlagen (Auswertung)"]
        )
        assert exams.get_exam(session, listed["Test 1: Grundlagen (Auswertung)"]).status == "review"
        assert found_evaluation.overall.pairs == 32  # 11 copies, 3 exercises, 1 without points
        assert len(found_evaluation.students) == 10
        generous = found_evaluation.exercises[1].metrics
        assert generous.bias is not None
        assert generous.bias > 0  # the AI gives too much there
        # The review exam has something of everything to check.
        in_review: int = listed["Test 1: Grundlagen (Durchsicht)"]
        assert exams.get_exam(session, in_review).status == "review"
        entries: list[review.ReviewEntry] = review.review_entries(session, in_review)
        outcomes: list[str] = [e.grade.outcome for e in entries]
        assert (outcomes.count("blank"), outcomes.count("failed")) == (3, 1)
        assert "sample" in {e.reason for e in entries}
    engine.dispose()
    assert not data_dir.lock_file.exists()  # released again


def _blank_answers(session: Session, data_dir: DataDir, of: list[Exercise]) -> list[int]:
    """How many answers to each exercise are blank, as the check grid shows them."""
    counts: list[int] = []
    for exercise in of:
        answers: list[Answer] = [
            copy.answer
            for copy in answer_sheets.check_exercise(session, data_dir, exercise.id).copies
        ]
        blanks.measure(session, data_dir, answers)
        counts.append(sum(answer.sheet.is_blank for answer in answers))
    return counts


def test_rebuild_refuses_and_deletes_nothing_while_trace_runs(tmp_path: Path) -> None:
    data_dir = DataDir(root=tmp_path)
    (tmp_path / "keep.txt").write_text(data="keep")
    running = DataDirLock(path=data_dir.lock_file, host="container")
    running.acquire()
    try:
        with pytest.raises(expected_exception=DataDirInUseError):
            rebuild(data_dir)
    finally:
        running.release()

    assert (tmp_path / "keep.txt").exists()
