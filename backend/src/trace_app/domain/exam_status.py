"""The lifecycle of an exam (spec §5): which status can follow which."""

from enum import StrEnum


class ExamStatus(StrEnum):
    SETUP = "setup"
    """Exercises, rubrics, settings."""
    INGEST = "ingest"
    """Upload, pages, regions, students, pseudonymization check."""
    GRADING = "grading"
    REVIEW = "review"
    RELEASED = "released"
    """Provisional reports are out; the veto window is open."""
    FINAL = "final"
    """Finished: the final reports are made, and everything is read-only."""


ALLOWED: dict[ExamStatus, frozenset[ExamStatus]] = {
    ExamStatus.SETUP: frozenset({ExamStatus.INGEST}),
    # Back to setup only while no scans exist; the services check that (M3).
    # To released if the late exam it went back for doesn't take place after all.
    ExamStatus.INGEST: frozenset({ExamStatus.SETUP, ExamStatus.GRADING, ExamStatus.RELEASED}),
    ExamStatus.GRADING: frozenset({ExamStatus.INGEST, ExamStatus.REVIEW}),  # back: late scans
    # Back to grading after a rubric change, or to ingest for a late submission.
    ExamStatus.REVIEW: frozenset({ExamStatus.INGEST, ExamStatus.GRADING, ExamStatus.RELEASED}),
    # Back to the review only while no report of the last release was sent (services/release.py),
    # to ingest for a late exam: what's released stays fixed (services/released.py).
    ExamStatus.RELEASED: frozenset({ExamStatus.REVIEW, ExamStatus.INGEST, ExamStatus.FINAL}),
    # Opened again by the teacher, e.g. for a contest file that came late (services/final.py).
    ExamStatus.FINAL: frozenset({ExamStatus.RELEASED}),
}


class StatusChangeError(ValueError):
    """This status can't follow the current one."""


def check_change(current: ExamStatus, new: ExamStatus) -> None:
    if new not in ALLOWED[current]:
        raise StatusChangeError(f"An exam in {current} can't go to {new}")
