"""revision proposal fields on terms_approvals (FR-4.4.3, DB-5)

Revision ID: a1c3e5f70002
Revises: a1c3e5f70001
Create Date: 2026-12-19 13:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1c3e5f70002"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f70001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("terms_approvals", sa.Column("proposed_author_share_pct", sa.Integer(), nullable=True))
    op.add_column(
        "terms_approvals", sa.Column("proposed_fee_amount", sa.Numeric(precision=12, scale=2), nullable=True)
    )
    op.create_check_constraint(
        "proposed_share_range",
        "terms_approvals",
        "proposed_author_share_pct IS NULL OR proposed_author_share_pct BETWEEN 0 AND 100",
    )
    op.create_check_constraint(
        "proposed_fee_nonnegative",
        "terms_approvals",
        "proposed_fee_amount IS NULL OR proposed_fee_amount >= 0",
    )


def downgrade() -> None:
    op.drop_constraint("proposed_fee_nonnegative", "terms_approvals", type_="check")
    op.drop_constraint("proposed_share_range", "terms_approvals", type_="check")
    op.drop_column("terms_approvals", "proposed_fee_amount")
    op.drop_column("terms_approvals", "proposed_author_share_pct")
