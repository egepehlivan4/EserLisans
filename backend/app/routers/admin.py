"""Sistem Yöneticisi uç noktaları: hesap listesi, askıya alma ve yeniden açma (UC-03, FR-4.1.14–4.1.15).

Sistem Yöneticisi olağan işleyişe ve lisans işlemlerine karışmaz (BR-10); hesaplar kayıtla aktif açılır.
"""
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import require_roles
from app.config import ayarlar
from app.core.audit import get_client_ip, record_audit
from app.core.email import send_transactional_email
from app.database import get_db
from app.models.enums import UserRole
from app.models.identity import User
from app.schemas.auth import AccountListItem, AccountStatusChangeRequest

router = APIRouter(prefix="/api/admin", tags=["Sistem Yönetimi"])

SUSPEND_REASON_REQUIRED = "Askıya alma gerekçesi zorunludur."
REACTIVATE_REASON_REQUIRED = "Yeniden açma gerekçesi zorunludur."


def _to_list_item(user: User) -> AccountListItem:
    org = user.organization
    return AccountListItem(
        id=user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        email=user.email,
        role=user.role,
        organization_name=org.name if org else None,
        tax_or_mersis_no=org.tax_or_mersis_no if org else None,
        is_active=user.is_active,
    )


@router.get(
    "/accounts",
    response_model=list[AccountListItem],
    summary="Hesapları ad, e-posta, rol, kurum ve durumla listeler (UC-03 / FR-4.1.14)",
)
def list_accounts(
    _: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> list[AccountListItem]:
    users = db.scalars(
        select(User)
        .where(User.deleted_at.is_(None))
        .options(selectinload(User.organization))
        .order_by(User.created_at.desc(), User.id.desc())
    ).all()
    return [_to_list_item(u) for u in users]


def _change_account_status(
    *,
    db: Session,
    request: Request,
    admin_user: User,
    user_id: int,
    reason: str,
    activate: bool,
) -> AccountListItem:
    """Hesabı askıya alır ya da yeniden açar; gerekçeyi işlem geçmişine yazar ve e-posta gönderir."""
    clean_reason = reason.strip()
    if not clean_reason:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=REACTIVATE_REASON_REQUIRED if activate else SUSPEND_REASON_REQUIRED,
        )

    user = db.get(User, user_id)
    if user is None or user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Hesap bulunamadı.")
    if user.role == UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Sistem Yöneticisi hesabı bu ekrandan askıya alınamaz.",
        )
    if user.is_active == activate:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Hesap zaten aktif." if activate else "Hesap zaten askıya alınmış.",
        )

    user.is_active = activate
    record_audit(
        db,
        actor_user_id=admin_user.id,
        action="user.reactivated" if activate else "user.suspended",
        entity_type="user",
        entity_id=user.id,
        old_value={"is_active": not activate},
        new_value={"is_active": activate, "reason": clean_reason},
        ip_address=get_client_ip(request),
    )
    db.commit()
    db.refresh(user)

    action_text = "yeniden açıldı" if activate else "askıya alındı"
    send_transactional_email(
        to_email=user.email,
        subject=f"EserLisans hesabınız {action_text}",
        body=(
            f"Merhaba {user.first_name},\n\n"
            f"EserLisans hesabınız Sistem Yöneticisi tarafından {action_text}.\n"
            f"Gerekçe: {clean_reason}\n\n"
            f"Sorularınız için destek adresi: {ayarlar().destek_adresi}"
        ),
    )
    return _to_list_item(user)


@router.post(
    "/accounts/{user_id}/suspend",
    response_model=AccountListItem,
    summary="Sorunlu hesabı gerekçeyle askıya alır (UC-03 / FR-4.1.15)",
)
def suspend_account(
    user_id: int,
    payload: AccountStatusChangeRequest,
    request: Request,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> AccountListItem:
    return _change_account_status(
        db=db, request=request, admin_user=admin_user, user_id=user_id,
        reason=payload.reason, activate=False,
    )


@router.post(
    "/accounts/{user_id}/reactivate",
    response_model=AccountListItem,
    summary="Askıdaki hesabı gerekçeyle yeniden açar (UC-03 / FR-4.1.15)",
)
def reactivate_account(
    user_id: int,
    payload: AccountStatusChangeRequest,
    request: Request,
    admin_user: User = Depends(require_roles(UserRole.ADMIN)),
    db: Session = Depends(get_db),
) -> AccountListItem:
    return _change_account_status(
        db=db, request=request, admin_user=admin_user, user_id=user_id,
        reason=payload.reason, activate=True,
    )
