"""Kimlik ve yetkilendirme uç noktaları (SCRUM-36: BFR-01, BFR-02, BFR-03, BFR-04)."""
from datetime import datetime, timezone
import hashlib

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.core.audit import get_client_ip, record_audit
from app.core.email import send_transactional_email
from app.core.security import (
    create_access_token,
    generate_author_code,
    hash_password,
    login_rate_limiter,
    verify_password,
)
from app.database import get_db
from app.models.catalog import Work, WorkAuthor
from app.config import ayarlar
from app.models.enums import InvitationStatus, OrganizationType, UserRole
from app.models.identity import Invitation, Organization, User
from app.schemas.auth import (
    InvitationInfoResponse,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)

router = APIRouter(prefix="/api/auth", tags=["Kimlik ve Yetkilendirme"])

ROLE_LABELS_TR: dict[UserRole, str] = {
    UserRole.PUBLISHER_STAFF: "Yayınevi Yetkilisi",
    UserRole.AUTHOR: "Yazar",
    UserRole.LICENSEE: "Lisans Alıcısı",
    UserRole.ADMIN: "Sistem Yöneticisi",
}
INVALID_INVITATION_MESSAGE = "Davet bulunamadı, süresi doldu ya da daha önce kullanıldı."
INVITATION_EMAIL_MISMATCH_MESSAGE = (
    "Bu davet kodu yalnızca davetin gönderildiği e-posta adresiyle kullanılabilir."
)
SUSPENDED_LOGIN_MESSAGE = "Hesabınız askıya alınmıştır. Ayrıntı için destek adresine yazın."


def _hash_invitation_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.strip().encode("utf-8")).hexdigest()


def _find_usable_invitation(db: Session, raw_token: str, now: datetime) -> Invitation:
    """Bekleyen ve süresi dolmamış daveti döndürür; değilse A2 hatası (FR-4.1.9, BR-11)."""
    invitation = db.scalar(
        select(Invitation)
        .where(Invitation.token_hash == _hash_invitation_token(raw_token))
        .options(selectinload(Invitation.work).selectinload(Work.publisher))
    )
    if (
        invitation is None
        or invitation.status != InvitationStatus.PENDING
        or _as_utc(invitation.expires_at) < now
    ):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=INVALID_INVITATION_MESSAGE)
    return invitation


def _as_utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


@router.get(
    "/invitations/{token}",
    response_model=InvitationInfoResponse,
    summary="Davet bağlantısındaki yayınevi, eser ve e-postayı gösterir (UC-01 A1)",
)
def get_invitation_info(token: str, db: Session = Depends(get_db)) -> InvitationInfoResponse:
    invitation = _find_usable_invitation(db, token, datetime.now(timezone.utc))
    return InvitationInfoResponse(
        email=invitation.email,
        work_title=invitation.work.title,
        publisher_name=invitation.work.publisher.name,
    )


def _unique_author_code(db: Session) -> str:
    for _ in range(10):
        code = generate_author_code()
        exists = db.scalar(select(User.id).where(User.author_code == code))
        if exists is None:
            return code
    raise RuntimeError("Benzersiz yazar kodu üretilemedi.")


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Yeni kullanıcı hesabı oluşturur (UC1)",
)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    normalized_email = payload.email.strip().lower()
    existing_user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if existing_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bu e-posta adresi ile kayıtlı bir hesap zaten mevcut.",
        )

    now = datetime.now(timezone.utc)
    org: Organization | None = None

    # Davet kodu hesap açılmadan önce doğrulanır (FR-4.1.9, A2): hatada hesap açılmaz.
    invitation: Invitation | None = None
    if payload.invitation_token and payload.invitation_token.strip():
        if payload.role != UserRole.AUTHOR:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Davet kodu yalnızca Yazar kaydında kullanılabilir.",
            )
        invitation = _find_usable_invitation(db, payload.invitation_token, now)
        if invitation.email.lower() != normalized_email:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=INVITATION_EMAIL_MISMATCH_MESSAGE,
            )

    if payload.organization is not None:
        existing_org = db.scalar(
            select(Organization).where(
                Organization.tax_or_mersis_no == payload.organization.tax_or_mersis_no.strip()
            )
        )
        if existing_org is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Bu vergi/MERSİS numarası ile kayıtlı bir kurum zaten mevcut.",
            )

        org_type = (
            OrganizationType.PUBLISHER
            if payload.role == UserRole.PUBLISHER_STAFF
            else OrganizationType.LICENSEE
        )
        # FR-4.1.6: Bütün hesaplar kayıt anında aktif açılır; yönetici onayı beklenmez.
        org = Organization(
            type=org_type,
            name=payload.organization.name.strip(),
            tax_or_mersis_no=payload.organization.tax_or_mersis_no.strip(),
            corporate_email=payload.organization.corporate_email.strip().lower(),
        )
        db.add(org)
        db.flush()

    author_code = _unique_author_code(db) if payload.role == UserRole.AUTHOR else None

    user = User(
        email=normalized_email,
        password_hash=hash_password(payload.password),
        first_name=payload.first_name.strip(),
        last_name=payload.last_name.strip(),
        role=payload.role,
        organization_id=org.id if org else None,
        author_code=author_code,
        is_active=True,
        privacy_notice_accepted_at=now,
        pilot_consent_at=now if payload.pilot_consent_accepted else None,
    )
    db.add(user)
    db.flush()

    # FR-4.1.8: Geçerli davetle kayıt olan yazar davet edildiği esere davetteki pay oranıyla bağlanır.
    # A1: Aynı adrese gönderilmiş, süresi dolmamış diğer davetler de kabul edilir (BR-11: e-posta eşleşiyor).
    if invitation is not None:
        same_email_invites = db.scalars(
            select(Invitation).where(
                func.lower(Invitation.email) == normalized_email,
                Invitation.status == InvitationStatus.PENDING,
            )
        ).all()
        for inv in same_email_invites:
            if _as_utc(inv.expires_at) < now:
                continue
            inv.status = InvitationStatus.ACCEPTED
            inv.accepted_user_id = user.id
            if db.get(WorkAuthor, (inv.work_id, user.id)) is None:
                db.add(WorkAuthor(work_id=inv.work_id, author_id=user.id, split_percent=inv.split_percent))
            record_audit(
                db,
                actor_user_id=user.id,
                action="invitation.accepted",
                entity_type="invitation",
                entity_id=inv.id,
                old_value={"status": InvitationStatus.PENDING.value},
                new_value={"status": InvitationStatus.ACCEPTED.value, "work_id": inv.work_id},
                ip_address=get_client_ip(request),
            )

    record_audit(
        db,
        actor_user_id=user.id,
        action="user.registered",
        entity_type="user",
        entity_id=user.id,
        new_value={
            "role": user.role.value,
            "organization_id": user.organization_id,
            "pilot_consent": payload.pilot_consent_accepted,
        },
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)

    send_transactional_email(
        to_email=user.email,
        subject="EserLisans hesabınız oluşturuldu",
        body=(
            f"Merhaba {user.first_name},\n\n"
            f"EserLisans hesabınız {ROLE_LABELS_TR[user.role]} rolüyle oluşturuldu.\n"
            + (f"Yazar ID'niz: {user.author_code}\n" if user.author_code else "")
            + f"Giriş sayfası: {ayarlar().uygulama_adresi}/login"
        ),
    )
    return user


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="E-posta ve şifre ile giriş yapar, JWT döndürür (UC2)",
)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> TokenResponse:
    normalized_email = payload.email.strip().lower()
    client_ip = get_client_ip(request) or "unknown"
    rate_key = f"{client_ip}:{normalized_email}"

    if login_rate_limiter.is_limited(rate_key):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Çok fazla başarısız giriş denemesi. Lütfen birkaç dakika sonra tekrar deneyin.",
        )

    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if (
        user is None
        or user.deleted_at is not None
        or not verify_password(payload.password, user.password_hash)
    ):
        login_rate_limiter.record_failure(rate_key)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="E-posta veya şifre hatalı.",
        )

    # A3 / FR-4.1.12: Bilgiler doğru ama hesap askıda → belirteç verilmez.
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=SUSPENDED_LOGIN_MESSAGE)

    login_rate_limiter.reset(rate_key)
    token, expires_in = create_access_token(user.id, user.role.value)

    record_audit(
        db,
        actor_user_id=user.id,
        action="user.login",
        entity_type="user",
        entity_id=user.id,
        ip_address=get_client_ip(request),
    )
    db.commit()

    return TokenResponse(
        access_token=token,
        expires_in=expires_in,
        user=UserResponse.model_validate(user),
    )


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Giriş yapmış kullanıcının bilgilerini döndürür",
)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user