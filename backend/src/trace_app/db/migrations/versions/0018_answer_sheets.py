"""answer sheets: one per copy and exercise, each with its own pseudonym

Copies that exist already, with a known variant, get theirs here; from now on a copy gets
them when it comes into being (services/answer_sheets.py).

Revision 0018, after 0017, created 2026-12-24 20:00.
"""

import secrets
from collections.abc import Sequence
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision: str = "0018"
down_revision: str | None = "0017"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# As in domain/pseudonyms.py when this was written (a migration doesn't change with the app).
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"


def _pseudonym() -> str:
    def group() -> str:
        return "".join(secrets.choice(_ALPHABET) for _ in range(4))

    return f"{group()}-{group()}"


def upgrade() -> None:
    answer_sheet = op.create_table(
        "answer_sheet",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("submission_id", sa.Integer(), nullable=False),
        sa.Column("exercise_id", sa.Integer(), nullable=False),
        sa.Column("pseudonym", sa.String(), nullable=False),
        sa.Column("content_type", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=True),
        sa.Column("is_blank", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "content_type IN ('image', 'text')", name=op.f(name="ck_answer_sheet_content_type")
        ),
        sa.CheckConstraint(
            "content_type = 'text' OR text IS NULL",
            name=op.f(name="ck_answer_sheet_text_for_text_only"),
        ),
        sa.ForeignKeyConstraint(
            columns=["submission_id"],
            refcolumns=["submission.id"],
            name=op.f(name="fk_answer_sheet_submission_id_submission"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            columns=["exercise_id"],
            refcolumns=["exercise.id"],
            name=op.f(name="fk_answer_sheet_exercise_id_exercise"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f(name="pk_answer_sheet")),
        sa.UniqueConstraint("pseudonym", name=op.f(name="uq_answer_sheet_pseudonym")),
        sa.UniqueConstraint(
            "submission_id",
            "exercise_id",
            name=op.f(name="uq_answer_sheet_submission_id_exercise_id"),
        ),
        sqlite_autoincrement=True,  # ids are never used again (0014, 0015)
    )
    with op.batch_alter_table(table_name="answer_sheet", schema=None) as batch_op:
        for column in ("submission_id", "exercise_id"):
            batch_op.create_index(
                index_name=batch_op.f(name=f"ix_answer_sheet_{column}"),
                columns=[column],
                unique=False,
            )

    pairs = op.get_bind().execute(
        sa.text(
            "SELECT submission.id, exercise.id FROM submission"
            " JOIN exercise ON exercise.form_id = submission.form_id"
            " ORDER BY submission.id, exercise.id"
        )
    )
    now = datetime.now(tz=UTC).replace(tzinfo=None)
    used: set[str] = set()
    rows: list[dict[str, object]] = []
    for submission_id, exercise_id in pairs:
        pseudonym = _pseudonym()
        while pseudonym in used:
            pseudonym = _pseudonym()
        used.add(pseudonym)
        rows.append(
            {
                "submission_id": submission_id,
                "exercise_id": exercise_id,
                "pseudonym": pseudonym,
                "content_type": "image",
                "text": None,
                "is_blank": False,
                "created_at": now,
            }
        )
    if rows:
        op.bulk_insert(answer_sheet, rows)


def downgrade() -> None:
    op.drop_table(table_name="answer_sheet")
