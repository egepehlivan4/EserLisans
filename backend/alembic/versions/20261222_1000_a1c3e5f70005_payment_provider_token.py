"""iyzico Checkout Form: ödeme kaydında sağlayıcı oturum anahtarı (token)

Revision ID: a1c3e5f70005
Revises: a1c3e5f70004
Create Date: 2026-12-22 10:00:00

- payments.provider_token: iyzico'nun initialize'da verdiği token. Tarayıcı geri dönüşü yalnızca
  bu token'ı getirir (çerez yok); ödeme kaydı onunla bulunur, bu yüzden benzersizdir.
- provider_reference iyzico'nun paymentId'sini tutar. payments_guard yalnızca 'pending' kaydın
  çekirdek dışı alanlarının değişmesine izin verir; token da sonuçlanmış kayıtta sabit kalır.
- payments.provider_page_url: iyzico ödeme sayfası adresi; alıcı sayfayı kapatıp yeniden "öde"
  derse aynı sayfaya gönderilir (aynı token, ikinci tahsilat yok).
"""
from alembic import op
import sqlalchemy as sa

revision = "a1c3e5f70005"
down_revision = "a1c3e5f70004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("payments", sa.Column("provider_token", sa.String(length=64), nullable=True))
    op.add_column("payments", sa.Column("provider_page_url", sa.String(length=500), nullable=True))
    op.create_unique_constraint(op.f("uq_payments_provider_token"), "payments", ["provider_token"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_payments_provider_token"), "payments", type_="unique")
    op.drop_column("payments", "provider_page_url")
    op.drop_column("payments", "provider_token")
