"""Eser araması veritabanında: Türkçe normalize fonksiyonu ve ifade dizinleri (NFR-PER-3, DB-7)

Revision ID: a1c3e5f70008
Revises: a1c3e5f70007
Create Date: 2026-12-22 13:00:00

- eserlisans_normalize(text): app/services/isbn_service.normalize_turkish ile aynı kuralları uygular
  (İ→i, I→ı, küçük harf, NFKD, birleşik işaretleri at, ı/ç/ğ/ö/ş/ü/â/î/û katlama, baştaki/sondaki boşluk).
  Ayrı bir arama sütunu tutulmaz (DB-7); dizinler bu fonksiyonun ifadesi üzerindedir.
- ix_works_title_norm_trgm: normalize başlık üzerinde pg_trgm GIN (LIKE '%...%' araması).
- ix_works_title_norm_sirala: başlığa göre sıralama + LIMIT (FR-4.5.4) için btree; COLLATE "C" Python'daki
  kod noktası sıralamasıyla aynıdır.
- ix_works_title_trgm (ham başlık) artık kullanılmadığı için kaldırılır.
"""
from alembic import op

revision = "a1c3e5f70008"
down_revision = "a1c3e5f70007"
branch_labels = None
depends_on = None

NORMALIZE_FUNCTION = r"""
CREATE OR REPLACE FUNCTION eserlisans_normalize(metin text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$
    SELECT btrim(
        translate(
            regexp_replace(normalize(lower(translate(metin, 'İI', 'iı')), NFKD), '[̀-ͯ]', '', 'g'),
            'çğıöşüâîû', 'cgiosuaiu'
        ),
        E' \t\n\r\f\v'
    )
$$
"""


def upgrade() -> None:
    op.execute(NORMALIZE_FUNCTION)
    op.execute(
        "CREATE INDEX ix_works_title_norm_trgm ON works USING gin (eserlisans_normalize(title) gin_trgm_ops)"
    )
    op.execute('CREATE INDEX ix_works_title_norm_sirala ON works ((eserlisans_normalize(title) COLLATE "C"), id)')
    op.execute("DROP INDEX IF EXISTS ix_works_title_trgm")


def downgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS ix_works_title_trgm ON works USING gin (title gin_trgm_ops)")
    op.execute("DROP INDEX IF EXISTS ix_works_title_norm_sirala")
    op.execute("DROP INDEX IF EXISTS ix_works_title_norm_trgm")
    op.execute("DROP FUNCTION IF EXISTS eserlisans_normalize(text)")
