"""Sprint 5-7 testleri: SCRUM-60 (kullanım raporu), SCRUM-69 (CSV/audit), SCRUM-81 (OpenAPI)."""
import csv
from datetime import date, timedelta
import io
import re

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.models.identity import User
from tests.conftest import auth_headers, postgres_only
from tests.test_revenue_and_licensing import _setup_approved_work


def _activate_paid_license(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
    *,
    isbn: str = "9789750719387",
) -> tuple[int, int, dict[str, str], dict[str, str], dict[str, str]]:
    work_id, pub_h, auth_h, lic_h = _setup_approved_work(
        client,
        db_session,
        approved_publisher_user,
        monkeypatch,
        isbn=isbn,
        permission_level="commercial_included",
        fee_amount="10000.00",
    )
    req = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={
            "work_id": work_id,
            "intended_use": "commercial",
            "purpose_description": "Türkçe dil modeli ön eğitimi için lisans talebi.",
        },
    )
    req_id = req.json()["id"]
    client.post(f"/api/license-requests/{req_id}/decision", headers=auth_h, json={"decision": "approved"})
    client.post(f"/api/license-requests/{req_id}/decision", headers=pub_h, json={"decision": "approved"})
    client.post(f"/api/license-requests/{req_id}/accept-contract", headers=lic_h, json={"accepted": True})
    pay = client.post(
        f"/api/license-requests/{req_id}/pay",
        headers=lic_h,
        json={
            "provider": "internal_simulation",
            "idempotency_key": f"pay-report-{isbn}",
            "simulation_scenario": "success",
        },
    )
    assert pay.status_code == 200
    license_id = pay.json()["license"]["id"]
    return req_id, license_id, pub_h, auth_h, lic_h


def test_usage_report_lifecycle_and_validation(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    admin_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    _, license_id, pub_h, auth_h, lic_h = _activate_paid_license(
        client, db_session, approved_publisher_user, monkeypatch
    )

    # Beyan onaysız (False) veya ters tarih aralığı 422 dönmeli
    bad_decl = client.post(
        f"/api/licenses/{license_id}/usage-reports",
        headers=lic_h,
        json={
            "usage_type": "pretraining",
            "period_start": "2026-11-01",
            "period_end": "2026-11-25",
            "model_name": "GaziLLM-v1",
            "description": "İlk Türkçe derlem ön eğitim denemesi.",
            "declaration_accepted": False,
        },
    )
    assert bad_decl.status_code == 422

    bad_dates = client.post(
        f"/api/licenses/{license_id}/usage-reports",
        headers=lic_h,
        json={
            "usage_type": "pretraining",
            "period_start": "2026-11-25",
            "period_end": "2026-11-01",
            "description": "Hatalı tarih aralığı kontrolü.",
            "declaration_accepted": True,
        },
    )
    assert bad_dates.status_code == 422

    # Aktif lisans için geçerli kullanım raporu (SCRUM-60 / BFR-27)
    ok = client.post(
        f"/api/licenses/{license_id}/usage-reports",
        headers=lic_h,
        json={
            "usage_type": "fine_tuning",
            "period_start": "2026-11-01",
            "period_end": "2026-11-27",
            "model_name": "GaziLLM-v1",
            "description": "Akademik ince ayar aşamasında izinli metin olarak kullanıldı.",
            "declaration_accepted": True,
        },
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["usage_type"] == "fine_tuning"

    # Lisans alıcısı, yazar ve yayınevi raporu görebilmeli
    for headers in (lic_h, auth_h, pub_h):
        lst = client.get(f"/api/licenses/{license_id}/usage-reports", headers=headers)
        assert lst.status_code == 200
        assert len(lst.json()) == 1

    # Lisans süresi dolduktan sonra yeni kullanım raporu 409 dönmeli (BFR-27)
    # Günlük görev (scheduler servisi) bitiş tarihinden sonra çalışır
    from app.routers.licensing import process_license_expirations

    future = date.today() + timedelta(days=400)
    assert process_license_expirations(db_session, as_of_date=future).expired_count == 1

    after_expire = client.post(
        f"/api/licenses/{license_id}/usage-reports",
        headers=lic_h,
        json={
            "usage_type": "evaluation",
            "period_start": "2026-11-01",
            "period_end": "2026-11-27",
            "description": "Süresi dolmuş lisansta rapor engellenmeli.",
            "declaration_accepted": True,
        },
    )
    assert after_expire.status_code == 409


def test_license_report_csv_export_and_audit_logs(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    admin_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    _, license_id, pub_h, auth_h, lic_h = _activate_paid_license(
        client, db_session, approved_publisher_user, monkeypatch, isbn="9780132350884"
    )
    client.post(
        f"/api/licenses/{license_id}/usage-reports",
        headers=lic_h,
        json={
            "usage_type": "pretraining",
            "period_start": "2026-11-10",
            "period_end": "2026-11-20",
            "model_name": "TurkLM-7B",
            "description": "Ön eğitim kümesine eklendi.",
            "declaration_accepted": True,
        },
    )

    # Lisans alıcısı gelir/lisans dışa aktarma raporuna erişemez (UC17: Yazar, Yayınevi)
    assert client.get("/api/reports/licenses/export", headers=lic_h).status_code == 403

    # Yazar CSV dışa aktarımı (SCRUM-69 / BFR-30)
    author_csv_resp = client.get("/api/reports/licenses/export", headers=auth_h)
    assert author_csv_resp.status_code == 200
    assert "text/csv" in author_csv_resp.headers["content-type"]
    # FR-4.11.3: UTF-8 BOM, ";" ayırıcı, ondalıkta virgül; UC-17 dosya adı
    assert author_csv_resp.content.startswith(b"\xef\xbb\xbf")
    assert re.search(
        r'filename="eserlisans-lisans-raporu-\d{4}-\d{2}-\d{2}\.csv"',
        author_csv_resp.headers["content-disposition"],
    )
    text_body = author_csv_resp.content.decode("utf-8-sig")
    parsed_author = list(csv.DictReader(io.StringIO(text_body), delimiter=";"))
    # FR-4.11.2: sütunlar ve sırası
    assert list(parsed_author[0].keys()) == [
        "Talep No", "Lisans No", "ISBN", "Eser", "Yazar", "Lisans Alıcısı", "İzin Seviyesi",
        "Kullanım Amacı", "Lisans Bedeli", "Para Birimi", "Durum", "Başlangıç", "Bitiş",
        "Pay Tutarı", "Platform Komisyonu", "Kullanım Raporu Sayısı", "Oluşturulma Tarihi",
    ]
    assert len(parsed_author) == 1
    row = parsed_author[0]
    assert row["Pay Tutarı"] == "5100,00"
    assert row["Platform Komisyonu"] == "1500,00"
    assert row["Lisans Bedeli"] == "10000,00"
    assert row["Kullanım Raporu Sayısı"] == "1"
    assert row["Yazar"] == "Ayşe Bilgin"
    assert row["Lisans Alıcısı"] == "Emre Araştırmacı"
    assert row["İzin Seviyesi"] == "Ticari kullanım dahil"
    assert row["Durum"] == "Aktif"
    assert re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", row["Başlangıç"])

    # Yayınevi JSON ve CSV raporu
    pub_json = client.get("/api/reports/licenses", headers=pub_h)
    assert pub_json.status_code == 200
    assert pub_json.json()[0]["my_revenue_share"] == "3400.00"

    # UC16 / BFR-29: Sistem Yöneticisi tüm denetim kayıtlarını, yazar sadece kendininkini görür
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    admin_logs = client.get("/api/audit-logs", headers=admin_h).json()
    author_logs = client.get("/api/audit-logs", headers=auth_h).json()
    assert len(admin_logs) > len(author_logs)
    assert len(author_logs) > 0
    author_ids_in_log = {row["actor_user_id"] for row in author_logs}
    assert len(author_ids_in_log) == 1

    # BFR-28: Denetim günlüğü model katmanında değiştirilemez ve silinemez
    first_log = db_session.scalar(select(AuditLog).limit(1))
    assert first_log is not None
    first_log.action = "tampered"
    with pytest.raises(PermissionError):
        db_session.commit()
    db_session.rollback()

    db_session.delete(first_log)
    with pytest.raises(PermissionError):
        db_session.commit()
    db_session.rollback()


def test_openapi_documentation_endpoints(client: TestClient):
    """SCRUM-81: Swagger UI ve OpenAPI şeması tüm uç noktalarla hatasız üretilmeli."""
    docs_resp = client.get("/docs")
    assert docs_resp.status_code == 200

    schema_resp = client.get("/openapi.json")
    assert schema_resp.status_code == 200
    paths = schema_resp.json()["paths"]
    for required_path in (
        "/api/auth/register",
        "/api/auth/login",
        "/api/admin/accounts",
        "/api/admin/accounts/{user_id}/suspend",
        "/api/works",
        "/api/works/isbn/{isbn}",
        "/api/license-requests",
        "/api/license-requests/{request_id}/pay",
        "/api/revenue-shares",
        "/api/licenses/{license_id}/usage-reports",
        "/api/audit-logs",
        "/api/reports/licenses/export",
    ):
        assert required_path in paths

def test_admin_sees_no_business_data(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    admin_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """BR-10; FR-4.8.1, FR-4.9.3, FR-4.10.5, FR-4.11.4: yönetici talep, kullanım raporu, lisans raporu
    ve işlem geçmişindeki bedel/pay alanlarını göremez."""
    req_id, license_id, _, _, lic_h = _activate_paid_license(
        client, db_session, approved_publisher_user, monkeypatch, isbn="9780134685991"
    )
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")

    assert client.get("/api/license-requests", headers=admin_h).status_code == 403
    assert client.get(f"/api/license-requests/{req_id}", headers=admin_h).status_code == 404
    assert client.get(f"/api/licenses/{license_id}/usage-reports", headers=admin_h).status_code == 404
    assert client.get("/api/reports/licenses", headers=admin_h).status_code == 403
    assert client.get("/api/reports/licenses/export", headers=admin_h).status_code == 403

    logs = client.get("/api/audit-logs", headers=admin_h).json()
    accepted = next(r for r in logs if r["action"] == "license_request.contract_accepted")
    assert accepted["new_value"]["fee_amount"] == "[gizli]"
    # payment.succeeded: tutar, komisyon ve yayınevi payı da gizli (komisyondan bedel hesaplanamaz)
    paid = next(r for r in logs if r["action"] == "payment.succeeded")
    for key, value in paid["new_value"].items():
        if key not in {"request_id", "request_status", "license_number", "status", "provider"}:
            assert value == "[gizli]", (key, value)
    assert accepted["new_value"]["status"] == "awaiting_payment"
    flat = str([(r["old_value"], r["new_value"]) for r in logs])
    assert "10000" not in flat and "5100" not in flat and "3400" not in flat
    # Veritabanındaki kayıt değişmez (FR-4.10.4); yalnızca yanıtta gizlenir
    stored = db_session.scalar(select(AuditLog).where(AuditLog.action == "license_request.contract_accepted"))
    assert stored.new_value["fee_amount"] == "10000.00"

    # Lisans alıcısı kendi işlemlerinde bedeli görmeye devam eder
    lic_logs = client.get("/api/audit-logs", headers=lic_h).json()
    accepted = next(r for r in lic_logs if r["action"] == "license_request.contract_accepted")
    assert accepted["new_value"]["fee_amount"] == "10000.00"


def test_admin_audit_log_hides_free_text_but_keeps_record_facts(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    admin_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.10.5, BR-10: yönetici işlem geçmişinde kullanıcıların yazdığı serbest metinleri (ret gerekçesi,
    revizyon açıklaması, kullanılamaz gerekçesi, model adı...) [gizli] görür. İşlem türü, işlemi yapan,
    zaman, kayıt türü/numarası, durumlar, eser başlığı ve ISBN görünür; kendi askıya alma gerekçesi görünür."""
    from datetime import datetime, timezone

    from app.core.security import hash_password
    from app.models.enums import UserRole

    isbn = "9780262033848"
    req_id, license_id, pub_h, auth_h, lic_h = _activate_paid_license(
        client, db_session, approved_publisher_user, monkeypatch, isbn=isbn
    )
    work_id = client.get(f"/api/license-requests/{req_id}", headers=lic_h).json()["work_id"]

    other = User(
        email="gizli.alici@nlp.com", password_hash=hash_password("Alici123!"), first_name="Gizli",
        last_name="Alıcı", role=UserRole.LICENSEE, is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    db_session.add(other)
    db_session.commit()
    other_h = auth_headers(client, other.email, "Alici123!")
    rejected = client.post("/api/license-requests", headers=other_h, json={
        "work_id": work_id, "intended_use": "academic_noncommercial",
        "purpose_description": "GIZLI-AMAC ile yazılmış kullanım amacı açıklaması.",
    }).json()["id"]
    assert client.post(f"/api/license-requests/{rejected}/decision", headers=auth_h,
                       json={"decision": "rejected", "comment": "GIZLI-RET-GEREKCESI"}).status_code == 200
    assert client.post(f"/api/licenses/{license_id}/usage-reports", headers=lic_h, json={
        "usage_type": "fine_tuning", "period_start": date.today().isoformat(),
        "period_end": (date.today() + timedelta(days=10)).isoformat(), "model_name": "GIZLI-MODEL-ADI",
        "description": "GIZLI-KULLANIM-ACIKLAMASI ile yazılmış beyan.", "declaration_accepted": True,
    }).status_code == 201
    new_terms = client.post(f"/api/works/{work_id}/terms", headers=pub_h, json={
        "permission_level": "commercial_included", "fee_amount": "10000.00", "duration_months": 12,
        "author_share_pct": "60", "publisher_share_pct": "40", "revision_note": "GIZLI-REVIZYON-NOTU",
    })
    assert new_terms.status_code == 201
    terms_id = new_terms.json()["current_terms"]["id"]
    assert client.post(f"/api/works/{work_id}/terms/{terms_id}/decision", headers=auth_h, json={
        "decision": "revision_requested", "comment": "GIZLI-REVIZYON-ACIKLAMASI",
    }).status_code == 200
    assert client.post(f"/api/works/{work_id}/mark-unavailable", headers=auth_h,
                       json={"reason": "GIZLI-KULLANILAMAZ-GEREKCESI"}).status_code == 200
    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    assert client.post(f"/api/admin/accounts/{other.id}/suspend", headers=admin_h,
                       json={"reason": "Yönetici gerekçesi: kural ihlali"}).status_code == 200

    logs = client.get("/api/audit-logs?limit=500", headers=admin_h).json()
    flat = str([(r["old_value"], r["new_value"]) for r in logs])
    assert "GIZLI-" not in flat
    by_action = {r["action"]: r for r in logs}
    assert by_action["license_request.author_rejected"]["new_value"]["comment"] == "[gizli]"
    assert by_action["license_request.author_rejected"]["new_value"]["status"] == "rejected"
    assert by_action["work.terms_revision_requested"]["new_value"]["comment"] == "[gizli]"
    assert by_action["work.marked_unavailable"]["new_value"]["reason"] == "[gizli]"
    assert by_action["usage_report.submitted"]["new_value"]["model_name"] == "[gizli]"
    # Kayıt bilgileri görünür
    created = by_action["work.created"]
    assert created["new_value"]["isbn"] == isbn and created["new_value"]["title"] == "Türkçe Büyük Dil Modelleri"
    for row in logs:
        assert row["action"] and row["entity_type"] and row["occurred_at"]
    rej = by_action["license_request.author_rejected"]
    assert rej["entity_id"] == str(rejected) and rej["actor_user_id"] is not None
    # Yöneticinin kendi yazdığı askıya alma gerekçesi görünür
    assert by_action["user.suspended"]["new_value"]["reason"] == "Yönetici gerekçesi: kural ihlali"
    # Veritabanı değişmez (FR-4.10.4); yazar kendi işleminde gerekçesini görmeye devam eder
    stored = db_session.scalar(select(AuditLog).where(AuditLog.action == "license_request.author_rejected"))
    assert stored.new_value["comment"] == "GIZLI-RET-GEREKCESI"
    own = client.get("/api/audit-logs", headers=auth_h).json()
    assert next(r for r in own if r["action"] == "license_request.author_rejected")["new_value"]["comment"] == (
        "GIZLI-RET-GEREKCESI"
    )


def test_usage_reports_in_date_order_and_counted_in_request_list(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.9.3: bildirim tarihi sırası; FR-4.9.4: talepler listesinde rapor sayısı."""
    req_id, license_id, pub_h, _, lic_h = _activate_paid_license(
        client, db_session, approved_publisher_user, monkeypatch, isbn="9780201616224"
    )
    for desc in ("Birinci bildirim metni.", "İkinci bildirim metni."):
        resp = client.post(
            f"/api/licenses/{license_id}/usage-reports",
            headers=lic_h,
            json={
                "usage_type": "evaluation",
                "period_start": "2026-11-01",
                "period_end": "2026-11-30",
                "description": desc,
                "declaration_accepted": True,
            },
        )
        assert resp.status_code == 201, resp.text
    reports = client.get(f"/api/licenses/{license_id}/usage-reports", headers=pub_h).json()
    assert [r["description"] for r in reports] == ["Birinci bildirim metni.", "İkinci bildirim metni."]
    listed = {r["id"]: r for r in client.get("/api/license-requests", headers=pub_h).json()}
    assert listed[req_id]["usage_report_count"] == 2


@postgres_only
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit_log SET action = 'degistirildi'",
        "DELETE FROM audit_log",
        "TRUNCATE audit_log",
    ],
)
def test_pg_audit_log_is_append_only_at_database_level(
    client: TestClient, db_session: Session, approved_publisher_user: User, statement: str
):
    """FR-4.10.4: ORM'yi atlayan ham SQL de işlem geçmişini değiştiremez (tetikleyici)."""
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    auth_headers(client, approved_publisher_user.email, "Yayinevi123!")  # en az bir giriş kaydı
    client.post("/api/auth/login", json={"email": approved_publisher_user.email, "password": "yanlis"})
    before = db_session.execute(text("SELECT count(*) FROM audit_log")).scalar()
    assert before > 0
    with pytest.raises(DBAPIError, match="audit_log table is append-only"):
        db_session.execute(text(statement))
    db_session.rollback()
    assert db_session.execute(text("SELECT count(*) FROM audit_log")).scalar() == before



def test_csv_with_no_requests_has_only_header(client: TestClient, approved_publisher_user: User):
    """UC-17 A1: talep yoksa dosya yalnızca başlık satırını içerir."""
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    resp = client.get("/api/reports/licenses/export", headers=pub_h)
    assert resp.status_code == 200
    lines = resp.content.decode("utf-8-sig").splitlines()
    assert lines == ["Talep No;Lisans No;ISBN;Eser;Yazar;Lisans Alıcısı;İzin Seviyesi;Kullanım Amacı;"
                     "Lisans Bedeli;Para Birimi;Durum;Başlangıç;Bitiş;Pay Tutarı;Platform Komisyonu;"
                     "Kullanım Raporu Sayısı;Oluşturulma Tarihi"]


@pytest.mark.parametrize(
    "value,expected",
    [
        ("=HYPERLINK(\"http://kotu\";\"x\")", "'=HYPERLINK(\"http://kotu\";\"x\")"),
        ("+SUM(1;1)", "'+SUM(1;1)"),
        ("-2+3", "'-2+3"),
        ("@cmd", "'@cmd"),
        ("\t=1", "'\t=1"),
        ("Normal Başlık", "Normal Başlık"),
        ("a=b", "a=b"),
        ("10000,00", "10000,00"),
        ("", ""),
        (7, 7),
    ],
)
def test_csv_safe_escapes_formula_cells(value, expected):
    from app.routers.reports import _csv_safe

    assert _csv_safe(value) == expected


def test_csv_export_neutralises_formula_injection(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """R4: kullanıcı girdisi (eser başlığı, alıcı ve yazar adı) Excel'de formül olarak çalışmaz."""
    from app.models.catalog import Work
    from app.models.enums import UserRole

    _, _, pub_h, _, _ = _activate_paid_license(
        client, db_session, approved_publisher_user, monkeypatch, isbn="9780134685991"
    )
    db_session.scalar(select(Work)).title = '=HYPERLINK("http://kotu.example";"tikla")'
    licensee = db_session.scalar(select(User).where(User.role == UserRole.LICENSEE))
    licensee.first_name, licensee.last_name = "+SUM(1;1)", "Alıcı"
    author = db_session.scalar(select(User).where(User.role == UserRole.AUTHOR))
    author.first_name, author.last_name = "@cmd", "Yazar"
    db_session.commit()

    resp = client.get("/api/reports/licenses/export", headers=pub_h)
    assert resp.status_code == 200
    row = next(csv.DictReader(io.StringIO(resp.content.decode("utf-8-sig")), delimiter=";"))
    assert row["Eser"] == '\'=HYPERLINK("http://kotu.example";"tikla")'
    assert row["Lisans Alıcısı"] == "'+SUM(1;1) Alıcı"
    assert row["Yazar"] == "'@cmd Yazar"
    # Sayısal ve normal hücreler değişmez
    assert row["Lisans Bedeli"] == "10000,00"
    assert row["ISBN"] == "9780134685991"
