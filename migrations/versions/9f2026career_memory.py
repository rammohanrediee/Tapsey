"""Add reviewed, user-owned career memory."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "9f2026career_memory"
down_revision: str | Sequence[str] | None = "8e2026tal_cv"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "career_memories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "source_conversation_id",
            sa.Uuid(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
        ),
        sa.Column(
            "replaces_id", sa.Uuid(), sa.ForeignKey("career_memories.id", ondelete="SET NULL")
        ),
        sa.Column("text", sa.String(250), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("category", sa.String(24), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "fingerprint", name="uq_career_memory_fact"),
    )
    op.create_index("ix_career_memories_user_id", "career_memories", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_career_memories_user_id", table_name="career_memories")
    op.drop_table("career_memories")
