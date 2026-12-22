"""Sprint 3 testleri: SCRUM-44, SCRUM-46, SCRUM-45, SCRUM-85."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import generate_author_code, hash_password
from app.models.catalog import IsbnCatalog
from app.models.enums import CatalogSource, InvitationStatus, UserRole
from app.models.identity import Invitation, User
from app.services import isbn_service
from app.services.isbn_service import normalize_turkish, validate_and_normalize_isbn
from tests.conftest import auth_headers, postgres_only


def _create_author(db: Session, email: str, first_name: str, last_name: str) -> User:
    user = User(
        email=email,
        password_hash=hash_password("YazarSifre123!"),
        first_name=first_name,
        last_name=last_name,
        role=UserRole.AUTHOR,
        author_code=generate_author_code(),
        is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _create_licensee(db: Session, email: str = "alici@nlp.com") -> User:
    user = User(
        email=email,
        password_hash=hash_password("AliciSifre123!"),
        first_name="Can",
        last_name="Araştırmacı",
        role=UserRole.LICENSEE,
        is_active=True,
        privacy_notice_accepted_at=datetime.now(timezone.utc),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def test_isbn_validation_and_turkish_normalization():
    # Geçerli ISBN-13 ve ISBN-10 -> 13 dönüşümü
    assert validate_and_normalize_isbn("978-975-07-1938-7") == "9789750719387"
    assert validate_and_normalize_isbn("0-306-40615-2") == "9780306406157"

    with pytest.raises(ValueError):
        validate_and_normalize_isbn("9789750719380")  # yanlış sağlama basamağı
    with pytest.raises(ValueError):
        validate_and_normalize_isbn("12345")

    assert normalize_turkish("İSTANBUL'da Işık ve Şeker") == "istanbul'da isik ve seker"
    assert normalize_turkish("Yapay Zekâ Öğrenme") == "yapay zeka ogrenme"


def test_hybrid_isbn_lookup_cache_and_fallback(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    pub_headers = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")

    # 1) Yerel katalogda varsa doğrudan local_catalog döner
    db_session.add(
        IsbnCatalog(
            isbn="9789750719387",
            title="İnce Memed",
            authors_text="Yaşar Kemal",
            publisher_name="Yapı Kredi",
            publication_year=1955,
            source=CatalogSource.SEED,
        )
    )
    db_session.commit()

    r1 = client.get("/api/works/isbn/978-975-07-1938-7", headers=pub_headers)
    assert r1.status_code == 200
    assert r1.json()["found"] is True
    assert r1.json()["metadata_source"] == "local_catalog"
    assert r1.json()["title"] == "İnce Memed"

    # 2) Yerelde yoksa Google Books'tan çekip yerel kataloğa önbellekler
    monkeypatch.setattr(
        isbn_service,
        "_fetch_google_books",
        lambda isbn: {
            "title": "Türkçe Doğal Dil İşleme",
            "authors_text": "Örnek Yazar",
            "publisher_name": "Gazi Yayınları",
            "publication_year": 2025,
            "language_code": "tr",
            "category": "Bilgisayar",
            "raw_payload": {"mock": True},
        },
    )
    r2 = client.get("/api/works/isbn/9780306406157", headers=pub_headers)
    assert r2.status_code == 200
    assert r2.json()["metadata_source"] == "google_books"
    assert db_session.get(IsbnCatalog, "9780306406157") is not None

    # 3) Dış servisler başarısız olursa found=False döner (elle girişe düşer)
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    r3 = client.get("/api/works/isbn/9780131103627", headers=pub_headers)
    assert r3.status_code == 200
    assert r3.json()["found"] is False


def test_maker_checker_approval_revision_unavailable_and_turkish_search(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)

    author = _create_author(db_session, "yazar1@gazi.com", "İsmail", "Şahin")
    licensee = _create_licensee(db_session)

    pub_headers = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    author_headers = auth_headers(client, author.email, "YazarSifre123!")
    licensee_headers = auth_headers(client, licensee.email, "AliciSifre123!")

    # Yazar ID doğrulama (SCRUM-46)
    lookup = client.get(
        f"/api/works/authors/lookup?author_code={author.author_code}", headers=pub_headers
    )
    assert lookup.status_code == 200
    assert lookup.json()["id"] == author.id

    # Eser kaydı (SCRUM-44)
    create_resp = client.post(
        "/api/works",
        headers=pub_headers,
        json={
            "isbn": "978-0-13-110362-7",
            "title": "İleri Yapay Zekâ ve Öğrenme",
            "publication_year": 2026,
            "authors": [{"author_code": author.author_code, "split_percent": "100"}],
            "terms": {
                "permission_level": "academic_only",
                "fee_amount": "10000.00",
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    work = create_resp.json()
    work_id = work["id"]
    terms_v1_id = work["current_terms"]["id"]
    assert work["status"] == "pending_approval"

    # Onaylanmadan lisans alıcısı göremez (BFR-12, BFR-14)
    assert client.get("/api/works", headers=licensee_headers).json() == []
    assert client.get(f"/api/works/{work_id}", headers=licensee_headers).status_code == 404

    # Yazar revizyon talep eder (SCRUM-45 / BFR-10)
    rev_resp = client.post(
        f"/api/works/{work_id}/terms/{terms_v1_id}/decision",
        headers=author_headers,
        json={"decision": "revision_requested", "comment": "Yazar payı %70 olsun."},
    )
    assert rev_resp.status_code == 200
    assert rev_resp.json()["current_terms"]["status"] == "revision_requested"

    # Yayınevi v2 teklifini gönderir (BFR-11)
    v2_resp = client.post(
        f"/api/works/{work_id}/terms",
        headers=pub_headers,
        json={
            "permission_level": "commercial_included",
            "fee_amount": "12000.00",
            "author_share_pct": "70",
            "publisher_share_pct": "30",
        },
    )
    assert v2_resp.status_code == 201
    terms_v2_id = v2_resp.json()["current_terms"]["id"]
    assert v2_resp.json()["current_terms"]["version_no"] == 2

    # Yazar v2'yi onaylar -> eser lisanslanabilir olur (BFR-12)
    ok_resp = client.post(
        f"/api/works/{work_id}/terms/{terms_v2_id}/decision",
        headers=author_headers,
        json={"decision": "approved"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "licensable"

    # Türkçe karakter normalizasyonu ile arama (SCRUM-85)
    search1 = client.get("/api/works?q=ileri yapay zeka", headers=licensee_headers)
    assert search1.status_code == 200
    assert len(search1.json()) == 1

    search2 = client.get("/api/works?author=ismail sahin", headers=licensee_headers)
    assert len(search2.json()) == 1

    search3 = client.get(
        "/api/works?permission_level=commercial_included", headers=licensee_headers
    )
    assert len(search3.json()) == 1

    # Yazar eseri tek tıkla "kullanılamaz" yapabilir (BFR-10)
    unavail = client.post(
        f"/api/works/{work_id}/mark-unavailable",
        headers=author_headers,
        json={"reason": "Eğitim iznini kapattım"},
    )
    assert unavail.status_code == 200
    assert unavail.json()["status"] == "unavailable"
    assert unavail.json()["current_terms"]["permission_level"] == "unavailable"
    assert client.get("/api/works", headers=licensee_headers).json() == []


def test_unregistered_author_invitation_and_registration_link(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)

    captured_tokens: list[str] = []
    original_send = isbn_service  # sadece dosya içi import doğrulaması
    assert original_send is not None

    from app.routers import works as works_router

    def _capture_email(email: str, work, raw_token: str) -> None:
        captured_tokens.append(raw_token)

    monkeypatch.setattr(works_router, "_send_invitation_email", _capture_email)

    pub_headers = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")

    # Kayıtlı olmayan yazar e-postası ile eser kaydı (SCRUM-46)
    resp = client.post(
        "/api/works",
        headers=pub_headers,
        json={
            "isbn": "9780201633610",
            "title": "Tasarım Desenleri",
            "authors": [{"email": "yeni.yazar@gazi.com", "split_percent": "100"}],
            "terms": {
                "permission_level": "academic_only",
                "fee_amount": "5000.00",
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    )
    assert resp.status_code == 201, resp.text
    assert len(captured_tokens) == 1
    work_id = resp.json()["id"]

    # Davet edilen yazar token ile kaydolduğunda esere otomatik bağlanır
    reg = client.post(
        "/api/auth/register",
        json={
            "email": "yeni.yazar@gazi.com",
            "password": "YeniYazar123!",
            "first_name": "Zeynep",
            "last_name": "Kaya",
            "role": "author",
            "privacy_notice_accepted": True,
            "invitation_token": captured_tokens[0],
        },
    )
    assert reg.status_code == 201, reg.text

    inv = db_session.scalar(select(Invitation).where(Invitation.work_id == work_id))
    assert inv is not None and inv.status == InvitationStatus.ACCEPTED

    # Artık yeni yazar eseri görüp onaylayabilir
    new_author_headers = auth_headers(client, "yeni.yazar@gazi.com", "YeniYazar123!")
    my_works = client.get("/api/works", headers=new_author_headers)
    assert len(my_works.json()) == 1
    terms_id = my_works.json()[0]["current_terms"]["id"]

    approve = client.post(
        f"/api/works/{work_id}/terms/{terms_id}/decision",
        headers=new_author_headers,
        json={"decision": "approved"},
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "licensable"

def test_author_selection_rules_on_work_registration(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.2.6, FR-4.2.7, FR-4.2.8: yazar seçimi Yazar ID ya da e-postayla, yalnızca biriyle."""
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    author = _create_author(db_session, "kayitli@yazar.com", "Ali", "Yazar")
    _create_licensee(db_session, "alici.yazar.degil@nlp.com")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")

    def register(authors: list[dict]):
        return client.post(
            "/api/works",
            headers=pub_h,
            json={"isbn": "9780306406157", "title": "Seçim Kuralları", "authors": authors},
        )

    both = register([{"author_code": author.author_code, "email": author.email, "split_percent": "100"}])
    assert both.status_code == 422
    neither = register([{"split_percent": "100"}])
    assert neither.status_code == 422
    unknown_code = register([{"author_code": "YAZ-00000000", "split_percent": "100"}])
    assert unknown_code.status_code == 404
    non_author = register([{"email": "alici.yazar.degil@nlp.com", "split_percent": "100"}])
    assert non_author.status_code == 422
    assert "yazar rolünde olmayan" in non_author.json()["detail"]
    # Kayıtlı yazar e-postayla da seçilebilir
    ok = register([{"email": "KAYITLI@yazar.com", "split_percent": "100"}])
    assert ok.status_code == 201, ok.text
    assert ok.json()["authors"][0]["author_id"] == author.id


@pytest.mark.parametrize(
    "terms_patch,expected",
    [
        ({"fee_amount": "0"}, 201),
        ({"fee_amount": "9999999999.99"}, 201),
        ({"fee_amount": "10000000000.00"}, 422),
        ({"fee_amount": "10.001"}, 422),
        ({"fee_amount": "-1"}, 422),
        ({"duration_months": 1}, 201),
        ({"duration_months": 120}, 201),
        ({"duration_months": 0}, 422),
        ({"duration_months": 121}, 422),
        ({"author_share_pct": "0", "publisher_share_pct": "100"}, 201),
        ({"author_share_pct": "100", "publisher_share_pct": "0"}, 201),
        ({"author_share_pct": "50.555", "publisher_share_pct": "49.445"}, 422),
        ({"author_share_pct": "60", "publisher_share_pct": "30"}, 422),
    ],
)
def test_terms_boundary_values(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
    terms_patch: dict,
    expected: int,
):
    """FR-4.3.2, FR-4.3.4, FR-4.3.5 ve Tablo 37 sınır değerleri."""
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    author = _create_author(db_session, "sinir@yazar.com", "Sınır", "Yazar")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    terms = {
        "permission_level": "commercial_included",
        "fee_amount": "100",
        "duration_months": 12,
        "author_share_pct": "60",
        "publisher_share_pct": "40",
        **terms_patch,
    }
    resp = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780306406157",
            "title": "Sınır Değerleri",
            "authors": [{"author_code": author.author_code, "split_percent": "100"}],
            "terms": terms,
        },
    )
    assert resp.status_code == expected, resp.text


def test_terms_default_permission_and_duration(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.3.1 ve FR-4.3.4: izin belirtilmezse 'Kullanılamaz', süre belirtilmezse 36 ay."""
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    author = _create_author(db_session, "varsayilan@yazar.com", "Varsayılan", "Yazar")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    resp = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780306406157",
            "title": "Varsayılanlar",
            "authors": [{"author_code": author.author_code, "split_percent": "100"}],
            "terms": {"author_share_pct": "60", "publisher_share_pct": "40"},
        },
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["current_terms"]["permission_level"] == "unavailable"
    assert resp.json()["current_terms"]["duration_months"] == 36


def test_revision_request_with_proposed_values_shown_to_publisher(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """FR-4.4.3, FR-4.4.4, FR-4.4.5: açıklama 5–1000 karakter, önerilen pay (tam sayı) ve bedel;
    yayınevi önerilen değerlerle %15 komisyon sonrası kendi payını görür."""
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    author = _create_author(db_session, "revizyon@yazar.com", "Rev", "Yazar")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    auth_h = auth_headers(client, author.email, "YazarSifre123!")
    work = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780306406157",
            "title": "Revizyon Eseri",
            "authors": [{"author_code": author.author_code, "split_percent": "100"}],
            "terms": {
                "permission_level": "commercial_included",
                "fee_amount": "10000.00",
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    ).json()
    url = f"/api/works/{work['id']}/terms/{work['current_terms']['id']}/decision"

    too_short = client.post(url, headers=auth_h, json={"decision": "revision_requested", "comment": "kısa"})
    assert too_short.status_code == 422
    non_int = client.post(
        url, headers=auth_h,
        json={"decision": "revision_requested", "comment": "Pay artsın lütfen.", "proposed_author_share_pct": 70.5},
    )
    assert non_int.status_code == 422
    approve_with_values = client.post(
        url, headers=auth_h, json={"decision": "approved", "proposed_fee_amount": "1"}
    )
    assert approve_with_values.status_code == 422

    ok = client.post(
        url,
        headers=auth_h,
        json={
            "decision": "revision_requested",
            "comment": "Yazar payı %70, bedel 12.000 TL olsun.",
            "proposed_author_share_pct": 70,
            "proposed_fee_amount": "12000.00",
        },
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "pending_approval"

    pub_view = client.get(f"/api/works/{work['id']}", headers=pub_h).json()
    approval = pub_view["current_terms"]["approvals"][0]
    assert pub_view["current_terms"]["status"] == "revision_requested"
    assert approval["comment"] == "Yazar payı %70, bedel 12.000 TL olsun."
    assert approval["proposed_author_share_pct"] == 70
    assert approval["proposed_fee_amount"] == "12000.00"
    # 12.000 − 1.800 komisyon = 10.200; yazar %70 = 7.140; yayınevi = 3.060
    assert approval["proposed_publisher_amount"] == "3060.00"


def test_turkish_formatting_helpers():
    """YER-2, YER-3: 10.000,00 TL ve GG.AA.YYYY biçimleri."""
    from datetime import date, datetime, timezone
    from decimal import Decimal

    from app.core.turkce import format_date_tr, format_decimal_tr, format_tl

    assert format_tl(Decimal("10000")) == "10.000,00 TL"
    assert format_tl(Decimal("1234567.5")) == "1.234.567,50 TL"
    assert format_decimal_tr(Decimal("0.05")) == "0,05"
    assert format_date_tr(date(2026, 12, 1)) == "01.12.2026"
    # 31.12 23:30 UTC → İstanbul'da 01.01
    assert format_date_tr(datetime(2026, 12, 31, 21, 30, tzinfo=timezone.utc)) == "01.01.2027"


def _seed_licensable_works(db: Session, publisher: User, author: User, titles: list[str]) -> list[int]:
    """Doğrudan ORM ile onaylı, lisansa açık eserler oluşturur (arama testleri için)."""
    from decimal import Decimal

    from app.isbn import isbn13_check_digit
    from app.models.catalog import LicenseTerms, Work, WorkAuthor
    from app.models.enums import PermissionLevel, TermsStatus, WorkMetadataSource, WorkStatus

    ids = []
    for idx, title in enumerate(titles):
        base = f"978000{idx:06d}"
        work = Work(
            isbn=base + isbn13_check_digit(base),
            title=title,
            publisher_org_id=publisher.organization_id,
            metadata_source=WorkMetadataSource.MANUAL,
            status=WorkStatus.LICENSABLE,
            registered_by_user_id=publisher.id,
        )
        db.add(work)
        db.flush()
        db.add(WorkAuthor(work_id=work.id, author_id=author.id, split_percent=Decimal("100")))
        db.add(
            LicenseTerms(
                work_id=work.id, version_no=1, permission_level=PermissionLevel.COMMERCIAL_INCLUDED,
                fee_amount=Decimal("100"), duration_months=12, author_share_pct=Decimal("60"),
                publisher_share_pct=Decimal("40"), status=TermsStatus.APPROVED,
                proposed_by_user_id=publisher.id,
            )
        )
        ids.append(work.id)
    db.commit()
    return ids


def test_search_sorted_by_title_with_default_and_max_limit(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """FR-4.5.4: başlığa göre sıralı; varsayılan 50, istekle en çok 200 sonuç."""
    author = _create_author(db_session, "cok@yazar.com", "Çok", "Eser")
    titles = [f"Eser {i:03d}" for i in range(55, 0, -1)] + ["Çağdaş Türk Dili", "Zaman"]
    _seed_licensable_works(db_session, approved_publisher_user, author, titles)
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")

    default = client.get("/api/works", headers=lic_h).json()
    assert len(default) == 50
    assert [w["title"] for w in default[:3]] == ["Çağdaş Türk Dili", "Eser 001", "Eser 002"]
    all_rows = client.get("/api/works?limit=200", headers=lic_h).json()
    assert len(all_rows) == 57
    assert all_rows[-1]["title"] == "Zaman"
    assert client.get("/api/works?limit=201", headers=lic_h).status_code == 422


def test_search_isbn_with_dashes_and_literal_wildcards(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """FR-4.5.3, FR-4.5.5: tireli ISBN tam eşleşme; % ve _ joker değil düz karakterdir."""
    author = _create_author(db_session, "joker@yazar.com", "Joker", "Yazar")
    ids = _seed_licensable_works(db_session, approved_publisher_user, author, ["Yüzde %50 Kitap", "Alt_Çizgi", "Düz"])
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")
    isbn = client.get(f"/api/works/{ids[0]}", headers=lic_h).json()["isbn"]
    dashed = f"{isbn[:3]}-{isbn[3:6]}-{isbn[6:12]}-{isbn[12]}"
    assert [w["id"] for w in client.get("/api/works", headers=lic_h, params={"isbn": dashed}).json()] == [ids[0]]
    assert [w["title"] for w in client.get("/api/works", headers=lic_h, params={"q": "%"}).json()] == ["Yüzde %50 Kitap"]
    assert [w["title"] for w in client.get("/api/works", headers=lic_h, params={"q": "_"}).json()] == ["Alt_Çizgi"]


def test_search_turkish_case_isbn_and_author_in_sql(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """FR-4.5.2 (örnek: "istanbul" → "İSTANBUL"), FR-4.5.3 (q ile tireli/boşluklu ISBN tam eşleşme; kısmi ISBN
    eşleşmez), yazar adı ve Yazar ID ile arama (DB-7). Arama veritabanında yapılır."""
    author = _create_author(db_session, "sql@yazar.com", "Şükrü", "Işık")
    other = _create_author(db_session, "diger@yazar.com", "Diğer", "Yazar")
    from app.models.catalog import WorkAuthor

    *ids, other_id = _seed_licensable_works(
        db_session, approved_publisher_user, author, ["İSTANBUL HATIRALARI", "Çiçek", "Başka Kitap"]
    )
    db_session.scalars(select(WorkAuthor).where(WorkAuthor.work_id == other_id)).one().author_id = other.id
    db_session.commit()
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")

    def titles(**params: str) -> list[str]:
        r = client.get("/api/works", headers=lic_h, params=params)
        assert r.status_code == 200
        return [w["title"] for w in r.json()]

    assert titles(q="istanbul") == ["İSTANBUL HATIRALARI"]
    assert titles(q="ISTANBUL hatıraları") == ["İSTANBUL HATIRALARI"]
    assert titles(title="cicek") == ["Çiçek"]
    assert titles(q="sukru isik") == ["Çiçek", "İSTANBUL HATIRALARI"]
    assert titles(author="IŞIK") == ["Çiçek", "İSTANBUL HATIRALARI"]
    assert titles(q=author.author_code.lower()) == ["Çiçek", "İSTANBUL HATIRALARI"]

    isbn = client.get(f"/api/works/{other_id}", headers=lic_h).json()["isbn"]
    assert titles(q=f"{isbn[:3]}-{isbn[3:6]}-{isbn[6:12]}-{isbn[12]}") == ["Başka Kitap"]
    assert titles(q=f"{isbn[:3]} {isbn[3:]}") == ["Başka Kitap"]
    assert titles(q=isbn[:8]) == []  # tam eşleşme: ISBN'in bir parçası eşleşmez (FR-4.5.3)
    assert [w["id"] for w in client.get("/api/works", headers=lic_h, params={"q": "zzz"}).json()] == []
    assert ids  # yerleştirildi


def test_search_author_match_is_per_author(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """Yazar araması her yazarın kendi adı içinde yapılır (Codex r1 #2, bilinçli karar): iki yazarın adına
    yayılan bir metin ("Ayşe Yılmaz Mehmet") eşleşmez; her yazarın adı tek başına eşleşir."""
    from decimal import Decimal

    from app.models.catalog import WorkAuthor

    first = _create_author(db_session, "ayse@yazar.com", "Ayşe", "Yılmaz")
    second = _create_author(db_session, "mehmet@yazar.com", "Mehmet", "Kaya")
    [work_id] = _seed_licensable_works(db_session, approved_publisher_user, first, ["Ortak Kitap"])
    db_session.scalars(select(WorkAuthor).where(WorkAuthor.work_id == work_id)).one().split_percent = Decimal("50")
    db_session.add(WorkAuthor(work_id=work_id, author_id=second.id, split_percent=Decimal("50")))
    db_session.commit()
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")

    def ids(**params: str) -> list[int]:
        return [w["id"] for w in client.get("/api/works", headers=lic_h, params=params).json()]

    assert ids(q="ayse yilmaz") == [work_id]
    assert ids(q="Mehmet Kaya") == [work_id]
    assert ids(author="mehmet") == [work_id]
    assert ids(q="Ayşe Yılmaz Mehmet") == []
    assert ids(author="yilmaz mehmet") == []


def test_search_filters_sorts_and_limits_in_sql(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """NFR-PER-3, DB-7: süzme, sıralama ve sınır veritabanı sorgusunda; uygulama bütün eserleri çekmez."""
    from sqlalchemy import event

    author = _create_author(db_session, "sorgu@yazar.com", "Sorgu", "Yazar")
    _seed_licensable_works(db_session, approved_publisher_user, author, ["Deniz Feneri", "Dağ Evi", "Deniz Kızı"])
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
        if "FROM works" in statement and "ORDER BY" in statement:
            statements.append(statement)

    engine = db_session.get_bind()
    event.listen(engine, "before_cursor_execute", capture)
    try:
        r = client.get("/api/works", headers=lic_h, params={"q": "deniz", "limit": 1})
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert [w["title"] for w in r.json()] == ["Deniz Feneri"]
    [sql] = statements
    assert "eserlisans_normalize(works.title) LIKE" in sql
    assert "LIMIT" in sql and "COLLATE" in sql


@postgres_only
def test_pg_normalize_function_matches_python(db_session: Session):
    """DB-7: veritabanındaki eserlisans_normalize, Python'daki normalize_turkish ile aynı sonucu verir; aksi
    hâlde arama ve sıralama veritabanında farklı davranırdı. Örneklerin yanında Python'un tanıdığı BÜTÜN kod
    noktaları tek başına ve iki harf arasında denetlenir (Codex r1 #1). Python 3.13'ün (Unicode 15.1) bilmediği,
    PostgreSQL'in (Unicode 16) tanıdığı kod noktaları karşılaştırılamaz; bunlar atlanır."""
    import unicodedata

    from sqlalchemy import text

    samples = [
        "İSTANBUL", "ISTANBUL", "ıstanbul", "Çağdaş Türk Dili", "ŞİİRLER", "Göğüs Ölçüsü", "Âşık Veysel",
        "Îmân ve Ûmit", "  boşluklu başlık\t", "\u00a0\u3000Başlık\u2028", "Yüzde %50 Kitap", "Alt_Çizgi",
        "Café Crème", "ﬁligran", "Naïve Résumé", "KIRMIZI ışık", "Eser 001", "",
    ]
    for sample in samples:
        got = db_session.execute(text("SELECT eserlisans_normalize(:s)"), {"s": sample}).scalar_one()
        assert got == normalize_turkish(sample), sample
    assert db_session.execute(text("SELECT eserlisans_normalize(NULL)")).scalar_one() == normalize_turkish(None)

    code_points = [
        c for c in range(1, 0x110000)
        if not 0xD800 <= c <= 0xDFFF and unicodedata.category(chr(c)) != "Cn"
    ]
    mismatches: list[str] = []
    for template in ("{}", "x{}y"):
        for start in range(0, len(code_points), 100_000):
            chunk = [template.format(chr(c)) for c in code_points[start:start + 100_000]]
            got = db_session.execute(
                text("SELECT eserlisans_normalize(s) FROM unnest(CAST(:a AS text[])) WITH ORDINALITY AS t(s, n) ORDER BY n"),
                {"a": chunk},
            ).scalars().all()
            mismatches += [f"U+{ord(s[-1] if template == '{}' else s[1]):04X}" for s, g in zip(chunk, got)
                           if g != normalize_turkish(s)]
    assert mismatches == [], mismatches[:20]


def test_licensee_view_hides_shares_and_admin_sees_no_works(
    client: TestClient, db_session: Session, approved_publisher_user: User, admin_user: User
):
    """FR-4.5.6, FR-4.5.7: alıcıya pay ve e-posta yok; Sistem Yöneticisi eser göremez."""
    author = _create_author(db_session, "gizli@yazar.com", "Gizli", "Yazar")
    [work_id] = _seed_licensable_works(db_session, approved_publisher_user, author, ["Gizlilik"])
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")
    detail = client.get(f"/api/works/{work_id}", headers=lic_h).json()
    assert detail["authors"][0]["email"] is None
    assert detail["authors"][0]["split_percent"] is None
    assert detail["current_terms"]["author_share_pct"] is None
    assert detail["current_terms"]["approvals"] == []
    assert detail["terms_versions"] == []
    assert detail["current_terms"]["fee_amount"] == "100.00"

    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    assert client.get(f"/api/works/{work_id}", headers=pub_h).json()["current_terms"]["author_share_pct"] == "60.00"

    admin_h = auth_headers(client, admin_user.email, "AdminSifre123!")
    assert client.get("/api/works", headers=admin_h).status_code == 403
    assert client.get(f"/api/works/{work_id}", headers=admin_h).status_code == 404


def test_suspended_publisher_works_hidden_from_licensees(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """FR-4.5.1, BR-1: yayınevi hesabı askıdaysa eser listelenmez ve talep edilemez."""
    author = _create_author(db_session, "aski@yazar.com", "Askı", "Yazar")
    [work_id] = _seed_licensable_works(db_session, approved_publisher_user, author, ["Askıdaki Yayınevi"])
    _create_licensee(db_session)
    lic_h = auth_headers(client, "alici@nlp.com", "AliciSifre123!")
    assert len(client.get("/api/works", headers=lic_h).json()) == 1

    approved_publisher_user.is_active = False
    db_session.commit()
    assert client.get("/api/works", headers=lic_h).json() == []
    assert client.get(f"/api/works/{work_id}", headers=lic_h).status_code == 404
    req = client.post(
        "/api/license-requests",
        headers=lic_h,
        json={"work_id": work_id, "intended_use": "commercial", "purpose_description": "Model eğitimi amaçlı talep."},
    )
    assert req.status_code == 409


@postgres_only
def test_pg_one_approved_terms_version_per_work(
    client: TestClient, db_session: Session, approved_publisher_user: User
):
    """FR-4.3.9: kısmi benzersiz indeks bir esere ikinci onaylı koşul sürümü yazılmasını engeller."""
    from decimal import Decimal

    from sqlalchemy.exc import IntegrityError

    from app.models.catalog import LicenseTerms
    from app.models.enums import PermissionLevel, TermsStatus

    author = _create_author(db_session, "pg.terms@yazar.com", "Pg", "Yazar")
    [work_id] = _seed_licensable_works(db_session, approved_publisher_user, author, ["Tek Onaylı Sürüm"])
    db_session.add(
        LicenseTerms(
            work_id=work_id, version_no=2, permission_level=PermissionLevel.ACADEMIC_ONLY,
            fee_amount=Decimal("50"), duration_months=12, author_share_pct=Decimal("50"),
            publisher_share_pct=Decimal("50"), status=TermsStatus.APPROVED,
            proposed_by_user_id=approved_publisher_user.id,
        )
    )
    with pytest.raises(IntegrityError, match="uq_license_terms_one_approved_per_work"):
        db_session.flush()
    db_session.rollback()


def test_invite_cannot_push_author_shares_over_100_or_touch_licensable_work(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """İnceleme r2: lisansa açık esere davet payları %150'ye çıkarıp ödemeyi bozuyordu."""
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    from app.routers import works as works_router

    monkeypatch.setattr(works_router, "_send_invitation_email", lambda *a, **k: None)
    author_user = _create_author(db_session, "pay.yazar@gazi.com", "Ayşe", "Demir")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    resp = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780201633610",
            "title": "Pay Testi",
            "authors": [{"email": author_user.email, "split_percent": "100"}],
            "terms": {
                "permission_level": "academic_only",
                "fee_amount": "5000.00",
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    )
    assert resp.status_code == 201, resp.text
    work_id = resp.json()["id"]

    # Onay bekleyen eserde paylar zaten %100: yeni davet 422
    over = client.post(
        f"/api/works/{work_id}/invitations",
        headers=pub_h,
        json={"email": "ek.yazar@gazi.com", "split_percent": "50"},
    )
    assert over.status_code == 422
    assert over.json()["detail"] == "Yazar payları toplamı %100'ü aşamaz."

    # Yazar onaylar, eser lisansa açılır: artık davet 409
    author_h = auth_headers(client, author_user.email, "YazarSifre123!")
    terms_id = client.get(f"/api/works/{work_id}", headers=author_h).json()["current_terms"]["id"]
    approve = client.post(
        f"/api/works/{work_id}/terms/{terms_id}/decision",
        headers=author_h,
        json={"decision": "approved"},
    )
    assert approve.json()["status"] == "licensable"
    late = client.post(
        f"/api/works/{work_id}/invitations",
        headers=pub_h,
        json={"email": "ek.yazar@gazi.com", "split_percent": "1"},
    )
    assert late.status_code == 409
    assert db_session.scalar(select(Invitation).where(Invitation.work_id == work_id)) is None



def test_expired_invitation_can_be_resent_and_does_not_block_forever(
    client: TestClient,
    db_session: Session,
    approved_publisher_user: User,
    monkeypatch: pytest.MonkeyPatch,
):
    """İnceleme r3 (Codex): süresi dolan davet onayı ve yeniden daveti kalıcı olarak kilitliyordu."""
    monkeypatch.setattr(isbn_service, "_fetch_google_books", lambda isbn: None)
    monkeypatch.setattr(isbn_service, "_fetch_open_library", lambda isbn: None)
    from app.routers import works as works_router

    monkeypatch.setattr(works_router, "_send_invitation_email", lambda *a, **k: None)
    author = _create_author(db_session, "kalan.yazar@gazi.com", "Ali", "Yıldız")
    pub_h = auth_headers(client, approved_publisher_user.email, "Yayinevi123!")
    resp = client.post(
        "/api/works",
        headers=pub_h,
        json={
            "isbn": "9780201633610",
            "title": "Süresi Dolan Davet",
            "authors": [
                {"email": author.email, "split_percent": "50"},
                {"email": "gec.yazar@gazi.com", "split_percent": "50"},
            ],
            "terms": {
                "permission_level": "academic_only",
                "fee_amount": "1000.00",
                "author_share_pct": "60",
                "publisher_share_pct": "40",
            },
        },
    )
    assert resp.status_code == 201, resp.text
    work_id = resp.json()["id"]

    old = db_session.scalar(select(Invitation).where(Invitation.work_id == work_id))
    old.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
    db_session.commit()

    # Süresi dolan davetin payı boşa çıktı: aynı e-postaya yeniden davet gönderilebilir
    again = client.post(
        f"/api/works/{work_id}/invitations",
        headers=pub_h,
        json={"email": "gec.yazar@gazi.com", "split_percent": "50"},
    )
    assert again.status_code == 201, again.text
    db_session.expire_all()
    statuses = sorted(
        i.status.value for i in db_session.scalars(select(Invitation).where(Invitation.work_id == work_id))
    )
    assert statuses == ["expired", "pending"]

    # Mevcut yazar onaylasa da paylar %100 olmadan eser lisansa açılmaz
    author_h = auth_headers(client, author.email, "YazarSifre123!")
    terms_id = client.get(f"/api/works/{work_id}", headers=author_h).json()["current_terms"]["id"]
    approve = client.post(
        f"/api/works/{work_id}/terms/{terms_id}/decision",
        headers=author_h,
        json={"decision": "approved"},
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "pending_approval"
