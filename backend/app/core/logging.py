"""Uygulama ve günlük görev süreçleri için ortak günlük ayarı."""
import logging

# HTTP kütüphanelerinin ayıklama/bilgi günlükleri istek ayrıntısı yazar; iyzico Authorization başlığı (base64
# API anahtarı) hiçbir günlük seviyesinde çıkmasın diye kök seviye ne olursa olsun WARNING'e sabitlenir.
HTTP_LOGGERS = ("httpx", "httpcore")


def quiet_http_loggers() -> None:
    """httpx ve httpcore günlüklerini WARNING'e sabitler. Her süreç açılışında (API, scheduler) çağrılır."""
    for name in HTTP_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
