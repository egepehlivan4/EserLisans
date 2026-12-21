"""İşlem bildirimi e-posta servisi (pazarlama e-postası gönderilmez — BFR-31)."""
from email.message import EmailMessage
import logging
import smtplib

from app.config import ayarlar
from app.core.metin import kontrol_karakterlerini_temizle

logger = logging.getLogger("eserlisans.email")


def send_transactional_email(to_email: str, subject: str, body: str) -> None:
    """Hata yükseltmez: her çağrı tek alıcıdır, bir alıcıdaki hata diğerlerini durdurmaz (FR-4.12.3)."""
    cfg = ayarlar()
    subject = kontrol_karakterlerini_temizle(subject)  # başlıkta CR/LF olamaz
    if not cfg.smtp_sunucu:
        # %r: gövdedeki satır sonları (ör. yazar açıklaması) günlükte sahte satır üretemez
        logger.info("[E-POSTA SIMULASYON] Kime=%r | Konu=%r | Icerik=%r", to_email, subject, body)
        return

    try:
        # İleti de try içinde kurulur: geçersiz bir başlık işlemi bozmaz, günlüğe yazılır.
        msg = EmailMessage()
        msg["From"] = cfg.eposta_gonderen
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(body)
        with smtplib.SMTP(cfg.smtp_sunucu, cfg.smtp_port, timeout=10) as server:
            server.starttls()
            if cfg.smtp_kullanici:
                server.login(cfg.smtp_kullanici, cfg.smtp_sifre)
            server.send_message(msg)
    except Exception:
        logger.exception("E-posta gonderimi basarisiz: to=%r subject=%r", to_email, subject)
