"""Uygulama ayarları. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""
from decimal import Decimal
from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Ayarlar(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql+psycopg://eserlisans:eserlisans@localhost:55432/eserlisans"
    migration_database_url: str | None = None
    seed_password: str = ""
    seed_admin_email: str = "admin@eserlisans.example"
    # NFR-GUV-2: gizli anahtar kodda değil, .env / ortam değişkeninde durur (JWT_GIZLI_ANAHTAR).
    # Üretmek için: python -c "import secrets; print(secrets.token_urlsafe(48))"
    jwt_gizli_anahtar: str = Field(min_length=32)
    jwt_algoritma: str = "HS256"
    jwt_sure_dakika: int = 60
    # Platformun her lisans bedelinden aldığı komisyon (0.15 = %15)
    komisyon_orani: Decimal = Decimal("0.15")

    # E-posta: smtp_sunucu boşsa e-postalar gönderilmez, terminale yazılır (geliştirme ortamı).
    smtp_sunucu: str = ""
    smtp_port: int = 587
    smtp_kullanici: str = ""
    smtp_sifre: str = ""
    eposta_gonderen: str = "EserLisans <bildirim@eserlisans.local>"
    # Askıya alma e-postalarında gösterilen destek adresi (Tablo 35)
    destek_adresi: str = "destek@eserlisans.local"
    # Davet bağlantılarında kullanılan ön yüz adresi
    uygulama_adresi: str = "http://localhost:5173"

    # Dış ISBN servisleri (Google Books, Open Library). Testlerde ve çevrimdışı çalışırken kapatılabilir.
    dis_isbn_servisleri: bool = True


@lru_cache
def ayarlar() -> Ayarlar:
    return Ayarlar()