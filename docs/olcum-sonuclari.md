# Performans, erişilebilirlik ve yedekleme ölçümleri

**Tarih:** 21.12.2026; NFR-PER-3 yeniden ölçümü ve felaket kurtarma denemesi 22.12.2026, `arama-sql` branch'i. İlk ölçümler: `main` 9520aed ve `yedek-ve-olcum` branch'inin betikleri.

**Ölçen:** proje ekibi, `scripts/olcum/` ve `scripts/yedekten_geri_yukle.sh` ile.

**Önemli:** ölçümler **pilot sunucusunda (Azure B2s) değil**, geliştirici bilgisayarındaki Docker'da yapıldı. İsterler NFR-PER-1/2 için "pilot sunucusunda" ölçüm istiyor; bu sonuçlar kabul kanıtı değil, ön ölçümdür. Pilot sunucusu kurulunca aynı betikler orada çalıştırılmalı.

## Özet

| İster | Hedef | Mac (sınırsız) | 2 CPU / 4 GB | Sonuç |
|---|---|---|---|---|
| NFR-PER-1 | Lighthouse masaüstü LCP < 2 sn | 241–565 ms | 241–562 ms | Karşılıyor |
| NFR-KAL-3 | Lighthouse erişilebilirlik ≥ 90 | 100 / 100 / 100 | 100 / 100 / 100 | Karşılıyor |
| NFR-PER-2 | 20 eşzamanlı kullanıcıda dış servise gitmeyen isteklerin %95'i < 500 ms | p95 210 ms | p95 197 ms | Karşılıyor (genel API) |
| NFR-PER-2 (giriş) | aynı | 20 eşzamanlı girişte p95 728 ms | p95 2.151 ms | **Karşılamıyor** (argon2, aşağıda) |
| NFR-PER-3 | 10.000 eserde arama < 500 ms | Önce p50 656–767 ms; **sonra 3–53 ms** | Önce 575–675 ms; **sonra 4–56 ms** | Karşılıyor (`arama-sql` ile) |
| NFR-EMN-1 | Her gece 03:00 tam yedek, 7 gün saklama, sunucu dışı kopya | — | — | Servis eklendi. Sunucu dışı kopya elle alınır (README). |
| NFR-EMN-2 | Geri yükleme < 2 saat, pilottan önce bir kez denenmeli | Geçici DB'ye 0,49 sn (gerçek veri), 0,38 sn (10.000 eser); felaket kurtarma 12 sn | — | Denendi, karşılıyor |

## Makine ve yöntem

| | |
|---|---|
| Bilgisayar | MacBook Pro (Mac16,1), Apple M4, 10 çekirdek, 16 GB RAM, macOS 27.0.1 |
| Docker | Docker 29.9.3; Docker sanal makinesi 10 CPU, 8 GB |
| "2 CPU / 4 GB" | `backend`, `db` ve `web` container'larının her biri `docker update --cpus 2 --memory 4g --memory-swap 4g` ile sınırlandı. B2s'de 2 vCPU üç servis arasında paylaşılır; burada her servis ayrı 2 CPU aldı. Bu yüzden B2s'den iyimserdir. |
| Uygulama | Tek uvicorn süreci (`backend/Dockerfile`). 2 CPU sınırı genel API'yi neredeyse etkilemedi. Olası neden (ölçülmedi, çıkarım): Python tek süreçte istekleri büyük ölçüde tek çekirdekte işler. Argon2 ise çekirdekleri paralel kullanır, bu yüzden girişi etkiledi. |
| Veri | Ana veritabanı: 28 eser (20'si alıcıya görünür). Ölçüm hesabının 3 talebi var. NFR-PER-3 ayrı, geçici bir veritabanında 10.028 eserle ölçüldü. |
| Lighthouse | 13.9.1, Chrome 159, masaüstü ön ayarı; aynı bilgisayardan, ağ gecikmesi yok. Her sayfa 3 kez ölçüldü, medyan alındı. Her ölçümden sonra doğru sekmenin dolu açıldığı denetlendi (katalog 20 satır, talepler 3 satır). |
| Yük testi | 20 sanal kullanıcı, her biri kendi bağlantısı ve belirteciyle, Nginx (https://localhost) üzerinden, 60 sn, istekler arasında bekleme yok. Bu, gerçek kullanıcıdan ağır bir yük. Alıcı panelinin çağırdığı uçlar sırayla çağrıldı. ISBN sorgusu (Google Books) ve ödeme başlatma (iyzico) dış servise gittiği için dışarıda bırakıldı. Giriş ayrıca ölçüldü: 20 kullanıcı aynı anda. |
| 10.000 eser | En yeni yedek `eserlisans_olcum_10k` geçici veritabanına yüklendi. `eser_10k.sql` mevcut lisanslanabilir eserleri şablon alarak 10.000 eser ekledi (koşulları, onayları ve yazarlarıyla). Arama `backend` container'ında süreç içinde (TestClient) ölçüldü; Nginx ve ağ dışarıda kaldı, tek kullanıcı. Her sorgu 1 ısınma + 20 ölçüm. Geçici veritabanı sonunda silindi. |

## NFR-PER-1 ve NFR-KAL-3: Lighthouse (masaüstü)

LCP değerleri ms cinsinden; parantez içinde 3 ölçüm.

| Sayfa | Mac: LCP medyan | 2 CPU: LCP medyan | Erişilebilirlik | Performans |
|---|---|---|---|---|
| Giriş `/login` | 241 (554 / 241 / 241) | 241 (270 / 241 / 241) | 100 | 100 |
| Eser arama `/buyer`, katalog sekmesi | 565 (566 / 565 / 565) | 244 (524 / 243 / 244) | 100 | 100 |
| Talepler `/buyer?sozlesme=0`, talepler sekmesi | 562 (562 / 562 / 562) | 562 (562 / 561 / 562) | 100 | 100 |

Başarısız erişilebilirlik denetimi yok. Lighthouse otomatik denetimleri WCAG 2.1 AA'nın tamamını kapsamaz; UI-9'daki klavye ve ekran okuyucu denetimleri ayrıca elle yapılmalı.

## NFR-PER-2: 20 eşzamanlı kullanıcı

| Ölçüm | Mac | 2 CPU / 4 GB |
|---|---|---|
| Toplam istek (60 sn), hata | 10.799, 0 | 11.456, 0 |
| İstek/sn | 180 | 191 |
| p50 / **p95** / p99 / en çok (ms) | 96 / **210** / 243 / 341 | 92 / **197** / 228 / 309 |
| 500 ms altı | %100 | %100 |

Uçlara göre (p50 / p95, ms):

| Uç | Mac | 2 CPU / 4 GB |
|---|---|---|
| `GET /api/auth/me` | 56 / 100 | 52 / 94 |
| `GET /api/payments/config` | 55 / 96 | 53 / 95 |
| `GET /api/works/{id}` | 92 / 138 | 86 / 132 |
| `GET /api/license-requests` | 91 / 140 | 85 / 132 |
| `GET /api/license-requests/{id}` | 102 / 148 | 97 / 140 |
| `GET /api/works` (liste) | 183 / 234 | 172 / 219 |
| `GET /api/works?q=a` (arama) | 183 / 238 | 171 / 221 |
| **`POST /api/auth/login`, 20 aynı anda** | 658 / **728** | 1.798 / **2.151** |

### Giriş neden yavaş: argon2'nin bilinçli yavaşlığı

Parolalar argon2id ile saklanır (`argon2-cffi` varsayılanları: 3 geçiş, 64 MiB bellek, 4 paralel şerit). Bu yavaşlık kasıtlıdır: veritabanı sızarsa parolaların kaba kuvvetle denenmesini pahalı kılar (NFR-GUV-1: Argon2id). Bir giriş tek parola doğrulaması yapar:

- **Tek doğrulama:** `backend` container'ında yaklaşık 21 ms (10 ölçümün medyanı).
- **20 eşzamanlı doğrulama:** toplam 620 ms (Mac, sınırsız). Her biri 64 MiB bellek ve birden çok çekirdek ister, bu yüzden aynı anda gelen girişler sıraya girer.
- **2 CPU'da:** aynı iş yaklaşık 5 kat daha az işlemciye düşer; son girişler 2 saniyeye yaklaşır (p95 2.151 ms).
- **Değişkenlik:** aynı gün önceki bir Mac ölçümünde p95 509 ms çıktı; 20 örnekli bir ani yükte değer bilgisayarın o anki yüküne bağlı.

Değerlendirme: giriş dış servise gitmediği için NFR-PER-2 kapsamında sayılır ve 20 kişinin **aynı saniyede** giriş yaptığı en kötü durumda hedefi aşar. Girişten sonraki bütün isteklerin p95'i 200 ms civarında. Gerçek kullanımda 20 kişinin aynı anda giriş yapması seyrektir. Argon2 ayarlarını düşürmek güvenliği zayıflatır; ister metnine "giriş, parola özeti nedeniyle hariç" notu eklenmesi ya da pilot sunucusunda ölçülüp kabul edilmesi ekip kararıdır (EKSIKLER.md).

## NFR-PER-3: 10.000 eserde arama

Süreler uç noktanın toplam süresidir (ms; süreç içinde, Nginx hariç; 1 ısınma + 20 ölçüm).

- **Önce:** 21.12.2026, `main` 9520aed; 10.028 eser, 10.020'si alıcıya görünür.
- **Sonra:** 22.12.2026, `arama-sql` (Codex r1 düzeltmeleri dahil); 10.040 eser, 10.028'i alıcıya görünür. Ana veri smoke testlerle büyüdüğü için şablon eser sayısı farklı.

| Sorgu | Sonuç | Önce, Mac p50 / p95 | Önce, 2 CPU p50 / p95 | **Sonra, Mac p50 / p95** | **Sonra, 2 CPU p50 / p95** |
|---|---|---|---|---|---|
| Liste (filtresiz, ilk 50) | 50 | 722 / 746 | 636 / 667 | **17 / 21** | **18 / 21** |
| Başlık kelimesi: `deniz` | 50 | 672 / 829 | 603 / 629 | **21 / 22** | **22 / 23** |
| Başlık, Türkçe: `şiirler` | 50 | 666 / 732 | 598 / 619 | **22 / 23** | **23 / 27** |
| Yazar soyadı | 50 | 667 / 704 | 596 / 619 | **23 / 27** | **24 / 27** |
| ISBN (tam) | 1 | 656 / 685 | 578 / 608 | **6 / 7** | **6 / 7** |
| Sonuçsuz: `zzzyok` | 0 | 658 / 740 | 575 / 604 | **3 / 4** | **4 / 6** |
| En çok sonuç (`limit=200`) | 200 | 767 / 792 | 675 / 695 | **53 / 58** | **56 / 79** |

**Önceki neden:** `GET /api/works` alıcıya görünen bütün eserleri ilişkileriyle yükleyip Python'da süzüp sıralıyordu.

**Değişiklik (`arama-sql`):** arama veritabanında yapılıyor.

- **Normalize fonksiyonu:** `eserlisans_normalize(text)` Python'daki `normalize_turkish` ile aynı kuralları uygular (İ→i, I→ı, küçük harf, NFKD, birleşik işaretleri at, ı/ç/ğ/ö/ş/ü/â/î/û katlama, baş/son boşluk; NULL → ''). Birleşik işaret ve boşluk kümeleri Python 3.13 (Unicode 15.1) `unicodedata`'sından üretildi. PostgreSQL testi Python'un tanıdığı bütün kod noktalarını tek başına ve iki harf arasında karşılaştırır. Fark yalnızca Python'un henüz tanımadığı, Unicode 16 ile gelen 83 kod noktasında kalır; ilk sürümde 2.364 fark vardı. Ayrı arama sütunu yok (DB-7).
- **Başlık:** normalize başlık üzerinde `pg_trgm` GIN ifade dizini (`ix_works_title_norm_trgm`).
- **Sıralama:** başlığa göre sıralama ve LIMIT için btree ifade dizini (`ix_works_title_norm_sirala`, `COLLATE "C"`).
- **Yazar adı:** `work_authors`/`users` üzerinden aranır.
- **ISBN:** benzersiz dizinle tam eşleşir.
- **Sınır:** veritabanında 50/200.

- **Dizinler:** `CREATE INDEX CONCURRENTLY` ile kurulur; canlı veritabanında `works` tablosuna yazma kilitlenmez.

Kalan süre çoğunlukla 50/200 eserin yanıta dönüştürülmesidir; veritabanı süresi 0,1–8 ms (aşağıda).

### EXPLAIN ANALYZE (10.000 eser)

`arama_10k.py` uç noktanın gönderdiği sorguyu parametreleriyle yakalayıp `EXPLAIN (ANALYZE, BUFFERS)` ile çalıştırır. PostgreSQL fonksiyonu gövdesiyle açar; dizin koşulunda bu yüzden `btrim(translate(...))` görünür. Değerler 22.12.2026'daki son ölçümden.

| Sorgu | Kullanılan dizin | Veritabanı süresi (Mac / 2 CPU) |
|---|---|---|
| Liste (filtresiz) | `Index Scan using ix_works_title_norm_sirala`: sıralama yok, ilk 50 satırda durur | 0,18 / 0,20 ms |
| Başlık `deniz` | `Bitmap Index Scan on ix_works_title_norm_trgm` + `ix_work_authors_author_id` | 2,7 / 3,6 ms |
| Başlık `şiirler` | `Bitmap Index Scan on ix_works_title_norm_trgm` | 3,3 / 5,7 ms |
| Yazar soyadı | `Bitmap Index Scan on ix_work_authors_author_id` (1.434 satır); başlık dizini 0 satır | 5,2 / 7,9 ms |
| ISBN (tam) | `Index Scan using uq_works_isbn`, `Index Cond: (isbn = '9789900006747')` | 0,96 / 1,5 ms |
| Sonuçsuz | `Bitmap Index Scan on ix_works_title_norm_trgm` (0 satır) | 0,14 / 0,31 ms |
| `limit=200` | `Index Scan using ix_works_title_norm_sirala` | 0,63 / 1,1 ms |

Örnek plan, `q=deniz` (21.12.2026 sonrası ilk ölçümün gerçek çıktısı; dizinler son ölçümde aynı; normalize ifadesi `NORM(...)` diye kısaltıldı, tampon satırları çıkarıldı):

```
Limit (actual time=2.386..2.392 rows=50)
  ->  Sort  Sort Key: NORM(works.title) COLLATE "C", works.id   Sort Method: top-N heapsort
        ->  Hash Semi Join (rows=333)   Hash Cond: (works.publisher_org_id = users.organization_id)   -- yayınevi askıda değil
              ->  Hash Join (rows=333)   Hash Cond: (works.id = works_1.id)
                    ->  Seq Scan on works (rows=10020)   Filter: (status = 'licensable')               -- 0,54 ms
                    ->  Hash -> HashAggregate (rows=333)   Group Key: works_1.id                      -- UNION
                          ->  Append
                                ->  Bitmap Heap Scan on works works_1 (rows=333)
                                      ->  Bitmap Index Scan on ix_works_title_norm_trgm (rows=333)
                                            Index Cond: (NORM(title) ~~ '%deniz%')
                                ->  Nested Loop (rows=0)                                              -- yazar adı
                                      ->  Seq Scan on users users_1 (rows=4)   Filter: NORM(ad soyad Yazar ID) ~~ '%deniz%'
                                      ->  Bitmap Index Scan on ix_work_authors_author_id
              ->  Hash -> Seq Scan on users (rows=5)   Filter: is_active AND role = 'publisher_staff'
Execution Time: 2.426 ms
```

Aramalarda dış `works` taraması bir sıralı taramadır (10.020 satır, yaklaşık 0,5 ms). Bu tarama aday kümesini durum ve yayınevi süzgeciyle birleştirir; eşleşmeyi bulan kısım dizinlerdir. `users` tablosu küçük olduğu için sıralı taranır.

## NFR-EMN-1 ve NFR-EMN-2: yedekleme ve geri yükleme

| Deneme | Yedek boyutu | Yedek alma | Geri yükleme (veritabanı oluşturma + pg_restore) | Karşılaştırma |
|---|---|---|---|---|
| Ana veritabanı (gerçek veri) | 104 KB | 365 ms (`yedekle.sh --simdi`, komut süresi) | 0,489 sn | 16 tablonun hepsinde satır sayısı eşit |
| 10.028 eserli geçici veritabanı | 372 KB | 149 ms | 376 ms | eser 10.028, koşul 10.032, onay 12.028, yazar bağı 12.028: iki tarafta eşit |

Yöntem:

1. `docker compose exec backup sh /betikler/yedekle.sh --simdi` ile yedek alındı.
2. `scripts/yedekten_geri_yukle.sh yedekler/<dosya> --sil` ile geçici bir veritabanına yüklendi.
3. Her tablonun `count(*)` değeri ana veritabanıyla karşılaştırıldı, sonra geçici veritabanı silindi.

Ana veritabanına yazılmadı. 2 saatlik hedefin çok altında; veri büyüdükçe süre artar, pilotta yeniden denenmeli.

### Felaket kurtarma denemesi (22.12.2026)

README'deki "Felaket kurtarma" adımları ayrı ve geçici bir compose projesinde (`-p eserlisans-fk`) denendi. Projenin kendi veritabanı birimi vardı ve dışa portu açılmadı; ana sisteme dokunulmadı.

1. Geçici sistem boş hâliyle kuruldu (`db`, `migrate`, `backend`).
2. Backend durduruldu, veritabanı `eserlisans_eski_<tarih>` adıyla kenara alındı.
3. Boş veritabanı oluşturuldu ve ana sistemin en yeni yedeği `pg_restore --no-owner --no-privileges` ile yüklendi.
4. `migrate` ve `backend` başlatıldı. Zamanlayıcı ve web, gerçek verinin kopyasıyla e-posta ya da iyzico sorgusu çıkmasın diye başlatılmadı.

| Ölçüm | Sonuç |
|---|---|
| Boş veritabanı oluşturma → backend sağlıklı | 12 sn |
| Alembic sürümü | `a1c3e5f70008` (head) |
| Tablo satır sayıları | 16 tablonun hepsi ana sistemle eşit |
| Uygulama rolü (`eserlisans_app`) ile okuma | 28 eser; `GET /api/works?q=istanbul` 200, `GET /api/license-requests` 200 |
| Eski veritabanı | `eserlisans_eski_20261222_0002` olarak duruyordu |

Deneme sonunda geçici proje kendi container, birim ve imajlarıyla silindi (`down -v --rmi local`).

## Yeniden çalıştırma

Depo kökünde, `docker compose` çalışırken:

```bash
# Bir kez: ölçüm hesabı. Kayıt e-posta gönderdiği için SMTP kapalıyken çalıştırın.
SMTP_SUNUCU= docker compose up -d backend
python3 scripts/olcum/hazirla.py
docker compose up -d backend

# Lighthouse
cd scripts/olcum && npm install && node lighthouse.mjs && cd ../..

# Yük testi (httpx gerekir: backend sanal ortamı)
backend/.venv/bin/python scripts/olcum/yuk_testi.py

# 10.000 eserde arama (önce bir yedek gerekir)
docker compose exec backup sh /betikler/yedekle.sh --simdi
scripts/olcum/arama_10k.sh

# Yedekten geri yükleme denemesi
scripts/yedekten_geri_yukle.sh yedekler/<dosya>.dump --sil
```

Container sınırı için ölçümden önce `docker update --cpus 2 --memory 4g --memory-swap 4g eserlisans-backend-1 eserlisans-db-1 eserlisans-web-1` çalıştırın. Ölçümden sonra `docker compose up -d --force-recreate` ile sınırlar kalkar.
