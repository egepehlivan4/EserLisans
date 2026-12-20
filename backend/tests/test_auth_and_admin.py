"""Sprint 2 testleri: SCRUM-35, SCRUM-36, SCRUM-37."""
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.identity import User
from tests.conftest import auth_headers


def test_saglik_db(client: TestClient):
    resp = client.get("/api/saglik/db")
    assert resp.status_code == 200
    assert resp.json() == {"durum": "ok", "veritabani": "bagli"}


def test_author_register_login_and_me(client: TestClient, db_session: Session):
    resp = client.post(
        "/api/auth/register",
        json={
            "email": "Yazar@Test.COM",
            "password": "GucluSifre123!",
            "first_name": "Mehmet",
            "last_name": "Yazar",
            "role": "author",
            "privacy_notice_accepted": True,
            "pilot_consent_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["email"] == "yazar@test.com"
    assert data["author_code"].startswith("YAZ-")
    assert data["pilot_consent_at"] is not None

    # Şifrenin düz metin değil Argon2 özetiyle saklandığını doğrula (BFR-02)
    db_user = db_session.scalar(select(User).where(User.email == "yazar@test.com"))
    assert db_user is not None
    assert db_user.password_hash.startswith("$argon2")

    # Giriş ve /me
    headers = auth_headers(client, "yazar@test.com", "GucluSifre123!")
    me_resp = client.get("/api/auth/me", headers=headers)
    assert me_resp.status_code == 200
    assert me_resp.json()["author_code"] == data["author_code"]


def test_duplicate_email_and_missing_kvkk_rejected(client: TestClient):
    # KVKK onaysız kayıt reddedilmeli
    resp_no_kvkk = client.post(
        "/api/auth/register",
        json={
            "email": "kvkk@test.com",
            "password": "GucluSifre123!",
            "first_name": "Ali",
            "last_name": "Veli",
            "role": "licensee",
            "privacy_notice_accepted": False,
        },
    )
    assert resp_no_kvkk.status_code == 422

    # Aynı e-posta ikinci kez kaydedilememeli
    payload = {
        "email": "alici@test.com",
        "password": "GucluSifre123!",
        "first_name": "Ali",
        "last_name": "Alıcı",
        "role": "licensee",
        "privacy_notice_accepted": True,
    }
    assert client.post("/api/auth/register", json=payload).status_code == 201
    assert client.post("/api/auth/register", json=payload).status_code == 409


def test_login_rate_limit(client: TestClient):
    """FR-4.1.13: aynı IP–e-posta için 5 dk içinde 10 başarısız denemeden sonra 429."""
    for email in ("limit@test.com", "diger@test.com"):
        client.post(
            "/api/auth/register",
            json={
                "email": email,
                "password": "DogruSifre123!",
                "first_name": "Deneme",
                "last_name": "Kullanıcı",
                "role": "licensee",
                "privacy_notice_accepted": True,
            },
        )
    for _ in range(9):
        r = client.post("/api/auth/login", json={"email": "limit@test.com", "password": "yanlis"})
        assert r.status_code == 401
    # 9 başarısızdan sonra doğru şifre hâlâ çalışır; başarılı giriş sayacı sıfırlar
    assert client.post(
        "/api/auth/login", json={"email": "limit@test.com", "password": "DogruSifre123!"}
    ).status_code == 200

    for _ in range(10):
        r = client.post("/api/auth/login", json={"email": "limit@test.com", "password": "yanlis"})
        assert r.status_code == 401
    # 11. istek, şifre doğru olsa da 429
    r11 = client.post("/api/auth/login", json={"email": "limit@test.com", "password": "DogruSifre123!"})
    assert r11.status_code == 429
    # Başka e-posta aynı IP'den etkilenmez
    assert client.post(
        "/api/auth/login", json={"email": "diger@test.com", "password": "DogruSifre123!"}
    ).status_code == 200


def test_rate_limiter_blocks_for_five_minutes_then_releases():
    """Engel 5 dakika sürer, sonra kalkar; pencere dışındaki eski denemeler sayılmaz."""
    from app.core.security import LoginRateLimiter

    now = [1000.0]
    limiter = LoginRateLimiter(clock=lambda: now[0])
    key = "1.2.3.4:a@b.com"
    for _ in range(9):
        limiter.record_failure(key)
    now[0] += 301  # pencere doldu; eski 9 deneme düşer
    limiter.record_failure(key)
    assert not limiter.is_limited(key)
    for _ in range(9):
        limiter.record_failure(key)
    assert limiter.is_limited(key)
    now[0] += 299
    assert limiter.is_limited(key)
    now[0] += 2
    assert not limiter.is_limited(key)


def test_publisher_account_is_active_immediately_and_can_register_work(
    client: TestClient, monkeypatch
):
    """FR-4.1.6: Yayınevi hesabı yönetici onayı beklemeden aktif açılır ve eser kaydedebilir."""
    from app.services import isbn_service

    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda x: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda x: None)
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "yetkili@yayin.com",
            "password": "YayinSifre123!",
            "first_name": "Deniz",
            "last_name": "Yetkili",
            "role": "publisher_staff",
            "privacy_notice_accepted": True,
            "organization": {
                "name": "Örnek Yayıncılık A.Ş.",
                "tax_or_mersis_no": "9988776655",
                "corporate_email": "kurumsal@yayin.com",
            },
        },
    )
    assert reg.status_code == 201, reg.text
    assert reg.json()["is_active"] is True
    assert "approval_status" not in reg.json()["organization"]

    pub_headers = auth_headers(client, "yetkili@yayin.com", "YayinSifre123!")
    work = client.post(
        "/api/works",
        headers=pub_headers,
        json={
            "isbn": "9780306406157",
            "title": "Onaysız Kayıt",
            "authors": [{"email": "yeni.yazar@test.com", "split_percent": "100"}],
        },
    )
    assert work.status_code == 201, work.text


def test_publisher_registration_requires_org_fields(client: TestClient):
    """FR-4.1.2: Yayınevi Yetkilisinde kurum adı, 10–20 karakter vergi/MERSİS ve kurumsal e-posta zorunlu."""
    base = {
        "email": "eksik@yayin.com",
        "password": "YayinSifre123!",
        "first_name": "Eksik",
        "last_name": "Kurum",
        "role": "publisher_staff",
        "privacy_notice_accepted": True,
    }
    assert client.post("/api/auth/register", json=base).status_code == 422
    short_tax = {**base, "organization": {"name": "Kısa", "tax_or_mersis_no": "123", "corporate_email": "k@y.com"}}
    assert client.post("/api/auth/register", json=short_tax).status_code == 422


def _register_licensee(client: TestClient, email: str, password: str) -> int:
    resp = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "first_name": "Askı",
            "last_name": "Adayı",
            "role": "licensee",
            "privacy_notice_accepted": True,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_admin_lists_accounts_without_business_data(client: TestClient, admin_user: User):
    """FR-4.1.14: Hesap listesi ad, e-posta, rol, kurum, vergi no ve durumdan ibarettir."""
    _register_licensee(client, "liste@test.com", "ListeSifre123!")
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    resp = client.get("/api/admin/accounts", headers=admin_h)
    assert resp.status_code == 200
    row = next(r for r in resp.json() if r["email"] == "liste@test.com")
    assert set(row) == {
        "id", "first_name", "last_name", "email", "role",
        "organization_name", "tax_or_mersis_no", "is_active",
    }

    other_h = auth_headers(client, "liste@test.com", "ListeSifre123!")
    assert client.get("/api/admin/accounts", headers=other_h).status_code == 403


def test_admin_suspend_and_reactivate_account(
    client: TestClient, admin_user: User, db_session: Session
):
    """FR-4.1.12, FR-4.1.15, A3, A4: gerekçeli askı, mevcut belirteç reddi, yeniden açma ve audit."""
    user_id = _register_licensee(client, "aski@test.com", "AskiSifre123!")
    user_h = auth_headers(client, "aski@test.com", "AskiSifre123!")
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")

    # A4: gerekçesiz askı reddedilir, durum değişmez
    no_reason = client.post(f"/api/admin/accounts/{user_id}/suspend", headers=admin_h, json={"reason": "  "})
    assert no_reason.status_code == 422
    assert no_reason.json()["detail"] == "Askıya alma gerekçesi zorunludur."
    assert client.get("/api/auth/me", headers=user_h).status_code == 200

    ok = client.post(
        f"/api/admin/accounts/{user_id}/suspend", headers=admin_h, json={"reason": "Kötüye kullanım şikâyeti"}
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["is_active"] is False

    # FR-4.1.12: mevcut belirteçle istek ve doğru şifreyle giriş reddedilir (A3)
    assert client.get("/api/auth/me", headers=user_h).status_code == 401
    login = client.post("/api/auth/login", json={"email": "aski@test.com", "password": "AskiSifre123!"})
    assert login.status_code == 403
    assert login.json()["detail"] == "Hesabınız askıya alınmıştır. Ayrıntı için destek adresine yazın."
    assert "access_token" not in login.json()

    # Yanlış şifrede yine genel mesaj (FR-4.1.11)
    wrong = client.post("/api/auth/login", json={"email": "aski@test.com", "password": "YanlisSifre1"})
    assert wrong.status_code == 401
    assert wrong.json()["detail"] == "E-posta veya şifre hatalı."

    # İkinci askı 409; yeniden açma gerekçe ister
    assert client.post(
        f"/api/admin/accounts/{user_id}/suspend", headers=admin_h, json={"reason": "tekrar"}
    ).status_code == 409
    assert client.post(
        f"/api/admin/accounts/{user_id}/reactivate", headers=admin_h, json={"reason": ""}
    ).status_code == 422
    reopened = client.post(
        f"/api/admin/accounts/{user_id}/reactivate", headers=admin_h, json={"reason": "Sorun giderildi"}
    )
    assert reopened.status_code == 200
    assert reopened.json()["is_active"] is True
    auth_headers(client, "aski@test.com", "AskiSifre123!")

    actions = [
        (log.action, (log.new_value or {}).get("reason"))
        for log in db_session.scalars(
            select(AuditLog).where(AuditLog.entity_type == "user", AuditLog.entity_id == str(user_id))
        ).all()
    ]
    assert ("user.suspended", "Kötüye kullanım şikâyeti") in actions
    assert ("user.reactivated", "Sorun giderildi") in actions


def test_admin_cannot_suspend_admin(client: TestClient, admin_user: User):
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    resp = client.post(
        f"/api/admin/accounts/{admin_user.id}/suspend", headers=admin_h, json={"reason": "deneme"}
    )
    assert resp.status_code == 409


def _invite_author(client: TestClient, publisher: User, monkeypatch, isbn: str, email: str) -> tuple[int, str]:
    """Kayıtlı olmayan yazara davetli eser kaydeder; (eser id, ham davet kodu) döndürür."""
    from app.routers import works as works_router
    from app.services import isbn_service

    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda x: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda x: None)
    tokens: list[str] = []
    monkeypatch.setattr(works_router, "_send_invitation_email", lambda e, w, t: tokens.append(t))
    pub_h = auth_headers(client, publisher.email, "Yayinevi123!")
    resp = client.post(
        "/api/works",
        headers=pub_h,
        json={"isbn": isbn, "title": "Davetli Eser", "authors": [{"email": email, "split_percent": "100"}]},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"], tokens[0]


def _author_payload(email: str, token: str) -> dict:
    return {
        "email": email,
        "password": "DavetliYazar123!",
        "first_name": "Davetli",
        "last_name": "Yazar",
        "role": "author",
        "privacy_notice_accepted": True,
        "invitation_token": token,
    }


def test_invitation_info_and_acceptance_is_audited(
    client: TestClient, approved_publisher_user: User, db_session: Session, monkeypatch
):
    """UC-01 A1, FR-4.1.8: davet bilgisi gösterilir; kabul işlem geçmişine yazılır."""
    work_id, token = _invite_author(client, approved_publisher_user, monkeypatch, "9780306406157", "davetli@test.com")
    info = client.get(f"/api/auth/invitations/{token}")
    assert info.status_code == 200
    assert info.json() == {
        "email": "davetli@test.com",
        "work_title": "Davetli Eser",
        "publisher_name": "Gazi Yayınevi",
    }
    reg = client.post("/api/auth/register", json=_author_payload("davetli@test.com", token))
    assert reg.status_code == 201, reg.text
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "invitation.accepted")) is not None

    # Tek kullanım (BR-11): ikinci kullanım ve bilgi sorgusu A2 mesajıyla reddedilir
    again = client.post("/api/auth/register", json=_author_payload("baska@test.com", token))
    assert again.status_code == 422
    assert again.json()["detail"] == "Davet bulunamadı, süresi doldu ya da daha önce kullanıldı."
    assert client.get(f"/api/auth/invitations/{token}").status_code == 422


def test_invitation_rejected_for_other_email_unknown_or_expired_code(
    client: TestClient, approved_publisher_user: User, db_session: Session, monkeypatch
):
    """FR-4.1.9: başka e-posta, bilinmeyen ve 14 günü geçmiş kod reddedilir; hesap açılmaz."""
    from datetime import datetime, timedelta, timezone

    from app.models.identity import Invitation

    _, token = _invite_author(client, approved_publisher_user, monkeypatch, "9780306406157", "asil@test.com")

    wrong_email = client.post("/api/auth/register", json=_author_payload("sahte@test.com", token))
    assert wrong_email.status_code == 422
    assert wrong_email.json()["detail"] == (
        "Bu davet kodu yalnızca davetin gönderildiği e-posta adresiyle kullanılabilir."
    )
    assert db_session.scalar(select(User).where(User.email == "sahte@test.com")) is None

    unknown = client.post("/api/auth/register", json=_author_payload("asil@test.com", "yok-boyle-kod"))
    assert unknown.status_code == 422
    assert unknown.json()["detail"] == "Davet bulunamadı, süresi doldu ya da daha önce kullanıldı."

    inv = db_session.scalar(select(Invitation).where(Invitation.email == "asil@test.com"))
    inv.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    db_session.commit()
    expired = client.post("/api/auth/register", json=_author_payload("asil@test.com", token))
    assert expired.status_code == 422
    assert expired.json()["detail"] == "Davet bulunamadı, süresi doldu ya da daha önce kullanıldı."

    # Davet koduyla Yazar dışında rol açılamaz
    as_licensee = {**_author_payload("asil@test.com", token), "role": "licensee"}
    assert client.post("/api/auth/register", json=as_licensee).status_code == 422


def test_validation_errors_are_turkish_and_per_field(client: TestClient, approved_publisher_user: User):
    """FR-4.13.1, UI-3: doğrulama hataları hangi alanın neden reddedildiğini Türkçe söyler."""
    resp = client.post(
        "/api/auth/register",
        json={"email": "gecersiz", "password": "kisa", "first_name": "", "role": "author"},
    )
    assert resp.status_code == 422
    body = resp.json()
    by_field = {e["field"]: e["message"] for e in body["errors"]}
    assert by_field["email"] == "E-posta için geçerli bir e-posta adresi girin."
    assert by_field["password"] == "Şifre en az 8 karakter olmalıdır."
    assert by_field["last_name"] == "Soyad alanı zorunludur."
    assert body["detail"] == body["errors"][0]["message"]

    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    fee = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780306406157",
            "authors": [{"author_code": "YAZ-00000000", "split_percent": "100"}],
            "terms": {"fee_amount": "10.001", "author_share_pct": "60", "publisher_share_pct": "40"},
        },
    )
    assert fee.status_code == 422
    assert {"field": "fee_amount", "label": "Lisans bedeli",
            "message": "Lisans bedeli en fazla 2 ondalık basamak içerebilir."} in fee.json()["errors"]

    # Modelin kendi kuralı (Türkçe ValueError) olduğu gibi iletilir
    both = client.post(
        "/api/works",
        headers=pub_h,
        json={"isbn": "9780306406157", "authors": [{"author_code": "YAZ-1", "email": "a@b.com"}]},
    )
    assert both.json()["detail"] == "Her yazar için Yazar ID ya da e-posta adresinden yalnızca biri girilmelidir."
