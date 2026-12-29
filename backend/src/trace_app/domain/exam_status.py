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
    """Read-only."""


ALLOWED: dict[ExamStatus, frozenset[ExamStatus]] = {
    ExamStatus.SETUP: frozenset({ExamStatus.INGEST}),
    # Back to setup only while no scans exist; the services check that (M3).
    ExamStatus.INGEST: frozenset({ExamStatus.SETUP, ExamStatus.GRADING}),
    ExamStatus.GRADING: frozenset({ExamStatus.INGEST, ExamStatus.REVIEW}),  # back: late scans
    # Back to grading after a rubric change, or to ingest for a late submission.
    ExamStatus.REVIEW: frozenset({ExamStatus.INGEST, ExamStatus.GRADING, ExamStatus.RELEASED}),
    # Back to the review only while no report was sent (services/release.py).
    ExamStatus.RELEASED: frozenset({ExamStatus.REVIEW, ExamStatus.FINAL}),
    ExamStatus.FINAL: frozenset(),
}


class StatusChangeError(ValueError):
    """This status can't follow the current one."""


def check_change(current: ExamStatus, new: ExamStatus) -> None:
    if new not in ALLOWED[current]:
        raise StatusChangeError(f"An exam in {current} can't go to {new}")
