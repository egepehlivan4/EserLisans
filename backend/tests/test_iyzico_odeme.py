"""iyzico sandbox Checkout Form: istemci, imza ve (işaretli) canlı sandbox testleri.

Varsayılan çalıştırmada iyzico taklit edilir (httpx.MockTransport). @pytest.mark.iyzico testleri
gerçek sandbox'a gider; pytest.ini onları varsayılan olarak atlar: `pytest -m iyzico`.
"""
import base64
from decimal import Decimal
import hashlib
import hmac
import json
from pathlib import Path
from urllib.parse import urlsplit
import uuid

import httpx
import pytest

from app.config import Ayarlar
from app.services import iyzico_client as iyz

SECRET = "test-gizli-anahtar"
API_KEY = "test-api-anahtari"


def _hex(data: str, key: str = SECRET) -> str:
    return hmac.new(key.encode(), data.encode(), hashlib.sha256).hexdigest()


# --- Birim testleri -----------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("50.00", "50"), ("10.0", "10"), ("10.50", "10.5"), ("10.510", "10.51"),
        ("10.51050", "10.5105"), ("1000", "1000"), ("0.10", "0.1"), ("1234.56", "1234.56"),
    ],
)
def test_fiyat_bicimi_sondaki_sifirlari_atar(value: str, expected: str):
    assert iyz.fmt_price(Decimal(value)) == expected


def test_auth_header_iyzwsv2_bicimi():
    header = iyz.auth_header(API_KEY, SECRET, "/payment/test", '{"a":1}', "rnd123")
    scheme, encoded = header.split(" ", 1)
    assert scheme == "IYZWSv2"
    decoded = base64.b64decode(encoded).decode()
    assert decoded == f"apiKey:{API_KEY}&randomKey:rnd123&signature:{_hex('rnd123/payment/test{\"a\":1}')}"


def test_initialize_imzasi_conversation_id_ve_token():
    resp = {"conversationId": "ODEME-1", "token": "tok-1", "signature": _hex("ODEME-1:tok-1")}
    assert iyz.initialize_signature_ok(SECRET, resp)
    assert not iyz.initialize_signature_ok(SECRET, {**resp, "token": "tok-2"})
    assert not iyz.initialize_signature_ok(SECRET, {**resp, "signature": None})
    assert not iyz.initialize_signature_ok("baska-anahtar", resp)


def test_retrieve_imzasi_alan_sirasi_ve_sifirsiz_fiyat():
    resp = {
        "paymentStatus": "SUCCESS", "paymentId": "2200001", "currency": "TRY", "basketId": "TALEP-7",
        "conversationId": "ODEME-3", "paidPrice": Decimal("1000.00"), "price": Decimal("1000.0"), "token": "tok-9",
    }
    resp["signature"] = _hex("SUCCESS:2200001:TRY:TALEP-7:ODEME-3:1000:1000:tok-9")
    assert iyz.retrieve_signature_ok(SECRET, resp)
    assert not iyz.retrieve_signature_ok(SECRET, {**resp, "paidPrice": Decimal("999.00")})
    assert not iyz.retrieve_signature_ok(SECRET, {**resp, "basketId": "TALEP-8"})


def test_initialize_istegi_kart_ve_kisisel_veri_icermez():
    """FR-4.7.5 / NFR-KVKK-3: istekte kart alanı yok; alıcı alanları sabit sandbox değerleri."""
    payload = iyz.build_initialize_payload(
        conversation_id="ODEME-1", basket_id="TALEP-1", buyer_id="EL-U42", amount=Decimal("1500.00"),
        currency="TRY", item_id="TERMS-3", item_name="Türkçe Büyük Dil Modelleri",
        callback_url="https://localhost/api/payments/iyzico/callback",
    )
    text = json.dumps(payload, ensure_ascii=False)
    assert "paymentCard" not in text and "cardNumber" not in text
    assert payload["buyer"] == {"id": "EL-U42", **iyz.SANDBOX_ALICI}
    assert payload["price"] == payload["paidPrice"] == payload["basketItems"][0]["price"] == "1500"
    assert payload["basketItems"][0]["itemType"] == "VIRTUAL"


def test_istemci_imzali_istek_gonderir_ve_fiyatlari_decimal_okur():
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["Authorization"]
        seen["rnd"] = request.headers["x-iyzi-rnd"]
        seen["body"] = request.content.decode()
        return httpx.Response(200, text='{"status":"success","price":1000.0,"paidPrice":1000.00}')

    client = iyz.IyzicoClient(API_KEY, SECRET, transport=httpx.MockTransport(handler))
    resp = client.retrieve("tok-1", "ODEME-1")
    assert seen["url"] == iyz.IYZICO_SANDBOX_URL + iyz.RETRIEVE_PATH
    assert seen["auth"] == iyz.auth_header(API_KEY, SECRET, iyz.RETRIEVE_PATH, seen["body"], seen["rnd"])
    assert resp["price"] == Decimal("1000.0") and isinstance(resp["paidPrice"], Decimal)


def test_istemci_ag_hatasinda_iyzico_unavailable():
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectTimeout("zaman aşımı", request=request)

    client = iyz.IyzicoClient(API_KEY, SECRET, transport=httpx.MockTransport(handler))
    with pytest.raises(iyz.IyzicoUnavailable):
        client.initialize({})


def test_anahtarsiz_istemci_kurulmaz():
    with pytest.raises(ValueError):
        iyz.IyzicoClient("", SECRET)


def test_iyzico_secilip_anahtar_yoksa_ayarlar_hata_verir():
    with pytest.raises(ValueError):
        Ayarlar(_env_file=None, jwt_gizli_anahtar="x" * 32, odeme_saglayici="iyzico")
    ok = Ayarlar(_env_file=None, jwt_gizli_anahtar="x" * 32)
    assert ok.odeme_saglayici == "simulasyon"


# --- Uç nokta davranışı ------------------------------------------------------------------------
def test_iyzico_modunda_eszamanli_pay_409_ve_kayit_olusmaz(client, db_session, approved_publisher_user, monkeypatch):
    """ODEME_SAGLAYICI=iyzico iken simülasyon /pay kapalıdır; ödeme kaydı açılmaz, durum değişmez."""
    from sqlalchemy import func, select

    from app.config import ayarlar
    from app.models.payments import Payment
    from tests.test_revenue_and_licensing import _approved_paid_request

    req_id, lic_h, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780262033848")
    monkeypatch.setattr(ayarlar(), "odeme_saglayici", "iyzico")
    r = client.post(f"/api/license-requests/{req_id}/pay", headers=lic_h,
                    json={"idempotency_key": "iyzico-modu-0001", "simulation_scenario": "success"})
    assert r.status_code == 409
    assert r.json()["detail"] == "Bu ortamda lisans bedeli iyzico test ödeme sayfasından ödenir."
    assert db_session.scalar(select(func.count(Payment.id))) == 0
    assert client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["status"] == "awaiting_payment"


# --- Canlı sandbox (pytest -m iyzico) ----------------------------------------------------------
ROOT_ENV = Path(__file__).resolve().parents[2] / ".env"


@pytest.fixture(scope="module")
def live_client() -> iyz.IyzicoClient:
    """Anahtarlar yalnızca kök .env'den (ya da ortam değişkeninden) okunur; hiçbir yere yazdırılmaz."""
    cfg = Ayarlar(_env_file=ROOT_ENV if ROOT_ENV.exists() else None, jwt_gizli_anahtar="x" * 32)
    if not (cfg.iyzico_api_anahtari and cfg.iyzico_gizli_anahtar):
        pytest.fail("IYZICO_API_ANAHTARI ve IYZICO_GIZLI_ANAHTAR .env içinde tanımlı değil.")
    return iyz.IyzicoClient(cfg.iyzico_api_anahtari, cfg.iyzico_gizli_anahtar)


@pytest.fixture(scope="module")
def live_init(live_client: iyz.IyzicoClient) -> dict:
    conv = f"EL-TEST-{uuid.uuid4().hex[:12]}"
    payload = iyz.build_initialize_payload(
        conversation_id=conv, basket_id="TALEP-TEST", buyer_id="EL-U0", amount=Decimal("1.00"),
        currency="TRY", item_id="TERMS-TEST", item_name="EserLisans sandbox testi",
        callback_url="http://127.0.0.1:8000/api/payments/iyzico/callback",
    )
    resp = live_client.initialize(payload)
    resp["_conversation_id"] = conv
    return resp


@pytest.mark.iyzico
def test_canli_sandbox_initialize_ve_imza(live_client: iyz.IyzicoClient, live_init: dict):
    resp = live_init
    assert resp.get("status") == "success", f"errorCode={resp.get('errorCode')} errorMessage={resp.get('errorMessage')}"
    assert resp.get("conversationId") == resp["_conversation_id"]
    assert resp.get("token")
    host = urlsplit(resp.get("paymentPageUrl", "")).hostname or ""
    assert host.endswith(".iyzipay.com"), host
    assert iyz.initialize_signature_ok(live_client.secret_key, resp), "initialize imzası doğrulanamadı"


@pytest.mark.iyzico
def test_canli_sandbox_odenmemis_token_retrieve(live_client: iyz.IyzicoClient, live_init: dict):
    """Ödenmemiş token sorgusu başarılı ödeme göstermemeli; yanıtta imza varsa doğrulanmalı."""
    if not live_init.get("token"):
        pytest.fail(f"initialize başarısız: errorCode={live_init.get('errorCode')}")
    resp = live_client.retrieve(live_init["token"], live_init["_conversation_id"])
    print(
        f"\nretrieve: status={resp.get('status')} paymentStatus={resp.get('paymentStatus')} "
        f"errorCode={resp.get('errorCode')} imza={'var' if resp.get('signature') else 'yok'}"
    )
    assert resp.get("paymentStatus") != "SUCCESS"
    if resp.get("signature"):
        assert iyz.retrieve_signature_ok(live_client.secret_key, resp), "retrieve imzası doğrulanamadı"
