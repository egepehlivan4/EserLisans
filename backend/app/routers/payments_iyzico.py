"""iyzico SANDBOX Checkout Form ile lisans bedeli ödemesi (UC-12; FR-4.7.5, 4.7.6, 4.7.10, 4.7.11).

Akış: başlat (initialize) → Lisans Alıcısı iyzico sayfasında kartını girer (kart bize hiç gelmez)
→ tarayıcı callbackUrl'e yalnızca token POST eder → retrieve ile sonuç iyzico'dan sorgulanır,
imza, tutar ve talep numarası doğrulanır → başarılıysa tek işlemde Aktif.

Geri dönüşe güvenilmez: callback yalnızca sorguyu tetikler; sonuç retrieve yanıtından okunur.
Yalnızca ODEME_SAGLAYICI=iyzico iken açıktır.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import logging
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.config import ayarlar
from app.core.audit import get_client_ip, record_audit
from app.database import get_db
from app.models.enums import PaymentFailureReason, PaymentProvider, PaymentStatus, UserRole
from app.models.identity import User
from app.models.licensing import LicenseRequest
from app.models.payments import Payment
from app.routers.licensing import (
    REQUEST_NOT_FOUND,
    _load_request,
    _send_license_activated_email,
    finalize_payment_success,
    payable_breakdown,
    record_payment_failure,
)
from app.schemas.licensing import LicenseResponse, PaymentAttemptResponse, PaymentResponse
from app.services import iyzico_client as iyz
from app.services.payment_service import FAILURE_MESSAGES

logger = logging.getLogger("eserlisans.iyzico")
router = APIRouter(tags=["Ödeme (iyzico sandbox)"])

# iyzico ödeme sayfası token'ı 1800 (sn) geçerli (örnek yanıt; birim belgede yok). Bu süreden sonra
# token ödenemez; ödenmemiş "bekleyen" kayıt kapatılabilir. Pay bırakmak için 35 dk.
PENDING_STALE_AFTER = timedelta(minutes=35)

# iyzico hata kodu → FR-4.7.10 nedeni (docs.iyzico.com test kartları ve hata kodları)
_ERROR_REASONS: dict[str, PaymentFailureReason] = {
    "10051": PaymentFailureReason.INSUFFICIENT_FUNDS,
    "10034": PaymentFailureReason.SUSPECTED_FRAUD,
    **{code: PaymentFailureReason.INVALID_CARD for code in ("10005", "10012", "10041", "10043", "10054", "10084", "12", "15")},
}

PENDING_EXISTS_MESSAGE = (
    "Bu talep için başlatılmış bir ödemenin sonucu doğrulanamadı. Birkaç dakika sonra yeniden deneyin; "
    "ödeme iki kez alınmaz."
)


def make_client() -> iyz.IyzicoClient:
    """Testler bu fonksiyonu taklit istemciyle değiştirir."""
    cfg = ayarlar()
    return iyz.IyzicoClient(cfg.iyzico_api_anahtari, cfg.iyzico_gizli_anahtar)


def _require_iyzico() -> None:
    if ayarlar().odeme_saglayici != "iyzico":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bu ortamda iyzico ödemesi kapalı.")


def _conversation_id(payment: Payment) -> str:
    return f"ODEME-{payment.id}"


def _basket_id(license_req: LicenseRequest) -> str:
    return f"TALEP-{license_req.id}"


def _is_iyzico_page(url: str) -> bool:
    """Yalnızca https, varsayılan port, *.iyzipay.com (açık yönlendirme yok; ön yüz de denetler)."""
    try:
        parts = urlsplit(url)
        return parts.scheme == "https" and parts.port is None and (parts.hostname or "").endswith(".iyzipay.com")
    except ValueError:
        return False


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# --- Sonucun iyzico'dan doğrulanması (callback, başlatma ve günlük görev ortak kullanır) ---------
@dataclass(frozen=True)
class SettleOutcome:
    kind: str  # "basarili" | "basarisiz" | "beklemede"
    reason: PaymentFailureReason | None = None


def _to_decimal(value: object) -> Decimal | None:
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None


def _verification_problems(resp: dict, payment: Payment, license_req: LicenseRequest, secret: str) -> list[str]:
    """Başarılı görünen yanıtın bizim kaydımızla birebir eşleşmesi gerekir."""
    problems = []
    if not iyz.retrieve_signature_ok(secret, resp):
        problems.append("imza")
    if resp.get("conversationId") != _conversation_id(payment):
        problems.append("conversationId")
    if resp.get("basketId") != _basket_id(license_req):
        problems.append("basketId (talep no)")
    if resp.get("token") != payment.provider_token:
        problems.append("token")
    if resp.get("currency") != payment.currency:
        problems.append("para birimi")
    if _to_decimal(resp.get("price")) != payment.amount or _to_decimal(resp.get("paidPrice")) != payment.amount:
        problems.append("tutar")
    if not resp.get("paymentId"):
        problems.append("paymentId")
    return problems


def _fail(
    db: Session, payment: Payment, reason: PaymentFailureReason, ip: str | None, resp: dict | None = None
) -> SettleOutcome:
    if resp and resp.get("paymentId"):
        payment.provider_reference = str(resp["paymentId"])[:100]
    record_payment_failure(
        db, payment=payment, reason=reason, actor_user_id=payment.request.licensee_user_id, ip_address=ip
    )
    db.commit()
    return SettleOutcome("basarisiz", reason)


def _failure_verified(resp: dict, payment: Payment, secret: str) -> bool:
    """İmzalı ret sonucu (status=success, paymentStatus=FAILURE) bu ödemeye mi ait?"""
    return (
        resp.get("status") == "success"
        and resp.get("paymentStatus") == "FAILURE"
        and iyz.retrieve_signature_ok(secret, resp)
        and resp.get("conversationId") == _conversation_id(payment)
        and resp.get("token") == payment.provider_token
    )


def _hold(
    db: Session, license_req: LicenseRequest, payment: Payment, ip: str | None, problems: list[str], message: str
) -> SettleOutcome:
    """Para çekilmiş olabilir ama lisans açılamıyor: kayıt BEKLEMEDE kalır (FAILED geri alınamaz ve
    ikinci ödemeye yol açar), denetim kaydı ve kritik günlük elle inceleme ister."""
    logger.critical("%s (ödeme %s, talep %s): %s", message, payment.id, license_req.id, ", ".join(problems))
    record_audit(
        db,
        actor_user_id=license_req.licensee_user_id,
        action="payment.verification_failed",
        entity_type="payment",
        entity_id=payment.id,
        new_value={"request_id": license_req.id, "problems": problems},
        ip_address=ip,
    )
    db.commit()
    return SettleOutcome("beklemede")


def settle_pending_payment(
    db: Session,
    license_req: LicenseRequest,
    payment: Payment,
    client: iyz.IyzicoClient,
    *,
    ip: str | None,
    now: datetime | None = None,
) -> SettleOutcome:
    """Bekleyen iyzico ödemesini retrieve ile sonuçlandırır. Çağıran talep satırını kilitlemiş olmalı.

    "Başarısız" (geri alınamaz) yalnızca iki durumda yazılır: iyzico bu ödemeye ait imzalı bir ret
    döndürdü, ya da token süresi doldu (sayfa artık ödenemez) ve ödeme alınmamış. Ödenmemiş ama hâlâ
    ödenebilir token, 3DS sürmekte, fraudStatus incelemede, doğrulanamayan yanıt ya da iyzico'ya
    ulaşılamaması: kayıt BEKLEMEDE kalır; başlatmada ve günlük görevde yeniden sorulur."""
    if payment.status == PaymentStatus.SUCCEEDED:
        return SettleOutcome("basarili")
    if payment.status == PaymentStatus.FAILED:
        return SettleOutcome("basarisiz", payment.failure_reason)
    stale = is_stale(payment, now)
    if not payment.provider_token:
        # initialize yanıtı hiç kaydedilemedi: ödeme sayfası açılmadı
        return _fail(db, payment, PaymentFailureReason.PROVIDER_ERROR, ip) if stale else SettleOutcome("beklemede")

    try:
        resp = client.retrieve(payment.provider_token, _conversation_id(payment))
    except iyz.IyzicoUnavailable:
        return SettleOutcome("beklemede")

    if resp.get("status") == "success" and resp.get("paymentStatus") == "SUCCESS":
        problems = _verification_problems(resp, payment, license_req, client.secret_key)
        if problems:
            return _hold(db, license_req, payment, ip, problems, "iyzico başarı yanıtı doğrulanamadı; ELLE İNCELEYİN")
        fraud = resp.get("fraudStatus")
        if fraud == -1:
            return _fail(db, payment, PaymentFailureReason.SUSPECTED_FRAUD, ip, resp)
        if fraud != 1:  # 0: iyzico incelemede; sonuç sonra sorulur
            logger.warning("iyzico fraudStatus=%s (ödeme %s): beklemede", fraud, payment.id)
            return SettleOutcome("beklemede")
        try:
            breakdown = payable_breakdown(license_req)
        except HTTPException as exc:
            return _hold(
                db, license_req, payment, ip, [str(exc.detail), f"paymentId={resp.get('paymentId')}"],
                "iyzico ödemesi alındı ama lisans açılamıyor; MANUEL İADE GEREKİR",
            )
        payment.provider_reference = str(resp["paymentId"])[:100]
        try:
            lic = finalize_payment_success(
                db, license_req=license_req, payment=payment, breakdown=breakdown,
                actor_user_id=license_req.licensee_user_id, ip_address=ip,
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        _send_license_activated_email(license_req.licensee_user.email, license_req.work.title, lic)
        return SettleOutcome("basarili")

    reason = _ERROR_REASONS.get(str(resp.get("errorCode") or ""), PaymentFailureReason.PROVIDER_ERROR)
    if _failure_verified(resp, payment, client.secret_key):
        return _fail(db, payment, reason, ip, resp)
    if stale:
        # Token süresi doldu, ödeme alınmadı: sayfa artık ödenemez
        return _fail(db, payment, reason, ip)
    return SettleOutcome("beklemede")


def _locked_request_and_payment(db: Session, payment_id: int, request_id: int) -> tuple[LicenseRequest, Payment]:
    license_req = _load_request(db, request_id, lock=True)
    payment = db.scalar(
        select(Payment).where(Payment.id == payment_id).execution_options(populate_existing=True)
    )
    assert license_req is not None and payment is not None
    return license_req, payment


def is_stale(payment: Payment, now: datetime | None = None) -> bool:
    now = _aware(now or datetime.now(timezone.utc))
    return _aware(payment.created_at) <= now - PENDING_STALE_AFTER


# --- Uç noktalar ---------------------------------------------------------------------------------
class IyzicoInitializeRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=64)


class IyzicoInitializeResponse(PaymentAttemptResponse):
    payment_page_url: str | None = None


class PaymentConfigResponse(BaseModel):
    saglayici: str


@router.get("/api/payments/config", response_model=PaymentConfigResponse, summary="Etkin ödeme sağlayıcısı")
def payment_config(_: User = Depends(get_current_user)) -> PaymentConfigResponse:
    return PaymentConfigResponse(saglayici=ayarlar().odeme_saglayici)


def _attempt_response(
    payment: Payment, license_req: LicenseRequest, *, url: str | None = None, replay: bool = False,
    error: str | None = None,
) -> IyzicoInitializeResponse:
    return IyzicoInitializeResponse(
        payment=PaymentResponse.model_validate(payment),
        request_status=license_req.status,
        license=LicenseResponse.model_validate(license_req.license) if license_req.license else None,
        idempotent_replay=replay,
        error_message=error,
        payment_page_url=url,
    )


@router.post(
    "/api/license-requests/{request_id}/payments/iyzico/initialize",
    response_model=IyzicoInitializeResponse,
    summary="iyzico sandbox ödeme sayfasını başlatır; kart bilgisi bize gelmez (UC-12, FR-4.7.5)",
)
def initialize_iyzico_payment(
    request_id: int,
    payload: IyzicoInitializeRequest,
    request: Request,
    licensee_user: User = Depends(require_roles(UserRole.LICENSEE)),
    db: Session = Depends(get_db),
) -> IyzicoInitializeResponse:
    _require_iyzico()
    ip = get_client_ip(request)
    license_req = _load_request(db, request_id, lock=True)
    if license_req is None or license_req.licensee_user_id != licensee_user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=REQUEST_NOT_FOUND)

    # FR-4.7.11: aynı anahtar yeni ödeme açmaz
    existing = db.scalar(select(Payment).where(Payment.idempotency_key == payload.idempotency_key))
    if existing is not None:
        if existing.request_id != license_req.id:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bu ödeme isteği başka bir lisans talebi için kullanılmıştır.",
            )
        pending_url = existing.provider_page_url if existing.status == PaymentStatus.PENDING else None
        return _attempt_response(existing, license_req, url=pending_url, replay=True)

    client = make_client()
    # Önceki bekleyen deneme ödenmiş olabilir: yeni sayfa açmadan önce iyzico'ya sorulur (çift tahsilat yok)
    for pending in db.scalars(
        select(Payment).where(Payment.request_id == license_req.id, Payment.status == PaymentStatus.PENDING)
    ).all():
        outcome = settle_pending_payment(db, license_req, pending, client, ip=ip)
        license_req, pending = _locked_request_and_payment(db, pending.id, license_req.id)
        if outcome.kind == "beklemede":
            if pending.provider_page_url and not is_stale(pending):
                # Alıcı iyzico sayfasını kapatmış olabilir: aynı sayfaya (aynı token) geri gönderilir
                return _attempt_response(pending, license_req, url=pending.provider_page_url, replay=True)
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=PENDING_EXISTS_MESSAGE)

    # 409: ödeme beklemiyor / ücretsiz / pay dağılımı geçersiz. Paylar sonuç doğrulanınca yeniden hesaplanır.
    payable_breakdown(license_req)

    payment = Payment(
        request_id=license_req.id,
        amount=license_req.terms.fee_amount,
        currency=license_req.terms.currency,
        status=PaymentStatus.PENDING,
        provider=PaymentProvider.IYZICO_SANDBOX,
        idempotency_key=payload.idempotency_key,
    )
    db.add(payment)
    db.flush()
    record_audit(
        db,
        actor_user_id=licensee_user.id,
        action="payment.initiated",
        entity_type="payment",
        entity_id=payment.id,
        new_value={"request_id": license_req.id, "amount": str(payment.amount), "provider": payment.provider.value},
        ip_address=ip,
    )
    db.commit()

    callback_url = f"{ayarlar().uygulama_adresi}/api/payments/iyzico/callback"
    conversation_id = _conversation_id(payment)
    try:
        resp = client.initialize(
            iyz.build_initialize_payload(
                conversation_id=conversation_id,
                basket_id=_basket_id(license_req),
                buyer_id=f"EL-ODEME-{payment.id}",  # kullanıcıya bağlanamayan, ödeme başına kimlik
                amount=payment.amount,
                currency=payment.currency,
                item_id=f"TERMS-{license_req.terms_id}",
                item_name=license_req.work.title,
                callback_url=callback_url,
            )
        )
    except iyz.IyzicoUnavailable:
        resp = {}

    page_url = str(resp.get("paymentPageUrl") or "")
    ok = (
        resp.get("status") == "success"
        and resp.get("token")
        and resp.get("conversationId") == conversation_id
        and iyz.initialize_signature_ok(client.secret_key, resp)
        and _is_iyzico_page(page_url)
    )
    license_req, payment = _locked_request_and_payment(db, payment.id, license_req.id)
    if payment.status != PaymentStatus.PENDING:
        return _attempt_response(payment, license_req, replay=True)
    if not ok:
        logger.error(
            "iyzico başlatılamadı (ödeme %s): status=%s errorCode=%s",
            payment.id, resp.get("status"), resp.get("errorCode"),
        )
        _fail(db, payment, PaymentFailureReason.PROVIDER_ERROR, ip)
        return _attempt_response(
            payment, license_req,
            error=f"Ödeme alınamadı. {FAILURE_MESSAGES[PaymentFailureReason.PROVIDER_ERROR]}",
        )

    payment.provider_token = str(resp["token"])[:64]
    payment.provider_page_url = page_url
    db.commit()
    return _attempt_response(payment, license_req, url=page_url)


def _result_url(outcome: SettleOutcome | None, request_id: int | None) -> str:
    params: dict[str, str] = {"odeme": outcome.kind if outcome else "basarisiz"}
    if request_id is not None:
        params["talep"] = str(request_id)
    if outcome and outcome.reason:
        params["neden"] = outcome.reason.value
    return f"{ayarlar().uygulama_adresi}/buyer?{urlencode(params)}"


@router.post(
    "/api/payments/iyzico/callback",
    summary="iyzico ödeme sayfasından tarayıcıyla dönüş (yalnızca token); sonuç retrieve ile doğrulanır",
)
def iyzico_callback(
    request: Request,
    token: str = Form(default=""),
    db: Session = Depends(get_db),
) -> RedirectResponse:
    """Oturum ya da çerez gerektirmez (tarayıcı iyzico'dan çapraz-site POST eder). Her durumda ön yüze
    303 ile döner; 500 göstermez. İkinci geri dönüş yeni ödeme oluşturmaz (FR-4.7.11)."""
    if ayarlar().odeme_saglayici != "iyzico" or not token:
        return RedirectResponse(_result_url(None, None), status_code=status.HTTP_303_SEE_OTHER)

    found = db.scalar(select(Payment).where(Payment.provider_token == token[:64]))
    if found is None:
        logger.warning("iyzico geri dönüşü: bilinmeyen token")
        return RedirectResponse(_result_url(None, None), status_code=status.HTTP_303_SEE_OTHER)

    try:
        license_req, payment = _locked_request_and_payment(db, found.id, found.request_id)
        outcome = settle_pending_payment(db, license_req, payment, make_client(), ip=get_client_ip(request))
    except Exception:
        db.rollback()
        logger.exception("iyzico geri dönüşü işlenemedi (ödeme %s)", found.id)
        outcome = SettleOutcome("beklemede")
    return RedirectResponse(_result_url(outcome, found.request_id), status_code=status.HTTP_303_SEE_OTHER)


def reconcile_pending_iyzico_payments(db: Session, *, now: datetime | None = None) -> int:
    """Günlük görev: geri dönüşü gelmemiş bekleyen iyzico ödemelerini retrieve ile sonuçlandırır.
    Ödenmişse Aktif olur; ödenmemiş ve token süresi geçmişse başarısız yazılır; aksi hâlde beklemede
    kalır. Her ödeme kendi işleminde; birinin hatası diğerlerini ve görevin geri kalanını durdurmaz.
    Sonuçlanan kayıt sayısını döndürür."""
    if ayarlar().odeme_saglayici != "iyzico":
        return 0
    pending_ids = db.execute(
        select(Payment.id, Payment.request_id).where(
            Payment.status == PaymentStatus.PENDING, Payment.provider == PaymentProvider.IYZICO_SANDBOX
        )
    ).all()
    if not pending_ids:
        return 0
    client = make_client()
    settled = 0
    for payment_id, request_id in pending_ids:
        try:
            license_req, payment = _locked_request_and_payment(db, payment_id, request_id)
            outcome = settle_pending_payment(db, license_req, payment, client, ip=None, now=now)
            db.commit()  # beklemede kalan için satır kilidini bırak
            settled += outcome.kind != "beklemede"
        except Exception:
            db.rollback()
            logger.exception("Bekleyen iyzico ödemesi sonuçlandırılamadı (ödeme %s)", payment_id)
    return settled
