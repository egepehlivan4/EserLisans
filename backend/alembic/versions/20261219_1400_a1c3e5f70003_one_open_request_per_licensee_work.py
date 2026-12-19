"""one open/active license request per licensee and work (FR-4.6.3, BR-3)

Revision ID: a1c3e5f70003
Revises: a1c3e5f70002
Create Date: 2026-12-19 14:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1c3e5f70003"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f70002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index(
        "uq_license_requests_one_open_per_licensee_work",
        "license_requests",
        ["work_id", "licensee_user_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('expired', 'rejected')"),
    )


def downgrade() -> None:
    op.drop_index("uq_license_requests_one_open_per_licensee_work", table_name="license_requests")
