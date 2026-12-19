"""drop publisher approval columns (isterler v1.2, FR-4.1.6)

Hesaplar kayıtla aktif açılır; Sistem Yöneticisinin yayınevi onayı kaldırıldı.

Revision ID: a1c3e5f70001
Revises: 7317721f363f
Create Date: 2026-12-19 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1c3e5f70001"
down_revision: Union[str, Sequence[str], None] = "7317721f363f"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Sütunla birlikte enum CHECK kısıtı da düşer.
    op.drop_column("organizations", "rejection_reason")
    op.drop_column("organizations", "reviewed_at")
    op.drop_column("organizations", "approval_status")


def downgrade() -> None:
    op.add_column(
        "organizations",
        sa.Column(
            "approval_status",
            sa.Enum(
                "pending", "approved", "rejected", name="approval_status",
                native_enum=False, create_constraint=True, length=30,
            ),
            server_default="approved",
            nullable=False,
        ),
    )
    op.add_column("organizations", sa.Column("reviewed_at", sa.TIMESTAMP(timezone=True), nullable=True))
    op.add_column("organizations", sa.Column("rejection_reason", sa.String(), nullable=True))
