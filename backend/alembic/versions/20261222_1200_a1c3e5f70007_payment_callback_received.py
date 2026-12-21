"""iyzico: geri dönüşün geldiği an

Revision ID: a1c3e5f70007
Revises: a1c3e5f70006
Create Date: 2026-12-22 12:00:00

- payments.callback_received_at: iyzico yalnızca tamamlanan ödemede tarayıcıyı geri gönderir (reddedilen
  kartta geri dönüş yok, canlı gözlem 21.12.2026). Geri dönüş gelmişse retrieve'daki ret "ödeme yok"
  kanıtı sayılmaz; ödeme incelemeye alınır.
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c3e5f70007"
down_revision = "a1c3e5f70006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("callback_received_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "callback_received_at")
