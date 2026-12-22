"""Preferences changed in the UI (spec §6). Secrets never go here; they stay in `.env`."""

from sqlalchemy import JSON
from sqlalchemy.orm import Mapped, mapped_column

from trace_app.db.base import Base, UpdatedAtMixin
from trace_app.domain.json import JSONObject


class Setting(UpdatedAtMixin, Base):
    """One preference, e.g. key "exam_defaults" with the defaults for new exams."""

    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(unique=True)
    value: Mapped[JSONObject] = mapped_column(JSON)
