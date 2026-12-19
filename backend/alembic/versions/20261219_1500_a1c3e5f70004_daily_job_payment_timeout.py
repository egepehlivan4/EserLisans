"""daily job: payment timeout and one-time expiry reminder (FR-4.8.3, BR-12)

- license_requests.contract_accepted_at: start of the 7-day payment window
- licenses.expiry_reminder_sent_at: the 30-day reminder is sent once
- license_requests_guard: allow awaiting_payment -> expired

Revision ID: a1c3e5f70004
Revises: a1c3e5f70003
Create Date: 2026-12-19 15:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "a1c3e5f70004"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f70003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _guard_function(allowed_pairs: str) -> str:
    return f"""
    CREATE OR REPLACE FUNCTION license_requests_guard() RETURNS trigger
    LANGUAGE plpgsql AS $fn$
    BEGIN
        IF TG_OP = 'DELETE' THEN
            RAISE EXCEPTION 'license_requests rows cannot be deleted'
                USING ERRCODE = 'restrict_violation';
        END IF;

        IF NEW.work_id <> OLD.work_id
           OR NEW.terms_id <> OLD.terms_id
           OR NEW.licensee_user_id <> OLD.licensee_user_id
        THEN
            RAISE EXCEPTION 'work_id, terms_id and licensee_user_id cannot be modified'
                USING ERRCODE = 'restrict_violation';
        END IF;

        IF NEW.status = OLD.status THEN
            RETURN NEW;
        END IF;

        IF (OLD.status, NEW.status) IN ({allowed_pairs}) THEN
            RETURN NEW;
        END IF;

        RAISE EXCEPTION 'Invalid license_requests status transition: % -> %', OLD.status, NEW.status
            USING ERRCODE = 'check_violation';
    END;
    $fn$;
    """


_V1_PAIRS = """
            ('requested', 'awaiting_approval'),
            ('requested', 'rejected'),
            ('awaiting_approval', 'approved'),
            ('awaiting_approval', 'rejected'),
            ('approved', 'awaiting_payment'),
            ('approved', 'active'),
            ('awaiting_payment', 'active'),
            ('active', 'expired')"""


def upgrade() -> None:
    op.add_column(
        "license_requests", sa.Column("contract_accepted_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("licenses", sa.Column("expiry_reminder_sent_at", sa.DateTime(timezone=True), nullable=True))
    op.execute(_guard_function(_V1_PAIRS + ",\n            ('awaiting_payment', 'expired')"))


def downgrade() -> None:
    op.execute(_guard_function(_V1_PAIRS))
    op.drop_column("licenses", "expiry_reminder_sent_at")
    op.drop_column("license_requests", "contract_accepted_at")
