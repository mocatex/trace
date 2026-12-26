"""What the name reader read in each copy's name box (Students step). Names never leave this
computer: no AI ever sees them (spec §4.4)."""

from sqlalchemy import JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from trace_app.db.base import Base


class NameReading(Base):
    """The reader's best guesses for one copy's name, the best first. Read again whenever the
    picture changes (another page, a turn, a moved name box): `version` says which was read."""

    __tablename__ = "name_reading"

    submission_id: Mapped[int] = mapped_column(
        ForeignKey(column="submission.id", ondelete="CASCADE"), unique=True
    )
    version: Mapped[str]
    guesses: Mapped[list[str]] = mapped_column(JSON, default=list)
    offered: Mapped[bool] = mapped_column(default=False)
    """Its copy was considered for filling in a sure student: once per picture, so a student
    the teacher took away isn't filled in again."""
