# EserLisans

EserLisans, kitapların yapay zekâ eğitiminde kullanımı için ISBN tabanlı bir lisanslama ve telif paylaşım
platformudur. Yayınevleri eserlerini ISBN ile kaydedip lisans koşullarını belirler, yazarlar bu koşulları onaylar,
yapay zekâ geliştiricileri (Lisans Alıcısı) eser arayıp lisans talep eder ve öder; bedel yazarlar, yayınevi ve
platform arasında otomatik paylaştırılır. Gazi Üniversitesi BMT315 Yazılım Mühendisliği dersi dönem projesidir.

## Ekip ve roller

| Üye | Rol |
|---|---|
| Ege Pehlivan | Proje yöneticisi, test ve dağıtım |
| Mervenur Ata | Arka uç |
| Gülsüm Durmaz | Ön yüz |
| Sude Aksu | Veritabanı ve modelleme |

## Özellikler

**Yayınevi Yetkilisi**
- Kurum bilgileriyle (vergi/MERSİS no) kayıt; ISBN-10 ya da ISBN-13 ile eser kaydı (künye yerel katalog,
  Google Books ve Open Library'den gelir, bulunamazsa elle girilir).
- Yazarları Yazar ID ile ekleme ya da kayıtlı olmayan yazara e-postayla davet; çok yazarlı eserde pay oranları.
- Lisans koşulları: izin seviyesi (yalnızca akademik / ticari dahil), bedel, süre, yazar–yayınevi gelir payı;
  yazarın revizyon isteğine yeni koşul sürümüyle yanıt.
- Lisans taleplerini onaylama ya da gerekçeli reddetme; gelir payları, lisans raporu ve CSV dışa aktarımı.

**Yazar**
- Kayıtta Yazar ID (`YAZ-XXXXXXXX`) alır; davet bağlantısıyla kayıt.
- Eser koşullarını onaylama ya da revizyon isteme (önerilen pay ve bedelle); eseri kullanıma kapatma.
- Lisans taleplerini değerlendirme (talep, yayınevi ve eserin tüm yazarları onaylayınca onaylanır), gelir payları,
  lisans raporu ve CSV.

**Lisans Alıcısı**
- Türkçe karakter duyarlı arama (başlık, yazar, ISBN); yalnızca lisansa açık eserler görünür.
- Kullanım amacını beyan ederek talep; sözleşme kabulü, ödeme (iç simülasyon ya da iyzico sandbox), lisans.
- Yapay zekâ kullanım raporu bildirme.

**Sistem Yöneticisi**
- Hesap listesi, gerekçeli askıya alma ve yeniden açma.
- İşlem geçmişinin tamamı; bedel, pay ve kullanıcıların yazdığı serbest metinler gizli görünür.
- Eser, talep, ödeme ve gelir bilgisi göremez (BR-10).

**Lisans yaşam döngüsü:** Talep Edildi → Hak Sahipleri Onayı Bekleniyor → Onaylandı → Ödeme Bekleniyor → Aktif →
Süresi Doldu (ret: Reddedildi; bedeli 0 olan lisans Onaylandı'dan doğrudan Aktif olur; 7 gün içinde ödenmeyen talep
Süresi Doldu olur).

Bütün işlemler değiştirilemez işlem geçmişine yazılır; olaylarda Türkçe e-posta bildirimi gider; günlük görev her
gece süresi dolan lisansları kapatır, ödeme zaman aşımını uygular ve 30 gün kala hatırlatma gönderir.

## Mimari

```mermaid
flowchart LR
    T[Tarayıcı] -->|HTTPS 443| N[Nginx<br/>React ön yüz]
    N -->|/api| B[FastAPI<br/>backend]
    B --> P[(PostgreSQL 18)]
    S[scheduler<br/>günlük görev] --> P
    Y[backup<br/>gece yedeği] --> P
    Y --> D[./yedekler]
    B --> G[Google Books /<br/>Open Library]
    B --> M[SMTP]
    S --> M
    B --> I[iyzico sandbox]
    S --> I
```

| Servis | Görevi |
|---|---|
| `web` | Nginx: React ön yüzü sunar, `/api` isteklerini backend'e iletir; HTTP→HTTPS, HSTS ve güvenlik başlıkları |
| `backend` | FastAPI; yalnızca iç ağda, Nginx üzerinden erişilir (API belgeleri: https://localhost/docs) |
| `db` | PostgreSQL 18; yalnızca `127.0.0.1:55432`'den erişilir, dış ağa açık değildir |
| `migrate` | Açılışta `alembic upgrade head` ve kısıtlı uygulama rolü (`eserlisans_app`) yetkileri; tek seferlik |
| `scheduler` | Günlük görev, her gün 03:30 (Europe/Istanbul): süresi dolan lisanslar, 7 günlük ödeme zaman aşımı, 30 gün hatırlatması, bekleyen iyzico ödemelerinin sonuçlandırılması |
| `backup` | Veritabanı tam yedeği, her gece 03:00 (Europe/Istanbul) `./yedekler`'e; 7 günden eskiler silinir ([Yedekleme](#yedekleme)) |

Dış servisler: Google Books ve Open Library (ISBN künyesi), SMTP (e-posta; ayarlanmazsa e-postalar günlüğe
yazılır), iyzico sandbox (isteğe bağlı ödeme).

## Teknolojiler

Sürümler çalışan Docker imajlarından ve `frontend/node_modules`'tan okunmuştur (21.12.2026); `requirements.txt`
ve `package.json` izin verilen aralığı belirler.

| Katman | Teknoloji | Sürüm |
|---|---|---|
| Arka uç | Python | 3.13 |
| | FastAPI / Uvicorn | 0.168 / 0.58 |
| | SQLAlchemy / Alembic | 2.1 / 1.20 |
| | Pydantic / pydantic-settings | 2.14 / 2.16 |
| | psycopg | 3.3 |
| | argon2-cffi (şifre özeti) / PyJWT | 25.1 / 2.15 |
| | httpx (dış servisler) | 0.29 |
| Veritabanı | PostgreSQL | 18 |
| Ön yüz | React / React Router | 19.3 / 8.5 |
| | TypeScript / Vite | 7.0 / 8.3 |
| | Node.js (derleme) | 22 |
| Sunucu | Nginx | 1.29 |
| Test | pytest / pytest-cov | 9.2 / 7.1 |
| Dağıtım | Docker Compose | — |

## Hızlı başlangıç

Gereksinimler: Docker Desktop (Compose dahil) ve Git. Yerel geliştirme için ayrıca Python 3.13 ve Node.js 22.

```bash
git clone https://github.com/egepehlivan4/EserLisans.git
cd EserLisans
cp .env.example .env
```

`.env` içinde en az `POSTGRES_PASSWORD`, `APP_DB_PASSWORD` (en az 12 karakter) ve `JWT_GIZLI_ANAHTAR`
(en az 32 karakter) doldurun. Yönetici hesabı için `SEED_PASSWORD` (en az 8 karakter) de gerekir.
JWT anahtarı üretmek için:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"
```

Sistemi başlatın ve yönetici hesabını oluşturun (seed ISBN örnek kataloğunu ve `SEED_ADMIN_EMAIL` adresli yönetici
hesabını ekler; tekrar çalıştırılabilir, var olanı atlar):

```bash
docker compose up -d --build
docker compose exec backend python -m scripts.seed
```

Ardından https://localhost açın (http://localhost otomatik HTTPS'e yönlenir). Yerel kurulum öz imzalı sertifika
kullandığı için tarayıcı bir kez uyarı gösterir; uyarı sayfasından "devam et" ile geçilir. Yönetici girişi:
`SEED_ADMIN_EMAIL` ve `SEED_PASSWORD`.

Sık kullanılan komutlar:

```bash
docker compose ps                                                # servislerin durumu
docker compose logs backend                                      # backend günlüğü (SMTP yoksa e-postalar burada)
docker compose exec backend python -m scripts.daily_jobs --once  # günlük görevi elle çalıştır
```

### Yerel geliştirme (Docker'sız arka uç ve ön yüz)

Veritabanı Docker'da kalır; arka uç `backend/.env` dosyasını okur. `backend/.env.example`'daki bağlantı
adreslerinde şifreleri kök `.env`'deki `APP_DB_PASSWORD` ve `POSTGRES_PASSWORD` ile değiştirin.

```bash
docker compose up -d db

cd backend
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env        # DATABASE_URL, MIGRATION_DATABASE_URL ve JWT_GIZLI_ANAHTAR'ı doldurun
alembic upgrade head
uvicorn app.main:app --reload                           # http://localhost:8000/docs
```

Ayrı bir terminalde ön yüz (`/api` istekleri `localhost:8000`'e yönlenir):

```bash
cd frontend
npm install
npm run dev                                             # http://localhost:5173
```

## Ortam değişkenleri

Docker Compose kök `.env` dosyasını okur (şablon: [`.env.example`](.env.example)). Gizli değerler yalnızca `.env`'de
durur; `.env` git'e eklenmez. Şifrelerde URL'de sorun çıkaran karakterler (`@ : / ? # %`) kullanmayın.

| Değişken | Açıklama | Zorunlu | Varsayılan |
|---|---|---|---|
| `POSTGRES_PASSWORD` | Veritabanı şema sahibi (`eserlisans`) şifresi | Evet | — |
| `APP_DB_PASSWORD` | Uygulamanın bağlandığı kısıtlı rol (`eserlisans_app`) şifresi, en az 12 karakter | Evet | — |
| `JWT_GIZLI_ANAHTAR` | Oturum belirteci imza anahtarı, en az 32 karakter | Evet | — |
| `UYGULAMA_ADRESI` | Tarayıcıdaki adres; davet, e-posta ve iyzico dönüş bağlantıları | Hayır | `https://localhost` |
| `SERVER_NAME` | Nginx sunucu adı (sertifika) | Hayır | `localhost` |
| `HTTP_PORT` / `HTTPS_PORT` | Nginx'in dışa açtığı portlar | Hayır | `80` / `443` |
| `SMTP_SUNUCU` | SMTP sunucusu; boşsa e-posta gönderilmez, günlüğe yazılır | Hayır | boş |
| `SMTP_PORT` | SMTP portu (STARTTLS) | Hayır | `587` |
| `SMTP_KULLANICI` / `SMTP_SIFRE` | SMTP kimlik bilgileri | SMTP kullanılıyorsa | boş |
| `EPOSTA_GONDEREN` | Gönderen adı ve adresi | Hayır | `EserLisans <bildirim@eserlisans.local>` |
| `DESTEK_ADRESI` | Askıya alma e-postasında gösterilen destek adresi | Hayır | `destek@eserlisans.local` |
| `ODEME_SAGLAYICI` | `simulasyon` ya da `iyzico` (yalnızca sandbox) | Hayır | `simulasyon` |
| `IYZICO_API_ANAHTARI` / `IYZICO_GIZLI_ANAHTAR` | iyzico sandbox anahtarları | `iyzico` seçilirse | boş |
| `SEED_PASSWORD` | Seed ile açılan yönetici hesabının şifresi, en az 8 karakter | Seed için | boş |
| `SEED_ADMIN_EMAIL` | Yönetici hesabının e-postası | Hayır | `admin@eserlisans.example` |
| `GUNLUK_GOREV_SAATI` | Günlük görev saati (Europe/Istanbul) | Hayır | `03:30` |
| `YEDEK_SAATI` | Gece yedeğinin saati (Europe/Istanbul) | Hayır | `03:00` |
| `YEDEK_SAKLAMA_GUN` | Yedeklerin saklanacağı gün sayısı | Hayır | `7` |

Zorunlu değerlerden biri boşsa `docker compose` başlamaz ve hangi değişkenin eksik olduğunu yazar. `ODEME_SAGLAYICI=iyzico`
seçilip anahtarlar boşsa backend açılmaz.

## Gerçek e-posta ve iyzico sandbox

### Gerçek e-posta (SMTP)

`SMTP_SUNUCU` boşken e-postalar gönderilmez, `docker compose logs backend` çıktısına yazılır. Gerçek gönderim için
kök `.env`'de `SMTP_SUNUCU`, `SMTP_PORT` (STARTTLS, genellikle `587`), `SMTP_KULLANICI`, `SMTP_SIFRE` ve
`EPOSTA_GONDEREN` değerlerini doldurun (ör. bir e-posta sağlayıcısının uygulama şifresi), sonra servisleri yeniden
başlatın:

```bash
docker compose up -d backend scheduler
```

### iyzico sandbox (yalnızca test)

Varsayılan ödeme iç simülasyondur ve ayar gerektirmez. iyzico **sandbox** Checkout Form'u için:

1. https://sandbox-merchant.iyzipay.com adresinde standart (pazaryeri olmayan) bir test üye işyeri hesabı açın.
2. Kök `.env`'ye `ODEME_SAGLAYICI=iyzico`, `IYZICO_API_ANAHTARI` ve `IYZICO_GIZLI_ANAHTAR` yazın.
3. `docker compose up -d --build` ile yeniden başlatın; Lisans Alıcısı "Ödeme Bekleniyor" talepte
   **Lisans bedelini öde** der ve iyzico'nun test sayfasına yönlenir.

| Test kartı | Sonuç |
|---|---|
| `5528 7900 0000 0008` | Başarılı |
| `4111 1111 1111 1129` | Yetersiz bakiye |
| `4121 1111 1111 1119` | Şüpheli işlem |
| `4124 1111 1111 1116` | Geçersiz CVC |

Son kullanma tarihi ileri herhangi bir tarih; 3D Secure şifresi `283126`.

- **Yalnızca sandbox:** iyzico adresi kodda sabit sandbox adresidir; gerçek para çekilmez.
- **Kart bilgisi sunucumuza gelmez** (FR-4.7.5): kart iyzico'nun sayfasına girilir; dönüşte tarayıcı yalnızca bir
  `token` gönderir, sonuç iyzico'dan sorgulanıp imza, tutar ve talep numarasıyla doğrulanır. İkinci geri dönüş yeni
  ödeme açmaz.
- **Alıcı bilgileri sabit test değerleridir** (NFR-KVKK-3): iyzico'ya her ödemede "Sandbox Alici", iyzico'nun örnek
  TCKN, telefon ve adresi gider; kullanıcıdan TCKN, adres ya da telefon alınmaz ve kullanıcıya bağlanamayan bir
  ödeme kimliği (`EL-ODEME-<ödeme no>`) gönderilir (`backend/app/services/iyzico_client.py`, `SANDBOX_ALICI`).
- **Reddedilen kart:** iyzico hatayı kendi sayfasında gösterir ve aynı sayfada başka kartla denemeye izin verir;
  ödeme sayfası açıkken (25 dk) ret kesin sayılmaz, alıcı yeniden "öde" derse aynı sayfaya döner. Token süresi
  (35 dk) dolunca ödeme yalnızca "ödeme yok" kanıtıyla başarısız yazılır.
- **İnceleme:** sonucu otomatik kesinleşemeyen ödeme beklemede kalır ve incelemeye alınır; alıcı "Ödemeniz iyzico
  tarafından incelemede" mesajını görür. Elle sonuçlandırma yönetici paneli yerine bir betikle yapılır (BR-10);
  gerekçe zorunludur ve işlem geçmişine yazılır:

  ```bash
  docker compose exec backend python -m scripts.iyzico_odeme_sonuclandir --help
  ```

  Betik token süresi dolmadan çalışmaz, iyzico'ya sorar; iyzico başarı diyorsa `basarisiz`ı ancak `--iade-edildi`
  ile yazar, `basarili` için `--iyzico-odeme-no` ister.
- **localhost:** iyzico'nun dönüşü alıcının tarayıcısından gelir; yerelde tünel gerekmez. `https://localhost`
  sertifikasını tarayıcıda önce kabul edin. İade iyzico üye işyeri panelinden yapılır.

## Yedekleme

`backup` servisi her gece 03:00'te (Europe/Istanbul) veritabanının tam yedeğini `pg_dump` ile
`./yedekler/eserlisans_YYYY-MM-DD_SSDD.dump` dosyasına yazar ve 7 günden eski yedekleri siler. `yedekler/` klasörü
git'e eklenmez. Yedekler kişisel veri içerir; dosyalar yalnızca sahibine okunur.

```bash
docker compose logs backup                                  # sonraki yedek zamanı ve alınan yedekler
docker compose exec backup sh /betikler/yedekle.sh --simdi           # hemen yedek al
scripts/yedekten_geri_yukle.sh yedekler/<dosya>.dump --sil  # geri yükleme denemesi
```

Geri yükleme betiği yedeği **ayrı, geçici** bir veritabanına (`eserlisans_geri_<zaman>`) yükler. Ana veritabanına
dokunmaz. Her tablonun satır sayısını ana veritabanıyla karşılaştırır ve süreyi yazar. `--sil` verilirse geçici
veritabanı sonunda silinir. Yedek alındıktan sonra yazılan satırlar fark olarak görünür.

**Sunucu dışı kopya (elle, NFR-EMN-1):** otomatik değildir. Proje ekibinden biri her gün en yeni yedeği sunucu
dışına kopyalar:

1. Yedeği sunucudan bilgisayara indirin: `scp <kullanici>@<sunucu>:EserLisans/yedekler/eserlisans_<tarih>.dump .`
2. Dosyayı yalnızca proje ekibiyle paylaşılmış Google Drive klasörüne yükleyin. Bağlantıyla paylaşmayın; dosya
   kişisel veri içerir.
3. Drive'da 7 günden eski kopyaları silin.

### Felaket kurtarma (yedekten ana veritabanını geri yükleme)

Ana veritabanı bozulduysa ya da veri kaybolduysa, en yeni sağlam yedek ana veritabanının yerine yüklenir. Mevcut
veritabanı silinmez, `eserlisans_eski_<tarih>` adıyla kenara alınır. Sunucu sıfırdan kurulduysa önce
[Hızlı başlangıç](#hızlı-başlangıç) ile sistemi boş hâliyle kurun, yedek dosyasını `yedekler/` klasörüne koyun,
sonra aynı adımları izleyin.

```bash
# 1. Uygulamayı durdurun (veritabanı açık kalır; web bu sırada 502 döner)
docker compose stop backend scheduler backup
# 2. Mevcut veritabanını silmeden kenara alın
docker compose exec db psql -U eserlisans -d postgres -c "ALTER DATABASE eserlisans RENAME TO eserlisans_eski_$(date +%Y%m%d_%H%M)"
# 3. Boş veritabanı oluşturup yedeği yükleyin
docker compose exec db createdb -U eserlisans eserlisans
docker compose exec -T db pg_restore -U eserlisans -d eserlisans --no-owner --no-privileges --exit-on-error < yedekler/<dosya>.dump
# 4. Uygulamayı başlatın (zamanlayıcı ve yedek henüz değil). migrate şema geçişlerini tamamlar ve uygulama
#    rolünün yetkilerini yeniden verir.
docker compose up -d migrate backend web
# 5. Denetleyin: servisler sağlıklı mı, migrate hatasız mı?
docker compose ps
docker compose logs migrate
# 6. Yönetici hesabıyla giriş yapıp verinin doğru olduğunu gördükten sonra zamanlayıcıyı ve yedeği başlatın
docker compose up -d scheduler backup
```

Zamanlayıcı denetimden önce başlatılmaz: geri yüklenen veride süresi dolan lisanslar, ödeme zaman aşımları,
e-postalar ve iyzico sorguları için hemen çalışırdı. Her şey doğruysa eski veritabanını silin:
`docker compose exec db dropdb -U eserlisans eserlisans_eski_<tarih>`.

Bu adımlar 22.12.2026'da ayrı, geçici bir compose projesinde denendi; ana veritabanına dokunulmadı:

- Boş sistem kuruldu, eski veritabanı kenara alındı ve gerçek yedek yüklendi.
- 16 tablonun satır sayıları ana sistemle eşit çıktı.
- Uygulama rolü okuyabildi; arama ve talep listesi çalıştı.
- Boş veritabanından sağlıklı backend'e 12 sn sürdü.
- Denemede 4. adımda `migrate` ve `backend` başlatıldı. `web` port çakışmasın diye, 6. adım ise geçici kopya
  e-posta göndermesin diye çalıştırılmadı.

Ayrıntı: [`docs/olcum-sonuclari.md`](docs/olcum-sonuclari.md).

## Testler

| Test | Komut | Son sonuç (21.12.2026) |
|---|---|---|
| Arka uç, SQLite (varsayılan) | `cd backend && python -m pytest -q --cov=app` | 633 geçti, 7 atlandı (PostgreSQL'e özgü); kapsam %95 |
| Arka uç, PostgreSQL | aşağıda | 640 geçti |
| iyzico sandbox, canlı | `cd backend && python -m pytest -m iyzico` | 2 geçti (başlatma + imza, ödenmemiş token sorgusu) |
| Uçtan uca duman testi | aşağıda | 103/103 kontrol geçti |
| Ön yüz tip kontrolü ve derleme | `cd frontend && npm run build` | Başarılı |

Arka uç testleri (`backend/tests/`) hesap ve yönetici işlemleri, ISBN doğrulama, eser kaydı ve onayı, arama, lisans
talebi, ödeme ve gelir paylaşımı (yuvarlama dahil), günlük görev, kullanım raporu, işlem geçmişi ve gizlilik, CSV,
e-posta metinleri, Türkçe hata mesajları ve iyzico akışını (sahte iyzico ve kayıtlı canlı yanıtlarla) kapsar.
Her pull request'te GitHub Actions SQLite testlerini ve ön yüz derlemesini çalıştırır.

**PostgreSQL:** tetikleyiciler, satır kilidi ve kısmi benzersiz indeksler gerçek veritabanında sınanır; test
oturumu başında `alembic upgrade head` uygulanır. Test veritabanını bir kez oluşturun, sonra çalıştırın
(`<POSTGRES_PASSWORD>` yerine kök `.env`'deki değeri yazın):

```bash
docker compose exec db psql -U eserlisans -c "CREATE DATABASE eserlisans_test"
cd backend
TEST_DATABASE_URL=postgresql+psycopg://eserlisans:<POSTGRES_PASSWORD>@localhost:55432/eserlisans_test python -m pytest -q
```

**iyzico canlı testleri** gerçek sandbox'a istek atar ve kök `.env`'deki anahtarları ister; varsayılan çalıştırmada
atlanır (`pytest.ini`: `-m "not iyzico"`).

**Uçtan uca duman testi** (`scripts/uctan_uca_test.py`) çalışan sisteme yalnızca API ile bağlanır; kayıt, giriş,
eser, yazar onayı, arama, talep, değerlendirme, sözleşme ve ödeme, rapor/CSV/işlem geçmişi, yönetici ve yetki
akışlarını dener. Her çalıştırma `@example.com` adresli yeni hesaplar açar, veri silmez. Gerçek e-posta gitmemesi ve
ödemenin simülasyonla yapılması için backend'i geçici olarak SMTP kapalı ve simülasyon modunda başlatın, testten
sonra normal ayarlara dönün (yönetici adımları için seed çalıştırılmış olmalı):

```bash
SMTP_SUNUCU= ODEME_SAGLAYICI=simulasyon docker compose up -d backend scheduler
python3 scripts/uctan_uca_test.py
docker compose up -d backend scheduler
```

Her adımı ✓/✗ ile yazar ve sonunda özet verir; hata varsa çıkış kodu 1'dir.

## Proje yapısı

```
backend/                 FastAPI arka uç (Python 3.13)
  app/                   routers/, models/, schemas/, services/, core/
  alembic/               veritabanı şema geçişleri (şema yalnızca migration ile değişir)
  scripts/               seed.py, daily_jobs.py, apply_db_roles.py, iyzico_odeme_sonuclandir.py
  seed/                  ISBN örnek kataloğu (CSV)
  tests/                 pytest testleri; fixtures/iyzico: maskelenmiş canlı sandbox yanıtları
frontend/                React + TypeScript + Vite; Dockerfile ve nginx.conf
scripts/uctan_uca_test.py  çalışan sisteme uçtan uca duman testi
scripts/yedekle.sh       gece yedeği (backup servisi); yedekten_geri_yukle.sh: geri yükleme denemesi
scripts/olcum/           Lighthouse, yük testi ve 10.000 eserde arama ölçümü
docs/                    eksikler raporu, ölçüm sonuçları, veritabanı tasarımı, inceleme raporları
.github/workflows/       her pull request'te çalışan testler
docker-compose.yml       tam sistem (db, migrate, backend, scheduler, web, backup)
yedekler/                veritabanı yedekleri (git'e eklenmez)
```

**Çalışma düzeni:** her iş bir Jira görevidir (`ESL-12` gibi); dal görev anahtarıyla açılır
(`git switch -c ESL-12-eser-kaydet`), commit mesajı anahtarla başlar. `main` dalına doğrudan gönderim yapılmaz;
değişiklik pull request ile, testler geçtikten sonra birleştirilir.

## Bilinen kısıtlar

Ayrıntı ve tam liste: [`docs/EKSIKLER.md`](docs/EKSIKLER.md) (bölüm 0.3, 0.4 ve 0.7). Açık maddelerin özeti:

- **Arayüz:** doğrulama mesajları alan altında değil formun üstünde listelenir; talepte her yazarın kararı adıyla
  gösterilmez; yazarın onay listesi yalnızca bekleyenlere süzülmez.
- **Kayıt ve rapor:** kullanım raporu mesajları isterlerle birebir değil; işlem geçmişi olay listesi Tablo 32'ye
  göre bütünüyle denetlenmedi.
- **Performans** ([ölçüm sonuçları](docs/olcum-sonuclari.md); geliştirici bilgisayarında, pilot sunucusunda değil):
  - Lighthouse LCP ≤ 565 ms ve erişilebilirlik 100 (NFR-PER-1, NFR-KAL-3).
  - 20 eşzamanlı kullanıcıda API p95 ≈ 200 ms.
  - Karşılanmayan 1: aynı anda 20 girişte p95 0,7–2,2 sn. Argon2 parola özeti bilinçli olarak yavaştır.
  - 10.000 eserde arama p50 3–56 ms, p95 en çok 79 ms (NFR-PER-3: < 500 ms). Arama veritabanında yapılır; normalize başlık üzerindeki
    `pg_trgm` GIN dizini ve ISBN dizini kullanılır.
  - UI-10 (360 px) ve elle WCAG denetimi yapılmadı.
- **Tek arka uç süreci:** giriş hız sınırı (5 dakikada 10 deneme) süreç belleğinde tutulur; bu yüzden backend tek
  uvicorn süreciyle çalışır ve yeniden başlayınca sayaçlar sıfırlanır. Pilot ölçeği (20 eşzamanlı kullanıcı) için
  yeterli; ölçeklemek için paylaşılan sayaç (PostgreSQL ya da Redis) gerekir.
- **iyzico:** webhook yok (kayıp dönüş günlük görevde sonuçlanır); iade uç noktası yok; elle sonuçlandırma betiğinde
  birkaç ek denetim açık; ödenmiş token'ın ≈24 saat sonraki yanıtı ve 3DS başarısızlığında dönüş gelip gelmediği
  ölçülmedi.
- **Pilot sunucusu:** alan adı DuckDNS, sertifika Let's Encrypt ile alınır (`.env`'de `SERVER_NAME` ve
  `UYGULAMA_ADRESI`); üretilen `fullchain.pem` ve `privkey.pem` `eserlisans_certs` birimine (`/etc/nginx/certs`)
  konunca öz imzalı sertifikanın yerine kullanılır. Sunucuda `db` servisinin `ports` satırı kaldırılmalıdır.

**Kapsam dışı:** gerçek (canlı) ödeme ve iade, e-imza, dosya yükleme, mobil uygulama.

## Proje belgeleri

- [`docs/EKSIKLER.md`](docs/EKSIKLER.md): isterlere göre eksikler raporu, ölçülen sonuçlar ve açık maddeler
- [`docs/olcum-sonuclari.md`](docs/olcum-sonuclari.md): performans, erişilebilirlik ve yedekleme ölçümleri
- [`docs/db/er_diagram.png`](docs/db/er_diagram.png) ([PDF](docs/db/er_diagram.pdf)): varlık-ilişki diyagramı
- [`docs/db/eserlisans_schema.dbml`](docs/db/eserlisans_schema.dbml): veritabanı şeması (DBML)
- [`docs/db/karar_ve_kurallar.md`](docs/db/karar_ve_kurallar.md): veritabanı kararları ve iş kuralları
- İnceleme raporları ([`docs/reviews/`](docs/reviews/)):
  - Aşama 2: [BHR r1](docs/reviews/2026-12-19-phase2-review-r1.md), [r2](docs/reviews/2026-12-19-phase2-review-r2.md),
    [r3](docs/reviews/2026-12-19-phase2-review-r3.md); Codex [r1](docs/reviews/2026-12-19-phase2-codex-r1.md),
    [r2](docs/reviews/2026-12-19-phase2-codex-r2.md), [r3](docs/reviews/2026-12-19-phase2-codex-r3.md),
    [r4](docs/reviews/2026-12-19-phase2-codex-r4.md), [r5](docs/reviews/2026-12-19-phase2-codex-r5-son-iki-commit.md)
  - E-posta bildirimleri: Codex [r1](docs/reviews/2026-12-21-eposta-codex-r1.md),
    [r2](docs/reviews/2026-12-21-eposta-codex-r2.md)
  - iyzico sandbox: BHR [r1](docs/reviews/2026-12-21-iyzico-review-r1.md),
    [r2](docs/reviews/2026-12-21-iyzico-review-r2.md), [r3](docs/reviews/2026-12-21-iyzico-review-r3.md),
    [r4](docs/reviews/2026-12-21-iyzico-review-r4.md); Codex [r1](docs/reviews/2026-12-21-iyzico-codex-r1.md),
    [r2](docs/reviews/2026-12-21-iyzico-codex-r2.md), [r3](docs/reviews/2026-12-21-iyzico-codex-r3.md),
    [r4](docs/reviews/2026-12-21-iyzico-codex-r4.md), [r5](docs/reviews/2026-12-21-iyzico-codex-r5.md)
  - Düzeltme günlükleri: `*-fix.md` dosyaları aynı klasördedir.
