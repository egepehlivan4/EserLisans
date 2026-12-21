"""E-posta bildirimleri: Tablo 35 olayları ve FR-4.12.1 – FR-4.12.4.

SMTP, smtplib.SMTP sahte bir sınıfla değiştirilerek taklit edilir; gerçek sunucuya bağlanılmaz
ve .env'deki SMTP değerleri kullanılmaz (her test sahte değerleri kendisi verir).
"""
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
import logging
import smtplib

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import event, select
from sqlalchemy.orm import Session

from app.config import ayarlar
from app.core import email as email_module
from app.core.security import generate_author_code, hash_password
from app.core.turkce import format_date_tr
from app.models.enums import UserRole
from app.models.identity import User
from app.services import isbn_service
from tests.conftest import auth_headers

APP_URL = "https://eserlisans.test.example"
SUPPORT = "destek@test.example"
CORPORATE = "info@gaziyayinevi.com"  # conftest: approved_publisher_user'ın kurumsal adresi
STAFF = "yayinevi@eserlisans.com"  # conftest: yayınevi yetkilisinin kişisel adresi
TITLE = "Türkçe Büyük Dil Modelleri"
TR_CHARS = set("çğıöşüÇĞİÖŞÜ")
# Tablo 35 dışında kalan tanıtım dili (FR-4.12.2)
MARKETING_WORDS = ("kampanya", "indirim", "fırsat", "bülten", "tanıtım", "abone", "promosyon", "reklam")


# --- SMTP taklidi -------------------------------------------------------------------------------
@dataclass
class Outbox:
    messages: list[EmailMessage] = field(default_factory=list)
    connections: int = 0
    fail_with: Exception | None = None
    on_send: list = field(default_factory=list)  # gönderim anında çağrılan kontroller

    def to(self, address: str) -> list[EmailMessage]:
        return [m for m in self.messages if m["To"] == address]

    def subjects(self) -> list[str]:
        return [m["Subject"] for m in self.messages]

    def find(self, subject_prefix: str) -> list[EmailMessage]:
        return [m for m in self.messages if m["Subject"].startswith(subject_prefix)]


def _body(msg: EmailMessage) -> str:
    return msg.get_content()


@pytest.fixture()
def outbox(monkeypatch: pytest.MonkeyPatch) -> Iterator[Outbox]:
    """SMTP ayarlı bir ortamı sahte değerlerle kurar ve smtplib.SMTP'yi taklit eder."""
    box = Outbox()
    cfg = ayarlar()
    monkeypatch.setattr(cfg, "smtp_sunucu", "smtp.test.invalid")
    monkeypatch.setattr(cfg, "smtp_port", 2525)
    monkeypatch.setattr(cfg, "smtp_kullanici", "test-kullanici")
    monkeypatch.setattr(cfg, "smtp_sifre", "test-sifre")
    monkeypatch.setattr(cfg, "eposta_gonderen", "EserLisans <bildirim@test.example>")
    monkeypatch.setattr(cfg, "destek_adresi", SUPPORT)
    monkeypatch.setattr(cfg, "uygulama_adresi", APP_URL)

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            assert (host, port) == ("smtp.test.invalid", 2525)
            box.connections += 1

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *exc) -> None:
            return None

        def starttls(self) -> None:
            return None

        def login(self, user: str, password: str) -> None:
            assert (user, password) == ("test-kullanici", "test-sifre")

        def send_message(self, msg: EmailMessage) -> None:
            for check in box.on_send:
                check(msg)
            if box.fail_with is not None:
                raise box.fail_with
            box.messages.append(msg)

    monkeypatch.setattr(email_module.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda x: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda x: None)
    yield box


# --- Ortak kurulum ------------------------------------------------------------------------------
def _user(db: Session, email: str, role: UserRole, first: str, last: str, password: str) -> User:
    user = User(
        email=email,
        password_hash=hash_password(password),
        first_name=first,
        last_name=last,
        role=role,
        author_code=generate_author_code() if role == UserRole.AUTHOR else None,
        is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@dataclass
class World:
    work_id: int
    terms_id: int
    pub_h: dict
    a1_h: dict
    a2_h: dict
    lic_h: dict
    a1: User
    a2: User
    lic: User


def _two_author_work(
    client: TestClient, db: Session, publisher: User, *, isbn: str = "9780262046305", fee: str = "1000.00",
    approve: bool = True,
) -> World:
    """İki kayıtlı yazarlı (%50/%50) eser; approve=True ise iki yazar da koşulları onaylar."""
    a1 = _user(db, "birinci.yazar@gazi.com", UserRole.AUTHOR, "Ayşe", "Bilgin", "Yazar123!")
    a2 = _user(db, "ikinci.yazar@gazi.com", UserRole.AUTHOR, "Çağrı", "Öztürk", "Yazar123!")
    lic = _user(db, "alici@nlp.com", UserRole.LICENSEE, "Emre", "Araştırmacı", "Alici123!")
    pub_h = auth_headers(client, publisher.email, "Yayinevi123!")
    a1_h = auth_headers(client, a1.email, "Yazar123!")
    a2_h = auth_headers(client, a2.email, "Yazar123!")
    lic_h = auth_headers(client, lic.email, "Alici123!")
    w = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": isbn,
            "title": TITLE,
            "authors": [
                {"author_code": a1.author_code, "split_percent": "50"},
                {"author_code": a2.author_code, "split_percent": "50"},
            ],
            "terms": {
                "permission_level": "commercial_included",
                "fee_amount": fee,
                "duration_months": 12,
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    )
    assert w.status_code == 201, w.text
    work_id, terms_id = w.json()["id"], w.json()["current_terms"]["id"]
    if approve:
        for h in (a1_h, a2_h):
            r = client.post(f"/api/works/{work_id}/terms/{terms_id}/decision", headers=h, json={"decision": "approved"})
            assert r.status_code == 200, r.text
    return World(work_id, terms_id, pub_h, a1_h, a2_h, lic_h, a1, a2, lic)


def _request(client: TestClient, w: World) -> int:
    r = client.post(
        "/api/license-requests",
        headers=w.lic_h,
        json={"work_id": w.work_id, "intended_use": "commercial", "purpose_description": "Model eğitimi için talep."},
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _approve_all(client: TestClient, w: World, req_id: int) -> None:
    for h in (w.a1_h, w.a2_h, w.pub_h):
        r = client.post(f"/api/license-requests/{req_id}/decision", headers=h, json={"decision": "approved"})
        assert r.status_code == 200, r.text


def _active_paid_license(client: TestClient, w: World) -> tuple[int, dict]:
    req_id = _request(client, w)
    _approve_all(client, w, req_id)
    acc = client.post(f"/api/license-requests/{req_id}/accept-contract", headers=w.lic_h, json={"accepted": True})
    assert acc.json()["status"] == "awaiting_payment"
    pay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=w.lic_h,
        json={"provider": "internal_simulation", "idempotency_key": "eposta-odeme-0001", "simulation_scenario": "success"},
    )
    assert pay.json()["request_status"] == "active", pay.text
    detail = client.get(f"/api/license-requests/{req_id}", headers=w.lic_h).json()
    return req_id, detail["license"]


def _assert_turkish(msg: EmailMessage) -> None:
    """Konu ve gövde Türkçe: Türkçe karakter içerir, İngilizce durum kodu sızmaz."""
    text = f"{msg['Subject']}\n{_body(msg)}"
    assert TR_CHARS & set(text), f"Türkçe karakter yok: {msg['Subject']}"
    prose = text.split("http")[0]
    for raw in ("approved", "rejected", "awaiting", "active", "expired", "pending", "licensee", "publisher_staff"):
        assert raw not in prose, f"İngilizce değer '{raw}': {msg['Subject']}"


def _links(msg: EmailMessage) -> list[str]:
    return [tok for tok in _body(msg).split() if tok.startswith("http")]


def _assert_links_use_config(msg: EmailMessage) -> None:
    links = _links(msg)
    assert links, f"Bağlantı yok: {msg['Subject']}"
    assert all(link.startswith(APP_URL + "/") for link in links), links


# === 1. Tablo 35: olay başına alıcı ve içerik ====================================================
def test_hesap_olusturuldu_rol_ve_giris_baglantisi(client: TestClient, outbox: Outbox):
    """Hesap oluşturuldu → hesap sahibi: rol bilgisi ve giriş sayfasının bağlantısı."""
    r = client.post(
        "/api/auth/register",
        json={
            "email": "yeni.alici@test.com", "password": "AliciSifre123!", "first_name": "Selin",
            "last_name": "Yılmaz", "role": "licensee", "privacy_notice_accepted": True,
        },
    )
    assert r.status_code == 201, r.text
    (msg,) = outbox.messages
    assert msg["To"] == "yeni.alici@test.com"
    assert "Lisans Alıcısı" in _body(msg)
    assert f"{APP_URL}/login" in _links(msg)
    _assert_turkish(msg)


def test_hesap_olusturuldu_yayinevi_yetkilisine_gider(client: TestClient, outbox: Outbox):
    """Yayınevi kaydında 'hesap sahibi' yetkilinin kendisidir (Tablo 35); rol Türkçe yazılır."""
    r = client.post(
        "/api/auth/register",
        json={
            "email": "yetkili@yayin.com", "password": "YayinSifre123!", "first_name": "Deniz",
            "last_name": "Yetkili", "role": "publisher_staff", "privacy_notice_accepted": True,
            "organization": {"name": "Örnek Yayıncılık A.Ş.", "tax_or_mersis_no": "9988776655",
                             "corporate_email": "kurumsal@yayin.com"},
        },
    )
    assert r.status_code == 201, r.text
    (msg,) = outbox.messages
    assert msg["To"] == "yetkili@yayin.com"
    assert "Yayınevi Yetkilisi" in _body(msg)
    _assert_links_use_config(msg)


def test_hesap_askiya_alindi_ve_yeniden_acildi(
    client: TestClient, db_session: Session, admin_user: User, outbox: Outbox
):
    """Askı / yeniden açma → hesap sahibi: işlem, gerekçe ve destek adresi."""
    user = _user(db_session, "sorunlu@test.com", UserRole.LICENSEE, "Can", "Şahin", "Sorunlu123!")
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    s = client.post(f"/api/admin/accounts/{user.id}/suspend", headers=admin_h, json={"reason": "Şüpheli işlem bildirimi"})
    r = client.post(f"/api/admin/accounts/{user.id}/reactivate", headers=admin_h, json={"reason": "İnceleme tamamlandı"})
    assert (s.status_code, r.status_code) == (200, 200)
    suspended, reopened = outbox.messages
    for msg in (suspended, reopened):
        assert msg["To"] == "sorunlu@test.com"
        assert SUPPORT in _body(msg)
        _assert_turkish(msg)
    assert "askıya alındı" in suspended["Subject"] and "Gerekçe: Şüpheli işlem bildirimi" in _body(suspended)
    assert "yeniden açıldı" in reopened["Subject"] and "Gerekçe: İnceleme tamamlandı" in _body(reopened)


def test_kayitli_olmayan_yazar_davet_edildi(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Davet → davet edilen adres: yayınevi adı, eser başlığı, davet kodlu kayıt bağlantısı.
    Hem eser kaydında hem sonradan 'yazar davet et' uç noktasında."""
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    w = client.post(
        "/api/works",
        headers=pub_h,
        json={"isbn": "9780306406157", "title": "Davetli Kitap",
              "authors": [{"email": "Ilk.Davetli@Gazi.com", "split_percent": "100"}]},
    )
    assert w.status_code == 201, w.text

    def _check(msg: EmailMessage) -> None:
        assert "Gazi Yayınevi" in _body(msg) and "Davetli Kitap" in _body(msg)
        (link,) = _links(msg)
        assert link.startswith(f"{APP_URL}/register?invitation_token=")
        token = link.split("invitation_token=", 1)[1]
        assert client.get(f"/api/auth/invitations/{token}").status_code == 200  # bağlantı gerçekten çalışır
        _assert_turkish(msg)

    (first,) = outbox.find("EserLisans yazar daveti")
    assert first["To"] == "ilk.davetli@gazi.com"
    _check(first)

    # İlk davetin süresi dolunca pay boşalır; yayınevi 'yazar davet et' uç noktasıyla yeniden davet eder
    from app.models.identity import Invitation

    inv = db_session.scalar(select(Invitation))
    inv.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()
    later = client.post(
        f"/api/works/{w.json()['id']}/invitations", headers=pub_h,
        json={"email": "ikinci.davetli@gazi.com", "split_percent": "100"},
    )
    assert later.status_code == 201, later.text
    second = outbox.find("EserLisans yazar daveti")[1]
    assert second["To"] == "ikinci.davetli@gazi.com"
    _check(second)
    # Davet edilen henüz yazar değildir; yayınevine ya da kayıtlı yazara davet gitmez
    assert not outbox.to(CORPORATE) and not outbox.to(STAFF)


def test_eser_kaydedildi_ve_kosullar_degisti_her_yazara(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Eser kaydı / koşul değişikliği → eserin bütün yazarları: yayınevi adı, başlık, onay sayfası."""
    w = _two_author_work(client, db_session, approved_publisher_user, approve=False)
    created = outbox.find("Onayınızı bekleyen eser")
    assert sorted(m["To"] for m in created) == sorted([w.a1.email, w.a2.email])

    outbox.messages.clear()
    r = client.post(
        f"/api/works/{w.work_id}/terms", headers=w.pub_h,
        json={"permission_level": "commercial_included", "fee_amount": "1500.00", "duration_months": 12,
              "author_share_pct": "60", "publisher_share_pct": "40"},
    )
    assert r.status_code == 201, r.text
    changed = outbox.find("Onayınızı bekleyen eser")
    assert sorted(m["To"] for m in changed) == sorted([w.a1.email, w.a2.email])
    assert "2. sürüm" in _body(changed[0])

    for msg in created + changed:
        assert "Gazi Yayınevi" in _body(msg) and TITLE in _body(msg)
        assert _links(msg) == [f"{APP_URL}/author"]
        _assert_turkish(msg)


def test_yazar_onayi_ve_revizyon_yayinevi_kurumsal_adresine(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Yazar kararı → eserin yayınevi (kurumsal adres): başlık, karar, açıklama ve önerilen değerler."""
    w = _two_author_work(client, db_session, approved_publisher_user, approve=False)
    outbox.messages.clear()
    client.post(f"/api/works/{w.work_id}/terms/{w.terms_id}/decision", headers=w.a1_h, json={"decision": "approved"})
    rev = client.post(
        f"/api/works/{w.work_id}/terms/{w.terms_id}/decision", headers=w.a2_h,
        json={"decision": "revision_requested", "comment": "Yazar payı düşük kaldı.",
              "proposed_author_share_pct": 70, "proposed_fee_amount": "2000.00"},
    )
    assert rev.status_code == 200, rev.text
    approved, revision = outbox.find("Yazar kararı")
    assert {approved["To"], revision["To"]} == {CORPORATE}
    assert not outbox.to(STAFF)
    assert TITLE in _body(approved) and "koşulları onayladı" in _body(approved)
    assert TITLE in _body(revision) and "revizyon istedi" in _body(revision)
    assert "Açıklama: Yazar payı düşük kaldı." in _body(revision)
    assert "Önerilen yazar payı: %70" in _body(revision)
    assert "Önerilen lisans bedeli:" in _body(revision) and "2.000" in _body(revision)
    for msg in (approved, revision):
        _assert_links_use_config(msg)
        _assert_turkish(msg)


def test_yazar_onayinda_aciklama_varsa_e_postada_yer_alir(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """BULGU-1: API onayda isteğe bağlı açıklama alır; varsa yayınevine giden e-postada yer alır.
    Açıklamasız onayda 'Açıklama:' satırı yoktur."""
    w = _two_author_work(client, db_session, approved_publisher_user, approve=False)
    outbox.messages.clear()
    r = client.post(
        f"/api/works/{w.work_id}/terms/{w.terms_id}/decision", headers=w.a1_h,
        json={"decision": "approved", "comment": "Koşullar uygun, teşekkürler."},
    )
    assert r.status_code == 200, r.text
    (msg,) = outbox.find("Yazar kararı")
    assert msg["To"] == CORPORATE
    assert "koşulları onayladı" in _body(msg) and "Açıklama: Koşullar uygun, teşekkürler." in _body(msg)

    outbox.messages.clear()
    client.post(f"/api/works/{w.work_id}/terms/{w.terms_id}/decision", headers=w.a2_h, json={"decision": "approved"})
    (plain,) = outbox.find("Yazar kararı")
    assert "Açıklama:" not in _body(plain)


def test_yeni_lisans_talebi_yazarlara_ve_kurumsal_adrese(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Yeni talep → bütün yazarlar ve yayınevi (kurumsal): başlık, talep numarası, talepler sayfası."""
    w = _two_author_work(client, db_session, approved_publisher_user)
    outbox.messages.clear()
    req_id = _request(client, w)
    msgs = outbox.find("Yeni lisans talebi")
    assert sorted(m["To"] for m in msgs) == sorted([w.a1.email, w.a2.email, CORPORATE])
    assert not outbox.to(STAFF) and not outbox.to(w.lic.email)
    for msg in msgs:
        assert TITLE in _body(msg) and f"#{req_id}" in _body(msg)
        expected = f"{APP_URL}/publisher" if msg["To"] == CORPORATE else f"{APP_URL}/author"
        assert _links(msg) == [expected]
        _assert_turkish(msg)


def test_talep_onaylandi_yalnizca_hepsi_onaylayinca_aliciya(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Talep onaylandı → Lisans Alıcısı: başlık ve sözleşmeyi kabul etme bağlantısı.
    Taraflardan biri henüz onaylamadıysa e-posta gitmez."""
    w = _two_author_work(client, db_session, approved_publisher_user)
    req_id = _request(client, w)
    outbox.messages.clear()
    for h in (w.a1_h, w.pub_h):
        client.post(f"/api/license-requests/{req_id}/decision", headers=h, json={"decision": "approved"})
    assert outbox.find("Lisans talebiniz onaylandı") == []  # ikinci yazar henüz onaylamadı
    client.post(f"/api/license-requests/{req_id}/decision", headers=w.a2_h, json={"decision": "approved"})
    (msg,) = outbox.find("Lisans talebiniz onaylandı")
    assert msg["To"] == w.lic.email
    assert TITLE in _body(msg) and _links(msg) == [f"{APP_URL}/buyer?sozlesme={req_id}"]
    _assert_turkish(msg)


def test_talep_onaylandi_baglantisi_ilgili_talebin_sozlesmesini_acar(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Tablo 35 "sözleşmeyi kabul etme bağlantısı": bağlantı genel /buyer değil, onaylanan talebe gider.
    Bağlantıdaki numara alıcının sözleşme bekleyen talebidir ve ön yüz bu parametreyi okur."""
    from pathlib import Path
    from urllib.parse import parse_qs, urlsplit

    w = _two_author_work(client, db_session, approved_publisher_user)
    other_req = _request(client, w)  # aynı alıcının ikinci, onaylanmamış talebi bağlantıya karışmamalı
    client.post(f"/api/license-requests/{other_req}/decision", headers=w.pub_h,
                json={"decision": "rejected", "comment": "Bu talep uygun değil."})
    req_id = _request(client, w)
    outbox.messages.clear()
    _approve_all(client, w, req_id)

    (msg,) = outbox.find("Lisans talebiniz onaylandı")
    (link,) = _links(msg)
    parts = urlsplit(link)
    assert f"{parts.scheme}://{parts.netloc}" == APP_URL and parts.path == "/buyer"
    assert parse_qs(parts.query) == {"sozlesme": [str(req_id)]}

    target = client.get(f"/api/license-requests/{req_id}", headers=w.lic_h).json()
    assert target["status"] == "approved"  # bağlantının açtığı talep sözleşme onayı bekliyor
    acc = client.post(f"/api/license-requests/{req_id}/accept-contract", headers=w.lic_h, json={"accepted": True})
    assert acc.status_code == 200 and acc.json()["status"] == "awaiting_payment"

    # Ön yüz sözleşmesi: BuyerPanel ?sozlesme= parametresiyle sözleşme penceresini açar
    buyer_panel = Path(__file__).resolve().parents[2] / "frontend" / "src" / "pages" / "BuyerPanel.tsx"
    if buyer_panel.exists():
        source = buyer_panel.read_text(encoding="utf-8")
        assert "searchParams.get('sozlesme')" in source and "setContractModalReq(req)" in source


def test_talep_reddedildi_gerekceyle_aliciya(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Talep reddedildi → Lisans Alıcısı: başlık ve ret gerekçesi."""
    w = _two_author_work(client, db_session, approved_publisher_user)
    req_id = _request(client, w)
    outbox.messages.clear()
    r = client.post(
        f"/api/license-requests/{req_id}/decision", headers=w.pub_h,
        json={"decision": "rejected", "comment": "Ticari kullanıma şimdilik izin vermiyoruz."},
    )
    assert r.status_code == 200, r.text
    (msg,) = outbox.find("Lisans talebiniz reddedildi")
    assert msg["To"] == w.lic.email
    assert TITLE in _body(msg) and "Ret gerekçesi: Ticari kullanıma şimdilik izin vermiyoruz." in _body(msg)
    _assert_turkish(msg)


def test_lisans_aktiflesti_ucretli_ve_ucretsiz(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Lisans aktifleşti → Lisans Alıcısı: başlık ve lisans numarası (ödeme sonrası ve ücretsiz)."""
    w = _two_author_work(client, db_session, approved_publisher_user)
    outbox.messages.clear()
    _, lic = _active_paid_license(client, w)
    (paid,) = outbox.find("Lisansınız aktifleşti")
    assert paid["To"] == w.lic.email
    assert TITLE in _body(paid) and f"Lisans numarası: {lic['license_number']}" in _body(paid)
    _assert_turkish(paid)

    # Ücretsiz lisans: sözleşme kabulünde doğrudan aktif olur
    pub_h = w.pub_h
    free = client.post(
        "/api/works", headers=pub_h,
        json={"isbn": "9780134757599", "title": "Ücretsiz Derlem",
              "authors": [{"author_code": w.a1.author_code, "split_percent": "100"}],
              "terms": {"permission_level": "commercial_included", "fee_amount": "0.00", "duration_months": 6,
                        "author_share_pct": "60", "publisher_share_pct": "40"}},
    ).json()
    client.post(f"/api/works/{free['id']}/terms/{free['current_terms']['id']}/decision", headers=w.a1_h,
                json={"decision": "approved"})
    req = client.post("/api/license-requests", headers=w.lic_h,
                      json={"work_id": free["id"], "intended_use": "commercial",
                            "purpose_description": "Model eğitimi için talep."}).json()
    for h in (w.a1_h, pub_h):
        client.post(f"/api/license-requests/{req['id']}/decision", headers=h, json={"decision": "approved"})
    outbox.messages.clear()
    acc = client.post(f"/api/license-requests/{req['id']}/accept-contract", headers=w.lic_h, json={"accepted": True})
    assert acc.json()["status"] == "active"
    (msg,) = outbox.find("Lisansınız aktifleşti")
    assert msg["To"] == w.lic.email and "Ücretsiz Derlem" in _body(msg)
    assert f"Lisans numarası: {acc.json()['license']['license_number']}" in _body(msg)


def test_kullanim_raporu_yazarlara_ve_kurumsal_adrese(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Kullanım raporu → bütün yazarlar ve yayınevi (kurumsal): başlık ve lisans numarası."""
    w = _two_author_work(client, db_session, approved_publisher_user)
    _, lic = _active_paid_license(client, w)
    outbox.messages.clear()
    today = datetime.now(timezone.utc).date()
    r = client.post(
        f"/api/licenses/{lic['id']}/usage-reports", headers=w.lic_h,
        json={"usage_type": "fine_tuning", "period_start": str(today - timedelta(days=7)), "period_end": str(today),
              "model_name": "TürkBERT", "description": "Eser ince ayar verisine eklendi.", "declaration_accepted": True},
    )
    assert r.status_code == 201, r.text
    msgs = outbox.find("Yeni kullanım raporu")
    assert sorted(m["To"] for m in msgs) == sorted([w.a1.email, w.a2.email, CORPORATE])
    assert not outbox.to(STAFF)
    for msg in msgs:
        assert TITLE in _body(msg) and lic["license_number"] in _body(msg)
        _assert_turkish(msg)


def test_zamanlanmis_gorev_30_gun_ve_suresi_doldu(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """30 gün kala / süresi doldu → Lisans Alıcısı: başlık, lisans numarası ve bitiş tarihi."""
    from app.models.licensing import LicenseRequest
    from app.routers.licensing import process_license_expirations

    w = _two_author_work(client, db_session, approved_publisher_user)
    req_id, lic = _active_paid_license(client, w)
    ends_on = db_session.get(LicenseRequest, req_id).license.ends_on
    outbox.messages.clear()

    process_license_expirations(db_session, as_of_date=ends_on - timedelta(days=30))
    process_license_expirations(db_session, as_of_date=ends_on + timedelta(days=1))
    reminder, expired = outbox.messages
    assert reminder["Subject"].startswith("Lisans bitiş hatırlatması")
    assert expired["Subject"].startswith("Lisans süresi doldu")
    for msg in (reminder, expired):
        assert msg["To"] == w.lic.email
        assert TITLE in _body(msg) and lic["license_number"] in _body(msg)
        assert format_date_tr(ends_on) in _body(msg)
        _assert_links_use_config(msg)
        _assert_turkish(msg)


# === 2. FR-4.12.3: commit sonrası gönderim; SMTP hatası işlemi bozmaz =============================
def test_eposta_veritabani_islemi_tamamlandiktan_sonra_gonderilir(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Her gönderim anında, son flush'tan sonra bir commit yapılmış olmalı (yazılmamış değişiklik yok)."""
    log: list[str] = []
    event.listen(db_session, "after_flush", lambda *a: log.append("flush"))
    event.listen(db_session, "after_commit", lambda *a: log.append("commit"))

    def _committed(msg: EmailMessage) -> None:
        last_flush = max((i for i, e in enumerate(log) if e == "flush"), default=-1)
        last_commit = max((i for i, e in enumerate(log) if e == "commit"), default=-1)
        assert last_commit > last_flush, f"Commit'ten önce gönderildi: {msg['Subject']}"
        assert not (db_session.new or db_session.dirty or db_session.deleted), msg["Subject"]
        log.append("send")

    outbox.on_send.append(_committed)
    w = _two_author_work(client, db_session, approved_publisher_user)
    req_id = _request(client, w)
    client.post(f"/api/license-requests/{req_id}/decision", headers=w.pub_h,
                json={"decision": "rejected", "comment": "Şimdilik uygun değil."})
    assert log.count("send") == len(outbox.messages) >= 7


@pytest.mark.parametrize("failure", [smtplib.SMTPServerDisconnected("bağlantı koptu"), OSError("ağ yok")])
def test_smtp_hatasi_islemi_geri_almaz_ve_loga_yazilir(
    client: TestClient, db_session: Session, admin_user: User, outbox: Outbox,
    caplog: pytest.LogCaptureFixture, failure: Exception,
):
    user = _user(db_session, "aski.hata@test.com", UserRole.LICENSEE, "Can", "Şahin", "Sorunlu123!")
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    outbox.fail_with = failure
    with caplog.at_level(logging.ERROR, logger="eserlisans.email"):
        r = client.post(f"/api/admin/accounts/{user.id}/suspend", headers=admin_h, json={"reason": "Şüpheli işlem"})
    assert r.status_code == 200, r.text
    db_session.expire_all()
    assert db_session.get(User, user.id).is_active is False  # işlem kalıcı
    errors = [rec for rec in caplog.records if rec.levelno >= logging.ERROR and rec.name == "eserlisans.email"]
    assert len(errors) == 1 and "aski.hata@test.com" in errors[0].getMessage()
    assert errors[0].exc_info is not None  # hatanın ayrıntısı (traceback) da günlükte


def test_smtp_hatasi_digerlerinin_gonderimini_durdurmaz(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Bir alıcıya gönderim hata verirse diğer alıcılara yine gönderilir; talep kaydı kalıcıdır."""
    from app.models.licensing import LicenseRequest

    w = _two_author_work(client, db_session, approved_publisher_user)
    outbox.messages.clear()

    def _first_author_fails(msg: EmailMessage) -> None:
        if msg["To"] == w.a1.email:
            raise smtplib.SMTPRecipientsRefused({w.a1.email: (550, b"yok")})

    outbox.on_send.append(_first_author_fails)
    req_id = _request(client, w)
    assert db_session.get(LicenseRequest, req_id) is not None
    assert sorted(m["To"] for m in outbox.find("Yeni lisans talebi")) == sorted([w.a2.email, CORPORATE])


def test_basliktaki_satir_sonu_istegi_bozmaz(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """BULGU-2: başlıktaki CR/LF girişte temizlenir; istek 201 döner ve e-posta tek satır konuyla gider."""
    a1 = _user(db_session, "tek.yazar@gazi.com", UserRole.AUTHOR, "Ayşe", "Bilgin", "Yazar123!")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    r = client.post(
        "/api/works", headers=pub_h,
        json={"isbn": "9780131103627", "title": "Birinci satır\r\nİkinci\tsatır\u2028son",
              "authors": [{"author_code": a1.author_code, "split_percent": "100"}]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["title"] == "Birinci satır İkinci satır son"
    (msg,) = outbox.find("Onayınızı bekleyen eser")
    assert msg["Subject"] == "Onayınızı bekleyen eser: Birinci satır İkinci satır son"


def test_yalnizca_kontrol_karakterinden_olusan_baslik_reddedilir(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    a1 = _user(db_session, "tek.yazar@gazi.com", UserRole.AUTHOR, "Ayşe", "Bilgin", "Yazar123!")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    r = client.post(
        "/api/works", headers=pub_h,
        json={"isbn": "9780131103627", "title": "\r\n\t",
              "authors": [{"author_code": a1.author_code, "split_percent": "100"}]},
    )
    assert r.status_code == 422
    assert outbox.messages == []


def test_kayitta_ad_ve_kurum_adindaki_kontrol_karakterleri_temizlenir(client: TestClient, outbox: Outbox):
    r = client.post(
        "/api/auth/register",
        json={
            "email": "yetkili@yayin.com", "password": "YayinSifre123!", "first_name": "Deniz\r\nBcc: x@y.com",
            "last_name": "Yet\x00kili", "role": "publisher_staff", "privacy_notice_accepted": True,
            "organization": {"name": "Örnek\nYayıncılık\x1fA.Ş.", "tax_or_mersis_no": "9988776655",
                             "corporate_email": "kurumsal@yayin.com"},
        },
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert (body["first_name"], body["last_name"]) == ("Deniz Bcc: x@y.com", "Yet kili")
    assert body["organization"]["name"] == "Örnek Yayıncılık A.Ş."
    (msg,) = outbox.messages
    assert msg["To"] == "yetkili@yayin.com" and msg["Bcc"] is None


def test_dis_servis_kunyesindeki_kontrol_karakterleri_temizlenir(monkeypatch: pytest.MonkeyPatch):
    """Google Books ve Open Library'den gelen başlık, yazar ve yayınevi adı tek satıra indirilir."""
    class _Resp:
        def __init__(self, data: dict) -> None:
            self._data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._data

    google = {"items": [{"volumeInfo": {"title": "Kitap\r\nAdı", "authors": ["Ayşe\nBilgin", "Can\tŞahin"],
                                        "publisher": "Gazi\u2029Yayınevi",
                                        "categories": ["Bilgisayar\r\nBilimi"]}}]}
    monkeypatch.setattr(isbn_service.httpx, "get", lambda url, timeout: _Resp(google))
    g = isbn_service._fetch_google_books("9780131103627")
    assert (g["title"], g["authors_text"], g["publisher_name"]) == ("Kitap Adı", "Ayşe Bilgin, Can Şahin", "Gazi Yayınevi")
    assert g["category"] == "Bilgisayar Bilimi"

    olib = {"ISBN:9780131103627": {"title": "Kitap\x0bAdı", "authors": [{"name": "Ayşe\r\nBilgin"}],
                                   "publishers": [{"name": "Gazi\x85Yayınevi"}],
                                   "subjects": [{"name": "Yapay\nZekâ"}]}}
    monkeypatch.setattr(isbn_service.httpx, "get", lambda url, timeout: _Resp(olib))
    o = isbn_service._fetch_open_library("9780131103627")
    assert (o["title"], o["authors_text"], o["publisher_name"]) == ("Kitap Adı", "Ayşe Bilgin", "Gazi Yayınevi")
    assert o["category"] == "Yapay Zekâ"


def test_ileti_kurulamazsa_hata_loga_yazilir_digerleri_gider(outbox: Outbox, caplog: pytest.LogCaptureFixture):
    """İleti kurulumu da try içinde: geçersiz başlıklı tek alıcı hata yükseltmez, sonraki alıcıya gider.
    Konudaki CR/LF e-posta katmanında da boşluğa çevrilir."""
    with caplog.at_level(logging.ERROR, logger="eserlisans.email"):
        email_module.send_transactional_email("bozuk@test.com\r\nBcc: x@y.com", "Konu", "Gövde")
        email_module.send_transactional_email("saglam@test.com", "Satır\r\nkırık konu", "Gövde")
    (msg,) = outbox.messages
    assert msg["To"] == "saglam@test.com" and msg["Subject"] == "Satır kırık konu"
    errors = [rec for rec in caplog.records if rec.name == "eserlisans.email" and rec.levelno >= logging.ERROR]
    assert len(errors) == 1 and "\n" not in errors[0].getMessage()  # %r: günlük satırı da bölünmez


# === 3. FR-4.12.4: SMTP ayarı yoksa gönderilmez, içerikle günlüğe yazılır =========================
def test_smtp_ayarsizsa_gonderilmez_icerikle_loga_yazilir(
    client: TestClient, outbox: Outbox, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    monkeypatch.setattr(ayarlar(), "smtp_sunucu", "")
    with caplog.at_level(logging.INFO, logger="eserlisans.email"):
        r = client.post(
            "/api/auth/register",
            json={"email": "simulasyon@test.com", "password": "AliciSifre123!", "first_name": "Selin",
                  "last_name": "Yılmaz", "role": "licensee", "privacy_notice_accepted": True},
        )
    assert r.status_code == 201, r.text
    assert outbox.connections == 0 and outbox.messages == []
    logged = "\n".join(rec.getMessage() for rec in caplog.records if rec.name == "eserlisans.email")
    assert "simulasyon@test.com" in logged
    assert "EserLisans hesabınız oluşturuldu" in logged
    assert "Lisans Alıcısı" in logged and f"{APP_URL}/login" in logged  # gövde de günlükte
    assert "\n" not in logged  # %r: gövdedeki satır sonları günlük satırını bölmez


def test_uygulama_logging_info_duzeyinde():
    """Simülasyon kaydı INFO düzeyinde; uygulama günlüğü INFO'yu bastırmamalı (FR-4.12.4)."""
    import app.main  # noqa: F401 — basicConfig'i çalıştırır

    assert logging.getLogger("eserlisans.email").getEffectiveLevel() <= logging.INFO


# === 4. FR-4.12.2: yalnızca işlem bildirimi =====================================================
TABLE_35_SUBJECTS = (
    "EserLisans hesabınız oluşturuldu", "EserLisans hesabınız askıya alındı", "EserLisans hesabınız yeniden açıldı",
    "EserLisans yazar daveti", "Onayınızı bekleyen eser", "Yazar kararı", "Yeni lisans talebi",
    "Lisans talebiniz onaylandı", "Lisans talebiniz reddedildi", "Lisansınız aktifleşti", "Yeni kullanım raporu",
    "Lisans bitiş hatırlatması", "Lisans süresi doldu",
    "Ödeme süresi doldu",  # Tablo 35'te yok; BR-12 talep kapanışı — işlem bildirimi
)


def test_yalnizca_islem_bildirimi_gonderilir(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    """Uçtan uca akışta her e-posta bir işlem olayına karşılık gelir; tanıtım dili yoktur.
    Giriş, arama ve listeleme gibi salt okuma işlemleri e-posta göndermez."""
    from app.models.licensing import LicenseRequest
    from app.routers.licensing import process_license_expirations

    w = _two_author_work(client, db_session, approved_publisher_user)
    req_id, lic = _active_paid_license(client, w)
    before_reads = len(outbox.messages)
    auth_headers(client, w.lic.email, "Alici123!")
    client.get("/api/works?q=Türkçe", headers=w.lic_h)
    client.get("/api/license-requests", headers=w.lic_h)
    client.get(f"/api/works/{w.work_id}", headers=w.pub_h)
    assert len(outbox.messages) == before_reads

    ends_on = db_session.get(LicenseRequest, req_id).license.ends_on
    process_license_expirations(db_session, as_of_date=ends_on + timedelta(days=1))
    assert outbox.messages
    for msg in outbox.messages:
        assert msg["Subject"].startswith(TABLE_35_SUBJECTS), msg["Subject"]
        text = f"{msg['Subject']} {_body(msg)}".lower()
        assert not any(word in text for word in MARKETING_WORDS), msg["Subject"]


def test_kodda_tablo_35_disinda_eposta_cagrisi_yok():
    """Statik kontrol: send_transactional_email yalnızca bilinen olay noktalarından çağrılır.
    Yeni bir çağrı eklenirse bu liste bilinçli olarak güncellenmeli (FR-4.12.2)."""
    import ast
    from pathlib import Path

    app_dir = Path(__file__).resolve().parents[1] / "app"
    calls: dict[str, int] = {}
    for path in app_dir.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "send_transactional_email":
                calls[path.relative_to(app_dir).as_posix()] = calls.get(path.relative_to(app_dir).as_posix(), 0) + 1
    assert calls == {
        "routers/auth.py": 1,  # hesap oluşturuldu
        "routers/admin.py": 1,  # askı / yeniden açma
        "routers/works.py": 3,  # davet, onay bekleyen eser, yazar kararı
        "routers/licensing.py": 5,  # aktifleşti, yeni talep, onay, ret, günlük görev
        # incelemedeki iyzico ödemesi başarısız sonuçlandı (Tablo 35 dışı; alıcıya "e-postayla
        # bildirilecek" sözü verildiği için, EKSIKLER 0.7)
        "routers/payments_iyzico.py": 1,
        "routers/reports.py": 2,  # kullanım raporu (yayınevi, yazarlar)
    }


# === 5. Geri alınan / başarısız işlemde "başarılı" e-postası gitmez ==============================
def test_reddedilen_odeme_ve_409_basarili_eposta_gondermez(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox
):
    w = _two_author_work(client, db_session, approved_publisher_user)
    req_id = _request(client, w)
    _approve_all(client, w, req_id)
    client.post(f"/api/license-requests/{req_id}/accept-contract", headers=w.lic_h, json={"accepted": True})
    outbox.messages.clear()

    def pay(key: str, scenario: str):
        return client.post(f"/api/license-requests/{req_id}/pay", headers=w.lic_h,
                           json={"provider": "internal_simulation", "idempotency_key": key,
                                 "simulation_scenario": scenario})

    declined = pay("red-odeme-00001", "insufficient_funds")
    assert declined.status_code == 200 and declined.json()["request_status"] == "awaiting_payment"
    assert outbox.messages == []  # reddedilen ödeme: "aktifleşti" yok

    assert pay("basarili-00001", "success").json()["request_status"] == "active"
    assert len(outbox.find("Lisansınız aktifleşti")) == 1
    second = pay("ikinci-odeme-001", "success")
    assert second.status_code == 409
    assert len(outbox.find("Lisansınız aktifleşti")) == 1  # ikinci ödeme yeni e-posta üretmez

    # Sonuçlanmış talebe yeni karar: 409, alıcıya e-posta yok
    outbox.messages.clear()
    late = client.post(f"/api/license-requests/{req_id}/decision", headers=w.a1_h,
                       json={"decision": "rejected", "comment": "Geç kalmış ret denemesi."})
    assert late.status_code == 409
    assert outbox.messages == []


def test_409_catismalarinda_eposta_gitmez(
    client: TestClient, db_session: Session, approved_publisher_user: User, admin_user: User, outbox: Outbox
):
    w = _two_author_work(client, db_session, approved_publisher_user, approve=False)
    outbox.messages.clear()
    dup = client.post(
        "/api/works", headers=w.pub_h,
        json={"isbn": "9780262046305", "title": "Aynı ISBN",
              "authors": [{"author_code": w.a1.author_code, "split_percent": "100"}]},
    )
    assert dup.status_code == 409
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    client.post(f"/api/admin/accounts/{w.lic.id}/suspend", headers=admin_h, json={"reason": "Şüpheli işlem"})
    outbox.messages.clear()
    again = client.post(f"/api/admin/accounts/{w.lic.id}/suspend", headers=admin_h, json={"reason": "Tekrar"})
    assert again.status_code == 409
    assert outbox.messages == []


def test_islem_commitlenmeden_hata_verirse_eposta_gitmez(
    client: TestClient, db_session: Session, approved_publisher_user: User, outbox: Outbox,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.13.3: istek ortasında hata → işlem geri alınır, hiçbir bildirim gitmez."""
    from app.models.licensing import LicenseRequest
    from app.routers import licensing as licensing_router

    w = _two_author_work(client, db_session, approved_publisher_user)
    outbox.messages.clear()

    def _boom(*args, **kwargs):
        raise RuntimeError("işlem geçmişi yazılamadı")

    monkeypatch.setattr(licensing_router, "record_audit", _boom)
    with pytest.raises(RuntimeError):
        client.post("/api/license-requests", headers=w.lic_h,
                    json={"work_id": w.work_id, "intended_use": "commercial",
                          "purpose_description": "Model eğitimi için talep."})
    assert outbox.messages == []
    db_session.rollback()
    assert db_session.scalar(select(LicenseRequest)) is None
