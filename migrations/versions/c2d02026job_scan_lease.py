"""Lease board scans so scheduled and user scans do not overlap."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "c2d02026job_scan_lease"
down_revision: str | Sequence[str] | None = "9f2026career_memory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("job_boards", sa.Column("scan_lease_until", sa.DateTime(timezone=True)))
    op.add_column("job_boards", sa.Column("scan_lease_token", sa.Uuid()))


def downgrade() -> None:
    op.drop_column("job_boards", "scan_lease_token")
    op.drop_column("job_boards", "scan_lease_until")
