# EserLisans

ISBN tabanlı yapay zekâ eğitim lisanslama ve telif paylaşım platformu. Gazi Üniversitesi BMT-315 Yazılım
Mühendisliği dönem projesi (Şube 1).

| Paket | Üye | Rol |
|---|---|---|
| 1 | Sude Aksu | Veritabanı ve Modelleme |
| 2 | Mervenur Ata | Arka Uç |
| 3 | Gülsüm Durmaz | Ön Yüz |
| 4 | Ege Pehlivan | Test ve Proje Yönetimi |

## Yapı

```
backend/     FastAPI + SQLAlchemy + Alembic (Python 3.13)
  app/       uygulama kodu (routers/, models/, schemas/, services/, core/)
  alembic/   veritabanı şema geçişleri (şema yalnızca migration ile değişir, NFR-KAL-9)
  scripts/   seed.py (pilot verisi), daily_jobs.py (günlük görev), apply_db_roles.py
  tests/     pytest testleri (izlenebilirlik matrisi, isterler Bölüm 4.14)
frontend/    React + TypeScript + Vite (Node.js 22); Dockerfile + nginx.conf
docs/        isterler.pdf (v1.2, tek doğru kaynak), EKSIKLER.md
.github/     her pull request'te çalışan otomatik testler
```

## Docker ile kurulum (önerilen)

Docker Desktop yeterlidir. Tüm sistem tek komutla kalkar:

```bash
cp .env.example .env
# .env içinde POSTGRES_PASSWORD, APP_DB_PASSWORD ve JWT_GIZLI_ANAHTAR'ı doldurun.
# JWT anahtarı üretmek için: python3 -c "import secrets; print(secrets.token_urlsafe(48))"
docker compose up -d --build
```

Ardından https://localhost açılır (http://localhost otomatik olarak HTTPS'e yönlenir). Yerel kurulum
**öz imzalı sertifika** kullandığı için tarayıcı bir kez uyarı gösterir; "devam et" ile geçilir.

| Servis | Görevi |
|---|---|
| `db` | PostgreSQL 18; yalnızca `127.0.0.1:55432`'den erişilir, dış ağa açık değildir |
| `migrate` | Açılışta `alembic upgrade head` ve kısıtlı uygulama rolü (`eserlisans_app`) yetkileri; tek seferlik |
| `backend` | FastAPI; yalnızca iç ağda, Nginx üzerinden `/api` ile erişilir (API belgeleri: https://localhost/docs) |
| `scheduler` | Günlük görev, her gün 03:30 (Europe/Istanbul): süresi dolan lisanslar, 7 günlük ödeme zaman aşımı, 30 gün hatırlatması |
| `web` | Nginx: ön yüz, HTTP→HTTPS, HSTS, `X-Content-Type-Options`, `X-Frame-Options` |

- Pilot verisi: `docker compose exec backend python -m scripts.seed` (`.env` içinde `SEED_PASSWORD` gerekir).
- Günlük görevi elle çalıştırmak: `docker compose exec backend python -m scripts.daily_jobs --once`
- SMTP ayarlanmazsa e-postalar gönderilmez, `docker compose logs backend` içine yazılır.
- Gizli değerler yalnızca `.env` dosyasındadır; `.env` git'e eklenmez.

### Bilinen kısıt: tek arka uç süreci

Arka uç tek uvicorn süreciyle çalışır. Giriş hız sınırı (FR-4.1.13, 5 dakikada 10 deneme) süreç belleğinde
tutulduğu için birden çok worker her biri ayrı sayar ve sınır etkisizleşir. Pilot ölçeği için (en çok 20
eşzamanlı kullanıcı, NFR-PER-6) tek süreç yeterlidir. Arka uç yeniden başlarsa hız sınırı sayaçları sıfırlanır.
Daha büyük ölçekte sayaç paylaşılan bir depoya (PostgreSQL ya da Redis) taşınmalı, sonra worker sayısı artırılmalıdır.

### Pilot sunucusu (A-7)

Pilot sunucusunda alan adı **DuckDNS** ile alınır (`<ad>.duckdns.org`) ve sertifika **Let's Encrypt** ile
üretilir. `.env` içinde `SERVER_NAME` ve `UYGULAMA_ADRESI=https://<ad>.duckdns.org` ayarlanır; certbot
HTTP-01 doğrulaması için Nginx `/.well-known/acme-challenge/` yolunu `/var/www/certbot` klasöründen sunar.
Üretilen `fullchain.pem` ve `privkey.pem`, `eserlisans_certs` birimine (`/etc/nginx/certs`) konunca öz
imzalı sertifika yerine kullanılır (betik var olan sertifikayı ezmez). Sunucuda `db` için `ports` satırı
kaldırılmalıdır.

## Geliştirme ortamı (Docker'sız arka uç ve ön yüz)

Python 3.13, Node.js 22 ve Docker gerekir.

```bash
# 1) Yalnızca veritabanı (localhost:55432)
docker compose up -d db

# 2) Arka uç: http://localhost:8000/docs
cd backend
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # JWT_GIZLI_ANAHTAR'ı doldurun (zorunlu, en az 32 karakter)
alembic upgrade head
uvicorn app.main:app --reload

# 3) Ön yüz: http://localhost:5173  (ayrı bir terminalde; /api istekleri 8000'e yönlenir)
cd frontend
npm install
npm run dev
```

## Testler

```bash
cd backend && python -m pytest -q --cov=app          # varsayılan: bellek içi SQLite
cd frontend && npm run build                         # tip kontrolü ve derleme
```

PostgreSQL'e özgü davranışlar (tetikleyiciler, satır kilidi, kısmi benzersiz indeksler) için testleri
gerçek veritabanında çalıştırın; test oturumu başında `alembic upgrade head` uygulanır:

```bash
docker compose exec db psql -U eserlisans -c "CREATE DATABASE eserlisans_test"   # bir kez
TEST_DATABASE_URL=postgresql+psycopg://eserlisans:<POSTGRES_PASSWORD>@localhost:55432/eserlisans_test \
  python -m pytest -q
```

## Çalışma düzeni

- Her iş Jira'da bir görevdir (`ESL-12` gibi). Görevi **Yapılıyor**'a çekince görev anahtarıyla dal açın:
  `git switch -c ESL-12-eser-kaydet`
- Commit mesajı görev anahtarıyla başlar: `ESL-12 ISBN ile eser kaydı ucu`
- Pull request açın ve görevi **İncelemede**'ye çekin. Bir arkadaşınız inceleyip birleştirince görev **Bitti** olur.
- `main` dalına doğrudan gönderim yapılmaz; her PR'da testler otomatik çalışır.
