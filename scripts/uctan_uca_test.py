#!/usr/bin/env python3
"""EserLisans uçtan uca duman testi: çalışan docker compose sistemine (https://localhost) yalnızca API ile.

Kullanım (depo kökünden):
    python3 scripts/uctan_uca_test.py

- Her çalıştırma rastgele bir etiketle (RUN) yeni hesaplar, eserler ve ISBN'ler açar; mevcut veriyi
  silmez ve değiştirmez (yalnızca kendi açtığı bir hesabı askıya alır).
- E-postalar @example.com (IANA ayrılmış alan adı) kullanır; yine de testten önce backend'de SMTP
  kapalı olmalıdır (gerçek e-posta gönderilmesin).
- Ödeme adımı simülasyon modu ister (ODEME_SAGLAYICI=simulasyon).
- Yönetici girişi: E2E_ADMIN_EPOSTA / E2E_ADMIN_SIFRE ortam değişkenleri; yoksa kök .env'deki
  SEED_ADMIN_EMAIL / SEED_PASSWORD süreç içinde okunur. Şifre hiçbir yere yazdırılmaz.
- Adres: E2E_ADRES (varsayılan https://localhost). Kendinden imzalı sertifika kabul edilir.

Yalnızca standart kütüphane kullanır. Çıkış kodu: tüm kontroller geçerse 0, aksi hâlde 1.
"""
from __future__ import annotations

import json
import os
import random
import re
import secrets
import ssl
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

BASE = os.environ.get("E2E_ADRES", "https://localhost").rstrip("/")
ROOT = Path(__file__).resolve().parents[1]
RUN = secrets.token_hex(3).upper()  # bu çalıştırmanın etiketi; başlık, e-posta ve soyadlarda geçer
TAG = f"Zq{RUN}"  # aramada başka verilerle çakışmayan benzersiz parça
PASSWORD = f"E2e-Test-{RUN}!a"
SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE  # yerel kendinden imzalı sertifika


# --- HTTP ----------------------------------------------------------------------------------------

@dataclass
class Resp:
    status: int
    body: Any
    raw: bytes
    headers: dict[str, str]

    @property
    def detail(self) -> str:
        if isinstance(self.body, dict):
            d = self.body.get("detail")
            if isinstance(d, list):  # pydantic doğrulama hatası listesi
                return "; ".join(str(x.get("msg", x)) for x in d)
            return str(d) if d is not None else ""
        return ""


def call(method: str, path: str, token: str | None = None, body: Any = None) -> Resp:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Accept", "application/json")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, context=SSL_CTX, timeout=60) as r:
            status, raw, headers = r.status, r.read(), dict(r.headers)
    except urllib.error.HTTPError as e:
        status, raw, headers = e.code, e.read(), dict(e.headers)
    try:
        parsed = json.loads(raw.decode("utf-8")) if raw else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        parsed = None
    return Resp(status, parsed, raw, headers)


# --- Sonuç kaydı ---------------------------------------------------------------------------------

@dataclass
class Result:
    step: str
    name: str
    ok: bool
    note: str


@dataclass
class Report:
    results: list[Result] = field(default_factory=list)
    current: str = ""

    def section(self, title: str) -> None:
        self.current = title.split(".")[0]
        print(f"\n== {title}")

    def check(self, name: str, ok: bool, note: str = "") -> bool:
        self.results.append(Result(self.current, name, bool(ok), note))
        mark = "✓" if ok else "✗"
        print(f"  {mark} {name}" + (f"  — {note}" if note else ""))
        return bool(ok)


R = Report()


def expect(name: str, resp: Resp, status: int | tuple[int, ...], detail: str | None = None) -> bool:
    """Durum kodunu (ve istenirse hata metnini) denetler; sapmada gerçek yanıtı açıklamaya yazar."""
    wanted = status if isinstance(status, tuple) else (status,)
    ok = resp.status in wanted and (detail is None or resp.detail == detail)
    note = f"HTTP {resp.status}" + (f", detail={resp.detail!r}" if resp.detail else "")
    if not ok:
        note = f"beklenen HTTP {'/'.join(map(str, wanted))}" + (f" + {detail!r}" if detail else "") + f"; olan {note}"
    return R.check(name, ok, note)


# --- Yardımcılar ---------------------------------------------------------------------------------

def isbn13() -> str:
    """Rastgele geçerli ISBN-13 (979-8 öneki; gerçek bir esere denk gelme olasılığı çok düşük)."""
    body = "9798" + "".join(random.choice("0123456789") for _ in range(8))
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


def isbn10() -> str:
    body = "".join(random.choice("0123456789") for _ in range(9))
    check = (11 - sum(int(d) * (10 - i) for i, d in enumerate(body)) % 11) % 11
    return body + ("X" if check == 10 else str(check))


def isbn10_to_13(i10: str) -> str:
    body = "978" + i10[:9]
    total = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(body))
    return body + str((10 - total % 10) % 10)


def hyphenate13(i13: str) -> str:
    return f"{i13[:3]}-{i13[3]}-{i13[4:7]}-{i13[7:12]}-{i13[12]}"


def email(label: str) -> str:
    return f"e2e-{RUN.lower()}-{label}@example.com"


def register(label: str, role: str, first: str, last: str, *, org: bool = False, kvkk: bool = True) -> Resp:
    payload: dict[str, Any] = {
        "email": email(label), "password": PASSWORD, "first_name": first, "last_name": last,
        "role": role, "privacy_notice_accepted": kvkk, "pilot_consent_accepted": True,
    }
    if org:
        payload["organization"] = {
            "name": f"E2E Yayınevi {TAG}",
            "tax_or_mersis_no": "".join(random.choice("0123456789") for _ in range(10)),
            "corporate_email": email(f"{label}-kurum"),
        }
    return call("POST", "/api/auth/register", body=payload)


def login(addr: str, password: str) -> Resp:
    return call("POST", "/api/auth/login", body={"email": addr, "password": password})


def token_for(addr: str) -> str | None:
    r = login(addr, PASSWORD)
    return r.body.get("access_token") if r.status == 200 and isinstance(r.body, dict) else None


def admin_credentials() -> tuple[str | None, str | None]:
    addr, pw = os.environ.get("E2E_ADMIN_EPOSTA"), os.environ.get("E2E_ADMIN_SIFRE")
    if addr and pw:
        return addr, pw
    env_file = ROOT / ".env"
    values: dict[str, str] = {}
    if env_file.exists():
        # Yalnızca iki anahtar okunur; diğer satırlar (SMTP, iyzico...) işlenmez ve yazdırılmaz
        for line in env_file.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in ("SEED_ADMIN_EMAIL", "SEED_PASSWORD"):
                values[key.strip()] = value.strip().strip('"').strip("'")
    return addr or values.get("SEED_ADMIN_EMAIL", "admin@eserlisans.example"), pw or values.get("SEED_PASSWORD")


def work_payload(isbn: str, title: str | None, authors: list[dict], *, level: str = "commercial_included",
                 fee: str = "12000.00", author_pct: str = "70", publisher_pct: str = "30") -> dict:
    payload: dict[str, Any] = {
        "isbn": isbn, "authors": authors,
        "terms": {"permission_level": level, "fee_amount": fee, "duration_months": 12,
                  "author_share_pct": author_pct, "publisher_share_pct": publisher_pct},
    }
    if title is not None:
        payload["title"] = title
    return payload


def approve_terms(work: dict, tok: str) -> Resp:
    return call("POST", f"/api/works/{work['id']}/terms/{work['current_terms']['id']}/decision", tok,
                {"decision": "approved"})


def get_work(work_id: int, tok: str) -> dict:
    return call("GET", f"/api/works/{work_id}", tok).body or {}


def search(tok: str, **params: str) -> list[dict]:
    from urllib.parse import urlencode

    r = call("GET", "/api/works?" + urlencode({**params, "limit": 200}), tok)
    return r.body if r.status == 200 and isinstance(r.body, list) else []


def new_request(tok: str, work_id: int, use: str) -> Resp:
    return call("POST", "/api/license-requests", tok, {
        "work_id": work_id, "intended_use": use,
        "purpose_description": f"E2E {TAG} uçtan uca test amaçlı yapay zekâ eğitimi talebi.",
    })


def decide(tok: str, req_id: int, decision: str, comment: str | None = None) -> Resp:
    body: dict[str, Any] = {"decision": decision}
    if comment is not None:
        body["comment"] = comment
    return call("POST", f"/api/license-requests/{req_id}/decision", tok, body)


def pay(tok: str, req_id: int, scenario: str) -> Resp:
    return call("POST", f"/api/license-requests/{req_id}/pay", tok, {
        "idempotency_key": f"e2e-{RUN}-{req_id}-{scenario}-{secrets.token_hex(4)}",
        "simulation_scenario": scenario,
    })


def revenue_for(tok: str, work_id: int) -> Decimal:
    r = call("GET", "/api/revenue-shares", tok)
    items = r.body.get("items", []) if isinstance(r.body, dict) else []
    return sum((Decimal(str(i["amount"])) for i in items if i.get("work_id") == work_id), Decimal("0"))


def request_status(tok: str, req_id: int) -> str | None:
    r = call("GET", f"/api/license-requests/{req_id}", tok)
    return r.body.get("status") if r.status == 200 and isinstance(r.body, dict) else None


# --- Akış ----------------------------------------------------------------------------------------

def main() -> int:  # noqa: C901, PLR0915  (adım adım okunabilirlik için tek akış)
    print(f"EserLisans uçtan uca test — {BASE} — çalıştırma etiketi {RUN}")
    health = call("GET", "/api/saglik")
    if health.status != 200:
        print(f"Sistem yanıt vermiyor (GET /api/saglik → HTTP {health.status}); test durduruldu.")
        return 1

    # 1. Kayıt ------------------------------------------------------------------------------------
    R.section("1. Kayıt")
    expect("KVKK onayı olmadan kayıt reddedilir", register("kvkk", "licensee", "Kvkk", "Yok", kvkk=False), 422)
    pub = register("yayinevi", "publisher_staff", "Yayın", f"Evi{TAG}", org=True)
    expect("Yayınevi kaydı", pub, 201)
    a1 = register("yazar1", "author", "Ayşe", f"Yılmaz{TAG}")
    expect("Yazar 1 kaydı", a1, 201)
    a2 = register("yazar2", "author", "Mehmet", f"Çelik{TAG}")
    expect("Yazar 2 kaydı", a2, 201)
    # Alıcının adı "@" ile başlar: CSV'de formül korumasını sınamak için (adım 9)
    buyer = register("alici", "licensee", "@Emre", f"Alıcı{TAG}")
    expect("Alıcı kaydı", buyer, 201)
    # 2. alıcının adı "-" ile başlar: reddedilen talebi CSV'de "Lisans Alıcısı" hücresinde görünür (adım 9)
    buyer2 = register("alici2", "licensee", "-Deniz", f"İkinci{TAG}")
    victim = register("askiya", "licensee", "Askı", f"Hesap{TAG}")
    lock_acc = register("kilit", "licensee", "Kilit", f"Deneme{TAG}")
    R.check("Yardımcı hesaplar (2. alıcı, askıya alınacak, kilit) kaydı",
            all(x.status == 201 for x in (buyer2, victim, lock_acc)),
            ", ".join(f"HTTP {x.status}" for x in (buyer2, victim, lock_acc)))
    dup = call("POST", "/api/auth/register", body={
        "email": email("yazar1").upper(), "password": PASSWORD, "first_name": "Kopya", "last_name": "Hesap",
        "role": "author", "privacy_notice_accepted": True,
    })
    expect("Aynı e-posta büyük harfle tekrar kaydı reddedilir", dup, 409)
    for label, r in (("Yazar 1", a1), ("Yazar 2", a2)):
        code = (r.body or {}).get("author_code") or ""
        R.check(f"{label} Yazar ID biçimi YAZ-XXXXXXXX (8 büyük onaltılık)",
                bool(re.fullmatch(r"YAZ-[0-9A-F]{8}", code)), f"author_code={code!r}")

    if not all(x.status == 201 for x in (pub, a1, a2, buyer, buyer2)):
        print("\nTemel hesaplar açılamadı; sonraki adımlar çalıştırılamaz.")
        return summary()

    # 2. Giriş ------------------------------------------------------------------------------------
    R.section("2. Giriş")
    expect("Yanlış şifre", login(email("yayinevi"), "YanlisSifre-123"), 401, "E-posta veya şifre hatalı.")
    attempts = [login(email("kilit"), f"Yanlis-{i}-xyz") for i in range(10)]
    R.check("İlk 10 hatalı deneme 401", all(a.status == 401 for a in attempts),
            "durumlar=" + ",".join(str(a.status) for a in attempts))
    eleventh = login(email("kilit"), "Yanlis-11-xyz")
    expect("11. hatalı deneme 429", eleventh, 429)

    t_pub, t_a1, t_a2 = token_for(email("yayinevi")), token_for(email("yazar1")), token_for(email("yazar2"))
    t_buy, t_buy2 = token_for(email("alici")), token_for(email("alici2"))
    if not all((t_pub, t_a1, t_a2, t_buy, t_buy2)):
        R.check("Doğru şifreyle girişler", False, "en az bir hesap giriş yapamadı")
        return summary()
    R.check("Doğru şifreyle girişler", True, "5 hesap")
    a1_code, a2_code = a1.body["author_code"], a2.body["author_code"]

    # 3. Eser -------------------------------------------------------------------------------------
    R.section("3. Eser")
    i1 = isbn13()
    w1r = call("POST", "/api/works", t_pub, work_payload(
        hyphenate13(i1), f"{TAG} İSTANBUL Yapay Zekâ Derlemi", [{"author_code": a1_code, "split_percent": "100"}]))
    expect("Tireli ISBN-13 ile eser kaydı", w1r, 201)
    w1 = w1r.body or {}
    R.check("Tireli ISBN tiresiz saklanır", w1.get("isbn") == i1, f"saklanan={w1.get('isbn')!r}, beklenen={i1!r}")

    i10 = isbn10()
    w2r = call("POST", "/api/works", t_pub, work_payload(
        i10, f"{TAG} Akademik %50 indirim_derlem", [{"author_code": a1_code, "split_percent": "100"}],
        level="academic_only", fee="1000.00"))
    expect("ISBN-10 ile eser kaydı", w2r, 201)
    w2 = w2r.body or {}
    R.check("ISBN-10 → ISBN-13 dönüşümü", w2.get("isbn") == isbn10_to_13(i10),
            f"girilen={i10}, saklanan={w2.get('isbn')!r}, beklenen={isbn10_to_13(i10)!r}")

    expect("Aynı ISBN'in tekrar kaydı (tiresiz yazımla) 409", call("POST", "/api/works", t_pub, work_payload(
        i1, f"{TAG} Kopya", [{"author_code": a1_code, "split_percent": "100"}])), 409,
        "Bu ISBN numarası ile kayıtlı bir eser zaten mevcut.")

    i5 = isbn13()
    no_title = call("POST", "/api/works", t_pub, work_payload(i5, None, [{"author_code": a1_code, "split_percent": "100"}]))
    expect("Künye bulunamayınca başlıksız kayıt reddedilir", no_title, 422,
           "Künye dış servislerde bulunamadı; eser başlığını elle girmelisiniz.")
    w5r = call("POST", "/api/works", t_pub, work_payload(
        i5, f"{TAG} Elle Künye Onaysız Eser", [{"author_code": a1_code, "split_percent": "100"}]))
    expect("Elle künye girişiyle kayıt", w5r, 201)
    w5 = w5r.body or {}
    R.check("Elle girilen künyenin kaynağı 'manual'", w5.get("metadata_source") == "manual",
            f"metadata_source={w5.get('metadata_source')!r}")

    invited = email("davetli")
    w6r = call("POST", "/api/works", t_pub, work_payload(
        isbn13(), f"{TAG} Davetli Yazarlı Eser", [{"email": invited, "split_percent": "100"}]))
    expect("Kayıtlı olmayan yazara davetle eser kaydı", w6r, 201)
    w6 = w6r.body or {}
    R.check("Davet bekleyen yazar listede", any(i.get("email") == invited for i in w6.get("pending_invitations", [])),
            f"pending_invitations={[i.get('email') for i in w6.get('pending_invitations', [])]}")

    # Başlık "+" ile başlar: CSV'de formül korumasını sınamak için (adım 9)
    w3r = call("POST", "/api/works", t_pub, work_payload(
        isbn13(), f"+{TAG} Ortak Eser", [{"author_code": a1_code, "split_percent": "50"},
                                         {"author_code": a2_code, "split_percent": "50"}]))
    expect("Çok yazarlı eser (%50/%50) kaydı", w3r, 201)
    w3 = w3r.body or {}
    splits = sorted(str(Decimal(str(a.get("split_percent")))) for a in w3.get("authors", []))
    R.check("Çok yazarlı eserde paylar 50/50", splits == ["50.00", "50.00"], f"split_percent={splits}")

    # Başlık "=" ile başlar, bedel 0: ücretsiz lisans ve CSV formül koruması (adım 8, 9)
    w4r = call("POST", "/api/works", t_pub, work_payload(
        isbn13(), f"={TAG} Ücretsiz Eser", [{"author_code": a1_code, "split_percent": "100"}], fee="0.00"))
    expect("Bedeli 0 olan eser kaydı", w4r, 201)
    w4 = w4r.body or {}

    # 4. Yazar onayı --------------------------------------------------------------------------------
    R.section("4. Yazar onayı")
    rev = call("POST", f"/api/works/{w1['id']}/terms/{w1['current_terms']['id']}/decision", t_a1, {
        "decision": "revision_requested", "comment": "Yazar payı %75 olsun.", "proposed_author_share_pct": "75",
    })
    expect("Yazar revizyon ister", rev, 200)
    w1_now = get_work(w1["id"], t_pub)
    R.check("Revizyon sonrası koşul durumu 'revision_requested'",
            (w1_now.get("current_terms") or {}).get("status") == "revision_requested",
            f"durum={(w1_now.get('current_terms') or {}).get('status')!r}, eser={w1_now.get('status')!r}")
    resp_terms = call("POST", f"/api/works/{w1['id']}/terms", t_pub, {
        "permission_level": "commercial_included", "fee_amount": "12000.00", "duration_months": 12,
        "author_share_pct": "70", "publisher_share_pct": "30",
        "revision_note": "Pay %70'te kalıyor; bedel 12.000 TL.",
    })
    expect("Yayınevi yeni koşul sürümüyle yanıtlar", resp_terms, (200, 201))
    w1_v2 = get_work(w1["id"], t_pub)
    v2 = w1_v2.get("current_terms") or {}
    R.check("Yeni sürüm 2 ve 'proposed'", v2.get("version_no") == 2 and v2.get("status") == "proposed",
            f"version_no={v2.get('version_no')!r}, status={v2.get('status')!r}")
    expect("Yazar yeni sürümü onaylar", approve_terms(w1_v2, t_a1), 200)
    R.check("Eser lisanslanabilir", get_work(w1["id"], t_pub).get("status") == "licensable",
            f"durum={get_work(w1['id'], t_pub).get('status')!r}")

    for label, w in (("akademik eser", w2), ("ücretsiz eser", w4)):
        expect(f"Yazar onayı: {label}", approve_terms(w, t_a1), 200)
    expect("Ortak eser: 1. yazar onaylar", approve_terms(w3, t_a1), 200)
    R.check("Ortak eser tek yazar onayıyla lisanslanabilir olmaz",
            get_work(w3["id"], t_pub).get("status") == "pending_approval",
            f"durum={get_work(w3['id'], t_pub).get('status')!r}")
    expect("Ortak eser: 2. yazar onaylar", approve_terms(w3, t_a2), 200)
    R.check("Ortak eser iki onayla lisanslanabilir", get_work(w3["id"], t_pub).get("status") == "licensable",
            f"durum={get_work(w3['id'], t_pub).get('status')!r}")

    # 5. Arama (alıcı) ------------------------------------------------------------------------------
    R.section("5. Arama")
    ids = lambda rows: {w["id"] for w in rows}  # noqa: E731
    R.check("Başlığın bir kısmıyla", w1["id"] in ids(search(t_buy, q=f"{TAG} İSTANBUL Yapay")))
    R.check("Küçük harf + Türkçe: 'istanbul' → 'İSTANBUL'",
            w1["id"] in ids(search(t_buy, q=f"{TAG.lower()} istanbul")), f"q={TAG.lower()} istanbul")
    R.check("Büyük harfle: 'İSTANBUL YAPAY ZEKÂ'", w1["id"] in ids(search(t_buy, q=f"{TAG.upper()} İSTANBUL YAPAY ZEKÂ")))
    R.check("Yazar adıyla (author=)", w1["id"] in ids(search(t_buy, author=f"Ayşe Yılmaz{TAG}")))
    R.check("Yazar adıyla, küçük harf (q=)", w1["id"] in ids(search(t_buy, q=f"ayşe yılmaz{TAG.lower()}")))
    R.check("Tireli ISBN ile (isbn=)", ids(search(t_buy, isbn=hyphenate13(i1))) == {w1["id"]},
            f"isbn={hyphenate13(i1)}")
    R.check("Tireli ISBN ile (q=)", w1["id"] in ids(search(t_buy, q=hyphenate13(i1))))
    for ch in ("%", "_"):
        rows = search(t_buy, q=ch)
        literal = all(ch in (w.get("title", "") + " ".join(f"{a.get('first_name')} {a.get('last_name')}"
                                                          for a in w.get("authors", [])) + w.get("isbn", ""))
                      for w in rows)
        R.check(f"'{ch}' joker değil, düz karakter", literal and w2["id"] in ids(rows) and w1["id"] not in ids(rows),
                f"{len(rows)} sonuç; hepsinde '{ch}' var={literal}")
    mine = ids(search(t_buy, q=TAG))
    R.check("Onaysız (lisansa açık olmayan) eser listede yok", w5["id"] not in mine and w6["id"] not in mine,
            f"etiketle bulunanlar={sorted(mine)}; onaysız={w5['id']},{w6['id']}")

    # 6. Talep --------------------------------------------------------------------------------------
    R.section("6. Talep")
    expect("Ticari beyan + akademik izinli eser reddedilir", new_request(t_buy, w2["id"], "commercial"), 422,
           "Bu eser yalnızca akademik / ticari olmayan yapay zekâ eğitimine açıktır.")
    r1 = new_request(t_buy, w1["id"], "commercial")
    expect("Ticari talep (ticari izinli eser)", r1, 201)
    req1 = (r1.body or {}).get("id")
    expect("Aynı eser için ikinci açık talep reddedilir", new_request(t_buy, w1["id"], "commercial"), 409)

    # 7. Değerlendirme --------------------------------------------------------------------------------
    R.section("7. Değerlendirme")
    expect("Yayınevi onaylar", decide(t_pub, req1, "approved"), 200)
    R.check("Yayınevi onayı tek başına yetmez", request_status(t_buy, req1) == "awaiting_approval",
            f"durum={request_status(t_buy, req1)!r}")
    expect("Gerekçesiz ret reddedilir", decide(t_a1, req1, "rejected"), 422)
    expect("Boşluklu gerekçeyle ret reddedilir", decide(t_a1, req1, "rejected", "   "), 422)
    expect("Yazar onaylar", decide(t_a1, req1, "approved"), 200)
    R.check("Çift onayla 'approved'", request_status(t_buy, req1) == "approved", f"durum={request_status(t_buy, req1)!r}")
    rr = new_request(t_buy2, w2["id"], "academic_noncommercial")
    expect("Ret senaryosu için talep (2. alıcı, akademik eser)", rr, 201)
    rej_id = (rr.body or {}).get("id")
    expect("Gerekçeli ret", decide(t_a1, rej_id, "rejected", "Bu kullanım amacı eserle uyumlu değil."), 200)
    R.check("Talep 'rejected'", request_status(t_buy2, rej_id) == "rejected", f"durum={request_status(t_buy2, rej_id)!r}")

    # 8. Sözleşme ve ödeme ----------------------------------------------------------------------------
    R.section("8. Sözleşme ve ödeme (simülasyon)")
    cfg = call("GET", "/api/payments/config", t_buy).body or {}
    R.check("Ödeme modu simülasyon", cfg.get("saglayici") == "simulasyon", f"saglayici={cfg.get('saglayici')!r}")
    expect("Kutu işaretlenmeden sözleşme kabulü reddedilir",
           call("POST", f"/api/license-requests/{req1}/accept-contract", t_buy, {"accepted": False}), 422)
    acc = call("POST", f"/api/license-requests/{req1}/accept-contract", t_buy, {"accepted": True})
    expect("Sözleşme kabulü", acc, 200)
    R.check("Kabulden sonra 'awaiting_payment'", request_status(t_buy, req1) == "awaiting_payment",
            f"durum={request_status(t_buy, req1)!r}")
    failed = pay(t_buy, req1, "insufficient_funds")
    fb = failed.body or {}
    R.check("Reddedilen ödeme: 200 + failed", failed.status == 200 and (fb.get("payment") or {}).get("status") == "failed",
            f"HTTP {failed.status}, payment={(fb.get('payment') or {}).get('status')!r}, mesaj={fb.get('error_message')!r}")
    R.check("Reddedilen ödemede durum değişmez", request_status(t_buy, req1) == "awaiting_payment",
            f"durum={request_status(t_buy, req1)!r}")
    ok_pay = pay(t_buy, req1, "success")
    ob = ok_pay.body or {}
    R.check("Başarılı ödeme → active + lisans", ok_pay.status == 200 and ob.get("request_status") == "active"
            and bool(ob.get("license")), f"HTTP {ok_pay.status}, durum={ob.get('request_status')!r}")
    lic1 = (ob.get("license") or {}).get("id")
    a1_w1, pub_w1 = revenue_for(t_a1, w1["id"]), revenue_for(t_pub, w1["id"])
    R.check("Yazar payı 7.140,00 (12.000 TL, %70)", a1_w1 == Decimal("7140.00"), f"olan={a1_w1}")
    R.check("Yayınevi payı 3.060,00", pub_w1 == Decimal("3060.00"), f"olan={pub_w1}")

    r3 = new_request(t_buy, w3["id"], "commercial")
    req3 = (r3.body or {}).get("id")
    for tok in (t_pub, t_a1, t_a2):
        decide(tok, req3, "approved")
    call("POST", f"/api/license-requests/{req3}/accept-contract", t_buy, {"accepted": True})
    p3 = pay(t_buy, req3, "success")
    R.check("İki yazarlı eser: ödeme başarılı", (p3.body or {}).get("request_status") == "active",
            f"HTTP {p3.status}, durum={(p3.body or {}).get('request_status')!r}")
    s1, s2, sp = revenue_for(t_a1, w3["id"]), revenue_for(t_a2, w3["id"]), revenue_for(t_pub, w3["id"])
    R.check("İki yazarlı eser: yazarlar 3.570,00 + 3.570,00, yayınevi 3.060,00",
            (s1, s2, sp) == (Decimal("3570.00"), Decimal("3570.00"), Decimal("3060.00")),
            f"yazar1={s1}, yazar2={s2}, yayınevi={sp}")

    r4 = new_request(t_buy, w4["id"], "commercial")
    req4 = (r4.body or {}).get("id")
    decide(t_pub, req4, "approved")
    decide(t_a1, req4, "approved")
    acc4 = call("POST", f"/api/license-requests/{req4}/accept-contract", t_buy, {"accepted": True})
    R.check("Bedeli 0: sözleşme kabulüyle doğrudan 'active'",
            acc4.status == 200 and request_status(t_buy, req4) == "active",
            f"HTTP {acc4.status}, durum={request_status(t_buy, req4)!r}")
    expect("Bedeli 0: ödeme ucu reddeder", pay(t_buy, req4, "success"), 409)

    # 9. Kullanım raporu, CSV, işlem geçmişi ---------------------------------------------------------
    R.section("9. Kullanım raporu, CSV, işlem geçmişi")
    today = date.today()
    ur = call("POST", f"/api/licenses/{lic1}/usage-reports", t_buy, {
        "usage_type": "fine_tuning", "period_start": today.isoformat(),
        "period_end": (today + timedelta(days=30)).isoformat(), "model_name": f"e2e-model-{RUN}",
        "description": "Uçtan uca test için ince ayar kullanım beyanı.", "declaration_accepted": True,
    })
    expect("Kullanım raporu gönderilir", ur, 201)
    listed = call("GET", f"/api/licenses/{lic1}/usage-reports", t_buy)
    names = [x.get("model_name") for x in (listed.body or [])] if isinstance(listed.body, list) else []
    R.check("Kullanım raporu listede", f"e2e-model-{RUN}" in names, f"HTTP {listed.status}, kayıt={len(names)}")

    csv_r = call("GET", "/api/reports/licenses/export", t_pub)
    raw = csv_r.raw
    R.check("CSV indirilir", csv_r.status == 200, f"HTTP {csv_r.status}, {csv_r.headers.get('Content-Type')}")
    R.check("CSV UTF-8 BOM ile başlar", raw.startswith(b"\xef\xbb\xbf"), f"ilk baytlar={raw[:3]!r}")
    text = raw.decode("utf-8-sig", errors="replace")
    header = text.splitlines()[0] if text else ""
    R.check("CSV ayırıcı ';'", header.count(";") >= 5 and "," not in header.replace("Lisans Bedeli", ""),
            f"başlık={header[:80]!r}")
    import csv as _csv
    import io as _io

    rows = list(_csv.reader(_io.StringIO(text), delimiter=";"))
    cells = [c for row in rows[1:] for c in row]
    for prefix, sample in (("=", f"={TAG} Ücretsiz Eser"), ("+", f"+{TAG} Ortak Eser"),
                           ("@", f"@Emre Alıcı{TAG}"), ("-", f"-Deniz İkinci{TAG}")):
        guarded = [c for c in cells if c.startswith("'" + prefix) and TAG in c]
        raw_bad = [c for c in cells if c.startswith(prefix) and TAG in c]
        R.check(f"CSV '{prefix}' ile başlayan hücre korunmuş ('{prefix}...)", bool(guarded) and not raw_bad,
                f"korunan={guarded[:1]}, korumasız={raw_bad[:1]}, örnek={sample!r}")
    tr_ok = f"Yılmaz{TAG}" in text and "İzin Seviyesi" in header
    R.check("CSV Türkçe karakterler bozulmadan", tr_ok)

    audit = call("GET", "/api/audit-logs?limit=200", t_pub)
    actions = {a.get("action") for a in (audit.body or [])} if isinstance(audit.body, list) else set()
    if isinstance(audit.body, dict):
        actions = {a.get("action") for a in audit.body.get("items", [])}
    R.check("İşlem geçmişi: yayınevinin kayıtları", audit.status == 200 and {"work.created"} <= actions,
            f"HTTP {audit.status}, eylemler={sorted(a for a in actions if a)[:8]}")

    # 10. Yönetici -----------------------------------------------------------------------------------
    R.section("10. Yönetici")
    admin_addr, admin_pw = admin_credentials()
    t_admin = None
    if admin_pw:
        lr = login(admin_addr, admin_pw)
        t_admin = lr.body.get("access_token") if lr.status == 200 and isinstance(lr.body, dict) else None
    if not R.check("Yönetici girişi", bool(t_admin), "kimlik bilgisi yok ya da giriş başarısız" if not t_admin else ""):
        return summary()
    victim_id = victim.body["id"]
    expect("Gerekçesiz askıya alma reddedilir", call("POST", f"/api/admin/accounts/{victim_id}/suspend", t_admin, {}), 422)
    expect("Gerekçeli askıya alma", call("POST", f"/api/admin/accounts/{victim_id}/suspend", t_admin,
                                         {"reason": f"E2E {TAG} test hesabı askıya alındı."}), 200)
    sl = login(email("askiya"), PASSWORD)
    R.check("Askıdaki hesap giriş yapamaz", sl.status == 403, f"HTTP {sl.status}, detail={sl.detail!r}")

    for label, path in (("eserler", "/api/works"), ("eser ayrıntısı", f"/api/works/{w1['id']}"),
                        ("talepler", "/api/license-requests"), ("talep ayrıntısı", f"/api/license-requests/{req1}"),
                        ("gelir payları", "/api/revenue-shares"), ("lisans raporu", "/api/reports/licenses"),
                        ("CSV", "/api/reports/licenses/export"),
                        ("kullanım raporları", f"/api/licenses/{lic1}/usage-reports")):
        r = call("GET", path, t_admin)
        R.check(f"Yönetici {label} göremez", r.status in (403, 404), f"GET {path} → HTTP {r.status}")
    adm_audit = call("GET", "/api/audit-logs?limit=500", t_admin)
    entries = adm_audit.body if isinstance(adm_audit.body, list) else (adm_audit.body or {}).get("items", [])
    money_keys = re.compile(r"amount|fee|price|share|tutar|bedel", re.I)
    leaks = []
    for e in entries:
        for part in ("old_value", "new_value"):
            for k, v in (e.get(part) or {}).items():
                if money_keys.search(k) and v not in (None, "", "***", "[gizli]") and not str(v).startswith("*"):
                    leaks.append(f"{e.get('action')}.{k}={v}")
    R.check("Yönetici işlem geçmişinde ödeme/gelir tutarı görünmez", adm_audit.status == 200 and not leaks,
            f"HTTP {adm_audit.status}, {len(entries)} kayıt, görünen={leaks[:4]}")
    # Serbest metinler (bu çalıştırmada yazılanlar) yöneticiye [gizli]; kayıt bilgileri ve kendi gerekçesi görünür
    flat = json.dumps([(e.get("old_value"), e.get("new_value")) for e in entries], ensure_ascii=False)
    texts = ("Yazar payı %75 olsun.", "Bu kullanım amacı eserle uyumlu değil.", f"e2e-model-{RUN}")
    shown = [t for t in texts if t in flat]
    R.check("Yönetici işlem geçmişinde serbest metinler [gizli]", not shown, f"görünen={shown}")
    facts = [e for e in entries if (e.get("new_value") or {}).get("isbn") == i1]
    R.check("Yönetici işlem geçmişinde eser başlığı/ISBN, işlem türü ve kayıt no görünür",
            bool(facts) and TAG in str(facts[0]["new_value"].get("title")) and facts[0].get("action") == "work.created"
            and facts[0].get("entity_id") == str(w1["id"]), f"bulunan={len(facts)}")
    own_reason = f"E2E {TAG} test hesabı askıya alındı."
    R.check("Yöneticinin kendi askıya alma gerekçesi görünür", own_reason in flat)

    # 11. Yetki --------------------------------------------------------------------------------------
    R.section("11. Yetki")
    expect("Başka alıcının talebi 404", call("GET", f"/api/license-requests/{req1}", t_buy2), 404)
    expect("Alıcı CSV isteyince 403", call("GET", "/api/reports/licenses/export", t_buy), 403)
    expect("Yazar başkasının eserini onaylayamaz 403", approve_terms(get_work(w2["id"], t_pub), t_a2), 403)

    return summary()


def summary() -> int:
    passed = sum(r.ok for r in R.results)
    failed = [r for r in R.results if not r.ok]
    print("\n" + "=" * 72)
    print(f"ÖZET (çalıştırma {RUN}): {passed}/{len(R.results)} kontrol geçti, {len(failed)} başarısız")
    for r in failed:
        print(f"  ✗ [{r.step}] {r.name} — {r.note}")
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
