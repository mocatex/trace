"""An AI import of blank exam material into a form (M8 step 5, spec §4.1)."""

from datetime import datetime

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from trace_app.db.base import Base
from trace_app.db.models.exam import ExamForm
from trace_app.domain.json import JSONObject


class ExerciseImport(Base):
    """One import: the uploaded files (kept in the data folder until the import is removed, for
    cutting a figure again and redoing one exercise), the jobs that read them (pass 1: the
    exercises; pass 2: per exercise its rubric draft and checks), and what came of it. Removing
    the import removes the exercises it created."""

    __tablename__ = "exercise_import"

    form_id: Mapped[int] = mapped_column(
        ForeignKey(column="exam_form.id", ondelete="CASCADE"), index=True
    )
    job_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="job.id", ondelete="SET NULL"), index=True, default=None
    )
    draft_job_id: Mapped[int | None] = mapped_column(
        ForeignKey(column="job.id", ondelete="SET NULL"), index=True, default=None
    )
    """The job of pass 2 (rubric drafts, solutions, checks), one item per exercise; the latest
    one if it was started again for exercises that failed."""
    files: Mapped[list[JSONObject]] = mapped_column(JSON)
    """In upload order (a file's place is its number in the import's folder):
    {"name", "kind", "pages", "bytes"}; `kind` as in `ingestion.exam_material.FileKind`."""
    found: Mapped[list[JSONObject]] = mapped_column(JSON, default=list)
    """What pass 1 found per created exercise that pass 2 needs: {"exercise_id", "pages",
    "rubric_text"} (the pages it is on; a marking scheme printed in the material, word for
    word)."""
    notes: Mapped[list[JSONObject]] = mapped_column(JSON, default=list)
    """For the teacher, about the whole import: {"code": "ai", "text"} from the AI, or TRACE's
    own, e.g. {"code": "label_taken", "label": "2", "now": "4"}."""
    model: Mapped[str | None] = mapped_column(default=None)
    """The model that read the material."""
    finished_at: Mapped[datetime | None] = mapped_column(default=None)
    """When its exercises were created; None while the job runs (or after it failed)."""

    form: Mapped[ExamForm] = relationship()
