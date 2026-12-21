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
- Uçtan uca duman testi (çalışan sisteme, yalnızca API ile): depo kökünden `python3 scripts/uctan_uca_test.py`.
  Her çalıştırma `@example.com` adresli yeni hesap ve eserler açar, veri silmez. Önce backend'i SMTP kapalı ve
  simülasyon modunda başlatın: `SMTP_SUNUCU= ODEME_SAGLAYICI=simulasyon docker compose up -d backend scheduler`.
  Yönetici adımları için seed ile admin hesabı açılmış olmalı. Sonunda ✓/✗ özeti verir; hata varsa çıkış kodu 1.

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

iyzico sandbox'a gerçekten bağlanan testler varsayılan çalıştırmada atlanır (`pytest.ini`: `-m "not iyzico"`).
Anahtarlar `.env`'deyken kökten: `cd backend && python -m pytest -m iyzico`.

## Ödeme: iyzico sandbox (yalnızca test)

Varsayılan ödeme sağlayıcısı iç simülasyondur (`ODEME_SAGLAYICI=simulasyon`); hiçbir ayar gerekmez.
iyzico **sandbox** Checkout Form'unu denemek için:

1. sandbox-merchant.iyzipay.com'da standart (pazaryeri olmayan) bir test üye işyeri hesabı açın.
2. Kök `.env`'ye yazın: `ODEME_SAGLAYICI=iyzico`, `IYZICO_API_ANAHTARI=…`, `IYZICO_GIZLI_ANAHTAR=…`
   (anahtarlar yalnızca `.env`'den okunur; `iyzico` seçilip anahtar boşsa arka uç açılmaz).
3. `docker compose up -d --build`, Lisans Alıcısı ile "Ödeme Bekleniyor" talebinde **Lisans bedelini öde**.

- **Kart bilgisi sunucumuza hiç gelmez** (FR-4.7.5): alıcı iyzico'nun sayfasına yönlendirilir; dönüşte
  tarayıcı yalnızca bir `token` gönderir ve sonuç iyzico'dan sorgulanıp imza, tutar ve talep numarasıyla
  doğrulanır. İkinci geri dönüş yeni ödeme açmaz.
- **Reddedilen kart** (canlı sandbox gözlemi, `backend/tests/fixtures/iyzico`): iyzico hatayı kendi sayfasında
  gösterir, geri dönüş göndermez ve aynı sayfada başka kartla denemeye izin verir; ret ve hata yanıtları
  imzasızdır. Bu yüzden sayfa açıkken (25 dk) hiçbir ret kesin sayılmaz: alıcı geri tuşuyla dönüp yeniden
  **Lisans bedelini öde** derse aynı iyzico sayfasına gider. Token süresi (35 dk) dolunca ödeme yalnızca
  "ödeme yok" kanıtıyla başarısız yazılır: kendi token'ımızla sorduğumuzda `5122`, ya da token ve sepet
  numarası bu ödemeye ait `paymentStatus=FAILURE`. Geri dönüş gelmişse (iyzico yalnızca tamamlanan ödemede
  geri gönderir) ret kanıt sayılmaz, ödeme incelemeye alınır. Önce reddedilip sonra aynı sayfada ödenen
  işlemde retrieve son denemeyi (başarı) döndürür. Aynı anda yalnızca bir bekleyen ödeme vardır.
- **İnceleme:** sonucu otomatik kesinleşemeyen ödeme (doğrulanamayan başarı, iyzico fraud incelemesi,
  ödenmiş ama lisans açılamayan talep, süresi dolmuş ama belirsiz sonuç) beklemede kalır ve incelemeye alınır:
  `payment.held_for_review` denetim kaydı ve kritik günlük bir kez yazılır, alıcı "Ödemeniz iyzico
  tarafından incelemede; sonuçlandığında e-postayla bildirilecek" mesajını görür ve yeniden ödeyemez.
  7 gün kuralı (BR-12) yine işler; talep "Süresi Doldu" olursa günlükte kritik not düşer. Elle sonuçlandırma
  (yönetici paneline uç nokta konmadı, BR-10), önce iyzico panelinden gerçek duruma bakarak:

  ```bash
  docker compose exec backend python -m scripts.iyzico_odeme_sonuclandir <ödeme no> --sonuc basarili \
      --gerekce "iyzico panelinde başarılı görüldü" --iyzico-odeme-no <paymentId>
  docker compose exec backend python -m scripts.iyzico_odeme_sonuclandir <ödeme no> --sonuc basarisiz \
      --gerekce "Talep süresi dolmuştu, tutar iade edildi"
  ```

  Gerekçe zorunludur ve `audit_log`'a (`payment.manual_resolution`, iyzico sorgusunun özetiyle) yazılır;
  alıcıya e-posta gider. Betik ödeme sayfası hâlâ ödenebilirken (token süresi dolmadan) çalışmaz, iyzico'ya
  sorar ve iyzico doğrulanmış başarı diyorsa `basarisiz`ı ancak `--iade-edildi` ile yazar; `basarili` için
  `--iyzico-odeme-no` zorunludur ve yalnızca talep hâlâ "Ödeme Bekleniyor" ise yapılır.
- **Alıcı bilgileri sabittir, yalnızca sandbox içindir** (NFR-KVKK-3): iyzico'ya ad "Sandbox Alici",
  `email@email.com`, TCKN `74300864791`, telefon `+905350000000` ve iyzico'nun örnek adresi gider; kullanıcıdan
  TCKN, adres ya da telefon alınmaz; kullanıcıya bağlanamayan, ödeme başına bir kimlik (`EL-ODEME-<ödeme no>`)
  gönderilir. Canlı ortam bu değerlerle çalışmaz (`app/services/iyzico_client.py`, `SANDBOX_ALICI`).
- **Test kartları:** başarılı `5528 7900 0000 0008`; yetersiz bakiye `4111 1111 1111 1129`; şüpheli işlem
  `4121 1111 1111 1119`; geçersiz CVC `4124 1111 1111 1116`. Son kullanma ileri bir tarih, 3D Secure şifresi `283126`.
- **localhost:** geri dönüş (`{UYGULAMA_ADRESI}/api/payments/iyzico/callback`) iyzico sunucusundan değil
  alıcının tarayıcısından gelir; bu yüzden yerelde tünel gerekmez. `https://localhost` sertifikasını tarayıcıda
  önce kabul edin. Canlıya geçiş herkese açık HTTPS adresi, iyzico webhook'u ve canlı alıcı bilgisi ister;
  bu sürümün kapsamında değildir.
- İade uç noktası kapsam dışıdır; iade iyzico üye işyeri panelinden yapılır.

## Çalışma düzeni

- Her iş Jira'da bir görevdir (`ESL-12` gibi). Görevi **Yapılıyor**'a çekince görev anahtarıyla dal açın:
  `git switch -c ESL-12-eser-kaydet`
- Commit mesajı görev anahtarıyla başlar: `ESL-12 ISBN ile eser kaydı ucu`
- Pull request açın ve görevi **İncelemede**'ye çekin. Bir arkadaşınız inceleyip birleştirince görev **Bitti** olur.
- `main` dalına doğrudan gönderim yapılmaz; her PR'da testler otomatik çalışır.
