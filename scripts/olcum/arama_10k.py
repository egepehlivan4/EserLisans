"""NFR-PER-3 ölçümü: 10.000 eserli GEÇİCİ veritabanında eser araması (GET /api/works) süresi.

backend container'ında çalışır (arama_10k.sh çağırır): veritabanı adresi OLCUM_DB'ye çevrilir, uygulama
süreç içinde (FastAPI TestClient) çağrılır; Nginx ve ağ dışarıda kalır. Her sorgu 1 ısınma + OLCUM_TEKRAR
(varsayılan 20) kez, tek kullanıcıyla sırayla ölçülür.

OLCUM_EXPLAIN=1 (varsayılan): uç noktanın veritabanına gönderdiği ana eser sorgusu (parametreleriyle) yakalanır
ve EXPLAIN (ANALYZE, BUFFERS) ile çalıştırılır; dizin kullanımı görülür.
"""
import json
import os
import re
import time

GECICI = os.environ["OLCUM_DB"]
if GECICI == "eserlisans" or not GECICI.startswith("eserlisans_olcum"):
    raise SystemExit("OLCUM_DB geçici ölçüm veritabanı olmalı (eserlisans_olcum...).")
os.environ["DATABASE_URL"] = re.sub(r"/[^/?]+$", f"/{GECICI}", os.environ["DATABASE_URL"])

from fastapi.testclient import TestClient  # noqa: E402  (adres değiştikten sonra yüklenmeli)
from sqlalchemy import event, func, select  # noqa: E402

from app.core.security import create_access_token  # noqa: E402
from app.database import OturumFabrikasi, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.models.enums import UserRole, WorkStatus  # noqa: E402
from app.models.identity import User  # noqa: E402
from app.models.catalog import Work, WorkAuthor  # noqa: E402

assert engine.url.database == GECICI, engine.url.database  # ana veritabanına bağlanılmadığını doğrula
TEKRAR = int(os.environ.get("OLCUM_TEKRAR", "20"))


def pct(xs: list[float], p: float) -> float:
    xs = sorted(xs)
    k = (len(xs) - 1) * p / 100
    f = int(k)
    return xs[f] + (xs[min(f + 1, len(xs) - 1)] - xs[f]) * (k - f)


with OturumFabrikasi() as db:
    alici = db.scalars(select(User).where(User.role == UserRole.LICENSEE, User.is_active.is_(True)).order_by(User.id)).first()
    toplam = db.scalar(select(func.count()).select_from(Work))
    gorunur = db.scalar(select(func.count()).select_from(Work).where(Work.status == WorkStatus.LICENSABLE))
    yazar = db.scalars(
        select(User).join(WorkAuthor, WorkAuthor.author_id == User.id).order_by(User.id)
    ).first()
    isbn = db.scalar(select(Work.isbn).where(Work.isbn.like("97899%")).order_by(Work.id.desc()))

token, _ = create_access_token(alici.id, alici.role.value)
client = TestClient(app)
client.headers["Authorization"] = f"Bearer {token}"
sorgular = {
    "liste (filtresiz, ilk 50)": "/api/works",
    "kelime: deniz": "/api/works?q=deniz",
    "kelime (Türkçe): şiirler": "/api/works?q=%C5%9Fiirler",
    "yazar soyadı": f"/api/works?q={yazar.last_name}",
    "ISBN (tam)": f"/api/works?q={isbn}",
    "sonuçsuz": "/api/works?q=zzzyok",
    "en çok sonuç (limit=200)": "/api/works?limit=200",
}
print(json.dumps({"veritabani": GECICI, "toplam_eser": toplam, "aliciya_gorunen": gorunur, "tekrar": TEKRAR}))
yakalanan: list[tuple[str, object]] = []


@event.listens_for(engine, "before_cursor_execute")
def _yakala(conn, cursor, statement, parameters, context, executemany):  # noqa: ARG001
    if "FROM works" in statement and "eserlisans_normalize(works.title)" in statement and "ORDER BY" in statement:
        yakalanan.append((statement, parameters))


planlar = {}
for ad, yol in sorgular.items():
    r = client.get(yol)
    assert r.status_code == 200, (yol, r.status_code)
    sure = []
    for _ in range(TEKRAR):
        t = time.perf_counter()
        r = client.get(yol)
        sure.append((time.perf_counter() - t) * 1000)
    print(json.dumps({"sorgu": ad, "sonuc": len(r.json()), "p50_ms": round(pct(sure, 50)),
                      "p95_ms": round(pct(sure, 95)), "maks_ms": round(max(sure))}, ensure_ascii=False))
    if yakalanan:
        planlar[ad] = yakalanan[-1]
    yakalanan.clear()

if os.environ.get("OLCUM_EXPLAIN", "1") == "1":
    event.remove(engine, "before_cursor_execute", _yakala)
    with engine.connect() as conn:
        for ad, (statement, parameters) in planlar.items():
            plan = conn.exec_driver_sql("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF) " + statement, parameters).scalars()
            print(f"\n=== EXPLAIN ANALYZE: {ad}")
            print("\n".join(plan))
