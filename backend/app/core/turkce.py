"""Türkçe gösterim biçimleri (YER-2, YER-3): para "10.000,00 TL", tarih "GG.AA.YYYY"."""
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from app.models.enums import IntendedUse, PermissionLevel, RequestStatus, TermsStatus

ISTANBUL = ZoneInfo("Europe/Istanbul")


def format_decimal_tr(value: Decimal) -> str:
    """Decimal'i binlik ayırıcı nokta, ondalık ayırıcı virgülle iki basamaklı yazar: 1234.5 → 1.234,50."""
    quantized = Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    sign = "-" if quantized < 0 else ""
    integer_part, fraction = f"{abs(quantized):.2f}".split(".")
    groups = []
    while integer_part:
        groups.insert(0, integer_part[-3:])
        integer_part = integer_part[:-3]
    return f"{sign}{'.'.join(groups)},{fraction}"


def format_tl(value: Decimal) -> str:
    return f"{format_decimal_tr(value)} TL"


def format_date_tr(value: date | datetime | None) -> str:
    """Tarihi GG.AA.YYYY yazar; zaman damgalarını Türkiye saatine çevirir (DB-6)."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        if value.tzinfo is not None:
            value = value.astimezone(ISTANBUL)
        value = value.date()
    return value.strftime("%d.%m.%Y")


# Ekranda ve CSV'de gösterilen Türkçe adlar (isterler Ek A, Şekil 13)
REQUEST_STATUS_TR: dict[RequestStatus, str] = {
    RequestStatus.REQUESTED: "Talep Edildi",
    RequestStatus.AWAITING_APPROVAL: "Hak Sahipleri Onayı Bekleniyor",
    RequestStatus.APPROVED: "Onaylandı",
    RequestStatus.AWAITING_PAYMENT: "Ödeme Bekleniyor",
    RequestStatus.ACTIVE: "Aktif",
    RequestStatus.EXPIRED: "Süresi Doldu",
    RequestStatus.REJECTED: "Reddedildi",
}
# Ön yüzdeki etiketlerle aynı (frontend/src/utils/format.ts TERMS_STATUS_META)
TERMS_STATUS_TR: dict[TermsStatus, str] = {
    TermsStatus.PROPOSED: "Teklif Edildi",
    TermsStatus.REVISION_REQUESTED: "Revizyon İstendi",
    TermsStatus.APPROVED: "Onaylandı",
    TermsStatus.SUPERSEDED: "Eski Sürüm",
}
PERMISSION_LEVEL_TR: dict[PermissionLevel, str] = {
    PermissionLevel.ACADEMIC_ONLY: "Yalnızca akademik / ticari olmayan",
    PermissionLevel.COMMERCIAL_INCLUDED: "Ticari kullanım dahil",
    PermissionLevel.UNAVAILABLE: "Kullanılamaz",
}
INTENDED_USE_TR: dict[IntendedUse, str] = {
    IntendedUse.ACADEMIC_NONCOMMERCIAL: "Akademik / ticari olmayan",
    IntendedUse.COMMERCIAL: "Ticari",
}
