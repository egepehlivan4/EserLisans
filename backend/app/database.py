"""Veritabanı bağlantısı ve oturum yönetimi."""
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
import sqlite3

from sqlalchemy import MetaData, Numeric, create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TIMESTAMP

from app.config import ayarlar

NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {
        datetime: TIMESTAMP(timezone=True),
        Decimal: Numeric(12, 2),
    }


@event.listens_for(Engine, "connect")
def _sqlite_arama_fonksiyonlari(dbapi_connection, _connection_record) -> None:
    """SQLite'ta (testler) PostgreSQL'deki eserlisans_normalize fonksiyonu ve "C" sıralaması yoktur; aynı
    adlarla Python karşılıkları kaydedilir, böylece eser araması tek kod yoluyla iki veritabanında çalışır."""
    if not isinstance(dbapi_connection, sqlite3.Connection):
        return
    from app.services.isbn_service import normalize_turkish  # döngüsel içe aktarım: modeller bu modülü yükler

    dbapi_connection.create_function(
        "eserlisans_normalize", 1, lambda metin: None if metin is None else normalize_turkish(metin),
        deterministic=True,
    )
    dbapi_connection.create_collation("C", lambda a, b: (a > b) - (a < b))  # kod noktası sırası


engine = create_engine(ayarlar().database_url, pool_pre_ping=True)
OturumFabrikasi = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """Her istek için bir oturum açar; hata olursa bütün değişiklikleri geri alır (FR-4.13.3)."""
    db = OturumFabrikasi()
    try:
        yield db
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()