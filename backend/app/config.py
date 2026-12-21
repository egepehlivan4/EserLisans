"""Uygulama ayarları. Değerler ortam değişkenlerinden veya .env dosyasından okunur."""
from decimal import Decimal
from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, model_validator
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

    # Ödeme sağlayıcısı: varsayılan dahili simülasyon. "iyzico" yalnızca iyzico SANDBOX'ı açar
    # (taban adres koddadır, canlıya çevrilemez). Anahtarlar yalnızca .env / ortam değişkeninden okunur.
    odeme_saglayici: Literal["simulasyon", "iyzico"] = "simulasyon"
    # SecretStr: ayarlar nesnesi, hata ve günlük çıktısında anahtarlar maskelenir
    iyzico_api_anahtari: SecretStr = SecretStr("")
    iyzico_gizli_anahtar: SecretStr = SecretStr("")

    # Dış ISBN servisleri (Google Books, Open Library). Testlerde ve çevrimdışı çalışırken kapatılabilir.
    dis_isbn_servisleri: bool = True

    @model_validator(mode="after")
    def _iyzico_anahtarlari(self) -> "Ayarlar":
        # Fail fast: iyzico seçilip anahtar girilmemişse uygulama hiç açılmaz
        keys = (self.iyzico_api_anahtari.get_secret_value(), self.iyzico_gizli_anahtar.get_secret_value())
        if self.odeme_saglayici == "iyzico" and not all(keys):
            raise ValueError("ODEME_SAGLAYICI=iyzico için IYZICO_API_ANAHTARI ve IYZICO_GIZLI_ANAHTAR gerekli.")
        return self


@lru_cache
def ayarlar() -> Ayarlar:
    return Ayarlar()