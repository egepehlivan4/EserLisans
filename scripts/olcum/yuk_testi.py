"""NFR-PER-2 yük testi: 20 eşzamanlı kullanıcı, dış servise gitmeyen API istekleri, p95 yanıt süresi.

1. 20 kullanıcı aynı anda giriş yapar (argon2; ayrı raporlanır).
2. Her kullanıcı kendi bağlantısı ve belirteciyle OLCUM_SURE saniye (varsayılan 60) ara vermeden, alıcı
   panelinin çağırdığı dış servise gitmeyen uçları sırayla çağırır (ISBN sorgusu Google Books'a, ödeme
   başlatma iyzico'ya gittiği için dışarıda). Nginx üzerinden ölçülür.
Çalıştırma (httpx gerekir; backend sanal ortamı yeterli):  python scripts/olcum/yuk_testi.py
Hesap: hesap.json (hazirla.py yazar). Adres: OLCUM_ADRESI (varsayılan https://localhost).
"""
import asyncio
import json
import os
import time
from pathlib import Path

import httpx

BASE = os.environ.get("OLCUM_ADRESI", "https://localhost")
USERS = int(os.environ.get("OLCUM_KULLANICI", "20"))
DURATION = float(os.environ.get("OLCUM_SURE", "60"))
acct = json.loads(Path(__file__).with_name("hesap.json").read_text(encoding="utf-8"))

def pct(xs, p):
    xs = sorted(xs); k = (len(xs) - 1) * p / 100; f = int(k)
    return xs[f] + (xs[min(f + 1, len(xs) - 1)] - xs[f]) * (k - f)

async def login(c):
    t = time.perf_counter(); r = await c.post("/api/auth/login", json={"email": acct["email"], "password": acct["password"]})
    return (time.perf_counter() - t) * 1000, r.status_code, r.json().get("access_token")

async def user(i, tok, works, reqs, lat, errs, stop):
    async with httpx.AsyncClient(base_url=BASE, verify=False, timeout=30, headers={"Authorization": f"Bearer {tok}"}) as c:
        paths = ["/api/auth/me", "/api/works", "/api/works?q=a", f"/api/works/{works[i % len(works)]}",
                 "/api/license-requests", f"/api/license-requests/{reqs[i % len(reqs)]}", "/api/payments/config"]
        n = i
        while time.perf_counter() < stop:
            p = paths[n % len(paths)]; n += 1
            t = time.perf_counter(); r = await c.get(p); ms = (time.perf_counter() - t) * 1000
            key = p.split("?")[0].rsplit("/", 1)[0] + "/{id}" if p.rsplit("/", 1)[-1].isdigit() else p
            lat.setdefault(key, []).append(ms)
            if r.status_code != 200: errs.append((p, r.status_code))

async def main():
    clients = [httpx.AsyncClient(base_url=BASE, verify=False, timeout=60) for _ in range(USERS)]
    res = await asyncio.gather(*(login(c) for c in clients))
    for c in clients: await c.aclose()
    lms = [r[0] for r in res]
    print(json.dumps({"giris_20_esanli": {"basarili": sum(r[1] == 200 for r in res), "p50_ms": round(pct(lms, 50)), "p95_ms": round(pct(lms, 95)), "maks_ms": round(max(lms))}}))
    tok = res[0][2]
    async with httpx.AsyncClient(base_url=BASE, verify=False, headers={"Authorization": f"Bearer {tok}"}) as c:
        works = [w["id"] for w in (await c.get("/api/works?limit=200")).json()]
        reqs = [r["id"] for r in (await c.get("/api/license-requests")).json()]
    lat, errs = {}, []
    stop = time.perf_counter() + DURATION; t0 = time.perf_counter()
    await asyncio.gather(*(user(i, res[i][2], works, reqs, lat, errs, stop) for i in range(USERS)))
    el = time.perf_counter() - t0
    allms = [x for v in lat.values() for x in v]
    print(json.dumps({"toplam": {"istek": len(allms), "hata": len(errs), "sure_s": round(el, 1), "istek_s": round(len(allms) / el),
                      "p50_ms": round(pct(allms, 50), 1), "p95_ms": round(pct(allms, 95), 1), "p99_ms": round(pct(allms, 99), 1), "maks_ms": round(max(allms), 1),
                      "500ms_alti_%": round(100 * sum(x < 500 for x in allms) / len(allms), 2)}}))
    for k, v in sorted(lat.items()):
        print(json.dumps({"uc": k, "istek": len(v), "p50_ms": round(pct(v, 50), 1), "p95_ms": round(pct(v, 95), 1)}))
    if errs: print("hatalar:", errs[:5])

asyncio.run(main())
