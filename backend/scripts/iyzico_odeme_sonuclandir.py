"""İncelemedeki (ya da sonuçlanmamış) iyzico ödemesini elle sonuçlandırır. YALNIZCA işletme ekibi içindir;
yönetici paneline uç nokta olarak konmaz (BR-10: Sistem Yöneticisi ödeme/gelir verisini görmez).

Önce iyzico üye işyeri panelinden ödemenin gerçek durumuna bakın. Gerekçe zorunludur ve denetim
kaydına (audit_log, "payment.manual_resolution") yazılır; alıcıya e-posta gider.

Kullanım (Docker):
    docker compose exec backend python -m scripts.iyzico_odeme_sonuclandir 12 --sonuc basarili \\
        --gerekce "iyzico panelinde ödeme başarılı, imza uyuşmazlığı incelendi" --iyzico-odeme-no 39471190
    docker compose exec backend python -m scripts.iyzico_odeme_sonuclandir 12 --sonuc basarisiz \\
        --gerekce "Talep süresi dolmuştu, tutar iyzico panelinden iade edildi"

"basarili" yalnızca talep hâlâ "Ödeme Bekleniyor" ise yapılabilir (paylar + lisans + Aktif tek işlemde,
FR-4.7.6). Talep süresi dolduysa ödeme iade edilip "basarisiz" işaretlenir.
"""
import argparse
import logging
import sys

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.database import OturumFabrikasi
from app.models.enums import PaymentFailureReason, PaymentProvider, PaymentStatus
from app.models.payments import Payment
from app.routers.licensing import (
    _load_request,
    _send_license_activated_email,
    finalize_payment_success,
    payable_breakdown,
    record_payment_failure,
)
from app.routers.payments_iyzico import send_payment_failed_email

logger = logging.getLogger("eserlisans.iyzico_odeme_sonuclandir")
MIN_GEREKCE = 10


class SonuclandirmaHatasi(Exception):
    """Ödeme sonuçlandırılamadı; mesaj Türkçe ve kullanıcıya gösterilir."""


def resolve_payment(
    db: Session,
    payment_id: int,
    *,
    sonuc: str,
    gerekce: str,
    iyzico_odeme_no: str | None = None,
    neden: PaymentFailureReason = PaymentFailureReason.PROVIDER_ERROR,
) -> str:
    """Bekleyen iyzico ödemesini başarılı ya da başarısız yazar, denetim kaydı ekler, commit eder ve
    alıcıya e-posta gönderir. Hata durumunda hiçbir şey yazılmaz."""
    gerekce = gerekce.strip()
    if len(gerekce) < MIN_GEREKCE:
        raise SonuclandirmaHatasi(f"Gerekçe zorunludur (en az {MIN_GEREKCE} karakter).")
    if sonuc not in ("basarili", "basarisiz"):
        raise SonuclandirmaHatasi("Sonuç 'basarili' ya da 'basarisiz' olmalı.")

    payment = db.get(Payment, payment_id)
    if payment is None or payment.provider != PaymentProvider.IYZICO_SANDBOX:
        raise SonuclandirmaHatasi(f"iyzico ödemesi bulunamadı: {payment_id}")
    license_req = _load_request(db, payment.request_id, lock=True)
    db.refresh(payment)
    if payment.status != PaymentStatus.PENDING:
        raise SonuclandirmaHatasi(f"Ödeme {payment_id} zaten sonuçlanmış: {payment.status.value}")

    audit = {
        "request_id": license_req.id,
        "sonuc": sonuc,
        "gerekce": gerekce,
        "incelemedeydi": payment.review_flagged_at is not None,
        "iyzico_odeme_no": iyzico_odeme_no,
    }
    try:
        if sonuc == "basarili":
            try:
                breakdown = payable_breakdown(license_req)
            except HTTPException as exc:
                raise SonuclandirmaHatasi(
                    f"Lisans açılamaz: {exc.detail} Ödeme iyzico panelinden iade edilip 'basarisiz' işaretlenmeli."
                ) from exc
            if iyzico_odeme_no:
                payment.provider_reference = iyzico_odeme_no[:100]
            lic = finalize_payment_success(
                db, license_req=license_req, payment=payment, breakdown=breakdown,
                actor_user_id=None, ip_address=None,
            )
        else:
            if iyzico_odeme_no:
                payment.provider_reference = iyzico_odeme_no[:100]
            record_payment_failure(db, payment=payment, reason=neden, actor_user_id=None, ip_address=None)
            audit["neden"] = neden.value
        record_audit(
            db,
            actor_user_id=None,
            action="payment.manual_resolution",
            entity_type="payment",
            entity_id=payment.id,
            new_value=audit,
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    if sonuc == "basarili":
        _send_license_activated_email(license_req.licensee_user.email, license_req.work.title, lic)
        return f"Ödeme {payment_id} başarılı yazıldı; talep {license_req.id} Aktif, lisans {lic.license_number}."
    send_payment_failed_email(license_req, neden)
    return f"Ödeme {payment_id} başarısız yazıldı ({neden.value}); talep {license_req.id}: {license_req.status.value}."


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="İncelemedeki iyzico ödemesini elle sonuçlandırır.")
    parser.add_argument("odeme_no", type=int, help="payments.id")
    parser.add_argument("--sonuc", required=True, choices=["basarili", "basarisiz"])
    parser.add_argument("--gerekce", required=True, help=f"Zorunlu, en az {MIN_GEREKCE} karakter; denetim kaydına yazılır")
    parser.add_argument("--iyzico-odeme-no", help="iyzico paymentId (panelden)")
    parser.add_argument(
        "--neden", default=PaymentFailureReason.PROVIDER_ERROR.value,
        choices=[r.value for r in PaymentFailureReason], help="basarisiz için FR-4.7.10 nedeni",
    )
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    with OturumFabrikasi() as db:
        try:
            print(resolve_payment(
                db, args.odeme_no, sonuc=args.sonuc, gerekce=args.gerekce,
                iyzico_odeme_no=args.iyzico_odeme_no, neden=PaymentFailureReason(args.neden),
            ))
        except SonuclandirmaHatasi as exc:
            print(f"HATA: {exc}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
