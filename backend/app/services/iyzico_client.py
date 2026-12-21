"""iyzico Checkout Form istemcisi — YALNIZCA SANDBOX.

Kart bilgisi hiçbir aşamada bize gelmez (FR-4.7.5): Lisans Alıcısı kartını iyzico'nun ödeme
sayfasına girer; biz yalnızca initialize (sayfayı başlat) ve retrieve (sonucu sorgula) çağırırız.

Kaynak: docs.iyzico.com — CF başlatma/sorgulama, "Response Signature Validation",
"HMACSHA256 Auth". Taban adres koddadır; ortam değişkeniyle canlı adrese çevrilemez.
"""
import base64
from decimal import Decimal
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import Any

import httpx
from pydantic import SecretStr

logger = logging.getLogger("eserlisans.iyzico")

IYZICO_SANDBOX_URL = "https://sandbox-api.iyzipay.com"
INITIALIZE_PATH = "/payment/iyzipos/checkoutform/initialize/auth/ecom"
RETRIEVE_PATH = "/payment/iyzipos/checkoutform/auth/ecom/detail"
TIMEOUT_SECONDS = 10.0

# YALNIZCA SANDBOX: iyzico alıcı için TCKN, telefon ve adres ister. Bunları kullanıcıdan
# toplamıyoruz (NFR-KVKK-3) ve kişisel veri göndermiyoruz; sandbox'ın kabul ettiği sabit test
# değerleri kullanılır (iyzipay SDK örneklerindeki değerler). Canlı ortamda KULLANILAMAZ.
SANDBOX_ALICI: dict[str, str] = {
    "name": "Sandbox",
    "surname": "Alici",
    "email": "email@email.com",  # iyzico ".example" alan adını reddediyor (hata 5)
    "identityNumber": "74300864791",
    "gsmNumber": "+905350000000",
    "registrationAddress": "Nidakule Göztepe, Merdivenköy Mah. Bora Sok. No:1",
    "city": "Istanbul",
    "country": "Turkey",
    "zipCode": "34732",
}
SANDBOX_FATURA_ADRESI: dict[str, str] = {
    "contactName": "Sandbox Alici",
    "address": SANDBOX_ALICI["registrationAddress"],
    "city": SANDBOX_ALICI["city"],
    "country": SANDBOX_ALICI["country"],
    "zipCode": SANDBOX_ALICI["zipCode"],
}


class IyzicoUnavailable(Exception):
    """iyzico'ya ulaşılamadı ya da yanıt okunamadı (sonuç bilinmiyor)."""


def fmt_price(value: Decimal) -> str:
    """iyzico fiyat biçimi: sondaki sıfırlar ve gereksiz nokta atılır (50.00→50, 10.50→10.5)."""
    text = format(Decimal(value), "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


# Anahtarlar SecretStr olarak taşınır: repr/str "**********" verir, böylece pytest'in assert
# ayrıntısı, hata mesajları ve günlükler anahtarı yazdıramaz. Açık değer yalnızca HMAC ve yetki
# başlığı hesaplanırken, bu modülün içinde okunur (_reveal).
Secret = str | SecretStr


def _reveal(value: Secret) -> str:
    return value.get_secret_value() if isinstance(value, SecretStr) else value


def _hmac_hex(secret_key: Secret, data: str) -> str:
    return hmac.new(_reveal(secret_key).encode("utf-8"), data.encode("utf-8"), hashlib.sha256).hexdigest()


def auth_header(api_key: Secret, secret_key: Secret, uri_path: str, body: str, random_key: str) -> str:
    """IYZWSv2: base64("apiKey:..&randomKey:..&signature:" + HMAC-SHA256(randomKey + yol + gövde))."""
    signature = _hmac_hex(secret_key, random_key + uri_path + body)
    raw = f"apiKey:{_reveal(api_key)}&randomKey:{random_key}&signature:{signature}"
    return "IYZWSv2 " + base64.b64encode(raw.encode("utf-8")).decode("ascii")


def verify_signature(secret_key: Secret, fields: list[str], signature: str | None) -> bool:
    """Yanıt imzası: HMAC-SHA256(gizli anahtar, alanların ':' ile birleşimi), hex; sabit zamanlı karşılaştırma."""
    if not signature:
        return False
    expected = _hmac_hex(secret_key, ":".join(fields))
    return hmac.compare_digest(expected, signature)


def _as_str(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return fmt_price(value)
    return str(value)


def initialize_signature_ok(secret_key: Secret, resp: dict[str, Any]) -> bool:
    """Initialize yanıtı imzası: conversationId:token."""
    return verify_signature(
        secret_key, [_as_str(resp.get("conversationId")), _as_str(resp.get("token"))], resp.get("signature")
    )


def retrieve_signature_ok(secret_key: Secret, resp: dict[str, Any]) -> bool:
    """Retrieve yanıtı imzası:
    paymentStatus:paymentId:currency:basketId:conversationId:paidPrice:price:token (fiyatlar sıfırsız)."""
    keys = ("paymentStatus", "paymentId", "currency", "basketId", "conversationId", "paidPrice", "price", "token")
    return verify_signature(secret_key, [_as_str(resp.get(k)) for k in keys], resp.get("signature"))


def build_initialize_payload(
    *,
    conversation_id: str,
    basket_id: str,
    buyer_id: str,
    amount: Decimal,
    currency: str,
    item_id: str,
    item_name: str,
    callback_url: str,
) -> dict[str, Any]:
    """Checkout Form başlatma isteği. Alıcı ve adres alanları sabit sandbox değerleridir (yukarıya bakın)."""
    price = fmt_price(amount)
    return {
        "locale": "tr",
        "conversationId": conversation_id,
        "price": price,
        "paidPrice": price,
        "currency": currency,
        "basketId": basket_id,
        "paymentGroup": "PRODUCT",
        "callbackUrl": callback_url,
        "enabledInstallments": [1],
        "buyer": {"id": buyer_id, **SANDBOX_ALICI},
        "billingAddress": dict(SANDBOX_FATURA_ADRESI),
        "basketItems": [
            {
                "id": item_id,
                "name": item_name[:200],
                "category1": "Lisans",
                "itemType": "VIRTUAL",
                "price": price,
            }
        ],
    }


class IyzicoClient:
    def __init__(self, api_key: Secret, secret_key: Secret, *, transport: httpx.BaseTransport | None = None) -> None:
        if not _reveal(api_key) or not _reveal(secret_key):
            raise ValueError("iyzico API anahtarı ve gizli anahtarı tanımlı değil.")
        self._api_key = SecretStr(_reveal(api_key))
        self._secret_key = SecretStr(_reveal(secret_key))
        self._transport = transport  # testlerde httpx.MockTransport

    def __repr__(self) -> str:
        return "IyzicoClient(api_key=**********, secret_key=**********)"

    @property
    def secret_key(self) -> SecretStr:
        """Maskeli; imza yardımcıları kabul eder, yazdırılınca "**********" görünür."""
        return self._secret_key

    def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        random_key = f"{int(time.time() * 1000)}{secrets.token_hex(6)}"
        headers = {
            "Authorization": auth_header(self._api_key, self._secret_key, path, body, random_key),
            "x-iyzi-rnd": random_key,
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            with httpx.Client(base_url=IYZICO_SANDBOX_URL, timeout=TIMEOUT_SECONDS, transport=self._transport) as c:
                resp = c.post(path, content=body.encode("utf-8"), headers=headers)
            # iyzico iş hatalarını da 200 ile döner (canlı gözlem 21.12.2026); 2xx dışı = ulaşılamadı
            resp.raise_for_status()
            # Fiyatlar Decimal okunur: float yuvarlaması imzayı bozmasın
            data = json.loads(resp.text, parse_float=Decimal)
            if not isinstance(data, dict):
                raise ValueError("JSON nesnesi değil")
            return data
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("iyzico isteği başarısız (%s): %s", path, type(exc).__name__)
            raise IyzicoUnavailable(path) from exc

    def initialize(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._post(INITIALIZE_PATH, payload)

    def retrieve(self, token: str, conversation_id: str) -> dict[str, Any]:
        return self._post(RETRIEVE_PATH, {"locale": "tr", "conversationId": conversation_id, "token": token})
