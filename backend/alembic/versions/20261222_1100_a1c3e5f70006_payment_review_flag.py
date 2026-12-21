"""iyzico: incelemeye alınan bekleyen ödeme işareti

Revision ID: a1c3e5f70006
Revises: a1c3e5f70005
Create Date: 2026-12-22 11:00:00

- payments.review_flagged_at: sonucu otomatik kesinleştirilemeyen (doğrulanamayan başarı, ödenmiş ama
  lisans açılamayan talep, iyzico fraud incelemesi, süresi dolmuş ama sonucu belirsiz token) bekleyen
  ödemenin incelemeye alındığı an. Denetim kaydı ve kritik günlük bir kez yazılır; alıcıya "incelemede"
  mesajı gösterilir. Sonuçlandırma: scripts/iyzico_odeme_sonuclandir.py. payments_guard bekleyen
  kayıtta bu alanın yazılmasına izin verir.
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c3e5f70006"
down_revision = "a1c3e5f70005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("review_flagged_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("payments", "review_flagged_at")
