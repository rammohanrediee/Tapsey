"""Store owner-scoped job evaluations and link saved applications."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7d2026job_evaluations"
down_revision: str | Sequence[str] | None = "a1b22026chat_ctx"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "job_evaluations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column(
            "resume_id", sa.Uuid(), sa.ForeignKey("resumes.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("idempotency_key", sa.String(100), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("company_name", sa.String(200), nullable=False),
        sa.Column("job_url", sa.String(2048)),
        sa.Column("submitted_description", sa.Text()),
        sa.Column("source_description", sa.Text()),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("error_message", sa.String(300)),
        sa.Column("report", sa.JSON()),
        sa.Column("cv_draft", sa.JSON()),
        sa.Column("score", sa.Integer()),
        sa.Column("pdf_storage_key", sa.String(512)),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("user_id", "idempotency_key", name="uq_evaluation_request"),
    )
    op.create_index("ix_job_evaluations_user_id", "job_evaluations", ["user_id"])
    op.create_index("ix_job_evaluations_resume_id", "job_evaluations", ["resume_id"])
    op.add_column("applications", sa.Column("evaluation_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_applications_evaluation",
        "applications",
        "job_evaluations",
        ["evaluation_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_applications_evaluation_id", "applications", ["evaluation_id"], unique=True)


def downgrade() -> None:
    op.drop_index("ix_applications_evaluation_id", table_name="applications")
    op.drop_constraint("fk_applications_evaluation", "applications", type_="foreignkey")
    op.drop_column("applications", "evaluation_id")
    op.drop_index("ix_job_evaluations_resume_id", table_name="job_evaluations")
    op.drop_index("ix_job_evaluations_user_id", table_name="job_evaluations")
    op.drop_table("job_evaluations")
