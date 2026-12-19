"""Uygulama veritabanı rolünü oluşturur ve yetkilerini verir (Compose 'migrate' servisi).

scripts/db_roles.sql'i şema sahibi bağlantısıyla (MIGRATION_DATABASE_URL) çalıştırır, ardından
eserlisans_app rolünün şifresini APP_DB_PASSWORD ortam değişkeninden ayarlar (şifre kodda durmaz).
"""
import os
from pathlib import Path

import psycopg
from psycopg import sql

from app.config import ayarlar


def main() -> None:
    password = os.environ.get("APP_DB_PASSWORD", "")
    if len(password) < 12:
        raise SystemExit("APP_DB_PASSWORD en az 12 karakter olmalıdır.")
    url = (ayarlar().migration_database_url or ayarlar().database_url).replace("postgresql+psycopg://", "postgresql://")
    script = (Path(__file__).parent / "db_roles.sql").read_text(encoding="utf-8")
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(script)
        conn.execute(sql.SQL("ALTER ROLE eserlisans_app PASSWORD {}").format(sql.Literal(password)))
    print("Veritabanı rolü ve yetkileri uygulandı: eserlisans_app")


if __name__ == "__main__":
    main()
