"""Ölçüm için bir Lisans Alıcısı hesabı ve 3 talep oluşturur; hesap bilgisini hesap.json'a yazar (depoya girmez).

Kayıt ve talep e-posta gönderir: backend'i SMTP kapalıyken çalıştırın, sonra normal ayarlarla yeniden başlatın.
    SMTP_SUNUCU= docker compose up -d backend
    python3 scripts/olcum/hazirla.py
    docker compose up -d backend
Yalnızca standart kütüphane kullanır. Adres: OLCUM_ADRESI (varsayılan https://localhost, öz imzalı sertifika).
"""
import json
import os
import secrets
import ssl
import sys
import urllib.error
import urllib.request
from pathlib import Path

BASE = os.environ.get("OLCUM_ADRESI", "https://localhost")
HESAP = Path(__file__).with_name("hesap.json")
CTX = ssl.create_default_context()
CTX.check_hostname = False
CTX.verify_mode = ssl.CERT_NONE


def call(method: str, path: str, tok: str | None = None, body: dict | None = None) -> tuple[int, object]:
    req = urllib.request.Request(
        BASE + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {tok}"} if tok else {})},
    )
    try:
        with urllib.request.urlopen(req, context=CTX, timeout=30) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"null")


def main() -> int:
    tag = secrets.token_hex(3)
    email, pw = f"olcum-alici-{tag}@example.com", "Olcum-" + secrets.token_urlsafe(12)
    st, _ = call("POST", "/api/auth/register", body={
        "email": email, "password": pw, "first_name": "Ölçüm", "last_name": f"Alıcı{tag}", "role": "licensee",
        "privacy_notice_accepted": True, "pilot_consent_accepted": True,
    })
    if st != 201:
        print(f"Kayıt başarısız: {st}", file=sys.stderr)
        return 1
    st, body = call("POST", "/api/auth/login", body={"email": email, "password": pw})
    tok = body["access_token"]
    st, works = call("GET", "/api/works?limit=200", tok)
    made = 0
    for w in works:
        if made == 3:
            break
        st, _ = call("POST", "/api/license-requests", tok, {
            "work_id": w["id"], "intended_use": "academic_noncommercial",
            "purpose_description": "Performans ölçümü için yapay zekâ eğitimi amaçlı örnek talep.",
        })
        made += st == 201
    HESAP.write_text(json.dumps({"email": email, "password": pw}), encoding="utf-8")
    HESAP.chmod(0o600)
    print(f"Hesap hazır ({len(works)} eser görünüyor, {made} talep açıldı): {HESAP}")
    return 0 if made == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
