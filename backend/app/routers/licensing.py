"""Lisans talebi, çift onay, sözleşme kabulü, ödeme, gelir paylaşımı ve süre dolumu (Sprint 4)."""
import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import logging
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user, require_roles
from app.config import ayarlar
from app.core.audit import get_client_ip, record_audit
from app.core.email import send_transactional_email
from app.core.turkce import ISTANBUL, REQUEST_STATUS_TR, format_date_tr
from app.database import get_db
from app.models.catalog import LicenseTerms, Work, WorkAuthor
from app.models.enums import (
    ApprovalParty,
    IntendedUse,
    PaymentFailureReason,
    PaymentProvider,
    PaymentStatus,
    PermissionLevel,
    RecipientType,
    RequestDecision,
    RequestStatus,
    TermsStatus,
    UserRole,
    WorkStatus,
)
from app.models.identity import User
from app.models.licensing import License, LicenseRequest, RequestApproval
from app.models.payments import Payment, RevenueShare
from app.schemas.licensing import (
    ContractAcceptRequest,
    LicenseRequestCreate,
    LicenseRequestDecisionInput,
    LicenseRequestResponse,
    LicenseResponse,
    PaymentAttemptResponse,
    PaymentExecuteRequest,
    PaymentResponse,
    RequestApprovalResponse,
    RevenueShareResponse,
    RevenueSummaryResponse,
)
from app.services.payment_service import get_payment_adapter
from app.services.revenue_service import RevenueBreakdown, calculate_revenue_shares

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Lisanslama ve Ödeme"])

# Lisans durum makinesi (LisansDurumDiyagrami.png & license_requests_guard — BFR-16)
DUPLICATE_REQUEST_MESSAGE = "Bu eser için sonuçlanmamış ya da aktif bir talebiniz zaten var."

ALLOWED_STATUS_TRANSITIONS: dict[RequestStatus, set[RequestStatus]] = {
    RequestStatus.REQUESTED: {RequestStatus.AWAITING_APPROVAL, RequestStatus.REJECTED},
    RequestStatus.AWAITING_APPROVAL: {RequestStatus.APPROVED, RequestStatus.REJECTED},
    RequestStatus.APPROVED: {RequestStatus.AWAITING_PAYMENT, RequestStatus.ACTIVE},
    # FR-4.8.3, BR-12: 7 gün içinde ödenmeyen talep zamanlanmış görevle "Süresi Doldu" olur
    RequestStatus.AWAITING_PAYMENT: {RequestStatus.ACTIVE, RequestStatus.EXPIRED},
    RequestStatus.ACTIVE: {RequestStatus.EXPIRED},
    RequestStatus.EXPIRED: set(),
    RequestStatus.REJECTED: set(),
}


def transition_request_status(license_req: LicenseRequest, target: RequestStatus) -> None:
    """Tanımlı olmayan her durum geçişini reddeder (BFR-16)."""
    allowed = ALLOWED_STATUS_TRANSITIONS.get(license_req.status, set())
    if target not in allowed:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                f"Talep “{REQUEST_STATUS_TR[license_req.status]}” durumundan "
                f"“{REQUEST_STATUS_TR[target]}” durumuna geçirilemez."
            ),
        )
    license_req.status = target


def _add_months(start_date: date, months: int) -> date:
    month_idx = start_date.month - 1 + months
    year = start_date.year + month_idx // 12
    month = month_idx % 12 + 1
    day = min(start_date.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _generate_license_number(request_id: int) -> str:
    year = datetime.now(timezone.utc).year
    return f"EL-{year}-{request_id:05d}-{secrets.token_hex(2).upper()}"


def _load_request(db: Session, request_id: int, *, lock: bool = False) -> LicenseRequest | None:
    if lock and db.bind is not None and db.bind.dialect.name == "postgresql":
        # Eşzamanlı onay/ödeme yarışlarını önlemek için satır kilidi (BFR-18)
        db.execute(select(LicenseRequest.id).where(LicenseRequest.id == request_id).with_for_update())

    stmt = (
        select(LicenseRequest)
        .where(LicenseRequest.id == request_id)
        .options(
            selectinload(LicenseRequest.work)
            .selectinload(Work.author_links)
            .selectinload(WorkAuthor.author),
            selectinload(LicenseRequest.work).selectinload(Work.publisher),
            selectinload(LicenseRequest.terms),
            selectinload(LicenseRequest.licensee_user),
            selectinload(LicenseRequest.approvals),
            selectinload(LicenseRequest.license).selectinload(License.usage_reports),
            selectinload(LicenseRequest.payments).selectinload(Payment.revenue_shares),
        )
        .execution_options(populate_existing=True)
    )
    return db.scalar(stmt)


def _send_license_activated_email(to_email: str, work_title: str, lic: License) -> None:
    """Tablo 35: lisans aktifleşti → eser başlığı ve lisans numarası (ücretli ve ücretsiz lisans)."""
    send_transactional_email(
        to_email=to_email,
        subject=f"Lisansınız aktifleşti: {work_title}",
        body=(
            f"'{work_title}' eseri için lisansınız aktifleşti.\n"
            f"Lisans numarası: {lic.license_number}\n"
            f"Geçerlilik: {format_date_tr(lic.starts_on)} – {format_date_tr(lic.ends_on)}"
        ),
    )


def _serialize_request(req: LicenseRequest) -> LicenseRequestResponse:
    return LicenseRequestResponse(
        id=req.id,
        work_id=req.work_id,
        work_title=req.work.title if req.work else None,
        work_isbn=req.work.isbn if req.work else None,
        terms_id=req.terms_id,
        fee_amount=req.terms.fee_amount if req.terms else None,
        currency=req.terms.currency if req.terms else "TRY",
        duration_months=req.terms.duration_months if req.terms else None,
        permission_level=req.terms.permission_level if req.terms else None,
        licensee_user_id=req.licensee_user_id,
        licensee_org_id=req.licensee_org_id,
        intended_use=req.intended_use,
        purpose_description=req.purpose_description,
        status=req.status,
        rejection_reason=req.rejection_reason,
        created_at=req.created_at,
        updated_at=req.updated_at,
        approvals=[RequestApprovalResponse.model_validate(a) for a in req.approvals],
        license=LicenseResponse.model_validate(req.license) if req.license else None,
        payments=[PaymentResponse.model_validate(p) for p in req.payments],
        # FR-4.9.4: talepler listesinde bildirilen kullanım raporu sayısı
        usage_report_count=len(req.license.usage_reports) if req.license else 0,
    )


REQUEST_NOT_FOUND = "Lisans talebi bulunamadı."


def _ensure_request_visible(req: LicenseRequest, user: User) -> None:
    """FR-4.8.1, FR-4.8.4: Sistem Yöneticisi talep görmez; görünmeyen talep için 404 (varlık açığa vurulmaz)."""
    if user.role == UserRole.LICENSEE and req.licensee_user_id == user.id:
        return
    if user.role == UserRole.PUBLISHER_STAFF and req.work.publisher_org_id == user.organization_id:
        return
    if user.role == UserRole.AUTHOR and any(link.author_id == user.id for link in req.work.author_links):
        return
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=REQUEST_NOT_FOUND)


def _create_active_license(
    db: Session,
    *,
    license_req: LicenseRequest,
    contract_template_version: str = "v1.0",
) -> License:
    starts_on = date.today()
    ends_on = _add_months(starts_on, license_req.terms.duration_months)
    lic = License(
        request_id=license_req.id,
        license_number=_generate_license_number(license_req.id),
        contract_template_version=contract_template_version,
        is_sample_contract=True,  # Pilotta örnek sözleşme (FSEK md. 52 — R7)
        starts_on=starts_on,
        ends_on=ends_on,
    )
    db.add(lic)
    db.flush()
    return lic


@router.post(
    "/api/license-requests",
    response_model=LicenseRequestResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Lisanslanabilir eser için yeni lisans talebi oluşturur (UC10 / SCRUM-50)",
)
def create_license_request(
    payload: LicenseRequestCreate,
    request: Request,
    licensee_user: User = Depends(require_roles(UserRole.LICENSEE)),
    db: Session = Depends(get_db),
) -> LicenseRequestResponse:
    work = db.scalar(
        select(Work)
        .where(Work.id == payload.work_id)
        .options(
            selectinload(Work.publisher),
            selectinload(Work.author_links).selectinload(WorkAuthor.author),
            selectinload(Work.terms_versions),
        )
        .execution_options(populate_existing=True)
    )
    if work is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Eser bulunamadı.")

    publisher_active = db.scalar(
        select(User.id).where(
            User.organization_id == work.publisher_org_id,
            User.role == UserRole.PUBLISHER_STAFF,
            User.is_active.is_(True),
        ).limit(1)
    )
    if work.status != WorkStatus.LICENSABLE or publisher_active is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu eser şu anda lisanslanabilir durumda değildir.",
        )

    approved_terms = next(
        (t for t in work.terms_versions if t.status == TermsStatus.APPROVED), None
    )
    if approved_terms is None or approved_terms.permission_level == PermissionLevel.UNAVAILABLE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Eserin onaylı ve lisanslamaya açık bir koşul sürümü bulunmamaktadır.",
        )

    # FR-4.6.3, BR-3: sonuçlanmamış ya da aktif talep varken yeni talep açılamaz
    open_request_id = db.scalar(
        select(LicenseRequest.id).where(
            LicenseRequest.work_id == work.id,
            LicenseRequest.licensee_user_id == licensee_user.id,
            LicenseRequest.status.not_in([RequestStatus.EXPIRED, RequestStatus.REJECTED]),
        ).limit(1)
    )
    if open_request_id is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_REQUEST_MESSAGE)

    # BFR-15: Ticari amaçlı talep, yalnızca akademik/ticari olmayan izinli eserde reddedilir
    if (
        payload.intended_use == IntendedUse.COMMERCIAL
        and approved_terms.permission_level == PermissionLevel.ACADEMIC_ONLY
    ):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Bu eser yalnızca akademik / ticari olmayan yapay zekâ eğitimine açıktır.",
        )

    license_req = LicenseRequest(
        work_id=work.id,
        terms_id=approved_terms.id,
        licensee_user_id=licensee_user.id,
        licensee_org_id=licensee_user.organization_id,
        intended_use=payload.intended_use,
        purpose_description=payload.purpose_description.strip(),
        status=RequestStatus.REQUESTED,
    )
    db.add(license_req)
    try:
        db.flush()
    except IntegrityError as exc:
        # Eşzamanlı iki talepte kısmi benzersiz indeks ikincisini durdurur (BR-3)
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_REQUEST_MESSAGE) from exc

    # Durum diyagramı: Talep Edildi --sistem doğrular--> Hak Sahipleri Onayı Bekleniyor
    transition_request_status(license_req, RequestStatus.AWAITING_APPROVAL)
    db.flush()

    record_audit(
        db,
        actor_user_id=licensee_user.id,
        action="license_request.created",
        entity_type="license_request",
        entity_id=license_req.id,
        new_value={
            "work_id": work.id,
            "terms_id": approved_terms.id,
            "intended_use": payload.intended_use.value,
            "status": license_req.status.value,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()

    # Tablo 35: eser başlığı, talep numarası ve talepler sayfasının bağlantısı (yazarlar ve yayınevi)
    app_url = ayarlar().uygulama_adresi
    recipients = [(link.author.email, f"{app_url}/author") for link in work.author_links]
    if work.publisher:
        recipients.append((work.publisher.corporate_email, f"{app_url}/publisher"))
    for to_email, page_url in recipients:
        send_transactional_email(
            to_email=to_email,
            subject=f"Yeni lisans talebi #{license_req.id}: {work.title}",
            body=(
                f"'{work.title}' eseri için #{license_req.id} numaralı yeni bir lisans talebi oluşturuldu. "
                "Talebi onaylayabilir ya da gerekçeyle reddedebilirsiniz.\n"
                f"Talepler sayfası: {page_url}"
            ),
        )

    loaded = _load_request(db, license_req.id)
    assert loaded is not None
    return _serialize_request(loaded)


@router.get(
    "/api/license-requests",
    response_model=list[LicenseRequestResponse],
    summary="Kullanıcının rolüne göre ilgili lisans taleplerini listeler (UC14 / BFR-20)",
)
def list_license_requests(
    req_status: RequestStatus | None = Query(default=None, alias="status"),
    # FR-4.8.1: Sistem Yöneticisine lisans talebi gösterilmez
    current_user: User = Depends(require_roles(UserRole.LICENSEE, UserRole.PUBLISHER_STAFF, UserRole.AUTHOR)),
    db: Session = Depends(get_db),
) -> list[LicenseRequestResponse]:
    stmt = select(LicenseRequest).options(
        selectinload(LicenseRequest.work).selectinload(Work.author_links),
        selectinload(LicenseRequest.terms),
        selectinload(LicenseRequest.approvals),
        selectinload(LicenseRequest.license).selectinload(License.usage_reports),
        selectinload(LicenseRequest.payments).selectinload(Payment.revenue_shares),
    )

    if current_user.role == UserRole.LICENSEE:
        stmt = stmt.where(LicenseRequest.licensee_user_id == current_user.id)
    elif current_user.role == UserRole.PUBLISHER_STAFF:
        stmt = stmt.join(Work, Work.id == LicenseRequest.work_id).where(
            Work.publisher_org_id == current_user.organization_id
        )
    elif current_user.role == UserRole.AUTHOR:
        stmt = stmt.join(WorkAuthor, WorkAuthor.work_id == LicenseRequest.work_id).where(
            WorkAuthor.author_id == current_user.id
        )

    if req_status is not None:
        stmt = stmt.where(LicenseRequest.status == req_status)

    items = list(
        db.scalars(
            stmt.order_by(LicenseRequest.created_at.desc()).execution_options(populate_existing=True)
        ).all()
    )
    return [_serialize_request(r) for r in items]


@router.get(
    "/api/license-requests/{request_id}",
    response_model=LicenseRequestResponse,
    summary="Lisans talebi ve varsa aktif lisans bilgisini döndürür (UC14)",
)
def get_license_request(
    request_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LicenseRequestResponse:
    license_req = _load_request(db, request_id)
    if license_req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lisans talebi bulunamadı.")
    _ensure_request_visible(license_req, current_user)
    return _serialize_request(license_req)


@router.post(
    "/api/license-requests/{request_id}/decision",
    response_model=LicenseRequestResponse,
    summary="Yazar veya Yayınevi lisans talebini onaylar veya reddeder (UC11 / SCRUM-50)",
)
def decide_license_request(
    request_id: int,
    payload: LicenseRequestDecisionInput,
    request: Request,
    current_user: User = Depends(require_roles(UserRole.AUTHOR, UserRole.PUBLISHER_STAFF)),
    db: Session = Depends(get_db),
) -> LicenseRequestResponse:
    license_req = _load_request(db, request_id, lock=True)
    if license_req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lisans talebi bulunamadı.")

    # Kullanıcının tarafını doğrula; hak sahibi olmayan talebin varlığını göremez (FR-4.8.4)
    _ensure_request_visible(license_req, current_user)
    party = ApprovalParty.AUTHOR if current_user.role == UserRole.AUTHOR else ApprovalParty.PUBLISHER

    if license_req.status != RequestStatus.AWAITING_APPROVAL:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=(
                "Bu talep değerlendirme aşamasında değildir "
                f"(mevcut durum: {REQUEST_STATUS_TR[license_req.status]})."
            ),
        )

    # BFR-18: Tekrarlı onay/ret kontrolü
    if any(a.user_id == current_user.id for a in license_req.approvals):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu lisans talebi için kararınızı zaten bildirdiniz.",
        )
    if party == ApprovalParty.PUBLISHER and any(
        a.party == ApprovalParty.PUBLISHER for a in license_req.approvals
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Yayınevi tarafı bu talep için kararını zaten bildirdi.",
        )

    old_status = license_req.status.value
    db.add(
        RequestApproval(
            request_id=license_req.id,
            party=party,
            user_id=current_user.id,
            decision=payload.decision,
            comment=payload.comment,
        )
    )
    db.flush()

    if payload.decision == RequestDecision.REJECTED:
        transition_request_status(license_req, RequestStatus.REJECTED)
        license_req.rejection_reason = payload.comment
    else:
        all_approvals = list(
            db.scalars(
                select(RequestApproval).where(
                    RequestApproval.request_id == license_req.id,
                    RequestApproval.decision == RequestDecision.APPROVED,
                )
            ).all()
        )
        publisher_approved = any(a.party == ApprovalParty.PUBLISHER for a in all_approvals)
        approved_author_ids = {a.user_id for a in all_approvals if a.party == ApprovalParty.AUTHOR}
        required_author_ids = {link.author_id for link in license_req.work.author_links}

        # BFR-17: Hem yayınevi hem tüm yazarlar onayladığında "approved" olur
        if publisher_approved and required_author_ids.issubset(approved_author_ids):
            transition_request_status(license_req, RequestStatus.APPROVED)

    record_audit(
        db,
        actor_user_id=current_user.id,
        action=f"license_request.{party.value}_{payload.decision.value}",
        entity_type="license_request",
        entity_id=license_req.id,
        old_value={"status": old_status},
        new_value={"status": license_req.status.value, "comment": payload.comment},
        ip_address=get_client_ip(request),
    )
    db.commit()

    # Tablo 35: onayda sözleşme bağlantısı, retta gerekçe
    title = license_req.work.title
    if license_req.status == RequestStatus.APPROVED:
        send_transactional_email(
            to_email=license_req.licensee_user.email,
            subject=f"Lisans talebiniz onaylandı: {title}",
            body=(
                f"'{title}' eseri için #{license_req.id} numaralı lisans talebiniz hak sahiplerince onaylandı.\n"
                # Tablo 35: sözleşmeyi kabul etme bağlantısı — ilgili talebin sözleşme penceresini açar
                f"Sözleşmeyi incelemek ve kabul etmek için: "
                f"{ayarlar().uygulama_adresi}/buyer?sozlesme={license_req.id}"
            ),
        )
    elif license_req.status == RequestStatus.REJECTED:
        send_transactional_email(
            to_email=license_req.licensee_user.email,
            subject=f"Lisans talebiniz reddedildi: {title}",
            body=(
                f"'{title}' eseri için #{license_req.id} numaralı lisans talebiniz reddedildi.\n"
                f"Ret gerekçesi: {license_req.rejection_reason or '-'}"
            ),
        )

    loaded = _load_request(db, license_req.id)
    assert loaded is not None
    return _serialize_request(loaded)


@router.post(
    "/api/license-requests/{request_id}/accept-contract",
    response_model=LicenseRequestResponse,
    summary="Lisans Alıcısı örnek sözleşmeyi kabul eder; ücretsizse aktif, ücretliyse ödeme bekleniyor olur (SCRUM-51)",
)
def accept_license_contract(
    request_id: int,
    payload: ContractAcceptRequest,
    request: Request,
    licensee_user: User = Depends(require_roles(UserRole.LICENSEE)),
    db: Session = Depends(get_db),
) -> LicenseRequestResponse:
    license_req = _load_request(db, request_id, lock=True)
    if license_req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lisans talebi bulunamadı.")
    if license_req.licensee_user_id != licensee_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=REQUEST_NOT_FOUND)

    old_status = license_req.status.value
    free_license: License | None = None
    fee = license_req.terms.fee_amount

    if fee == Decimal("0"):
        # karar_ve_kurallar.md: Ücretsiz lisansta ödeme kaydı açılmaz, doğrudan active olur
        transition_request_status(license_req, RequestStatus.ACTIVE)
        lic = free_license = _create_active_license(
            db,
            license_req=license_req,
            contract_template_version=payload.contract_template_version,
        )
        audit_new = {
            "status": license_req.status.value,
            "license_number": lic.license_number,
            "free_license": True,
        }
    else:
        transition_request_status(license_req, RequestStatus.AWAITING_PAYMENT)
        license_req.contract_accepted_at = datetime.now(timezone.utc)
        audit_new = {
            "status": license_req.status.value,
            "fee_amount": str(fee),
            "contract_template_version": payload.contract_template_version,
        }

    record_audit(
        db,
        actor_user_id=licensee_user.id,
        action="license_request.contract_accepted",
        entity_type="license_request",
        entity_id=license_req.id,
        old_value={"status": old_status},
        new_value=audit_new,
        ip_address=get_client_ip(request),
    )
    db.commit()

    if free_license is not None:
        _send_license_activated_email(licensee_user.email, license_req.work.title, free_license)

    loaded = _load_request(db, license_req.id)
    assert loaded is not None
    return _serialize_request(loaded)

IYZICO_ODEME_MESAJI = "Bu ortamda lisans bedeli iyzico test ödeme sayfasından ödenir."


def payable_breakdown(license_req: LicenseRequest) -> RevenueBreakdown:
    """Ödeme öncesi ortak kontroller (simülasyon /pay ve iyzico başlatma): talep "Ödeme Bekleniyor"
    olmalı (UC-12 A3), bedel 0'dan büyük olmalı ve pay dağılımı hesaplanabilmeli. Pay dağılımı
    karttan çekmeden önce hesaplanır: yapılandırma bozuksa (örn. yazar payları toplamı %100 değil)
    kart hiç çekilmez."""
    if license_req.status != RequestStatus.AWAITING_PAYMENT:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Bu talep ödeme beklemiyor.")
    amount = license_req.terms.fee_amount
    if amount <= Decimal("0"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ücretsiz lisanslar için ödeme işlemi yapılmaz.",
        )
    try:
        return calculate_revenue_shares(
            total_amount=amount,
            author_share_pct=license_req.terms.author_share_pct,
            publisher_share_pct=license_req.terms.publisher_share_pct,
            author_splits=[
                (link.author_id, link.split_percent) for link in license_req.work.author_links
            ],
        )
    except ValueError:
        logger.error("Gelir payı hesaplanamadı: talep %s", license_req.id)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Eserin pay dağılımı geçersiz olduğu için ödeme alınamıyor. Yayınevi ile iletişime geçin.",
        )


def record_payment_failure(
    db: Session,
    *,
    payment: Payment,
    reason: PaymentFailureReason,
    actor_user_id: int | None,
    ip_address: str | None,
) -> None:
    """FR-4.7.10: denemeyi 'başarısız' ödeme kaydı olarak saklar ve işlem geçmişine yazar; talebin
    durumu değişmez. Yeni ya da 'pending' bir ödeme kaydı alır; commit çağırana aittir."""
    payment.status = PaymentStatus.FAILED
    payment.failure_reason = reason
    payment.completed_at = datetime.now(timezone.utc)
    db.add(payment)
    db.flush()
    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="payment.failed",
        entity_type="payment",
        entity_id=payment.id,
        new_value={"request_id": payment.request_id, "amount": str(payment.amount), "failure_reason": reason.value},
        ip_address=ip_address,
    )


def finalize_payment_success(
    db: Session,
    *,
    license_req: LicenseRequest,
    payment: Payment,
    breakdown: RevenueBreakdown,
    actor_user_id: int | None,
    ip_address: str | None,
) -> License:
    """FR-4.7.6 / BFR-23: ödeme + gelir payları + lisans + "Aktif" durumu tek işlemde (commit çağırana ait).
    Yeni ya da 'pending' bir ödeme kaydı alır."""
    payment.status = PaymentStatus.SUCCEEDED
    payment.failure_reason = None
    payment.completed_at = datetime.now(timezone.utc)
    db.add(payment)
    db.flush()

    # Platform komisyonu (%15)
    db.add(
        RevenueShare(
            payment_id=payment.id,
            recipient_type=RecipientType.PLATFORM,
            recipient_user_id=None,
            recipient_org_id=None,
            share_percent=breakdown.platform_share_percent,
            amount=breakdown.platform_amount,
        )
    )
    # Yayınevi payı
    db.add(
        RevenueShare(
            payment_id=payment.id,
            recipient_type=RecipientType.PUBLISHER,
            recipient_user_id=None,
            recipient_org_id=license_req.work.publisher_org_id,
            share_percent=breakdown.publisher_share_percent,
            amount=breakdown.publisher_amount,
        )
    )
    # Yazar pay(lar)ı
    for alloc in breakdown.author_allocations:
        db.add(
            RevenueShare(
                payment_id=payment.id,
                recipient_type=RecipientType.AUTHOR,
                recipient_user_id=alloc.author_id,
                recipient_org_id=None,
                share_percent=alloc.effective_share_percent,
                amount=alloc.amount,
            )
        )

    old_status = license_req.status.value
    transition_request_status(license_req, RequestStatus.ACTIVE)
    lic = _create_active_license(db, license_req=license_req)

    record_audit(
        db,
        actor_user_id=actor_user_id,
        action="payment.succeeded",
        entity_type="payment",
        entity_id=payment.id,
        old_value={"request_status": old_status},
        new_value={
            "request_id": license_req.id,
            "request_status": license_req.status.value,
            "license_number": lic.license_number,
            "amount": str(payment.amount),
            "platform_commission": str(breakdown.platform_amount),
            "publisher_amount": str(breakdown.publisher_amount),
        },
        ip_address=ip_address,
    )
    return lic


@router.post(
    "/api/license-requests/{request_id}/pay",
    response_model=PaymentAttemptResponse,
    summary="Lisans bedelini ödeme adaptörü üzerinden öder, gelir paylaşımını ve lisansı tek ACID işlemde yazar (UC12 / SCRUM-90)",
)
def pay_license_request(
    request_id: int,
    payload: PaymentExecuteRequest,
    request: Request,
    licensee_user: User = Depends(require_roles(UserRole.LICENSEE)),
    db: Session = Depends(get_db),
) -> PaymentAttemptResponse:
    license_req = _load_request(db, request_id, lock=True)
    if license_req is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lisans talebi bulunamadı.")
    if license_req.licensee_user_id != licensee_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=REQUEST_NOT_FOUND)
    # BFR-24: İdempotency kontrolü — aynı anahtarla gelen ikinci istek tekrar işlenmez
    existing_payment = db.scalar(
        select(Payment)
        .where(Payment.idempotency_key == payload.idempotency_key)
        .options(selectinload(Payment.revenue_shares))
        .execution_options(populate_existing=True)
    )
    if existing_payment is not None:
        if existing_payment.request_id != license_req.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bu ödeme isteği başka bir lisans talebi için kullanılmıştır.",
            )
        return PaymentAttemptResponse(
            payment=PaymentResponse.model_validate(existing_payment),
            request_status=license_req.status,
            license=LicenseResponse.model_validate(license_req.license) if license_req.license else None,
            idempotent_replay=True,
        )
    if ayarlar().odeme_saglayici != "simulasyon":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=IYZICO_ODEME_MESAJI)

    breakdown = payable_breakdown(license_req)
    amount = license_req.terms.fee_amount

    adapter = get_payment_adapter()
    charge_result = adapter.charge(
        request_id=license_req.id,
        amount=amount,
        currency=license_req.terms.currency,
        idempotency_key=payload.idempotency_key,
        simulation_scenario=payload.simulation_scenario,
    )

    payment = Payment(
        request_id=license_req.id,
        amount=amount,
        currency=license_req.terms.currency,
        provider=PaymentProvider.INTERNAL_SIMULATION,
        provider_reference=charge_result.provider_reference,
        idempotency_key=payload.idempotency_key,
    )
    ip = get_client_ip(request)
    if not charge_result.succeeded:
        reason = charge_result.failure_reason or PaymentFailureReason.PROVIDER_ERROR
        record_payment_failure(db, payment=payment, reason=reason, actor_user_id=licensee_user.id, ip_address=ip)
        db.commit()
        db.refresh(payment)
        return PaymentAttemptResponse(
            payment=PaymentResponse.model_validate(payment),
            request_status=license_req.status,
            license=None,
            idempotent_replay=False,
            # UC-12 A2: "Ödeme alınamadı" mesajı sağlayıcının gerekçesiyle
            error_message=f"Ödeme alınamadı. {charge_result.error_message or ''}".strip(),
        )

    try:
        lic = finalize_payment_success(
            db, license_req=license_req, payment=payment, breakdown=breakdown,
            actor_user_id=licensee_user.id, ip_address=ip,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    reloaded_payment = db.scalar(
        select(Payment)
        .where(Payment.id == payment.id)
        .options(selectinload(Payment.revenue_shares))
        .execution_options(populate_existing=True)
    )
    assert reloaded_payment is not None

    _send_license_activated_email(licensee_user.email, license_req.work.title, lic)

    return PaymentAttemptResponse(
        payment=PaymentResponse.model_validate(reloaded_payment),
        request_status=license_req.status,
        license=LicenseResponse.model_validate(lic),
        idempotent_replay=False,
    )


@router.get(
    "/api/revenue-shares",
    response_model=RevenueSummaryResponse,
    summary="Yazar veya Yayınevi kendi gelir paylarını görüntüler (UC13 / SCRUM-91)",
)
def list_revenue_shares(
    # FR-4.7.12: Sistem Yöneticisine gelir payı gösterilmez
    current_user: User = Depends(require_roles(UserRole.AUTHOR, UserRole.PUBLISHER_STAFF)),
    db: Session = Depends(get_db),
) -> RevenueSummaryResponse:
    stmt = (
        select(RevenueShare)
        .options(
            selectinload(RevenueShare.payment)
            .selectinload(Payment.request)
            .selectinload(LicenseRequest.work)
        )
        .order_by(RevenueShare.created_at.desc())
    )

    if current_user.role == UserRole.AUTHOR:
        stmt = stmt.where(
            RevenueShare.recipient_type == RecipientType.AUTHOR,
            RevenueShare.recipient_user_id == current_user.id,
        )
    elif current_user.role == UserRole.PUBLISHER_STAFF:
        stmt = stmt.where(
            RevenueShare.recipient_type == RecipientType.PUBLISHER,
            RevenueShare.recipient_org_id == current_user.organization_id,
        )

    rows = list(db.scalars(stmt).all())
    total = sum((r.amount for r in rows), Decimal("0.00"))
    return RevenueSummaryResponse(
        total_amount=total,
        count=len(rows),
        items=[_serialize_revenue_share(r) for r in rows],
    )


def _serialize_revenue_share(share: RevenueShare) -> RevenueShareResponse:
    item = RevenueShareResponse.model_validate(share)
    work = share.payment.request.work
    item.work_id = work.id
    item.work_title = work.title
    item.fee_amount = share.payment.amount
    return item


PAYMENT_TIMEOUT_DAYS = 7  # BR-12


@dataclass(frozen=True)
class DailyJobResult:
    expired_count: int
    reminded_count: int
    payment_timeout_count: int
    iyzico_settled_count: int = 0


def process_license_expirations(
    db: Session,
    *,
    as_of_date: date | None = None,
    now: datetime | None = None,
    reminder_days: int = 30,
    actor_user_id: int | None = None,
    ip_address: str | None = None,
) -> DailyJobResult:
    """Günlük görev (FR-4.8.3):
    1. Bitiş tarihi geçmiş aktif lisansları "Süresi Doldu" yapar ve alıcıya bildirir.
    2. Sözleşme kabulünden 7 gün geçmiş "Ödeme Bekleniyor" talepleri "Süresi Doldu" yapar (BR-12).
    3. Bitişine 30 gün kalan aktif lisanslar için alıcıya bir kez hatırlatma gönderir.
    Önce bekleyen iyzico ödemeleri her biri kendi işleminde sonuçlandırılır; 1-3 tek veritabanı
    işleminde yazılır; e-postalar commit sonrasında gönderilir.
    """
    now = now or datetime.now(timezone.utc)
    # Ödeme zaman aşımından ÖNCE: geri dönüşü kaybolmuş iyzico ödemeleri sonuçlandırılır; aksi hâlde
    # parası alınmış bir talep "Süresi Doldu" yapılabilirdi. (Döngüsel içe aktarmayı önlemek için burada.)
    from app.routers.payments_iyzico import PENDING_STALE_AFTER, reconcile_pending_iyzico_payments

    iyzico_settled = reconcile_pending_iyzico_payments(db, now=now)
    today = as_of_date or now.astimezone(ISTANBUL).date()
    reminder_cutoff = today + timedelta(days=reminder_days)
    payment_deadline = now - timedelta(days=PAYMENT_TIMEOUT_DAYS)
    app_url = ayarlar().uygulama_adresi

    expired_count = reminded_count = timeout_count = 0
    emails_to_send: list[tuple[str, str, str]] = []

    active_requests = db.scalars(
        select(LicenseRequest)
        .where(LicenseRequest.status == RequestStatus.ACTIVE)
        .options(
            selectinload(LicenseRequest.license),
            selectinload(LicenseRequest.licensee_user),
            selectinload(LicenseRequest.work),
        )
        .with_for_update(of=LicenseRequest)
        .execution_options(populate_existing=True)
    ).all()

    for req in active_requests:
        lic = req.license
        if lic is None:
            continue
        if lic.ends_on < today:
            transition_request_status(req, RequestStatus.EXPIRED)
            record_audit(
                db,
                actor_user_id=actor_user_id,
                action="license.expired",
                entity_type="license_request",
                entity_id=req.id,
                old_value={"status": RequestStatus.ACTIVE.value},
                new_value={"status": RequestStatus.EXPIRED.value, "ends_on": str(lic.ends_on)},
                ip_address=ip_address,
            )
            expired_count += 1
            emails_to_send.append(
                (
                    req.licensee_user.email,
                    f"Lisans süresi doldu: {req.work.title}",
                    f"'{req.work.title}' eseri için {lic.license_number} numaralı lisansınızın süresi "
                    f"{format_date_tr(lic.ends_on)} tarihinde dolmuştur. Lisanslar otomatik yenilenmez; "
                    f"kullanıma devam etmek için yeni talep açabilirsiniz.\nTaleplerim: {app_url}/buyer",
                )
            )
        elif lic.ends_on <= reminder_cutoff and lic.expiry_reminder_sent_at is None:
            lic.expiry_reminder_sent_at = now
            reminded_count += 1
            emails_to_send.append(
                (
                    req.licensee_user.email,
                    f"Lisans bitiş hatırlatması: {req.work.title}",
                    f"'{req.work.title}' eseri için {lic.license_number} numaralı lisansınız "
                    f"{format_date_tr(lic.ends_on)} tarihinde sona erecektir.\nTaleplerim: {app_url}/buyer",
                )
            )

    overdue_payments = db.scalars(
        select(LicenseRequest)
        .where(
            LicenseRequest.status == RequestStatus.AWAITING_PAYMENT,
            LicenseRequest.contract_accepted_at.is_not(None),
            LicenseRequest.contract_accepted_at < payment_deadline,
            # Alıcı şu an iyzico sayfasındaysa (token süresi dolmadı) talep kapatılmaz; ertesi gün
            # kural uygulanır. İncelemedeki ya da süresi dolmuş bekleyen ödeme kuralı DURDURMAZ (BR-12).
            ~exists().where(
                Payment.request_id == LicenseRequest.id,
                Payment.status == PaymentStatus.PENDING,
                Payment.review_flagged_at.is_(None),
                Payment.created_at > now - PENDING_STALE_AFTER,
            ),
        )
        .options(
            selectinload(LicenseRequest.licensee_user),
            selectinload(LicenseRequest.work),
            selectinload(LicenseRequest.payments),
        )
        .with_for_update(of=LicenseRequest)
        .execution_options(populate_existing=True)
    ).all()

    for req in overdue_payments:
        unresolved = [p.id for p in req.payments if p.status == PaymentStatus.PENDING]
        if unresolved:
            # Para çekilmiş olabilir: ödeme elle sonuçlandırılmalı (çekildiyse iade)
            logger.critical(
                "Talep %s 7 gün kuralıyla Süresi Doldu; sonuçlanmamış ödeme(ler) %s — iyzico panelinden "
                "kontrol edin, scripts/iyzico_odeme_sonuclandir.py ile sonuçlandırın (çekildiyse iade)",
                req.id, unresolved,
            )
        transition_request_status(req, RequestStatus.EXPIRED)
        record_audit(
            db,
            actor_user_id=actor_user_id,
            action="license_request.payment_timeout",
            entity_type="license_request",
            entity_id=req.id,
            old_value={"status": RequestStatus.AWAITING_PAYMENT.value},
            new_value={"status": RequestStatus.EXPIRED.value, "reason": "7 gün içinde ödeme yapılmadı"},
            ip_address=ip_address,
        )
        timeout_count += 1
        emails_to_send.append(
            (
                req.licensee_user.email,
                f"Ödeme süresi doldu: {req.work.title}",
                f"'{req.work.title}' eseri için lisans talebinizin ödemesi sözleşme kabulünden itibaren "
                f"{PAYMENT_TIMEOUT_DAYS} gün içinde yapılmadığından talep kapatıldı. "
                + ("Kartınızdan tutar çekildiyse iade edilir. " if unresolved else "")
                + f"Yeniden lisans almak için yeni talep açabilirsiniz.\nTaleplerim: {app_url}/buyer",
            )
        )

    db.commit()

    for to_email, subject, body in emails_to_send:
        send_transactional_email(to_email=to_email, subject=subject, body=body)

    return DailyJobResult(
        expired_count=expired_count, reminded_count=reminded_count, payment_timeout_count=timeout_count,
        iyzico_settled_count=iyzico_settled,
    )
