"""UI-3 / YER-1: kullanıcıya dönen hata mesajlarında İngilizce durum adı ya da teknik kod olmaz.

Kaynak taraması: app/ altındaki her HTTPException(detail=...) ve ValueError(...) mesajı
(şemalardaki ValueError'lar doğrulama hatası olarak kullanıcıya gider) ve bunların kullandığı
modül sabitleri incelenir. Durum adları ön yüzdeki etiketlerle birebir aynı olmalıdır.
"""
import ast
from enum import StrEnum
from pathlib import Path
import re
from types import SimpleNamespace

from fastapi import HTTPException
from fastapi.testclient import TestClient
import pytest

from app.core.turkce import REQUEST_STATUS_TR, TERMS_STATUS_TR
from app.models import enums
from app.models.enums import RequestStatus

APP_DIR = Path(__file__).resolve().parents[1] / "app"
FORMAT_TS = Path(__file__).resolve().parents[2] / "frontend" / "src" / "utils" / "format.ts"

# Bütün enum değerleri (ör. "awaiting_payment", "active", "proposed") İngilizce teknik adlardır
ENUM_VALUES = sorted(
    {
        member.value
        for obj in vars(enums).values()
        if isinstance(obj, type) and issubclass(obj, StrEnum) and obj is not StrEnum
        for member in obj
    }
)
ENUM_VALUE_RE = re.compile(r"\b(" + "|".join(map(re.escape, ENUM_VALUES)) + r")\b")
SNAKE_CASE_RE = re.compile(r"\b[a-z]+_[a-z0-9_]+\b")
TECHNICAL_WORDS_RE = re.compile(
    r"\b(token|bearer|idempotency|null|none|true|false|field|required|invalid|error)\b", re.IGNORECASE
)


def _module_constants(tree: ast.Module) -> dict[str, ast.expr]:
    consts: dict[str, ast.expr] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            consts[node.targets[0].id] = node.value
    return consts


def _message_parts(expr: ast.expr, consts: dict[str, ast.expr], leaks: list[str]) -> list[str]:
    """Mesaj ifadesinin sabit metin parçaları; `.value` ile ham enum basılırsa `leaks`e yazar."""
    if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
        return [expr.value]
    if isinstance(expr, ast.JoinedStr):
        parts: list[str] = []
        for piece in expr.values:
            if isinstance(piece, ast.FormattedValue):
                if isinstance(piece.value, ast.Attribute) and piece.value.attr == "value":
                    leaks.append(ast.unparse(piece.value))
            else:
                parts.extend(_message_parts(piece, consts, leaks))
        return parts
    if isinstance(expr, ast.IfExp):
        return _message_parts(expr.body, consts, leaks) + _message_parts(expr.orelse, consts, leaks)
    if isinstance(expr, ast.Name) and expr.id in consts:
        return _message_parts(consts[expr.id], consts, leaks)
    return []


def _collect_messages() -> list[tuple[str, str, list[str]]]:
    found: list[tuple[str, str, list[str]]] = []
    for path in sorted(APP_DIR.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        consts = _module_constants(tree)
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            if name == "HTTPException":
                exprs = [k.value for k in node.keywords if k.arg == "detail"]
            elif name == "ValueError":
                exprs = node.args[:1]
            else:
                continue
            for expr in exprs:
                leaks: list[str] = []
                text = "".join(_message_parts(expr, consts, leaks))
                found.append((f"{path.relative_to(APP_DIR.parent)}:{node.lineno}", text, leaks))
    return found


MESSAGES = _collect_messages()


def test_message_scan_finds_the_known_messages():
    # Tarama boş dönerse test hiçbir şeyi denetlemiyordur
    assert len(MESSAGES) >= 50
    texts = [t for _, t, _ in MESSAGES]
    assert "Bu talep ödeme beklemiyor." in texts


@pytest.mark.parametrize("where,text,leaks", MESSAGES, ids=[m[0] for m in MESSAGES])
def test_error_messages_have_no_english_status_or_technical_code(where: str, text: str, leaks: list[str]):
    assert not leaks, f"{where}: ham enum değeri mesaja basılıyor: {leaks}"
    assert not ENUM_VALUE_RE.search(text), f"{where}: İngilizce durum/enum adı: {text!r}"
    assert not SNAKE_CASE_RE.search(text), f"{where}: teknik alan adı: {text!r}"
    assert not TECHNICAL_WORDS_RE.search(text), f"{where}: teknik terim: {text!r}"


def _ts_labels(const_name: str) -> dict[str, str]:
    source = FORMAT_TS.read_text(encoding="utf-8")
    block = re.search(rf"export const {const_name}[^=]*=\s*\{{(.*?)\n\}};", source, re.S)
    assert block, const_name
    return dict(re.findall(r"(\w+): \{ label: '([^']+)'", block.group(1)))


@pytest.mark.skipif(not FORMAT_TS.exists(), reason="ön yüz kaynakları yok")
@pytest.mark.parametrize(
    "const_name,backend_labels",
    [("REQUEST_STATUS_META", REQUEST_STATUS_TR), ("TERMS_STATUS_META", TERMS_STATUS_TR)],
)
def test_status_labels_match_frontend(const_name: str, backend_labels: dict):
    assert _ts_labels(const_name) == {k.value: v for k, v in backend_labels.items()}


def test_request_status_labels_follow_spec():
    # İsterler Raporu v1.2, 4.6–4.8'deki durum adları
    assert REQUEST_STATUS_TR[RequestStatus.AWAITING_APPROVAL] == "Hak Sahipleri Onayı Bekleniyor"
    assert REQUEST_STATUS_TR[RequestStatus.AWAITING_PAYMENT] == "Ödeme Bekleniyor"
    assert REQUEST_STATUS_TR[RequestStatus.ACTIVE] == "Aktif"


def test_invalid_transition_message_uses_turkish_labels():
    from app.routers.licensing import transition_request_status

    req = SimpleNamespace(status=RequestStatus.AWAITING_PAYMENT)
    with pytest.raises(HTTPException) as exc:
        transition_request_status(req, RequestStatus.REQUESTED)
    assert exc.value.detail == "Talep “Ödeme Bekleniyor” durumundan “Talep Edildi” durumuna geçirilemez."


def test_framework_default_errors_are_turkish(client: TestClient):
    missing = client.get("/api/boyle-bir-uc-yok")
    assert missing.status_code == 404
    assert missing.json() == {"detail": "İstenen kayıt veya sayfa bulunamadı."}

    wrong_method = client.delete("/api/saglik")
    assert wrong_method.status_code == 405
    assert wrong_method.json() == {"detail": "Bu işlem bu adreste desteklenmiyor."}

    no_token = client.get("/api/works")
    assert no_token.status_code == 401
    assert no_token.json() == {"detail": "Bu işlem için giriş yapmanız gerekir."}
