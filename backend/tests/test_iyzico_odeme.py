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
        self.retrieve_mode = "success"  # success | decline | decline_unsigned | threeds | unpaid | down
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
        if self.retrieve_mode == "unpaid":
            return httpx.Response(200, json={"status": "failure", "errorCode": "5122", "token": token})
        if self.retrieve_mode == "decline_unsigned":
            return httpx.Response(200, json={
                "status": "failure", "errorCode": self.decline_code, "errorMessage": "red",
                "paymentStatus": "FAILURE", "token": token,
            })
        resp = {
            "status": "success", "paymentStatus": "SUCCESS", "paymentId": "22004455",
            "currency": init["currency"], "basketId": init["basketId"], "conversationId": init["conversationId"],
            "price": float(init["price"]), "paidPrice": float(init["paidPrice"]), "token": token,
            "fraudStatus": self.fraud_status,
        }
        if self.retrieve_mode == "decline":
            resp.update(paymentStatus="FAILURE", errorCode=self.decline_code, errorMessage="red")
        if self.retrieve_mode == "threeds":
            resp.update(paymentStatus="INIT_THREEDS")
        # Belgedeki sıra, üretim yardımcısı kullanılmadan; fiyatlar sondaki sıfırlar atılarak
        plain = lambda v: format(Decimal(str(v)).normalize(), "f")  # noqa: E731
        text = ":".join([resp["paymentStatus"], resp["paymentId"], resp["currency"], resp["basketId"],
                         resp["conversationId"], plain(resp["paidPrice"]), plain(resp["price"]), token])
        resp["signature"] = _hex(text, self.sign_key)
        resp.update(self.tamper)
        return httpx.Response(200, text=json.dumps(resp))


@pytest.fixture()
def fake_iyzico(monkeypatch: pytest.MonkeyPatch) -> FakeIyzico:
    from app.config import ayarlar
    from app.routers import licensing as licensing_router, payments_iyzico

    fake = FakeIyzico()
    cfg = ayarlar()
    monkeypatch.setattr(cfg, "odeme_saglayici", "iyzico")
    monkeypatch.setattr(cfg, "iyzico_api_anahtari", API_KEY)
    monkeypatch.setattr(cfg, "iyzico_gizli_anahtar", SECRET)
    monkeypatch.setattr(cfg, "uygulama_adresi", APP_URL)
    monkeypatch.setattr(
        payments_iyzico, "make_client",
        lambda: iyz.IyzicoClient(API_KEY, SECRET, transport=httpx.MockTransport(fake.handler)),
    )
    fake.emails = []
    monkeypatch.setattr(licensing_router, "send_transactional_email",
                        lambda to_email, subject, body: fake.emails.append((to_email, subject)))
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


def test_callback_red_failed_neden_ve_yeniden_deneme(client, db_session, fake_iyzico, awaiting):
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "decline"
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert r.headers["location"] == f"{APP_URL}/buyer?odeme=basarisiz&talep={req_id}&neden=insufficient_funds"
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _counts(db_session) == (1, 0, 0)
    # FR-4.7.10: alıcı yeniden deneyebilir
    fake_iyzico.retrieve_mode = "success"
    retry = _init(client, req_id, lic_h, key="iyz-anahtar-0002").json()
    assert retry["payment"]["status"] == "pending"
    _callback(client, f"tok-ODEME-{retry['payment']['id']}")
    assert _status(client, req_id, lic_h) == "active"


def _payment_status(db, payment_id: int) -> str:
    from app.models.payments import Payment

    db.expire_all()
    return db.get(Payment, payment_id).status.value


@pytest.mark.parametrize(
    "change",
    [
        {"sign_key": "baska-gizli-anahtar"},
        {"tamper": {"price": 1.0, "paidPrice": 1.0}},
        {"tamper": {"basketId": "TALEP-999"}},
        {"tamper": {"conversationId": "ODEME-999"}},
        {"tamper": {"currency": "USD"}},
        {"tamper": {"token": "tok-baska"}},
    ],
)
def test_dogrulanamayan_basari_lisans_acmaz_ve_beklemede_kalir(
    client, db_session, fake_iyzico, awaiting, change, caplog
):
    """İmza/tutar/talep no uyuşmazlığı: lisans açılmaz. Para çekilmiş olabileceği için kayıt FAILED
    (geri alınamaz) yazılmaz; beklemede kalır, denetim kaydı ve kritik günlük elle inceleme ister."""
    import logging

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    for attr, value in change.items():
        setattr(fake_iyzico, attr, value)
    with caplog.at_level(logging.CRITICAL, logger="eserlisans.iyzico"):
        r = _callback(client, f"tok-ODEME-{payment_id}")
    assert r.headers["location"] == f"{APP_URL}/buyer?odeme=beklemede&talep={req_id}"
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _counts(db_session) == (1, 0, 0) and _payment_status(db_session, payment_id) == "pending"
    assert "payment.verification_failed" in _audit_actions(db_session)
    assert any("ELLE İNCELEYİN" in rec.getMessage() for rec in caplog.records)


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


@pytest.mark.parametrize(
    "tamper",
    [{"signature": "00"}, {"conversationId": "ODEME-999"}, {"token": "tok-baska"}],
)
def test_dogrulanamayan_ret_failed_yazmaz(client, db_session, fake_iyzico, awaiting, tamper):
    """Ret sonucu da imza + conversationId + token ile doğrulanmadan kesinleşmez."""
    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "decline"
    fake_iyzico.tamper = tamper
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert "odeme=beklemede" in r.headers["location"]
    assert _payment_status(db_session, payment_id) == "pending"


@pytest.mark.parametrize("mode", ["unpaid", "decline_unsigned", "threeds"])
def test_kesin_olmayan_sonuc_token_suresi_dolana_dek_beklemede(
    client, db_session, fake_iyzico, awaiting, monkeypatch, mode
):
    """Ödenmemiş ama hâlâ ödenebilir token, imzasız hata, 3DS sürmekte: FAILED yazılmaz (sonra ödenirse
    para FAILED kayda düşerdi). Token süresi dolunca başarısız kapatılır."""
    from app.routers import payments_iyzico

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = mode
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert "odeme=beklemede" in r.headers["location"]
    assert _payment_status(db_session, payment_id) == "pending"
    monkeypatch.setattr(payments_iyzico, "PENDING_STALE_AFTER", __import__("datetime").timedelta(seconds=-1))
    r = _callback(client, f"tok-ODEME-{payment_id}")
    assert "odeme=basarisiz" in r.headers["location"]
    assert _payment_status(db_session, payment_id) == "failed"
    assert _status(client, req_id, lic_h) == "awaiting_payment"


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
    from app.models.payments import Payment

    db_session.expire_all()
    assert db_session.get(Payment, payment_id).status.value == "pending"
    # iyzico geri gelince aynı token ile sonuçlanır
    fake_iyzico.retrieve_mode = "success"
    assert "odeme=basarili" in _callback(client, f"tok-ODEME-{payment_id}").headers["location"]


def test_baslatmada_eski_bekleyen_odeme_once_iyzicoya_sorulur(client, db_session, fake_iyzico, awaiting, monkeypatch):
    """Geri dönüşü kaybolmuş ama ödenmiş deneme: yeni sayfa açılmaz, ödeme sonuçlanır (çift tahsilat yok).
    Ödenmemiş ve süresi geçmişse başarısız yazılır ve yeni deneme açılır."""
    from app.routers import payments_iyzico

    req_id, lic_h = awaiting
    first = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "unpaid"
    monkeypatch.setattr(payments_iyzico, "PENDING_STALE_AFTER", __import__("datetime").timedelta(seconds=-1))
    second = _init(client, req_id, lic_h, key="iyz-anahtar-0002").json()
    assert second["payment"]["status"] == "pending" and second["payment"]["id"] != first
    from app.models.payments import Payment

    db_session.expire_all()
    assert db_session.get(Payment, first).status.value == "failed"

    fake_iyzico.retrieve_mode = "success"  # ikinci deneme ödendi ama geri dönüş gelmedi
    third = _init(client, req_id, lic_h, key="iyz-anahtar-0003")
    assert third.status_code == 409 and third.json()["detail"] == "Bu talep ödeme beklemiyor."
    assert _status(client, req_id, lic_h) == "active"
    assert _counts(db_session)[0] == 2


def test_odeme_alindi_ama_talep_artik_odeme_beklemiyor(client, db_session, fake_iyzico, awaiting, caplog):
    """Para çekildi ama talep bu arada "Süresi Doldu": lisans açılmaz, kayıt FAILED yazılmaz (para
    alındı), beklemede kalır ve günlükte MANUEL İADE GEREKİR yazar."""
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
    assert "odeme=beklemede" in r.headers["location"]
    assert any("MANUEL İADE GEREKİR" in rec.getMessage() for rec in caplog.records)
    assert _counts(db_session) == (1, 0, 0) and _payment_status(db_session, payment_id) == "pending"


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


def test_gunluk_gorev_bekleyen_odemesi_olan_talebi_zaman_asimina_ugratmaz(
    client, db_session, fake_iyzico, awaiting
):
    """7. gün dolarken alıcı iyzico sayfasında (ya da iyzico'ya ulaşılamıyor): para çekilmiş olabilir,
    talep "Süresi Doldu" yapılmaz; ödeme sonuçlanınca kural uygulanır."""
    from datetime import timedelta

    from app.models.licensing import LicenseRequest
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    payment_id = _init(client, req_id, lic_h).json()["payment"]["id"]
    fake_iyzico.retrieve_mode = "down"
    accepted = db_session.get(LicenseRequest, req_id).contract_accepted_at
    result = process_license_expirations(db_session, now=accepted + timedelta(days=8))
    assert result.payment_timeout_count == 0
    assert _status(client, req_id, lic_h) == "awaiting_payment"
    assert _payment_status(db_session, payment_id) == "pending"

    fake_iyzico.retrieve_mode = "unpaid"  # ertesi gün: token süresi çoktan doldu, ödenmemiş
    result = process_license_expirations(db_session, now=accepted + timedelta(days=9))
    assert (result.iyzico_settled_count, result.payment_timeout_count) == (1, 1)
    assert _status(client, req_id, lic_h) == "expired"


def test_gunluk_gorev_bir_odemenin_hatasi_digerlerini_durdurmaz(
    client, db_session, fake_iyzico, awaiting, monkeypatch
):
    from app.routers import payments_iyzico
    from app.routers.licensing import process_license_expirations

    req_id, lic_h = awaiting
    _init(client, req_id, lic_h)

    def boom(*args, **kwargs):
        raise RuntimeError("beklenmeyen")

    monkeypatch.setattr(payments_iyzico, "settle_pending_payment", boom)
    result = process_license_expirations(db_session)
    assert result.iyzico_settled_count == 0  # görev düşmedi, geri kalanı çalıştı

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
