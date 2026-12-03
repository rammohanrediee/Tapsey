"""Store source-backed job search metadata without inferring old values."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "d3c02026job_search_fields"
down_revision: str | Sequence[str] | None = "c2d02026job_scan_lease"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    columns = (
        sa.Column("posted_at", sa.DateTime(timezone=True)),
        sa.Column("hiring_countries", sa.String(900)),
        sa.Column("hiring_regions", sa.String(300)),
        sa.Column("hiring_worldwide", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("workplace_city", sa.String(200)),
        sa.Column("workplace_country", sa.String(100)),
        sa.Column("role_category", sa.String(100)),
        sa.Column("seniority", sa.String(40)),
        sa.Column("contract_type", sa.String(80)),
        sa.Column("salary_min", sa.Float()),
        sa.Column("salary_max", sa.Float()),
        sa.Column("salary_currency", sa.String(3)),
        sa.Column("salary_period", sa.String(20)),
        sa.Column("visa_sponsorship", sa.Boolean()),
        sa.Column("relocation", sa.String(40)),
        sa.Column("english_level", sa.String(20)),
        sa.Column("experience_min_years", sa.Float()),
    )
    for column in columns:
        op.add_column("job_postings", column)


def downgrade() -> None:
    for name in (
        "experience_min_years",
        "english_level",
        "relocation",
        "visa_sponsorship",
        "salary_period",
        "salary_currency",
        "salary_max",
        "salary_min",
        "contract_type",
        "seniority",
        "role_category",
        "workplace_country",
        "workplace_city",
        "hiring_worldwide",
        "hiring_countries",
        "hiring_regions",
        "posted_at",
    ):
        op.drop_column("job_postings", name)
