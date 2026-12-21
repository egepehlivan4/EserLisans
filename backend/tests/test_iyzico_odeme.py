"""iyzico sandbox Checkout Form: istemci, imza ve (işaretli) canlı sandbox testleri.

Varsayılan çalıştırmada iyzico taklit edilir (httpx.MockTransport). @pytest.mark.iyzico testleri
gerçek sandbox'a gider; pytest.ini onları varsayılan olarak atlar: `pytest -m iyzico`.
"""
import base64
from contextlib import contextmanager
from decimal import Decimal
import hashlib
import hmac
import json
import logging
from pathlib import Path
from urllib.parse import urlsplit
import uuid

import httpx
from pydantic import SecretStr
import pytest

from app.config import Ayarlar
from app.services import iyzico_client as iyz
from tests.conftest import postgres_only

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


# --- Anahtar sızıntısı: hiçbir çıktıda görünmemeli ---------------------------------------------

_LEAK_API = "api-SIZINTI-7f3c9a"
_LEAK_SECRET = "gizli-SIZINTI-41d8e2b6"

_LEAK_INNER_TESTS = '''
from app.config import Ayarlar
from app.services import iyzico_client as iyz


def _client():
    cfg = Ayarlar(_env_file=None, jwt_gizli_anahtar="x" * 32)  # anahtarlar ortamdan, uygulamadaki gibi
    return cfg, iyz.IyzicoClient(cfg.iyzico_api_anahtari, cfg.iyzico_gizli_anahtar)


def test_imza_assert_basarisiz():
    cfg, client = _client()
    assert iyz.retrieve_signature_ok(client.secret_key, {"status": "success", "signature": "00"})


def test_ayar_ve_istemci_esitlik_basarisiz():
    cfg, client = _client()
    assert cfg.iyzico_gizli_anahtar == cfg.iyzico_api_anahtari, (cfg, client)


def test_istemci_ozelligi_basarisiz():
    cfg, client = _client()
    assert client.secret_key is None, f"{client} {client.secret_key} {cfg!r}"
'''


def test_gizli_anahtar_basarisiz_assert_ciktisinda_gorunmez(tmp_path):
    """Kök neden: pytest başarısız assert'te çağrı argümanlarının değerini yazar; anahtar düz str iken
    `assert retrieve_signature_ok(client.secret_key, ...)` gizli anahtarı test çıktısına basmıştı.
    Anahtar SecretStr taşındığından ayar nesnesi, istemci ve assert ayrıntısı yalnızca ****** gösterir."""
    import os
    import subprocess
    import sys

    (tmp_path / "test_sizinti.py").write_text(_LEAK_INNER_TESTS, encoding="utf-8")
    backend = Path(__file__).resolve().parents[1]
    env = {k: v for k, v in os.environ.items() if not k.startswith(("IYZICO_", "ODEME_"))}
    env.update(PYTHONPATH=str(backend), ODEME_SAGLAYICI="iyzico",
               IYZICO_API_ANAHTARI=_LEAK_API, IYZICO_GIZLI_ANAHTAR=_LEAK_SECRET)
    run = subprocess.run(
        [sys.executable, "-m", "pytest", "-vv", "-p", "no:cacheprovider", "--rootdir", str(tmp_path),
         str(tmp_path / "test_sizinti.py")],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    output = run.stdout + run.stderr
    ran = "3 failed" in output  # üç assert de gerçekten başarısız oldu ve ayrıntı yazıldı
    leaked = _LEAK_SECRET in output or _LEAK_API in output
    assert ran, "iç pytest beklenen 3 başarısızlığı üretmedi"
    assert not leaked, "anahtar pytest çıktısında göründü"


def test_gizli_anahtar_hata_mesaji_ve_gunlukte_gorunmez(caplog):
    """İstemcinin hata yolları (HTTP 500, JSON değil, sözlük değil, ağ hatası) ve imza doğrulama:
    ne istisna metni ne günlük anahtarı içerir."""

    def network_error(request):
        raise httpx.ConnectError("bağlantı yok", request=request)

    handlers = [
        lambda r: httpx.Response(500, text="hata"),
        lambda r: httpx.Response(200, text="<html>"),
        lambda r: httpx.Response(200, text="[1]"),
        network_error,
    ]
    texts = []
    with caplog.at_level(logging.DEBUG):
        for handler in handlers:
            client = iyz.IyzicoClient(SecretStr(_LEAK_API), SecretStr(_LEAK_SECRET),
                                      transport=httpx.MockTransport(handler))
            texts += [repr(client), str(client), repr(client.secret_key), str(client.secret_key)]
            with pytest.raises(iyz.IyzicoUnavailable) as caught:
                client.retrieve("tok-1", "ODEME-1")
            texts += [str(caught.value), repr(caught.value), repr(caught.value.__cause__)]
        bad = iyz.retrieve_signature_ok(SecretStr(_LEAK_SECRET), {"status": "success", "signature": "00"})
    texts.append(caplog.text)
    leaked = any(_LEAK_SECRET in t or _LEAK_API in t for t in texts)
    assert bad is False
    assert not leaked, "anahtar hata mesajında ya da günlükte göründü"


@contextmanager
def _local_iyzico_server():
    """Gerçek bir HTTP taşıyıcısının gideceği yerel sahte iyzico (httpx/httpcore günlükleri gerçekten üretilir)."""
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import unittest.mock as mock

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "failure", "errorCode": "1000"}')

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with mock.patch.object(iyz, "IYZICO_SANDBOX_URL", f"http://127.0.0.1:{server.server_port}"):
            yield iyz.IyzicoClient(SecretStr(_LEAK_API), SecretStr(_LEAK_SECRET), transport=httpx.HTTPTransport())
    finally:
        server.shutdown()


def _http_log_problems(caplog) -> tuple[list, bool]:
    http_records = [r for r in caplog.records if r.name.startswith(("httpx", "httpcore"))]
    leaked = _LEAK_API in caplog.text or "IYZWSv2" in caplog.text
    return http_records, leaked


def test_http_kutuphane_gunlukleri_uygulama_acilisinda_warning_seviyesinde(caplog):
    """Codex r5: Authorization başlığı (base64 API anahtarı) HTTP ayıklama günlüğüne düşmesin. Uygulama
    açılışı httpx/httpcore günlüklerini WARNING'e sabitler; kök günlük DEBUG olsa da gerçek bir
    taşıyıcıyla yapılan istekte bu kütüphanelerden hiçbir kayıt çıkmaz."""
    import app.main  # noqa: F401  (açılış ayarı)

    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
    with _local_iyzico_server() as client, caplog.at_level(logging.DEBUG):
        assert client.retrieve("tok-1", "ODEME-1")["errorCode"] == "1000"
    http_records, leaked = _http_log_problems(caplog)
    assert http_records == []
    assert not leaked, "yetki başlığı günlüğe düştü"


def test_http_kutuphane_gunlukleri_gunluk_gorevde_de_warning_seviyesinde(caplog, monkeypatch):
    """Scheduler süreci app.main'i yüklemez; daily_jobs.main() açılışta aynı ayarı kendisi yapar. Seviyeler
    önce sıfırlanır (önceki testlerden kalan ayara güvenilmez); görev içinde gerçek taşıyıcıyla yapılan
    iyzico isteğinden httpx/httpcore kaydı çıkmaz."""
    import sys

    from scripts import daily_jobs

    for name in ("httpx", "httpcore"):
        monkeypatch.setattr(logging.getLogger(name), "level", logging.NOTSET)
    calls = []

    with _local_iyzico_server() as client:
        def fake_run_once() -> None:
            calls.append(client.retrieve("tok-1", "ODEME-1")["errorCode"])

        monkeypatch.setattr(daily_jobs, "run_once", fake_run_once)
        monkeypatch.setattr(sys, "argv", ["daily_jobs", "--once"])
        with caplog.at_level(logging.DEBUG):
            daily_jobs.main()
    assert calls == ["1000"]
    assert logging.getLogger("httpx").level == logging.WARNING
    assert logging.getLogger("httpcore").level == logging.WARNING
    http_records, leaked = _http_log_problems(caplog)
    assert http_records == []
    assert not leaked, "yetki başlığı günlüğe düştü"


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


def test_istemci_nesne_olmayan_json_ulasilamaz_sayilir():
    client = iyz.IyzicoClient(API_KEY, SECRET, transport=httpx.MockTransport(lambda r: httpx.Response(200, text="[1, 2]")))
    with pytest.raises(iyz.IyzicoUnavailable):
        client.retrieve("tok", "ODEME-1")


# --- Checkout Form uç noktaları (iyzico taklit) ------------------------------------------------
APP_URL = "https://eserlisans.test.example"
CALLBACK = "/api/payments/iyzico/callback"


class FakeIyzico:
    """sandbox-api.iyzipay.com taklidi: initialize kaydeder, retrieve istenen sonucu imzalı döndürür."""

    def __init__(self) -> None:
        self.initialized: dict[str, dict] = {}  # token -> initialize isteği
        self.init_bodies: list[str] = []
        self.retrieve_calls = 0
        self.init_mode = "ok"  # ok | down | bad_signature | failure
        self.retrieve_mode = "success"  # success | decline | threeds | unpaid | system_error | http500 | down
        self.sign_after_tamper = False  # True: değişiklik imzadan önce (yalnızca bağlama denetimi yakalar)
        self.decline_code = "10051"
        self.tamper: dict = {}  # imzalandıktan sonra değiştirilecek alanlar
        self.sign_key = SECRET
        self.fraud_status = 1
        self.delay = 0.0

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == iyz.INITIALIZE_PATH:
            self.init_bodies.append(request.content.decode())
            if self.init_mode == "down":
                raise httpx.ConnectError("yok", request=request)
            if self.init_mode == "failure":
                return httpx.Response(200, json={"status": "failure", "errorCode": "5", "errorMessage": "hata"})
            token = f"tok-{body['conversationId']}"
            self.initialized[token] = body
            sig = _hex(f"{body['conversationId']}:{token}", "yanlis" if self.init_mode == "bad_signature" else SECRET)
            host = {"bad_port": "sandbox-cpp.iyzipay.com:8443", "bad_host": "iyzipay.com.example"}.get(
                self.init_mode, "sandbox-cpp.iyzipay.com")
            return httpx.Response(200, json={
                "status": "success", "conversationId": body["conversationId"], "token": token,
                "paymentPageUrl": f"https://{host}?token={token}&lang=tr", "signature": sig,
            })
        self.retrieve_calls += 1
        if self.delay:
            import time
            time.sleep(self.delay)
        if self.retrieve_mode == "down":
            raise httpx.ConnectError("yok", request=request)
        token = body["token"]
        init = self.initialized[token]
        # Canlı sandbox biçimleri (tests/fixtures/iyzico): ret ve hata yanıtları imzasız
        if self.retrieve_mode == "unpaid":
            return httpx.Response(200, json={
                "status": "failure", "errorCode": "5122", "errorMessage": "Gönderilen tokena ait ödeme bilgisi bulunamadı",
                "conversationId": init["conversationId"], **self.tamper,
            })
        if self.retrieve_mode == "foreign_token":  # canlı: anahtar yenilenince eski token'lar, ödenmiş olsa da
            return httpx.Response(200, json={
                "status": "failure", "errorCode": "5126", "errorMessage": "Gönderilen token üye işyerine ait değildir",
                "conversationId": init["conversationId"], **self.tamper,
            })
        if self.retrieve_mode == "system_error":
            return httpx.Response(200, json={"status": "failure", "errorCode": "1", "errorMessage": "Sistem hatası",
                                             "conversationId": init["conversationId"]})
        if self.retrieve_mode == "http500":
            return httpx.Response(500, json={"status": "failure", "errorCode": "5122",
                                             "conversationId": init["conversationId"]})
        if self.retrieve_mode == "decline":
            return httpx.Response(200, json={
                "status": "failure", "errorCode": self.decline_code, "errorMessage": "Kart limiti yetersiz",
                "paymentStatus": "FAILURE", "paymentId": "39471191", "basketId": init["basketId"],
                "conversationId": init["conversationId"], "token": token, **self.tamper,
            })
        resp = {
            "status": "success", "paymentStatus": "SUCCESS", "paymentId": "22004455",
            "currency": init["currency"], "basketId": init["basketId"], "conversationId": init["conversationId"],
            "price": float(init["price"]), "paidPrice": float(init["paidPrice"]), "token": token,
            "fraudStatus": self.fraud_status,
        }
        if self.retrieve_mode == "threeds":
            resp.update(paymentStatus="INIT_THREEDS")
        if self.sign_after_tamper:
            resp.update(self.tamper)
        # Belgedeki sıra, üretim yardımcısı kullanılmadan; fiyatlar sondaki sıfırlar atılarak
        plain = lambda v: format(Decimal(str(v)).normalize(), "f")  # noqa: E731
        text = ":".join([resp["paymentStatus"], resp["paymentId"], resp["currency"], resp["basketId"],
                         resp["conversationId"], plain(resp["paidPrice"]), plain(resp["price"]), resp["token"]])
        resp["signature"] = _hex(text, self.sign_key)
        if not self.sign_after_tamper:
            resp.update(self.tamper)
        return httpx.Response(200, text=json.dumps(resp))

@pytest.fixture()
def fake_iyzico(monkeypatch: pytest.MonkeyPatch) -> FakeIyzico:
    from app.config import ayarlar
    from app.routers import licensing as licensing_router, payments_iyzico

    fake = FakeIyzico()
    cfg = ayarlar()
    monkeypatch.setattr(cfg, "odeme_saglayici", "iyzico")
    monkeypatch.setattr(cfg, "iyzico_api_anahtari", SecretStr(API_KEY))
    monkeypatch.setattr(cfg, "iyzico_gizli_anahtar", SecretStr(SECRET))
    monkeypatch.setattr(cfg, "uygulama_adresi", APP_URL)
    monkeypatch.setattr(
        payments_iyzico, "make_client",
        lambda: iyz.IyzicoClient(API_KEY, SECRET, transport=httpx.MockTransport(fake.handler)),
    )
    fake.emails = []
    capture = lambda to_email, subject, body: fake.emails.append((to_email, subject))  # noqa: E731
    monkeypatch.setattr(licensing_router, "send_transactional_email", capture)
    monkeypatch.setattr(payments_iyzico, "send_transactional_email", capture)
    return fake


@pytest.fixture()
def awaiting(client, db_session, approved_publisher_user, monkeypatch):
    """Sözleşmesi kabul edilmiş, 1000 TL'lik, ödeme bekleyen talep: (talep id, alıcı başlıkları)."""
    from tests.test_revenue_and_licensing import _approved_paid_request

    req_id, lic_h, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780262033848")
    return req_id, lic_h


def _init(client, req_id: int, lic_h: dict, key: str = "iyz-anahtar-0001"):
    return client.post(f"/api/license-requests/{req_id}/payments/iyzico/initialize", headers=lic_h,
                       json={"idempotency_key": key})


def _callback(client, token: str):
    return client.post(CALLBACK, data={"token": token}, follow_redirects=False)


def _counts(db) -> tuple[int, int, int]:
    from sqlalchemy import func, select

    from app.models.licensing import License
    from app.models.payments import Payment, RevenueShare

    db.expire_all()
    return tuple(db.scalar(select(func.count(m.id))) for m in (Payment, RevenueShare, License))


def _status(client, req_id: int, lic_h: dict) -> str:
    return client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["status"]


def _audit_actions(db) -> list[str]:
    from sqlalchemy import select

    from app.models.audit import AuditLog

    return list(db.scalars(select(AuditLog.action).order_by(AuditLog.id)))


def test_initialize_bekleyen_odeme_ve_sayfa_adresi(client, db_session, fake_iyzico, awaiting):
    req_id, lic_h = awaiting
    r = _init(client, req_id, lic_h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["payment"]["status"] == "pending" and data["payment"]["provider"] == "iyzico_sandbox"
    assert urlsplit(data["payment_page_url"]).hostname == "sandbox-cpp.iyzipay.com"
    assert data["request_status"] == "awaiting_payment" and data["license"] is None
    assert _status(client, req_id, lic_h) == "awaiting_payment"

    (body,) = fake_iyzico.init_bodies
    sent = json.loads(body)
    assert "paymentCard" not in body  # FR-4.7.5
    assert sent["callbackUrl"] == APP_URL + CALLBACK
    assert sent["basketId"] == f"TALEP-{req_id}" and sent["conversationId"] == f"ODEME-{data['payment']['id']}"
    assert sent["price"] == sent["paidPrice"] == "1000"
    buyer_id = sent["buyer"].pop("id")
    # kullanıcıya bağlanamayan, ödeme başına kimlik; geri kalanı sabit sandbox değerleri
    assert buyer_id == f"EL-ODEME-{data['payment']['id']}" and sent["buyer"] == iyz.SANDBOX_ALICI
    assert "nlp.com" not in body and "Araştırmacı" not in body  # alıcının e-postası ve adı gitmez
    assert "payment.initiated" in _audit_actions(db_session)


def test_initialize_ayni_anahtar_ve_yeni_deneme_ayni_sayfaya_doner(client, db_session, fake_iyzico, awaiting):
    """FR-4.7.11: aynı anahtar ya da sayfayı kapatıp yeniden "öde" yeni ödeme açmaz; aynı iyzico
    sayfası (aynı token) döner, böylece ikinci tahsilat olamaz."""
    req_id, lic_h = awaiting
    first = _init(client, req_id, lic_h).json()
    replay = _init(client, req_id, lic_h).json()
    assert replay["idempotent_replay"] is True and replay["payment"]["id"] == first["payment"]["id"]
    assert replay["payment_page_url"] == first["payment_page_url"]
    fake_iyzico.retrieve_mode = "unpaid"  # alıcı sayfayı kapattı, ödemedi
    other = _init(client, req_id, lic_h, key="iyz-anahtar-0002")
    assert other.status_code == 200
    assert other.json()["payment"]["id"] == first["payment"]["id"]
    assert other.json()["payment_page_url"] == first["payment_page_url"]
    assert _counts(db_session)[0] == 1 and len(fake_iyzico.init_bodies) == 1
    listed = client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["payments"]
    assert listed[0]["page_resumable"] is True


def test_bekleyen_sonucu_dogrulanamiyorsa_yeni_deneme_409(client, db_session, fake_iyzico, awaiting):
    req_id, lic_h = awaiting
    _init(client, req_id, lic_h)
    fake_iyzico.retrieve_mode = "down"
    other = _init(client, req_id, lic_h, key="iyz-anahtar-0002")
    assert other.status_code == 200  # sayfa adresi saklı: aynı sayfaya döner
    from app.routers import payments_iyzico
    from app.models.payments import Payment

    db_session.query(Payment).update({Payment.provider_page_url: None})
    db_session.commit()
    third = _init(client, req_id, lic_h, key="iyz-anahtar-0003")
    assert third.status_code == 409 and third.json()["detail"] == payments_iyzico.PENDING_EXISTS_MESSAGE
    assert _counts(db_session)[0] == 1


def test_initialize_korumalari(client, db_session, fake_iyzico, awaiting, monkeypatch):
    from app.config import ayarlar

    req_id, lic_h = awaiting
    stranger = client.post("/api/auth/register", json={
        "email": "baska.alici@test.com", "password": "BaskaAlici123!", "first_name": "Başka", "last_name": "Alıcı",
        "role": "licensee", "privacy_notice_accepted": True})
    assert stranger.status_code == 201
    from tests.conftest import auth_headers

    other_h = auth_headers(client, "baska.alici@test.com", "BaskaAlici123!")
    assert _init(client, req_id, other_h).status_code == 404
    monkeypatch.setattr(ayarlar(), "odeme_saglayici", "simulasyon")
    assert _init(client, req_id, lic_h).status_code == 404
    assert _counts(db_session)[0] == 0


@pytest.mark.parametrize("mode", ["down", "bad_signature", "failure", "bad_port", "bad_host"])
def test_initialize_basarisizsa_failed_kaydi_ve_durum_degismez(client, db_session, fake_iyzico, awaiting, mode):
    req_id, lic_h = awaiting
    fake_iyzico.init_mode = mode
    data = _init(client, req_id, lic_h).json()
    assert data["payment"]["provider"] == "iyzico_sandbox"
    assert data["payment"]["status"] == "failed" and data["payment"]["failure_reason"] == "provider_error"
    assert data["payment_page_url"] is None and data["error_message"].startswith("Ödeme alınamadı.")
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert "payment.failed" in _audit_actions(db_session)


def test_callback_basarili_tek_islemde_aktif_ve_ikinci_geri_donus_yeni_kayit_acmaz(
    client, db_session, fake_iyzico, awaiting
):
    from sqlalchemy import func, select

    from app.models.payments import Payment, RevenueShare

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    token = f"tok-ODEME-{payment_id}"
    r = _callback(client, token)
    assert r.status_code == 303
    assert r.headers["location"] == f"{APP_URL}/buyer?odeme=basarili&talep={req_id}"
    assert _status(client, req_id, lic_h) == "active"
    db_session.expire_all()
    payment = db_session.get(Payment, payment_id)
    assert payment.status.value == "succeeded" and payment.provider_reference == "22004455"
    shares = db_session.scalar(select(func.sum(RevenueShare.amount)).where(RevenueShare.payment_id == payment_id))
    assert shares == payment.amount == Decimal("1000.00")
    assert "payment.succeeded" in _audit_actions(db_session)
    assert any(s.startswith("Lisansınız aktifleşti") for _, s in fake_iyzico.emails)

    before = _counts(db_session)
    again = _callback(client, token)
    assert again.headers["location"] == r.headers["location"]
    assert _counts(db_session) == before and fake_iyzico.retrieve_calls == 1
    assert len([s for _, s in fake_iyzico.emails if s.startswith("Lisansınız aktifleşti")]) == 1


def _payment_status(db, payment_id: int) -> str:
    from app.models.payments import Payment

    db.expire_all()
    return db.get(Payment, payment_id).status.value


def _expire_pages(monkeypatch, *, stale: bool = True) -> None:
    """Sayfa geçerliliğini (ve istenirse token süresini) şimdiden doldurur."""
    from datetime import timedelta

    from app.routers import payments_iyzico

    monkeypatch.setattr(payments_iyzico, "PAGE_VALID_FOR", timedelta(seconds=-1))
    if stale:
        monkeypatch.setattr(payments_iyzico, "PENDING_STALE_AFTER", timedelta(seconds=-1))


def test_reddedilen_kart_sayfa_acikken_kesin_degil_ayni_sayfaya_donulur(
    client, db_session, fake_iyzico, awaiting, monkeypatch
):
    """Canlı gözlem: iyzico reddi kendi sayfasında gösterir, geri dönüş göndermez, aynı sayfada başka
    kartla denenebilir. Alıcı geri tuşuyla dönüp yeniden "öde" derse aynı sayfaya gider (yeni ödeme
    açılmaz). Token süresi dolunca eski ödeme "yetersiz bakiye" ile kapanır, yeni deneme açılır."""
    req_id, lic_h = awaiting
    first = _init(client, req_id, lic_h).json()
    fake_iyzico.retrieve_mode = "decline"
    again = _init(client, req_id, lic_h, key="iyz-anahtar-0002")
    assert again.status_code == 200 and again.json()["payment_page_url"] == first["payment_page_url"]
    assert _payment_status(db_session, first["payment"]["id"]) == "pending" and _counts(db_session)[0] == 1
    assert _status(client, req_id, lic_h) == "awaiting_payment"

    _expire_pages(monkeypatch)
    retry = _init(client, req_id, lic_h, key="iyz-anahtar-0003").json()
    assert retry["payment"]["id"] != first["payment"]["id"] and retry["payment"]["status"] == "pending"
    from app.models.payments import Payment

    db_session.expire_all()
    old = db_session.get(Payment, first["payment"]["id"])
    assert old.status.value == "failed" and old.failure_reason.value == "insufficient_funds"
    # Aynı anda yalnızca bir bekleyen ödeme
    pending = [p for p in db_session.query(Payment).all() if p.status.value == "pending"]
    assert [p.id for p in pending] == [retry["payment"]["id"]]
    fake_iyzico.retrieve_mode = "success"
    _callback(client, f"tok-ODEME-{retry['payment']['id']}")
    assert _status(client, req_id, lic_h) == "active"


def test_sayfa_gecerliligi_dolunca_ayni_sayfa_verilmez(client, db_session, fake_iyzico, awaiting, monkeypatch):
    """25-35 dk arası: sayfa ölmek üzere, yeni sayfa da açılmaz (eskisi henüz kesinleşmedi)."""
    from app.routers import payments_iyzico

    req_id, lic_h = awaiting
    _init(client, req_id, lic_h)
    _expire_pages(monkeypatch, stale=False)
    fake_iyzico.retrieve_mode = "unpaid"
    replay = _init(client, req_id, lic_h).json()
    assert replay["idempotent_replay"] is True and replay["payment_page_url"] is None
    assert replay["payment"]["page_resumable"] is False
    other = _init(client, req_id, lic_h, key="iyz-anahtar-0002")
    assert other.status_code == 409 and other.json()["detail"] == payments_iyzico.PENDING_EXISTS_MESSAGE


@pytest.mark.parametrize(
    "change",
    [
        {"sign_key": "baska-gizli-anahtar"},
        # Aşağıdakiler imzadan ÖNCE değiştirilir: imza geçerli, yalnızca bağlama denetimi yakalar
        {"sign_after_tamper": True, "tamper": {"price": 1.0, "paidPrice": 1.0}},
        {"sign_after_tamper": True, "tamper": {"basketId": "TALEP-999"}},
        {"sign_after_tamper": True, "tamper": {"conversationId": "ODEME-999"}},
        {"sign_after_tamper": True, "tamper": {"currency": "USD"}},
        {"sign_after_tamper": True, "tamper": {"token": "tok-baska"}},
    ],
)
def test_dogrulanamayan_basari_lisans_acmaz_incelemeye_alinir(
    client, db_session, fake_iyzico, awaiting, change, caplog
):
    """İmza/tutar/talep no uyuşmazlığı: lisans açılmaz; para çekilmiş olabileceği için FAILED (geri
    alınamaz) yazılmaz; ödeme incelemeye alınır, denetim kaydı ve kritik günlük BİR kez yazılır."""
    import logging

    from app.routers import payments_iyzico

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    for attr, value in change.items():
        setattr(fake_iyzico, attr, value)
    with caplog.at_level(logging.CRITICAL, logger="eserlisans.iyzico"):
        r = _callback(client, f"tok-ODEME-{payment_id}")
        _callback(client, f"tok-ODEME-{payment_id}")  # ikinci sorgu yeni kayıt/uyarı yazmaz
    assert r.headers["location"] == f"{APP_URL}/buyer?odeme=inceleme&talep={req_id}"
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _counts(db_session) == (1, 0, 0) and _payment_status(db_session, payment_id) == "pending"
    assert _audit_actions(db_session).count("payment.held_for_review") == 1
    assert [rec.levelno for rec in caplog.records if "ELLE İNCELEYİN" in rec.getMessage()] == [logging.CRITICAL]
    # İncelemedeki ödeme: yeniden "öde" 409 ve inceleme mesajı; sayfa adresi verilmez
    again = _init(client, req_id, lic_h, key="iyz-anahtar-0002")
    assert again.status_code == 409 and again.json()["detail"] == payments_iyzico.REVIEW_MESSAGE
    assert _init(client, req_id, lic_h).json()["payment_page_url"] is None
    listed = client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["payments"]
    assert listed[0]["review_flagged_at"] is not None


@pytest.mark.parametrize(("fraud", "expected"), [(0, "pending"), (-1, "failed"), (None, "pending")])
def test_fraud_durumu(client, db_session, fake_iyzico, awaiting, fraud, expected):
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.fraud_status = fraud
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert _payment_status(db_session, payment_id) == expected
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    if expected == "failed":
        assert r.headers["location"].endswith("&neden=suspected_fraud")
    else:
        assert "odeme=inceleme" in r.headers["location"]


@pytest.mark.parametrize(
    ("mode", "expected", "reason"),
    [
        ("unpaid", "failed", "provider_error"),  # 5122: sayfa açılıp ödenmedi
        ("decline", "failed", "insufficient_funds"),  # son deneme reddedildi
        ("threeds", "pending", None),  # süresi doldu ama 3DS'te kalmış: belirsiz → inceleme
        ("foreign_token", "pending", None),  # 5126: token başka üye işyeri kimliğine ait, ödeme yok kanıtı değil
        ("system_error", "pending", None),  # belirsiz → inceleme
        ("http500", "pending", None),  # ulaşılamadı → hiçbir şey yazılmaz
    ],
)
def test_sayfa_acikken_ret_kesin_degil_sure_dolunca_yalnizca_kanitla_basarisiz(
    client, db_session, fake_iyzico, awaiting, monkeypatch, mode, expected, reason
):
    """Ret ve ödenmemiş sayfada iyzico geri dönüş göndermez (canlı gözlem); sonucu günlük görev bulur."""
    from app.models.payments import Payment
    from app.routers.payments_iyzico import reconcile_pending_iyzico_payments

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = mode
    assert reconcile_pending_iyzico_payments(db_session) == 0
    assert _payment_status(db_session, payment_id) == "pending"

    _expire_pages(monkeypatch)
    reconcile_pending_iyzico_payments(db_session)
    db_session.expire_all()
    payment = db_session.get(Payment, payment_id)
    assert payment.status.value == expected
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    if reason:
        assert payment.failure_reason.value == reason
    elif mode == "http500":
        assert payment.review_flagged_at is None  # ulaşılamadı: hiçbir şey yazılmaz
    else:
        assert payment.review_flagged_at is not None  # belirsiz: incelemede


@pytest.mark.parametrize(
    "tamper",
    [{"conversationId": "ODEME-999"}, {"token": "tok-baska"}, {"basketId": "TALEP-999"}],
)
def test_baska_odemeye_ait_ret_kanit_sayilmaz(client, db_session, fake_iyzico, awaiting, monkeypatch, tamper):
    """Geri dönüş yok (günlük görev yolu): yalnızca token/basketId/conversationId bağlaması ayırt eder."""
    from app.models.payments import Payment
    from app.routers.payments_iyzico import reconcile_pending_iyzico_payments

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "decline"
    fake_iyzico.tamper = tamper
    _expire_pages(monkeypatch)
    reconcile_pending_iyzico_payments(db_session)
    db_session.expire_all()
    payment = db_session.get(Payment, payment_id)
    assert payment.status.value == "pending" and payment.review_flagged_at is not None


def test_geri_donus_geldiyse_ret_odeme_yok_kaniti_sayilmaz(client, db_session, fake_iyzico, awaiting, monkeypatch):
    """iyzico yalnızca tamamlanan ödemede geri gönderir. Geri dönüş geldi ama retrieve (ör. önceki
    denemeyi) ret gösteriyor: süre dolunca FAILED yazılmaz, ödeme incelemeye alınır."""
    from app.models.payments import Payment

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "decline"
    assert "odeme=beklemede" in _callback(client, f"tok-ODEME-{payment_id}").headers["location"]
    db_session.expire_all()
    assert db_session.get(Payment, payment_id).callback_received_at is not None
    _expire_pages(monkeypatch)
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert "odeme=inceleme" in r.headers["location"]
    assert _payment_status(db_session, payment_id) == "pending"
    assert "payment.held_for_review" in _audit_actions(db_session)


def test_sahte_geri_donus_odenmemis_odemeyi_aktiflestiremez(client, db_session, fake_iyzico, awaiting):
    """Geri dönüşe güvenilmez: token'ı bilen biri callback gönderse de sonuç retrieve'dan okunur;
    ödenmemiş token ne Aktif ne de (hâlâ ödenebilirken) FAILED yapılır."""
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "unpaid"
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert "odeme=beklemede" in r.headers["location"]
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _payment_status(db_session, payment_id) == "pending"


@pytest.mark.parametrize("token", ["", "tok-bilinmeyen"])
def test_bilinmeyen_token_hicbir_sey_degistirmez(client, db_session, fake_iyzico, awaiting, token):
    req_id, lic_h = awaiting
    _init(client, req_id, lic_h)
    before = _counts(db_session)
    r = _callback(client, token)
    assert r.status_code == 303 and r.headers["location"] == f"{APP_URL}/buyer?odeme=basarisiz"
    assert _counts(db_session) == before and fake_iyzico.retrieve_calls == 0


def test_iyzico_ulasilamazsa_odeme_beklemede_kalir(client, db_session, fake_iyzico, awaiting):
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "down"
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert r.headers["location"] == f"{APP_URL}/buyer?odeme=beklemede&talep={req_id}"
    assert _payment_status(db_session, payment_id) == "pending"
    # iyzico geri gelince aynı token ile sonuçlanır
    fake_iyzico.retrieve_mode = "success"
    assert "odeme=basarili" in _callback(client, f"tok-ODEME-{payment_id}").headers["location"]


def test_baslatmada_eski_bekleyen_odeme_once_iyzicoya_sorulur(client, db_session, fake_iyzico, awaiting, monkeypatch):
    """Geri dönüşü kaybolmuş ama ödenmiş deneme: yeni sayfa açılmaz, ödeme sonuçlanır (çift tahsilat yok).
    Ödenmemiş ve süresi geçmişse başarısız yazılır ve yeni deneme açılır."""
    req_id, lic_h = awaiting
    first = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "unpaid"
    _expire_pages(monkeypatch)
    second = _init(client, req_id, lic_h, key="iyz-anahtar-0002").json()
    assert second["payment"]["status"] == "pending" and second["payment"]["id"] != first
    assert _payment_status(db_session, first) == "failed"

    fake_iyzico.retrieve_mode = "success"  # ikinci deneme ödendi ama geri dönüş gelmedi
    third = _init(client, req_id, lic_h, key="iyz-anahtar-0003")
    assert third.status_code == 200  # hata değil: ödeme şimdi sonuçlandı
    assert third.json()["payment"]["status"] == "succeeded" and third.json()["license"] is not None
    assert _status(client, req_id, lic_h) == "active"
    assert _counts(db_session)[0] == 2


def test_odeme_alindi_ama_talep_artik_odeme_beklemiyor(client, db_session, fake_iyzico, awaiting, caplog):
    """Para çekildi ama talep bu arada "Süresi Doldu": lisans açılmaz, kayıt FAILED yazılmaz (para
    alındı), incelemeye alınır ve günlükte MANUEL İADE GEREKİR yazar."""
    import logging

    from app.models.enums import RequestStatus
    from app.models.licensing import LicenseRequest

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    req = db_session.get(LicenseRequest, req_id)
    req.status = RequestStatus.EXPIRED
    db_session.commit()
    with caplog.at_level(logging.CRITICAL, logger="eserlisans.iyzico"):
        r = _callback(client, f"tok-ODEME-{payment_id}")
    assert "odeme=inceleme" in r.headers["location"]
    assert any("MANUEL İADE GEREKİR" in rec.getMessage() for rec in caplog.records)
    assert _counts(db_session) == (1, 0, 0) and _payment_status(db_session, payment_id) == "pending"


def test_incelemedeki_odeme_sonra_basarisiz_olursa_e_posta_gider(client, db_session, fake_iyzico, awaiting):
    """Alıcıya "sonuçlandığında e-postayla bildirilecek" denir: fraud incelemesi reddedilince e-posta."""
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.fraud_status = 0
    _callback(client, f"tok-ODEME-{payment_id}")
    fake_iyzico.fraud_status = -1
    _callback(client, f"tok-ODEME-{payment_id}")
    assert _payment_status(db_session, payment_id) == "failed"
    assert any(subject.startswith("Ödemeniz alınamadı") for _, subject in fake_iyzico.emails)


def test_odeme_ayarlari_ucu(client, fake_iyzico, awaiting, monkeypatch):
    from app.config import ayarlar

    _, lic_h = awaiting
    assert client.get("/api/payments/config", headers=lic_h).json() == {"saglayici": "iyzico"}
    monkeypatch.setattr(ayarlar(), "odeme_saglayici", "simulasyon")
    assert client.get("/api/payments/config", headers=lic_h).json() == {"saglayici": "simulasyon"}
    assert client.get("/api/payments/config").status_code == 401


def test_gunluk_gorev_kayip_geri_donusu_zaman_asimindan_once_sonuclandirir(
    client, db_session, fake_iyzico, awaiting
):
    """Ödendi ama tarayıcı geri dönmedi: 8. gün çalışan görev talebi "Süresi Doldu" yapmaz, Aktif yapar."""
    from datetime import timedelta

    from app.models.licensing import LicenseRequest
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    _init(client, req_id, lic_h)
    accepted = db_session.get(LicenseRequest, req_id).contract_accepted_at
    result = process_license_expirations(db_session, now=accepted + timedelta(days=8))
    assert (result.iyzico_settled_count, result.payment_timeout_count) == (1, 0)
    assert _status(client, req_id, lic_h) == "active"
    assert _counts(db_session) == (1, 3, 1)


def test_gunluk_gorev_odenmemis_bekleyeni_suresi_gecince_kapatir(client, db_session, fake_iyzico, awaiting):
    from datetime import datetime, timedelta, timezone

    from app.models.payments import Payment
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "unpaid"
    now = datetime.now(timezone.utc)

    fresh = process_license_expirations(db_session, now=now + timedelta(minutes=5))
    db_session.expire_all()
    assert fresh.iyzico_settled_count == 0 and db_session.get(Payment, payment_id).status.value == "pending"

    stale = process_license_expirations(db_session, now=now + timedelta(minutes=40))
    db_session.expire_all()
    assert stale.iyzico_settled_count == 1
    payment = db_session.get(Payment, payment_id)
    assert payment.status.value == "failed" and payment.failure_reason.value == "provider_error"
    assert _status(client, req_id, lic_h) == "awaiting_payment"


def test_gunluk_gorev_iyzico_ulasilamazsa_bekleyeni_degistirmez(client, db_session, fake_iyzico, awaiting):
    from datetime import datetime, timedelta, timezone

    from app.models.payments import Payment
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "down"
    result = process_license_expirations(db_session, now=datetime.now(timezone.utc) + timedelta(hours=2))
    db_session.expire_all()
    assert result.iyzico_settled_count == 0 and db_session.get(Payment, payment_id).status.value == "pending"


def test_gunluk_gorev_simulasyon_modunda_iyzicoya_gitmez(client, db_session, fake_iyzico, awaiting, monkeypatch):
    from app.config import ayarlar
    from app.routers import payments_iyzico
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    monkeypatch.setattr(ayarlar(), "odeme_saglayici", "simulasyon")
    monkeypatch.setattr(payments_iyzico, "make_client", lambda: pytest.fail("iyzico istemcisi kurulmamalı"))
    assert process_license_expirations(db_session).iyzico_settled_count == 0
    assert _payment_status(db_session, payment_id) == "pending"


def _accepted_days_ago(db, req_id: int, days: int) -> None:
    from datetime import datetime, timedelta, timezone

    from app.models.licensing import LicenseRequest

    req = db.get(LicenseRequest, req_id)
    req.contract_accepted_at = datetime.now(timezone.utc) - timedelta(days=days)
    db.commit()


def test_gunluk_gorev_sayfa_acikken_talebi_kapatmaz(client, db_session, fake_iyzico, awaiting):
    """7. gün dolarken alıcı şu an iyzico sayfasında: talep o gün kapatılmaz."""
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    _accepted_days_ago(db_session, req_id, 8)
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "unpaid"
    result = process_license_expirations(db_session)
    assert result.payment_timeout_count == 0
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _payment_status(db_session, payment_id) == "pending"


@pytest.mark.parametrize("mode", ["fraud0", "down"])
def test_gunluk_gorev_incelemedeki_ya_da_belirsiz_odeme_7_gun_kuralini_durdurmaz(
    client, db_session, fake_iyzico, awaiting, monkeypatch, caplog, mode
):
    """BR-12: incelemedeki (ya da iyzico'ya ulaşılamayan, süresi dolmuş) ödemesi olan talep de 7 günde
    "Süresi Doldu" olur; kritik günlük ödemenin elle sonuçlandırılmasını ister, alıcıya e-posta gider."""
    import logging

    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    _accepted_days_ago(db_session, req_id, 8)
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    if mode == "fraud0":
        fake_iyzico.fraud_status = 0
        _callback(client, f"tok-ODEME-{payment_id}")
    else:
        _expire_pages(monkeypatch)
        fake_iyzico.retrieve_mode = "down"
    with caplog.at_level(logging.CRITICAL):
        result = process_license_expirations(db_session)
    assert result.payment_timeout_count == 1
    assert _status(client, req_id, lic_h) == "expired"
    assert _payment_status(db_session, payment_id) == "pending"
    assert any("iyzico_odeme_sonuclandir" in rec.getMessage() for rec in caplog.records)
    assert any(s.startswith("Ödeme süresi doldu") for _, s in fake_iyzico.emails)


def test_gunluk_gorev_bir_odemenin_hatasi_digerlerini_durdurmaz(
    client, db_session, fake_iyzico, awaiting, approved_publisher_user, monkeypatch
):
    from app.routers import payments_iyzico
    from app.routers.licensing import process_license_expirations
    from tests.test_revenue_and_licensing import _approved_paid_request

    req1, lic_h1 = awaiting
    p1 = _init(client, req1, lic_h1).json()["payment"]["id"]
    req2, lic_h2, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780131103627")
    p2 = _init(client, req2, lic_h2, key="iyz-anahtar-0002").json()["payment"]["id"]
    real = payments_iyzico.settle_pending_payment

    def flaky(db, license_req, payment, *args, **kwargs):
        if payment.id == p1:
            raise RuntimeError("beklenmeyen")
        return real(db, license_req, payment, *args, **kwargs)

    monkeypatch.setattr(payments_iyzico, "settle_pending_payment", flaky)
    result = process_license_expirations(db_session)
    assert result.iyzico_settled_count == 1
    assert _payment_status(db_session, p1) == "pending"
    assert _status(client, req2, lic_h2) == "active"


# --- Elle sonuçlandırma betiği (BR-10: uç nokta değil) -----------------------------------------
def _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch, *, expire: bool = True):
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.sign_key = "baska-gizli-anahtar"  # doğrulanamayan başarı → inceleme
    _callback(client, f"tok-ODEME-{payment_id}")
    assert _payment_status(db_session, payment_id) == "pending"
    if expire:
        _expire_pages(monkeypatch)  # betik yalnızca token süresi dolmuşken çalışır
    return req_id, payment_id, lic_h


def _audit_row(db, action: str):
    from sqlalchemy import select

    from app.models.audit import AuditLog

    db.expire_all()
    return db.scalars(select(AuditLog).where(AuditLog.action == action)).one()


def test_betik_basarili_isaretler_tek_islemde_aktif_ve_denetim(client, db_session, fake_iyzico, awaiting, monkeypatch):
    from scripts.iyzico_odeme_sonuclandir import resolve_payment

    req_id, payment_id, lic_h = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    msg = resolve_payment(db_session, payment_id, sonuc="basarili",
                          gerekce="iyzico panelinde ödeme başarılı görüldü", iyzico_odeme_no="39471190")
    assert "Aktif" in msg
    assert _status(client, req_id, lic_h) == "active"
    assert _counts(db_session) == (1, 3, 1)
    row = _audit_row(db_session, "payment.manual_resolution")
    assert row.new_value["gerekce"] == "iyzico panelinde ödeme başarılı görüldü"
    assert row.new_value["sonuc"] == "basarili" and row.new_value["incelemedeydi"] is True
    assert any(s.startswith("Lisansınız aktifleşti") for _, s in fake_iyzico.emails)


def test_betik_basarisiz_isaretler_ve_e_posta(client, db_session, fake_iyzico, awaiting, monkeypatch):
    from app.models.enums import PaymentFailureReason
    from scripts.iyzico_odeme_sonuclandir import resolve_payment

    req_id, payment_id, lic_h = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="Tutar iyzico panelinden iade edildi",
                    neden=PaymentFailureReason.SUSPECTED_FRAUD, iade_edildi=True)
    assert _payment_status(db_session, payment_id) == "failed"
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _audit_row(db_session, "payment.manual_resolution").new_value["neden"] == "suspected_fraud"
    assert any(s.startswith("Ödemeniz alınamadı") for _, s in fake_iyzico.emails)


@pytest.mark.parametrize("final_status", ["ACTIVE", "EXPIRED"])  # ödeme bekleyen talep yalnızca bunlara geçer
def test_betik_basarisiz_talep_aktif_ya_da_sonuclanmissa_e_posta_gitmez(
    client, db_session, fake_iyzico, awaiting, monkeypatch, final_status
):
    """Canlı vaka (ödeme 3): talep başka bir ödemeyle Aktif olmuştu; incelemedeki eski ödeme elle başarısız
    kapatılınca alıcıya "Ödemeniz alınamadı … yeni talep açabilirsiniz" gitti. Talep ödeme beklemiyorsa
    e-posta gitmez; ödeme başarısız yazılır ve denetim kayıtları (payment.failed, manual_resolution) kalır."""
    from app.models.enums import PaymentFailureReason, RequestStatus
    from app.models.licensing import LicenseRequest
    from scripts.iyzico_odeme_sonuclandir import resolve_payment

    req_id, payment_id, lic_h = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    req = db_session.get(LicenseRequest, req_id)
    req.status = RequestStatus[final_status]
    db_session.commit()
    fake_iyzico.emails.clear()
    resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="Sandbox testi: sayfa ödenmeden kapatıldı",
                    neden=PaymentFailureReason.PROVIDER_ERROR, iade_edildi=True)
    assert _payment_status(db_session, payment_id) == "failed"
    assert _audit_row(db_session, "payment.failed").entity_id == str(payment_id)
    assert _audit_row(db_session, "payment.manual_resolution").new_value["sonuc"] == "basarisiz"
    subjects = [s for _, s in fake_iyzico.emails]
    assert not any(s.startswith("Ödemeniz alınamadı") for s in subjects), subjects


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sonuc": "basarili", "gerekce": "kısa", "iyzico_odeme_no": "1"}, "Gerekçe zorunludur"),
        ({"sonuc": "basarili", "gerekce": "panelde başarılı görünüyor"}, "--iyzico-odeme-no"),
        ({"sonuc": "belki", "gerekce": "yeterince uzun gerekçe"}, "Sonuç"),
    ],
)
def test_betik_gecersiz_girdide_hicbir_sey_yazmaz(client, db_session, fake_iyzico, awaiting, monkeypatch, kwargs, message):
    from scripts.iyzico_odeme_sonuclandir import SonuclandirmaHatasi, resolve_payment

    _, payment_id, _ = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    with pytest.raises(SonuclandirmaHatasi, match=message):
        resolve_payment(db_session, payment_id, **kwargs)
    assert _payment_status(db_session, payment_id) == "pending"
    assert "payment.manual_resolution" not in _audit_actions(db_session)


def test_betik_suresi_dolmus_talebi_aktiflestirmez_sonuclanmisi_degistirmez(
    client, db_session, fake_iyzico, awaiting, monkeypatch
):
    from app.models.enums import RequestStatus
    from app.models.licensing import LicenseRequest
    from scripts.iyzico_odeme_sonuclandir import SonuclandirmaHatasi, resolve_payment

    req_id, payment_id, _ = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    db_session.get(LicenseRequest, req_id).status = RequestStatus.EXPIRED
    db_session.commit()
    with pytest.raises(SonuclandirmaHatasi, match="iade edilip"):
        resolve_payment(db_session, payment_id, sonuc="basarili", gerekce="panelde başarılı görünüyor",
                        iyzico_odeme_no="22004455")
    assert _payment_status(db_session, payment_id) == "pending"
    resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="Süresi dolmuştu, iade edildi", iade_edildi=True)
    with pytest.raises(SonuclandirmaHatasi, match="zaten sonuçlanmış"):
        resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="ikinci kez deneniyor", iade_edildi=True)


def test_betik_sayfa_hala_odenebilirken_sonuclandirmaz(client, db_session, fake_iyzico, awaiting, monkeypatch):
    from scripts.iyzico_odeme_sonuclandir import SonuclandirmaHatasi, resolve_payment

    _, payment_id, _ = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch, expire=False)
    with pytest.raises(SonuclandirmaHatasi, match="hâlâ ödenebilir"):
        resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="panelde ödeme görünmüyor")
    assert _payment_status(db_session, payment_id) == "pending"


def test_betik_iyzico_basarili_derken_iadesiz_basarisiz_yazmaz(client, db_session, fake_iyzico, awaiting, monkeypatch):
    """Süresi dolmuş, beklemede kalmış (ör. iyzico'ya ulaşılamamıştı) ödeme: iyzico şimdi doğrulanmış
    başarı diyor. Operatör "basarisiz" yazamaz; iade edip --iade-edildi ile yazabilir."""
    from scripts.iyzico_odeme_sonuclandir import SonuclandirmaHatasi, resolve_payment

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    _expire_pages(monkeypatch)
    with pytest.raises(SonuclandirmaHatasi, match="doğrulanmış BAŞARILI"):
        resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="panelde ödeme görünmüyor")
    with pytest.raises(SonuclandirmaHatasi, match="uyuşmuyor"):
        resolve_payment(db_session, payment_id, sonuc="basarili", gerekce="panelde başarılı görünüyor",
                        iyzico_odeme_no="99999")
    assert _payment_status(db_session, payment_id) == "pending"
    resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="Tutar panelden iade edildi",
                    iade_edildi=True)
    row = _audit_row(db_session, "payment.manual_resolution")
    assert row.new_value["iade_edildi"] is True and row.new_value["iyzico_sorgusu"]["dogrulanmis_basari"] is True
    assert _status(client, req_id, lic_h) == "awaiting_payment"


def test_betik_imzasi_dogrulanamayan_basarida_iadesiz_basarisiz_yazmaz(
    client, db_session, fake_iyzico, awaiting, monkeypatch
):
    """İncelemeye düşmenin tipik nedeni: iyzico SUCCESS diyor ama imza doğrulanamıyor. Para çekilmiş
    olabileceğinden operatör "basarisiz"ı ancak tutarı iade edip --iade-edildi ile yazabilir."""
    from scripts.iyzico_odeme_sonuclandir import SonuclandirmaHatasi, resolve_payment

    req_id, payment_id, lic_h = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    with pytest.raises(SonuclandirmaHatasi, match="imzası doğrulanamadı"):
        resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="panelde ödeme görünmüyor")
    assert _payment_status(db_session, payment_id) == "pending"
    assert "payment.manual_resolution" not in _audit_actions(db_session)

    resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="Tutar panelden iade edildi",
                    iade_edildi=True)
    row = _audit_row(db_session, "payment.manual_resolution")
    assert row.new_value["iyzico_sorgusu"]["basari_gorunuyor"] is True
    assert row.new_value["iyzico_sorgusu"]["dogrulanmis_basari"] is False
    assert _payment_status(db_session, payment_id) == "failed"
    assert _status(client, req_id, lic_h) == "awaiting_payment"


def test_betik_iyzicoya_ulasilamazsa_durur(client, db_session, fake_iyzico, awaiting, monkeypatch):
    from scripts.iyzico_odeme_sonuclandir import SonuclandirmaHatasi, resolve_payment

    _, payment_id, _ = _held_payment(client, db_session, fake_iyzico, awaiting, monkeypatch)
    fake_iyzico.retrieve_mode = "down"
    with pytest.raises(SonuclandirmaHatasi, match="ulaşılamadı"):
        resolve_payment(db_session, payment_id, sonuc="basarisiz", gerekce="panelde ödeme görünmüyor")
    assert _payment_status(db_session, payment_id) == "pending"


def test_betik_komut_satiri_gerekce_zorunlu(capsys):
    from scripts.iyzico_odeme_sonuclandir import main

    with pytest.raises(SystemExit):
        main(["5", "--sonuc", "basarili"])
    assert "--gerekce" in capsys.readouterr().err


# --- Canlı sandbox kayıtları (tests/fixtures/iyzico, 21.12.2026) ---------------------------------
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "iyzico"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / f"{name}.json").read_text(encoding="utf-8"))


def test_kayitli_yanitlar_maskeli_ve_kart_verisi_icermez():
    for path in FIXTURES.glob("*.json"):
        resp = json.loads(path.read_text(encoding="utf-8"))["yanit"]
        raw = json.dumps(resp)
        assert "5528790000000008" not in raw and "4111111111111129" not in raw
        for key in ("binNumber", "lastFourDigits", "authCode", "hostReference"):
            assert resp.get(key) in (None, "***"), (path.name, key)


@pytest.mark.parametrize(
    "name", ["retrieve_odendi", "retrieve_odendi_suresi_doldu", "retrieve_reddedildi_sonra_odendi"]
)
def test_kayitli_odenmis_yanitlar_basari_ve_odeme_yok_kaniti_degil(name):
    """Ödenmiş token süre dolduktan sonra da, önce ret sonra başarı olan sayfada da SON denemeyi (imzalı
    SUCCESS) döndürür. İmzalar kayıt anında o zamanki gizli anahtarla doğrulandı (kayıttaki "imza_dogru");
    anahtar sonradan yenilendiği için burada yeniden doğrulanmaz, kayıt anındaki sonuç okunur."""
    from types import SimpleNamespace

    from app.routers.payments_iyzico import _no_payment_evidence

    paid = _fixture(name)
    assert paid["imza_dogru"] is True and paid["yanit"]["paymentStatus"] == "SUCCESS"
    assert paid["yanit"]["fraudStatus"] == 1
    payment = SimpleNamespace(id=paid["odeme_id"], provider_token=paid["yanit"]["token"], callback_received_at=None)
    assert not _no_payment_evidence(paid["yanit"], payment, SimpleNamespace(id=paid["talep_id"]))


@pytest.mark.parametrize("name", [
    "retrieve_reddedildi_sayfa_acik", "retrieve_acilmadi_sayfa_acik",
    "retrieve_reddedildi_suresi_doldu", "retrieve_acilmadi_suresi_doldu",
])
def test_kayitli_ret_ve_hata_yanitlari_imzasiz_ve_odeme_yok_kaniti(name):
    from types import SimpleNamespace

    from app.routers.payments_iyzico import _no_payment_evidence

    rec = _fixture(name)
    resp = rec["yanit"]
    assert rec["imza_var"] is False and "signature" not in resp
    payment = SimpleNamespace(id=rec["odeme_id"], provider_token=resp.get("token"), callback_received_at=None)
    assert _no_payment_evidence(resp, payment, SimpleNamespace(id=rec["talep_id"]))
    assert not _no_payment_evidence(resp, SimpleNamespace(id=999, provider_token=resp.get("token"), callback_received_at=None),
                                    SimpleNamespace(id=rec["talep_id"]))


@pytest.mark.parametrize("name", [
    "retrieve_acilmadi_anahtar_yenilendi_5126", "retrieve_odendi_anahtar_yenilendi_5126",
])
def test_kayitli_5126_yaniti_odeme_yok_kaniti_degil(name):
    """Canlı gözlem: anahtarlar yenilendikten sonra eski token'ların hepsi, ÖDENMİŞ olanlar da, imzasız 5126
    ("Gönderilen token üye işyerine ait değildir") döndürüyor. 5126 ödeme yokluğunu göstermez; geri dönüş
    gelmemiş ve sayfa süresi dolmuş olsa da ödeme başarısız yazılmaz, incelemede kalır."""
    from types import SimpleNamespace

    from app.routers.payments_iyzico import _no_payment_evidence

    rec = _fixture(name)
    resp = rec["yanit"]
    assert resp["errorCode"] == "5126" and rec["imza_var"] is False and "signature" not in resp
    payment = SimpleNamespace(id=rec["odeme_id"], provider_token="tok", callback_received_at=None)
    assert not _no_payment_evidence(resp, payment, SimpleNamespace(id=rec["talep_id"]))


def test_kayitli_odenmis_token_anahtar_yenilenince_5126_doner():
    """Aynı ödeme (1): önce imzalı SUCCESS, anahtar yenilenince 5126. 5126'yı "ödeme yok" saymak ödenmiş
    ödemeyi başarısız yazardı."""
    before, after = _fixture("retrieve_odendi"), _fixture("retrieve_odendi_anahtar_yenilendi_5126")
    assert before["odeme_id"] == after["odeme_id"] and after["kayit_durumu"] == "succeeded"
    assert before["yanit"]["paymentStatus"] == "SUCCESS" and after["yanit"]["errorCode"] == "5126"


@postgres_only
def test_pg_eszamanli_iki_geri_donus_tek_basarili_odeme(client, db_session, fake_iyzico, awaiting):
    """İki geri dönüş aynı anda gelir (ayrı oturumlar): satır kilidi sayesinde yalnızca bir ödeme,
    bir lisans ve tek takım gelir payı yazılır (FR-4.7.11)."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from sqlalchemy.orm import sessionmaker

    from app.database import get_db
    from app.main import app as fastapi_app

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False, expire_on_commit=False)

    def _own_session():
        s = factory()
        try:
            yield s
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    fastapi_app.dependency_overrides[get_db] = _own_session
    fake_iyzico.delay = 0.3  # kilit sahibi retrieve beklerken ikincisi kilitte beklesin
    barrier = Barrier(2)

    def _go():
        barrier.wait()
        return _callback(client, f"tok-ODEME-{payment_id}").headers["location"]

    with ThreadPoolExecutor(2) as pool:
        locations = list(pool.map(lambda _: _go(), range(2)))
    assert locations == [f"{APP_URL}/buyer?odeme=basarili&talep={req_id}"] * 2
    payments, shares, licenses = _counts(db_session)
    assert (payments, licenses) == (1, 1) and shares == 3
    assert fake_iyzico.retrieve_calls == 1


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
    ok = iyz.initialize_signature_ok(live_client.secret_key, resp)  # anahtar hata çıktısına düşmesin
    assert ok, "initialize imzası doğrulanamadı"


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
        ok = iyz.retrieve_signature_ok(live_client.secret_key, resp)  # anahtar hata çıktısına düşmesin
        assert ok, "retrieve imzası doğrulanamadı"
