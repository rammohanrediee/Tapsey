"""Separate reusable Tapsey CV snapshots from job reports."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "8e2026tal_cv"
down_revision: str | Sequence[str] | None = "7d2026job_evaluations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tal_cvs",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "resume_id", sa.Uuid(), sa.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("content", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("resume_id", "version", name="uq_tal_cv_resume_version"),
    )
    op.create_index("ix_tal_cvs_user_id", "tal_cvs", ["user_id"])
    op.create_index("ix_tal_cvs_resume_id", "tal_cvs", ["resume_id"])
    op.add_column("job_evaluations", sa.Column("tal_cv_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_job_evaluations_tal_cv",
        "job_evaluations",
        "tal_cvs",
        ["tal_cv_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_job_evaluations_tal_cv_id", "job_evaluations", ["tal_cv_id"])


def downgrade() -> None:
    op.drop_index("ix_job_evaluations_tal_cv_id", table_name="job_evaluations")
    op.drop_constraint("fk_job_evaluations_tal_cv", "job_evaluations", type_="foreignkey")
    op.drop_column("job_evaluations", "tal_cv_id")
    op.drop_index("ix_tal_cvs_resume_id", table_name="tal_cvs")
    op.drop_index("ix_tal_cvs_user_id", table_name="tal_cvs")
    op.drop_table("tal_cvs")
