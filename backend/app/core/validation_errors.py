"""Doğrulama hatalarını Türkçe, alan bazlı mesajlara çevirir (FR-4.13.1, UI-3).

422 yanıt gövdesi:
    {"detail": "<ilk hata, ön yüzde tek satır>", "errors": [{"field": "fee_amount",
      "label": "Lisans bedeli", "message": "Lisans bedeli en fazla 2 ondalık basamak içerebilir."}]}
"""
from http import HTTPStatus
from typing import Any

from fastapi import Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

FIELD_LABELS: dict[str, str] = {
    "email": "E-posta",
    "password": "Şifre",
    "first_name": "Ad",
    "last_name": "Soyad",
    "role": "Kullanıcı rolü",
    "privacy_notice_accepted": "KVKK aydınlatma metni onayı",
    "pilot_consent_accepted": "Pilot onayı",
    "organization": "Kurum bilgileri",
    "name": "Yayınevi / Kurum adı",
    "tax_or_mersis_no": "Vergi / MERSİS No",
    "corporate_email": "Kurumsal e-posta",
    "invitation_token": "Davet kodu",
    "reason": "Gerekçe",
    "work_id": "Eser",
    "intended_use": "Kullanım amacı",
    "purpose_description": "Amaç açıklaması",
    "decision": "Karar",
    "comment": "Açıklama",
    "accepted": "Sözleşme onayı",
    "contract_template_version": "Sözleşme sürümü",
    "provider": "Ödeme sağlayıcısı",
    "idempotency_key": "İşlem anahtarı",
    "simulation_scenario": "Ödeme senaryosu",
    "usage_type": "Kullanım türü",
    "period_start": "Dönem başlangıcı",
    "period_end": "Dönem bitişi",
    "model_name": "Model adı",
    "description": "Açıklama",
    "declaration_accepted": "Beyan onayı",
    "author_code": "Yazar ID",
    "split_percent": "Yazar pay oranı",
    "permission_level": "İzin seviyesi",
    "fee_amount": "Lisans bedeli",
    "currency": "Para birimi",
    "duration_months": "Lisans süresi (ay)",
    "author_share_pct": "Yazar payı (%)",
    "publisher_share_pct": "Yayınevi payı (%)",
    "revision_note": "Revizyon notu",
    "isbn": "ISBN",
    "title": "Başlık",
    "publication_year": "Yayın yılı",
    "language_code": "Dil",
    "category": "Kategori",
    "authors": "Yazarlar",
    "terms": "Lisans koşulları",
    "proposed_author_share_pct": "Önerilen yazar payı",
    "proposed_fee_amount": "Önerilen lisans bedeli",
    "q": "Arama metni",
    "limit": "Sonuç sayısı",
    "status": "Durum",
}


def _field_of(loc: tuple[Any, ...]) -> str | None:
    """loc içinden son alan adını bulur ("body", liste sırası gibi parçaları atlar)."""
    for part in reversed(loc):
        if isinstance(part, str) and part not in {"body", "query", "path"}:
            return part
    return None


def _message(err: dict[str, Any], label: str) -> str:
    kind = err.get("type", "")
    ctx = err.get("ctx") or {}
    if kind == "missing":
        return f"{label} alanı zorunludur."
    if kind == "string_too_short":
        n = ctx.get("min_length")
        return f"{label} boş bırakılamaz." if n == 1 else f"{label} en az {n} karakter olmalıdır."
    if kind == "string_too_long":
        return f"{label} en fazla {ctx.get('max_length')} karakter olabilir."
    if kind in {"too_short", "too_long"}:
        return f"{label} için geçersiz sayıda öğe girildi."
    if kind == "greater_than_equal":
        return f"{label} en az {ctx.get('ge')} olmalıdır."
    if kind == "greater_than":
        return f"{label} {ctx.get('gt')} değerinden büyük olmalıdır."
    if kind == "less_than_equal":
        return f"{label} en fazla {ctx.get('le')} olabilir."
    if kind == "less_than":
        return f"{label} {ctx.get('lt')} değerinden küçük olmalıdır."
    if kind == "decimal_max_places":
        return f"{label} en fazla {ctx.get('decimal_places')} ondalık basamak içerebilir."
    if kind == "decimal_max_digits":
        return f"{label} çok büyük bir değer."
    if kind in {"int_parsing", "int_type", "int_from_float"}:
        return f"{label} tam sayı olmalıdır."
    if kind in {"decimal_parsing", "decimal_type", "float_parsing", "float_type"}:
        return f"{label} sayısal bir değer olmalıdır."
    if kind in {"bool_parsing", "bool_type"}:
        return f"{label} evet/hayır değeri olmalıdır."
    if kind in {"date_parsing", "date_from_datetime_parsing", "date_type"}:
        return f"{label} geçerli bir tarih olmalıdır (GG.AA.YYYY)."
    if kind in {"enum", "literal_error"}:
        return f"{label} için geçersiz bir seçim yapıldı."
    if kind in {"string_type", "dict_type", "list_type", "model_type", "model_attributes_type"}:
        return f"{label} biçimi geçersiz."
    if kind == "string_pattern_mismatch":
        return f"{label} biçimi geçersiz."
    if kind == "value_error":
        # Pydantic'in e-posta doğrulayıcısı ve bizim Türkçe ValueError mesajlarımız
        msg = str(ctx.get("error") or err.get("msg", ""))
        if "email" in msg.lower() and ("@" in msg or "address" in msg.lower()):
            return f"{label} için geçerli bir e-posta adresi girin."
        return msg.removeprefix("Value error, ") or f"{label} geçersiz."
    return f"{label} geçersiz."


def translate_errors(errors: list[dict[str, Any]]) -> list[dict[str, str | None]]:
    out: list[dict[str, str | None]] = []
    for err in errors:
        field = _field_of(tuple(err.get("loc", ())))
        label = FIELD_LABELS.get(field or "", "Gönderilen bilgi")
        out.append({"field": field, "label": label if field else None, "message": _message(err, label)})
    return out


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = translate_errors(list(exc.errors()))
    summary = errors[0]["message"] if errors else "Gönderilen bilgiler geçersiz."
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        content=jsonable_encoder({"detail": summary, "errors": errors}),
    )


# Çerçevenin kendi ürettiği İngilizce varsayılan metinler ("Not Found", "Method Not Allowed" …)
# kullanıcıya gitmesin (UI-3). Uygulamanın kendi Türkçe mesajlarına dokunulmaz.
DEFAULT_HTTP_MESSAGES_TR: dict[int, str] = {
    401: "Bu işlem için giriş yapmanız gerekir.",
    403: "Bu işlem için yetkiniz bulunmamaktadır.",
    404: "İstenen kayıt veya sayfa bulunamadı.",
    405: "Bu işlem bu adreste desteklenmiyor.",
    429: "Çok fazla istek gönderildi. Lütfen biraz sonra yeniden deneyin.",
}
GENERIC_HTTP_MESSAGE_TR = "İstek işlenemedi. Lütfen yeniden deneyin."


def _is_framework_default(status_code: int, detail: Any) -> bool:
    try:
        return detail == HTTPStatus(status_code).phrase
    except ValueError:
        return False


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    if _is_framework_default(exc.status_code, detail):
        detail = DEFAULT_HTTP_MESSAGES_TR.get(exc.status_code, GENERIC_HTTP_MESSAGE_TR)
    return JSONResponse(
        status_code=exc.status_code,
        content=jsonable_encoder({"detail": detail}),
        headers=getattr(exc, "headers", None),
    )
