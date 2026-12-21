"""Sprint 4 testleri: SCRUM-50, SCRUM-51, SCRUM-90, SCRUM-91 ve B7 (24 hesaplama senaryosu)."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.security import generate_author_code, hash_password
from app.models.enums import RequestStatus, UserRole
from app.models.identity import User
from app.services import isbn_service
from app.services.revenue_service import calculate_revenue_shares
from tests.conftest import auth_headers, postgres_only

# B7 Ölçütü: En az 20 elle hesaplanmış senaryo (22 tek yazarlı + 6 çoklu yazarlı = 28 senaryo)
B7_SINGLE_AUTHOR_SCENARIOS = [
    # (bedel, yazar_%, yayinevi_%, beklenen_platform, beklenen_yazar, beklenen_yayinevi)
    ("10000.00", "60", "40", "1500.00", "5100.00", "3400.00"),
    ("10000.00", "50", "50", "1500.00", "4250.00", "4250.00"),
    ("10000.00", "70", "30", "1500.00", "5950.00", "2550.00"),
    ("10000.00", "80", "20", "1500.00", "6800.00", "1700.00"),
    ("10000.00", "100", "0", "1500.00", "8500.00", "0.00"),
    ("10000.00", "0", "100", "1500.00", "0.00", "8500.00"),
    ("100.00", "60", "40", "15.00", "51.00", "34.00"),
    ("100.00", "50", "50", "15.00", "42.50", "42.50"),
    ("100.00", "70", "30", "15.00", "59.50", "25.50"),
    ("1.00", "50", "50", "0.15", "0.43", "0.42"),          # kuruş yuvarlama farkı yayınevine
    ("1.00", "60", "40", "0.15", "0.51", "0.34"),
    ("1.00", "70", "30", "0.15", "0.60", "0.25"),
    ("33.33", "60", "40", "5.00", "17.00", "11.33"),
    ("33.33", "50", "50", "5.00", "14.17", "14.16"),
    ("33.33", "70", "30", "5.00", "19.83", "8.50"),
    ("99.99", "60", "40", "15.00", "50.99", "34.00"),
    ("99.99", "50", "50", "15.00", "42.50", "42.49"),
    ("99.99", "70", "30", "15.00", "59.49", "25.50"),
    ("1234.56", "60", "40", "185.18", "629.63", "419.75"),
    ("1234.56", "70", "30", "185.18", "734.57", "314.81"),
    ("250000.00", "60", "40", "37500.00", "127500.00", "85000.00"),
    ("0.05", "50", "50", "0.01", "0.02", "0.02"),
]


@pytest.mark.parametrize(
    "total,author_pct,pub_pct,exp_platform,exp_author,exp_pub",
    B7_SINGLE_AUTHOR_SCENARIOS,
)
def test_b7_revenue_share_exact_calculations(
    total: str,
    author_pct: str,
    pub_pct: str,
    exp_platform: str,
    exp_author: str,
    exp_pub: str,
):
    res = calculate_revenue_shares(
        total_amount=Decimal(total),
        author_share_pct=Decimal(author_pct),
        publisher_share_pct=Decimal(pub_pct),
        author_splits=[(1, Decimal("100"))],
    )
    assert res.platform_amount == Decimal(exp_platform)
    assert res.author_allocations[0].amount == Decimal(exp_author)
    assert res.publisher_amount == Decimal(exp_pub)
    # Parçaların toplamı her zaman bedele kuruşu kuruşuna eşit olmalı
    assert res.platform_amount + res.publisher_amount + res.author_allocations[0].amount == Decimal(total)


# B7 çoklu yazar senaryoları (elle hesaplanmış). Her yazar = round(havuz × pay / 100);
# yayınevi = bedel − komisyon − yazarlar toplamı; kuruş farkı yayınevine yansır (FR-4.7.8, BR-7).
B7_MULTI_AUTHOR_SCENARIOS = [
    # (bedel, yazar_%, yazar payları, beklenen_platform, beklenen_yazarlar, beklenen_yayinevi)
    # havuz 510,00 → 169,98 + 169,98 + 170,03 = 509,99; fark 0,01 yayınevine (340,00 → 340,01)
    ("1000.00", "60", ["33.33", "33.33", "33.34"], "150.00", ["169.98", "169.98", "170.03"], "340.01"),
    # havuz 60,10 → 42,07 + 18,03; fark yok
    ("101.01", "70", ["70", "30"], "15.15", ["42.07", "18.03"], "25.76"),
    # yayınevi oranı %0 olsa da kuruş farkı yayınevine: havuz 0,85 → 0,28 × 3 = 0,84
    ("1.00", "100", ["33.33", "33.33", "33.34"], "0.15", ["0.28", "0.28", "0.28"], "0.01"),
    # komisyon 15,00; havuz round(84,99 × 0,455) = 38,67 → 23,20 + 15,47
    ("99.99", "45.5", ["60", "40"], "15.00", ["23.20", "15.47"], "46.32"),
    # dört eşit yazar: havuz 6532,40 → 1633,10 × 4
    ("12345.67", "62.25", ["25", "25", "25", "25"], "1851.85", ["1633.10"] * 4, "3961.42"),
    # yarım kuruş yukarı yazarları havuzun üstüne çıkarır (0,02 + 0,02 > 0,03): fazlalık en büyük paydan,
    # eşitlikte son yazardan düşer
    ("0.04", "100", ["50", "50"], "0.01", ["0.02", "0.01"], "0.00"),
]


@pytest.mark.parametrize(
    "total,author_pct,splits,exp_platform,exp_authors,exp_pub",
    B7_MULTI_AUTHOR_SCENARIOS,
)
def test_b7_multi_author_rounding_remainder_goes_to_publisher(
    total: str, author_pct: str, splits: list[str], exp_platform: str, exp_authors: list[str], exp_pub: str
):
    res = calculate_revenue_shares(
        total_amount=Decimal(total),
        author_share_pct=Decimal(author_pct),
        publisher_share_pct=Decimal("100") - Decimal(author_pct),
        author_splits=[(i, Decimal(sp)) for i, sp in enumerate(splits)],
    )
    assert res.platform_amount == Decimal(exp_platform)
    assert [a.amount for a in res.author_allocations] == [Decimal(x) for x in exp_authors]
    assert res.publisher_amount == Decimal(exp_pub)
    assert res.platform_amount + res.publisher_amount + sum(a.amount for a in res.author_allocations) == Decimal(total)


def test_rounding_excess_never_makes_an_author_share_negative():
    """İnceleme bulgusu: 0,06 TL, altı yazar (50/10/10/10/10/10). Eski kural son yazara −0,02 yazıyordu."""
    res = calculate_revenue_shares(
        total_amount=Decimal("0.06"),
        author_share_pct=Decimal("100"),
        publisher_share_pct=Decimal("0"),
        author_splits=[(0, Decimal("50"))] + [(i, Decimal("10")) for i in range(1, 6)],
    )
    amounts = [a.amount for a in res.author_allocations]
    assert all(a >= 0 for a in amounts)
    assert sum(amounts) == Decimal("0.05")  # havuz: 0,06 − 0,01 komisyon
    assert res.publisher_amount == Decimal("0.00")


@pytest.mark.parametrize("total", ["0.01", "0.02", "0.03", "0.04", "0.05", "0.06", "0.07", "0.09", "0.11", "0.17", "1.01"])
@pytest.mark.parametrize("author_pct", ["0", "33.33", "50", "99.99", "100"])
@pytest.mark.parametrize(
    "splits",
    [["100"], ["50", "50"], ["33.33", "33.33", "33.34"], ["50", "10", "10", "10", "10", "10"], ["0.01", "99.99"]],
)
def test_revenue_split_invariants(total: str, author_pct: str, splits: list[str]):
    """FR-4.7.8 değişmezleri: hiçbir pay negatif değil, yazarlar havuzu aşmaz, toplam bedele eşit."""
    res = calculate_revenue_shares(
        total_amount=Decimal(total),
        author_share_pct=Decimal(author_pct),
        publisher_share_pct=Decimal("100") - Decimal(author_pct),
        author_splits=[(i, Decimal(sp)) for i, sp in enumerate(splits)],
    )
    authors = [a.amount for a in res.author_allocations]
    assert all(a >= 0 for a in authors) and res.publisher_amount >= 0 and res.platform_amount >= 0
    assert res.platform_amount + res.publisher_amount + sum(authors) == Decimal(total)


def test_b7_validation():
    with pytest.raises(ValueError):
        calculate_revenue_shares(
            total_amount=Decimal("100.00"),
            author_share_pct=Decimal("60"),
            publisher_share_pct=Decimal("30"),
            author_splits=[(1, Decimal("100"))],
        )


def _setup_approved_work(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
    *,
    isbn: str,
    permission_level: str,
    fee_amount: str,
) -> tuple[int, dict[str, str], dict[str, str], dict[str, str]]:
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda x: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda x: None)

    author = User(
        email=f"yazar.{isbn[-4:]}@gazi.com",
        password_hash=hash_password("Yazar123!"),
        first_name="Ayşe",
        last_name="Bilgin",
        role=UserRole.AUTHOR,
        author_code=generate_author_code(),
        is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    licensee = User(
        email=f"alici.{isbn[-4:]}@nlp.com",
        password_hash=hash_password("Alici123!"),
        first_name="Emre",
        last_name="Araştırmacı",
        role=UserRole.LICENSEE,
        is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    db_session.add_all([author, licensee])
    db_session.commit()

    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    auth_h = auth_headers(client, author.email, "Yazar123!")
    lic_h = auth_headers(client, licensee.email, "Alici123!")

    w = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": isbn,
            "title": "Türkçe Büyük Dil Modelleri",
            "authors": [{"author_code": author.author_code, "split_percent": "100"}],
            "terms": {
                "permission_level": permission_level,
                "fee_amount": fee_amount,
                "duration_months": 12,
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    )
    assert w.status_code == 201, w.text
    work_id = w.json()["id"]
    terms_id = w.json()["current_terms"]["id"]

    ok = client.post(
        f"/api/works/{work_id}/terms/{terms_id}/decision",
        headers=auth_h,
        json={"decision": "approved"},
    )
    assert ok.status_code == 200
    return work_id, pub_h, auth_h, lic_h


def test_paid_license_end_to_end_failures_idempotency_and_expiration(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    admin_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    work_id, pub_h, auth_h, lic_h = _setup_approved_work(
        client,
        db_session,
        approved_publisher_user,
        monkeypatch,
        isbn="9780131103627",
        permission_level="academic_only",
        fee_amount="10000.00",
    )

    # BFR-15: academic_only esere ticari talep 422 dönmeli
    bad_use = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={
            "work_id": work_id,
            "intended_use": "commercial",
            "purpose_description": "Ticari sohbet robotu eğitimi için kullanılacaktır.",
        },
    )
    assert bad_use.status_code == 422

    # Akademik talep oluşturulur -> awaiting_approval
    req_resp = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={
            "work_id": work_id,
            "intended_use": "academic_noncommercial",
            "purpose_description": "Gazi Üniversitesi Türkçe NLP araştırması için kullanılacaktır.",
        },
    )
    assert req_resp.status_code == 201, req_resp.text
    req_id = req_resp.json()["id"]
    assert req_resp.json()["status"] == "awaiting_approval"

    # Yazar onaylar -> henüz yayınevi onaylamadığı için awaiting_approval kalır
    d1 = client.post(
        f"/api/license-requests/{req_id}/decision",
        headers=auth_h,
        json={"decision": "approved"},
    )
    assert d1.status_code == 200
    assert d1.json()["status"] == "awaiting_approval"

    # BFR-18: Aynı yazar tekrar onaylayamaz
    d1_dup = client.post(
        f"/api/license-requests/{req_id}/decision",
        headers=auth_h,
        json={"decision": "approved"},
    )
    assert d1_dup.status_code == 409

    # Yayınevi onaylar -> çift onay tamamlandı: approved
    d2 = client.post(
        f"/api/license-requests/{req_id}/decision",
        headers=pub_h,
        json={"decision": "approved"},
    )
    assert d2.status_code == 200
    assert d2.json()["status"] == "approved"

    # UC-12 A3: sözleşme kabul edilmeden ödeme reddedilir
    early_pay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={"provider": "internal_simulation", "idempotency_key": "key-early-00001", "simulation_scenario": "success"},
    )
    assert early_pay.status_code == 409
    assert early_pay.json()["detail"] == "Bu talep ödeme beklemiyor."

    # FR-4.7.1: sözleşme ekranı için hak, izin seviyesi, süre ve bedel talepte bulunur
    contract_view = client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()
    assert contract_view["permission_level"] == "academic_only"
    assert contract_view["fee_amount"] == "10000.00"
    assert contract_view["duration_months"] == 12

    # Sözleşme kabulü -> ücretli olduğu için awaiting_payment (SCRUM-51)
    acc = client.post(
        f"/api/license-requests/{req_id}/accept-contract",
        headers=lic_h,
        json={"accepted": True},
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "awaiting_payment"

    # BFR-22: Başarısız ödeme senaryoları (lisans aktif olmamalı)
    # Tablo 37: ödeme reddi 200 + "failed" (402 değil); dört FR-4.7.10 nedeni
    for scenario in ("insufficient_funds", "invalid_card", "suspected_fraud", "provider_error"):
        fail_resp = client.post(
            f"/api/license-requests/{req_id}/pay",
            headers=lic_h,
            json={
                "provider": "internal_simulation",
                "idempotency_key": f"key-{scenario}-0001",
                "simulation_scenario": scenario,
            },
        )
        assert fail_resp.status_code == 200
        body = fail_resp.json()
        assert body["payment"]["status"] == "failed"
        assert body["payment"]["failure_reason"] == scenario
        assert body["request_status"] == "awaiting_payment"
        assert body["license"] is None
        assert body["error_message"].startswith("Ödeme alınamadı.")

    # Başarılı ödeme (BFR-23). Sağlayıcıyı istemci seçemez: gönderilen "provider" yok sayılır
    pay_ok = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={
            "provider": "iyzico_sandbox",
            "idempotency_key": "key-success-0001",
            "simulation_scenario": "success",
        },
    )
    assert pay_ok.status_code == 200, pay_ok.text
    pay_data = pay_ok.json()
    assert pay_data["payment"]["status"] == "succeeded"
    assert pay_data["payment"]["provider"] == "internal_simulation"
    assert pay_data["request_status"] == "active"
    assert pay_data["license"]["license_number"].startswith("EL-")
    assert pay_data["idempotent_replay"] is False

    # BFR-24: Aynı idempotency_key tekrar gelirse ikinci kez tahsilat yapılmaz
    replay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={
            "provider": "internal_simulation",
            "idempotency_key": "key-success-0001",
            "simulation_scenario": "success",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["idempotent_replay"] is True
    assert replay.json()["payment"]["id"] == pay_data["payment"]["id"]

    # UC13: Yazar (5100 TL) ve yayınevi (3400 TL) gelir paylarını görüntüler
    author_rev = client.get("/api/revenue-shares", headers=auth_h)
    assert author_rev.status_code == 200
    assert Decimal(author_rev.json()["total_amount"]) == Decimal("5100.00")
    item = author_rev.json()["items"][0]
    assert item["work_id"] == work_id
    assert item["work_title"] == "Türkçe Büyük Dil Modelleri"
    assert item["fee_amount"] == "10000.00"

    pub_rev = client.get("/api/revenue-shares", headers=pub_h)
    assert pub_rev.status_code == 200
    assert Decimal(pub_rev.json()["total_amount"]) == Decimal("3400.00")

    # FR-4.7.12: Sistem Yöneticisi gelir payı göremez
    admin_rev = client.get("/api/revenue-shares", headers=auth_headers(client, admin_user.email, "AdminSifre123!"))
    assert admin_rev.status_code == 403

    # BFR-19: Bitiş tarihinden sonra günlük görev lisansı "Süresi Doldu" yapar
    from app.routers.licensing import process_license_expirations

    future_date = date.today() + timedelta(days=400)
    assert process_license_expirations(db_session, as_of_date=future_date).expired_count == 1

    # BR-10: yönetici lisans durumunu değiştiremez; elle tetikleme ucu yok
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    assert client.post("/api/licenses/expire-overdue", headers=admin_h).status_code in (404, 405)

    detail = client.get(f"/api/license-requests/{req_id}", headers=lic_h)
    assert detail.json()["status"] == "expired"


def test_free_license_skips_payment_and_activates_directly(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    work_id, pub_h, auth_h, lic_h = _setup_approved_work(
        client,
        db_session,
        approved_publisher_user,
        monkeypatch,
        isbn="9780201633610",
        permission_level="commercial_included",
        fee_amount="0.00",
    )

    req = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={
            "work_id": work_id,
            "intended_use": "commercial",
            "purpose_description": "Açık kaynak Türkçe model eğitimi için ücretsiz lisans talebi.",
        },
    )
    req_id = req.json()["id"]

    client.post(f"/api/license-requests/{req_id}/decision", headers=auth_h, json={"decision": "approved"})
    client.post(f"/api/license-requests/{req_id}/decision", headers=pub_h, json={"decision": "approved"})

    # Ücretsiz lisans sözleşme kabulünde ödeme kaydı olmadan doğrudan active olur
    acc = client.post(
        f"/api/license-requests/{req_id}/accept-contract",
        headers=lic_h,
        json={"accepted": True},
    )
    assert acc.status_code == 200
    assert acc.json()["status"] == "active"
    assert acc.json()["license"] is not None
    assert acc.json()["payments"] == []

def test_duplicate_open_request_blocked_until_previous_concludes(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.6.3, BR-3: sonuçlanmamış talep varken ikinci talep 409; ret sonrası yeni talep açılabilir."""
    work_id, pub_h, auth_h, lic_h = _setup_approved_work(
        client,
        db_session,
        approved_publisher_user,
        monkeypatch,
        isbn="9780262033848",
        permission_level="commercial_included",
        fee_amount="500.00",
    )
    body = {
        "work_id": work_id,
        "intended_use": "commercial",
        "purpose_description": "Türkçe dil modeli eğitimi için lisans talebi.",
    }
    first = client.post("/api/license-requests", headers=lic_h, json=body)
    assert first.status_code == 201, first.text

    dup = client.post("/api/license-requests", headers=lic_h, json=body)
    assert dup.status_code == 409
    assert dup.json()["detail"] == "Bu eser için sonuçlanmamış ya da aktif bir talebiniz zaten var."

    rej = client.post(
        f"/api/license-requests/{first.json()['id']}/decision",
        headers=auth_h,
        json={"decision": "rejected", "comment": "Bu kullanım amacına izin vermiyorum."},
    )
    assert rej.status_code == 200, rej.text
    assert rej.json()["status"] == "rejected"

    again = client.post("/api/license-requests", headers=lic_h, json=body)
    assert again.status_code == 201, again.text


def test_open_request_partial_unique_index_enforced_in_db(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """BR-3 veritabanı güvencesi: uygulama kontrolü atlansa da ikinci açık talep yazılamaz."""
    from sqlalchemy.exc import IntegrityError

    from app.models.licensing import LicenseRequest

    work_id, _, _, lic_h = _setup_approved_work(
        client,
        db_session,
        approved_publisher_user,
        monkeypatch,
        isbn="9780596517748",
        permission_level="commercial_included",
        fee_amount="500.00",
    )
    first = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={"work_id": work_id, "intended_use": "commercial", "purpose_description": "Model eğitimi için talep."},
    )
    assert first.status_code == 201, first.text
    existing = db_session.get(LicenseRequest, first.json()["id"])
    db_session.add(
        LicenseRequest(
            work_id=existing.work_id,
            terms_id=existing.terms_id,
            licensee_user_id=existing.licensee_user_id,
            intended_use=existing.intended_use,
            purpose_description="Doğrudan veritabanına ikinci talep.",
            status=RequestStatus.REQUESTED,
        )
    )
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def _approved_paid_request(client, db_session, publisher, monkeypatch, isbn: str) -> tuple[int, dict, dict]:
    """Sözleşmesi kabul edilmiş, ödeme bekleyen bir talep oluşturur."""
    work_id, pub_h, auth_h, lic_h = _setup_approved_work(
        client, db_session, publisher, monkeypatch,
        isbn=isbn, permission_level="commercial_included", fee_amount="1000.00",
    )
    req = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={"work_id": work_id, "intended_use": "commercial", "purpose_description": "Model eğitimi için talep."},
    ).json()
    client.post(f"/api/license-requests/{req['id']}/decision", headers=auth_h, json={"decision": "approved"})
    client.post(f"/api/license-requests/{req['id']}/decision", headers=pub_h, json={"decision": "approved"})
    acc = client.post(f"/api/license-requests/{req['id']}/accept-contract", headers=lic_h, json={"accepted": True})
    assert acc.json()["status"] == "awaiting_payment"
    return req["id"], lic_h, pub_h


def test_daily_job_expires_unpaid_requests_after_seven_days(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.8.3, BR-12: sözleşme kabulünden 7 gün sonra ödenmeyen talep "Süresi Doldu" olur ve bildirilir."""
    from sqlalchemy import select

    from app.models.audit import AuditLog
    from app.models.licensing import LicenseRequest
    from app.routers import licensing as licensing_router

    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        licensing_router, "send_transactional_email", lambda to_email, subject, body: sent.append((to_email, subject))
    )
    req_id, lic_h, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780262033848")
    accepted_at = db_session.get(LicenseRequest, req_id).contract_accepted_at
    assert accepted_at is not None

    # 6 gün 23 saat: henüz süre dolmadı
    early = licensing_router.process_license_expirations(db_session, now=accepted_at + timedelta(days=6, hours=23))
    assert early.payment_timeout_count == 0
    assert client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["status"] == "awaiting_payment"

    late = licensing_router.process_license_expirations(db_session, now=accepted_at + timedelta(days=7, minutes=1))
    assert late.payment_timeout_count == 1
    assert client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["status"] == "expired"
    assert any(subject.startswith("Ödeme süresi doldu") for _, subject in sent)
    assert db_session.scalar(select(AuditLog).where(AuditLog.action == "license_request.payment_timeout")) is not None

    # Süresi dolmuş talebe ödeme yapılamaz
    pay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={"provider": "internal_simulation", "idempotency_key": "key-late-000001", "simulation_scenario": "success"},
    )
    assert pay.status_code == 409


def test_daily_job_sends_thirty_day_reminder_once_and_expires(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.8.3: 30 gün kala hatırlatma bir kez; bitişten sonra "Süresi Doldu" ve bildirim (BR-8)."""
    from app.models.licensing import LicenseRequest
    from app.routers import licensing as licensing_router

    sent: list[str] = []
    monkeypatch.setattr(
        licensing_router, "send_transactional_email", lambda to_email, subject, body: sent.append(subject)
    )
    req_id, lic_h, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780596517748")
    pay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={"provider": "internal_simulation", "idempotency_key": "key-remind-0001", "simulation_scenario": "success"},
    )
    assert pay.json()["request_status"] == "active"
    ends_on = db_session.get(LicenseRequest, req_id).license.ends_on

    far = licensing_router.process_license_expirations(db_session, as_of_date=ends_on - timedelta(days=31))
    assert far.reminded_count == 0
    first = licensing_router.process_license_expirations(db_session, as_of_date=ends_on - timedelta(days=30))
    second = licensing_router.process_license_expirations(db_session, as_of_date=ends_on - timedelta(days=29))
    assert (first.reminded_count, second.reminded_count) == (1, 0)
    assert sum(s.startswith("Lisans bitiş hatırlatması") for s in sent) == 1

    on_last_day = licensing_router.process_license_expirations(db_session, as_of_date=ends_on)
    assert on_last_day.expired_count == 0
    after = licensing_router.process_license_expirations(db_session, as_of_date=ends_on + timedelta(days=1))
    assert after.expired_count == 1
    assert client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["status"] == "expired"
    assert any(s.startswith("Lisans süresi doldu") for s in sent)


def test_daily_job_scheduler_waits_until_0330_istanbul():
    """TBD-5: görev her gün 03:30'da (Europe/Istanbul) çalışır."""
    from datetime import time

    from scripts.daily_jobs import seconds_until

    # 00:30 UTC = 03:30 İstanbul → bir sonraki çalışma 24 saat sonra
    assert seconds_until(time(3, 30), datetime(2026, 12, 19, 0, 30, tzinfo=timezone.utc)) == 86400
    # 23:30 İstanbul (20:30 UTC) → 4 saat sonra
    assert seconds_until(time(3, 30), datetime(2026, 12, 19, 20, 30, tzinfo=timezone.utc)) == 4 * 3600


def test_invisible_request_returns_404_without_revealing_existence(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.8.4: başka alıcı ve esere bağlı olmayan yazar talebi göremez, karar veremez, ödeyemez: 404."""
    req_id, lic_h, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780134494166")
    other_lic = User(
        email="diger.alici@nlp.com", password_hash=hash_password("Alici123!"), first_name="Diğer",
        last_name="Alıcı", role=UserRole.LICENSEE, is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    other_author = User(
        email="diger.yazar@gazi.com", password_hash=hash_password("Yazar123!"), first_name="Diğer",
        last_name="Yazar", role=UserRole.AUTHOR, author_code=generate_author_code(), is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    db_session.add_all([other_lic, other_author])
    db_session.commit()
    other_lic_h = auth_headers(client, other_lic.email, "Alici123!")
    other_auth_h = auth_headers(client, other_author.email, "Yazar123!")

    for resp in (
        client.get(f"/api/license-requests/{req_id}", headers=other_lic_h),
        client.get(f"/api/license-requests/{req_id}", headers=other_auth_h),
        client.post(f"/api/license-requests/{req_id}/decision", headers=other_auth_h, json={"decision": "approved"}),
        client.post(
            f"/api/license-requests/{req_id}/pay",
            headers=other_lic_h,
            json={"provider": "internal_simulation", "idempotency_key": "key-other-00001", "simulation_scenario": "success"},
        ),
    ):
        assert resp.status_code == 404
        assert resp.json()["detail"] == "Lisans talebi bulunamadı."
    assert client.get("/api/license-requests/999999", headers=other_lic_h).status_code == 404


@postgres_only
def test_pg_row_lock_blocks_concurrent_decision_on_same_request(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.6.10: karar/ödeme sırasında talep satırı kilitlenir; ikinci işlem kilidi alamaz."""
    from sqlalchemy import text
    from sqlalchemy.exc import OperationalError

    from app.routers import licensing as licensing_router

    req_id, _, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780131101630")
    locked = licensing_router._load_request(db_session, req_id, lock=True)  # FOR UPDATE, işlem açık kalır
    assert locked is not None

    with db_session.get_bind().connect() as other:
        other.execute(text("SET lock_timeout = '300ms'"))
        with pytest.raises(OperationalError, match="lock"):
            other.execute(
                text("SELECT id FROM license_requests WHERE id = :id FOR UPDATE"), {"id": req_id}
            )
        other.rollback()
    db_session.rollback()  # kilit bırakılır

    with db_session.get_bind().connect() as other:
        other.execute(text("SET lock_timeout = '300ms'"))
        assert other.execute(
            text("SELECT id FROM license_requests WHERE id = :id FOR UPDATE"), {"id": req_id}
        ).scalar() == req_id
        other.rollback()


@postgres_only
def test_pg_one_succeeded_payment_per_request(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.7.11: kısmi benzersiz indeks bir talebe ikinci başarılı ödeme yazılmasını engeller."""
    from sqlalchemy.exc import IntegrityError

    from app.models.enums import PaymentProvider, PaymentStatus
    from app.models.payments import Payment

    req_id, lic_h, _ = _approved_paid_request(client, db_session, approved_publisher_user, monkeypatch, "9780321125217")
    pay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={"provider": "internal_simulation", "idempotency_key": "key-pg-unique-01", "simulation_scenario": "success"},
    )
    assert pay.json()["payment"]["status"] == "succeeded"

    db_session.add(
        Payment(
            request_id=req_id, amount=Decimal("1000.00"), currency="TRY", status=PaymentStatus.SUCCEEDED,
            provider=PaymentProvider.INTERNAL_SIMULATION, idempotency_key="key-pg-unique-02",
        )
    )
    with pytest.raises(IntegrityError, match="uq_payments_one_succeeded_per_request"):
        db_session.flush()
    db_session.rollback()


def _capture_emails(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, str]]:
    """Bütün routerlardaki e-posta gönderimini yakalar."""
    from app.routers import auth as auth_router, licensing as licensing_router, works as works_router

    sent: list[dict[str, str]] = []

    def _fake(to_email: str, subject: str, body: str) -> None:
        sent.append({"to": to_email, "subject": subject, "body": body})

    for module in (auth_router, licensing_router, works_router):
        monkeypatch.setattr(module, "send_transactional_email", _fake)
    return sent


def test_turkish_notification_emails_follow_table_35(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.12.1, Tablo 35: talep, karar ve lisans e-postaları gerekli bilgileri Türkçe içerir."""
    sent = _capture_emails(monkeypatch)
    work_id, pub_h, auth_h, lic_h = _setup_approved_work(
        client, db_session, approved_publisher_user, monkeypatch,
        isbn="9780262046305", permission_level="commercial_included", fee_amount="0.00",
    )
    # Eser kaydı: yayınevi adı, başlık ve onay sayfası bağlantısı
    registered = next(m for m in sent if m["subject"].startswith("Onayınızı bekleyen eser"))
    assert "Gazi Yayınevi" in registered["body"] and "Türkçe Büyük Dil Modelleri" in registered["body"]
    assert registered["body"].rstrip().endswith("/author")

    req = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={"work_id": work_id, "intended_use": "commercial", "purpose_description": "Model eğitimi için talep."},
    ).json()
    new_req = [m for m in sent if m["subject"].startswith("Yeni lisans talebi")]
    assert {m["to"] for m in new_req} >= {approved_publisher_user.organization.corporate_email}
    assert all(f"#{req['id']}" in m["body"] and "Talepler sayfası:" in m["body"] for m in new_req)

    client.post(f"/api/license-requests/{req['id']}/decision", headers=auth_h, json={"decision": "approved"})
    client.post(f"/api/license-requests/{req['id']}/decision", headers=pub_h, json={"decision": "approved"})
    approved = next(m for m in sent if m["subject"].startswith("Lisans talebiniz onaylandı"))
    assert approved["body"].rstrip().endswith(f"/buyer?sozlesme={req['id']}")

    client.post(f"/api/license-requests/{req['id']}/accept-contract", headers=lic_h, json={"accepted": True})
    active = next(m for m in sent if m["subject"].startswith("Lisansınız aktifleşti"))
    assert "Lisans numarası: EL-" in active["body"]

    # İngilizce durum değeri e-postalara sızmaz
    for m in sent:
        for raw in ("approved", "rejected", "awaiting", "active", "expired"):
            assert raw not in m["subject"] and raw not in m["body"].split("http")[0]


def test_rejection_email_contains_reason_and_invitation_names_publisher(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """Tablo 35: ret e-postasında gerekçe; davet e-postasında yayınevi adı ve kayıt bağlantısı."""
    sent = _capture_emails(monkeypatch)
    work_id, _, auth_h, lic_h = _setup_approved_work(
        client, db_session, approved_publisher_user, monkeypatch,
        isbn="9780134757599", permission_level="commercial_included", fee_amount="100.00",
    )
    req = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={"work_id": work_id, "intended_use": "commercial", "purpose_description": "Model eğitimi için talep."},
    ).json()
    client.post(
        f"/api/license-requests/{req['id']}/decision",
        headers=auth_h,
        json={"decision": "rejected", "comment": "Ticari kullanıma şimdilik izin vermiyorum."},
    )
    rejected = next(m for m in sent if m["subject"].startswith("Lisans talebiniz reddedildi"))
    assert "Ret gerekçesi: Ticari kullanıma şimdilik izin vermiyorum." in rejected["body"]

    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780306406157",
            "title": "Davetli Kitap",
            "authors": [{"email": "yeni.davetli@gazi.com", "split_percent": "100"}],
        },
    )
    invite = next(m for m in sent if m["subject"].startswith("EserLisans yazar daveti"))
    assert invite["to"] == "yeni.davetli@gazi.com"
    assert "Gazi Yayınevi" in invite["body"] and "Davetli Kitap" in invite["body"]
    assert "/register?invitation_token=" in invite["body"]
