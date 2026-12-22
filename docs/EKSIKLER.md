# EserLisans — Sürüm 1.0 Eksikler Raporu

Tarih: 19.12.2026 · Kaynak: `docs/isterler.pdf` (İsterler Raporu v1.2) · Dal: `phase2-v12-uyum`

Bu belgenin **0. bölümü Aşama 2 (düzeltme) sonucudur** ve teslimde "bilinen eksikler" olarak sunulur.
1–10. bölümler Aşama 1'deki inceleme anının fotoğrafıdır (düzeltmelerden önce); güncel durum için 0. bölüme bakın.

---

## 0. Aşama 2 sonucu ve bilinen eksikler (19.12.2026)

### 0.1 Ölçülen sonuçlar

| Komut | Aşama 1 | Aşama 2 sonu |
|---|---|---|
| `pytest --cov=app` (SQLite, CI ile aynı) | 70 passed, %89 | **500 passed, 6 skipped** (yalnızca PostgreSQL testleri), **%92** |
| `TEST_DATABASE_URL=… pytest --cov=app` (PostgreSQL 18, `alembic upgrade head` ile) | çalıştırılmadı | **506 passed**, **%92** |
| `npm run build` | başarılı | başarılı |
| `docker compose up -d --build` | yalnızca veritabanı | **5 servis ayakta** (db, migrate, backend, scheduler, web) |

PostgreSQL'de ayrıca doğrulananlar (testlerle, `postgres_only` işaretli):
- **Satır kilidi (FR-4.6.10):** `_load_request(lock=True)` tutarken ikinci bağlantı `FOR UPDATE` alamıyor (`lock_timeout` hatası); kilit bırakılınca alabiliyor.
- **audit_log değiştirilemezliği (FR-4.10.4):** ham SQL `UPDATE`, `DELETE`, `TRUNCATE` tetikleyici mesajıyla ("audit_log table is append-only") reddediliyor; satır sayısı değişmiyor. Compose'da uygulama `eserlisans_app` rolüyle bağlanıyor ve `UPDATE audit_log` için "permission denied" alıyor (elle denendi).
- **Kısmi benzersiz indeksler:** talep başına ikinci başarılı ödeme (`uq_payments_one_succeeded_per_request`), eser başına ikinci onaylı koşul (`uq_license_terms_one_approved_per_work`) ve alıcı+eser başına ikinci açık talep (`uq_license_requests_one_open_per_licensee_work`, yeni) `IntegrityError` veriyor.
- Yeni migration'lar (`a1c3e5f70001`–`a1c3e5f70004`) PostgreSQL'de `downgrade` ve tekrar `upgrade` ile denendi.

Compose üzerinden elle denenenler: `http://localhost` → 301 → `https://localhost`; HSTS, `X-Content-Type-Options`, `X-Frame-Options` başlıkları; `/api/saglik` 200; kayıt 201, giriş 200; 10 hatalı giriş sonrası 429 (istemcinin gönderdiği `X-Forwarded-For` dikkate alınmıyor); günlük görev konteynerde `--once` ile çalıştı, `--loop` bir sonraki 03:30'u bekliyor.

### 0.2 Yapılanlar (her biri ayrı commit)

| Commit | Madde | İsterler |
|---|---|---|
| `0489c5d` | H1 Yayınevi onayı kaldırıldı (migration ile kolonlar silindi); hesap listesi, gerekçeli askıya alma/yeniden açma, e-posta, audit, A3 mesajı; Yönetici paneli yeniden | 4.1.6, 4.1.12, 4.1.14, 4.1.15, BR-10 |
| `e731674` | H2 Giriş hız sınırı: 5 dk içinde 10 hatalı deneme → 5 dk engel (IP + e-posta) | 4.1.13 |
| `329ca33` | H3 Davet kodu hesap açılmadan doğrulanır; A2 mesajı; başka e-posta reddi; kabul audit'i; kayıt ekranında yayınevi/eser ve kilitli e-posta | 4.1.8, 4.1.9 |
| `a910bb3` | H4 Yazar ID + e-posta birlikte → 422; yazar olmayan hesabın e-postası → 422; hata olursa oturum geri alınır | 4.2.6, 4.2.8, 4.13.3 |
| `221947a` | H5 Bedel 0–9.999.999.999,99 ve iki ondalık; oran iki ondalık; sınır değer testleri | 4.3.2, 4.3.4, 4.3.5 |
| `172a736` | H6 Revizyon açıklaması 5–1000; önerilen pay (tam sayı) ve bedel (migration); yayınevine %15 sonrası tutar; form önerilen değerlerle dolar | 4.4.3–4.4.5, DB-5 |
| `625a950` | H7 Başlık sırası, 50/200 sınırı; askıdaki yayınevinin eserleri gizli; alıcıya pay/e-posta/revizyon gizli; yönetici eser göremez; görünmeyen eser 404 | 4.5.1, 4.5.4, 4.5.6, 4.5.7, BR-1 |
| `29ceedd` | H8 Açık/aktif talep varken yeni talep 409 + kısmi benzersiz indeks | 4.6.3, BR-3 |
| `9993c21` | H9a Yuvarlama farkı yayınevine (Soru 1); B7: 22 tek + 6 çok yazarlı senaryo | 4.7.8, BR-7 |
| `33038f5` | H9b Gelir payı yöneticiye kapalı, satırlarda eser ve bedel; "Bu talep ödeme beklemiyor.", "Ödeme alınamadı."; sözleşmede hak/izin/süre/bedel | 4.7.1, 4.7.4, 4.7.10, 4.7.12 |
| `4639fc9` | H10 "Eserimi kullanıma kapat" için onay penceresi | UI-4, NFR-EMN-4 |
| `e1e41a6` | M1 Günlük görev: lisans bitişi, 7 gün ödeme zaman aşımı, tekrarsız 30 gün hatırlatması; tetikleyici migration'ı | 4.8.3, BR-8, BR-12 |
| `019951d` | M2 Yönetici talep, kullanım raporu, lisans raporu/CSV göremez; görünmeyen talep 404; audit'te bedel/pay yöneticiye "[gizli]"; rapor sırası ve talep listesinde rapor sayısı | 4.8.1, 4.8.4, 4.9.3, 4.9.4, 4.10.5, 4.11.4 |
| `36cbb83` | M7 Dockerfile'lar, Nginx (80→443, HSTS, başlıklar, öz imzalı sertifika), tam Compose (migrate, scheduler, restart), JWT anahtarı zorunlu ve `.env`'de, README | NFR-KAL-6/11, NFR-GUV-2/4/7 |
| `e17c391` | PostgreSQL'e özgü testler (satır kilidi, audit tetikleyicisi, kısmi benzersizler) | 4.6.10, 4.10.4, 4.7.11, 4.3.9 |
| `c6a4d87` | M6a Belirteç `sessionStorage`'da; "Çıkış" belirteci silip girişe yönlendirir | 4.1.17 |
| `233ea6d` | M6b 401 gelince oturum kapanır, giriş sayfası "Oturumunuzun süresi doldu" der | 4.1.16 |
| `39f8294` | M6c Ağ hatası ve 502/503/504'te "Sunucuya ulaşılamadı. Bağlantınızı kontrol edip yeniden deneyin."; form verileri korunur | 4.13.2 |
| `06e279f` | M6d Role göre sol menü; üstte ad, rol, kurum ya da Yazar ID; 768 px altında menü sayfanın üstünde (masaüstü ve 390 px ekran görüntüsüyle denetlendi) | UI-1 |
| `efea1fa` | M6e Doğrulama hataları Türkçe ve alan bazlı (`errors: [{field, label, message}]`); teknik hata kodu gösterilmez | 4.13.1, UI-3 |
| `25402b4` | L1 CSV: FR-4.11.2 sütunları, `;` ayırıcı, ondalıkta virgül, UTF-8 BOM, Türkçe başlık/değer, `eserlisans-lisans-raporu-YYYY-AA-GG.csv` | 4.11.2, 4.11.3 |
| `60f85d3` | M5 E-postalar Tablo 35'e göre: yayınevi adı, sayfa bağlantıları, ret gerekçesi, ücretsiz lisansta da aktifleşme bildirimi | 4.12.1 |

### 0.3 Bilinen eksikler (yapılmadı)

Neden: süre. Kullanıcının belirlediği sıra (Yüksek → M1, M2, M7 → M6 → L1 → M5) tamamlandı; aşağıdakiler kapsam dışında kaldı.

| # | Eksik | İsterler | Etki |
|---|---|---|---|
| — | Doğrulama mesajları formun üstündeki hata kutusunda alan adıyla listeleniyor; her alanın altında ayrı gösterilmiyor (UI-3 iki yolu da kabul ediyor). (Hata mesajlarındaki İngilizce durum adları ve teknik kodlar düzeltildi; ayrıntı 0.5.) | UI-3 | Düşük |
| M3 | Kullanım raporu mesaj metinleri rapordakiyle birebir değil (sıra ve yönetici kısıtı yapıldı) | 4.9.1 | Düşük |
| M4 | İşlem geçmişi olay listesi bütünüyle Tablo 32'ye göre denetlenmedi (askıya alma, yeniden açma, davet kabulü, ödeme zaman aşımı eklendi) | 4.10.1 | Düşük |
| — | Talepte her yazarın kararı adıyla ön yüzde gösterilmiyor (veri API'de var) | 4.8.2 | Düşük |
| — | Yazarın onay listesi yalnızca bekleyenlere süzülmüyor | 4.4.1 | Düşük |
| — | NFR-PER-1 ve NFR-KAL-3 yalnızca geliştirici bilgisayarında ölçüldü (karşılıyor: LCP ≤ 565 ms, erişilebilirlik 100); pilot sunucusunda tekrarlanmalı. UI-10 (360 px) ve UI-9'un elle WCAG denetimi yapılmadı | UI-9, UI-10, NFR-PER-1, NFR-KAL-3 | Düşük |
| — | 20 eşzamanlı girişte p95 728 ms (Mac) / 2.151 ms (2 CPU): argon2id bilinçli olarak yavaş (NFR-GUV-1). Girişten sonraki istekler p95 ≈ 200 ms. Ekip kararı: ister notu ya da pilot sunucusunda ölçüm | NFR-PER-2 | Düşük |

### 0.4 Varsayımlar ve sınırlamalar (bilinçli kararlar)

- **Askıdaki yayınevi (H7, BR-1, FR-4.2.11) — varsayım, ekip onayladı:** Raporda "yayınevi askıda" kurum düzeyinde geçiyor, ama askıya alma hesap düzeyinde yapılıyor. Varsayım: kurumun **aktif Yayınevi Yetkilisi hesabı kalmadıysa** yayınevi askıda sayılır; eserleri aramada görünmez ve talep alınamaz (BR-1). Askıdaki yetkili giriş yapamadığı için eser de kaydedemez (FR-4.2.11). Kurumda birden çok yetkili varsa biri askıdayken eserler görünmeye devam eder. Bu yorum BR-1 ve FR-4.2.11 ile tutarlı kabul edildi.
- **Yuvarlama (Soru 1 cevabı):** Her yazar payı ayrı yuvarlanır, yayınevi kalanı alır. Çok küçük bedellerde (örn. 0,04 TL) yarım kuruş yukarı yuvarlama yazar toplamını havuzun üstüne çıkarabildiği için fazlalık kuruş kuruş o anda en büyük yazar payından (eşitlikte son yazardan) düşülür; hiçbir pay negatif olmaz (testler: B7 çok yazarlı 6. senaryo, inceleme bulgusu 0,06 TL / 6 yazar, 275 durumlu değişmez testi).
- **Tek arka uç süreci (bilinen kısıt, README'de de yazılı):** Giriş hız sınırı sayaçları süreç belleğinde; bu yüzden arka uç **tek uvicorn süreciyle** çalışıyor (iki worker'da sınır ikiye bölünüyordu — Compose testinde bulundu ve düzeltildi). Pilot ölçeği (20 eşzamanlı kullanıcı, NFR-PER-6) için yeterli. Arka uç yeniden başlarsa sayaçlar sıfırlanır. Ölçeklemek için paylaşılan bir sayaç (PostgreSQL/Redis) gerekir.
- **Gerçek IP:** `get_client_ip` `X-Forwarded-For`'un ilk değerini kullanıyor. Compose'da Nginx bu başlığı istemci değeriyle **ezdiği** için güvenli; arka uç doğrudan (Nginx'siz) açılırsa başlık sahtelenebilir.
- **Günlük görev yalnızca `scheduler` servisinde:** Yöneticinin elle tetikleme ucu (`/api/licenses/expire-overdue`) incelemede kaldırıldı; `as_of` parametresiyle bütün lisansları geri alınamaz biçimde bitirebiliyordu (BR-10). Elle çalıştırmak için: `docker compose exec backend python -m scripts.daily_jobs --once`.
- **Yerel veritabanı şifresi:** `config.py`'deki `DATABASE_URL` varsayılanı yalnızca yerel geliştirme adresi (Compose'da `.env`'den gelir). JWT anahtarının kodda varsayılanı kaldırıldı.
- **Sertifika:** Yerelde öz imzalı; pilotta DuckDNS + Let's Encrypt (A-7, README).

### 0.5 İnceleme durumu

Test sayısındaki artışın 275'i gelir paylaşımı değişmez testinin parametreli durumlarıdır (`test_revenue_split_invariants`).

İki bağımsız inceleme çalıştırıldı (raporlar `docs/reviews/`):
- **Codex** (`codex exec -s read-only`): r1 REVISE (1 HIGH) → r2 PASS → r3 (yeni commit sonrası) REVISE (1 HIGH) → **r4 PASS** (HEAD `b86c11c`, kodda son değişiklik).
- **Brutally Honest Review** (ayrı bağlamdaki alt ajan): r1 REVISE (1 Kritik, 2 Yüksek) → r2 REVISE (1 yeni Kritik) → **r3 PASS** (`3d793ac` üzerinde; sonrasında gelen `b86c11c` bu turun kapsamında değil, onu Codex r4 inceledi).

Düzeltilen Kritik/Yüksek bulgular:
1. **Negatif yazar payı (Kritik, r1):** çok küçük bedelde (0,06 TL, 6 yazar) yuvarlama fazlası son yazarı −0,02'ye düşürüyordu; kart çekildikten sonra DB CHECK hatası. Fazlalık artık kuruş kuruş en büyük paydan düşülüyor.
2. **Denetim kaydında komisyon (Yüksek, r1):** `payment.succeeded` içindeki `platform_commission` yöneticiye açıktı (bedel geri hesaplanabiliyordu). Gizleme artık anahtar adı kalıbıyla da yapılıyor (FR-4.10.5).
3. **Yöneticinin toplu süre bitirmesi (Yüksek, r1; Codex HIGH):** `/api/licenses/expire-overdue?as_of=…` bütün lisansları geri dönüşsüz bitirebiliyordu (BR-10). Uç kaldırıldı.
4. **Pay toplamı %100'ü aşabiliyordu (Kritik, r2):** lisansa açık esere sonradan yazar daveti payları %150'ye çıkarıyor, ödemede kart çekildikten sonra 500 alınıyordu. Davet yalnızca onay bekleyen esere ve boşta kalan payla; eser ancak paylar tam %100 ise lisansa açılıyor; pay dağılımı karttan çekmeden önce hesaplanıyor (bozuksa 409, kart çekilmez).
5. **Süresi dolan davet eseri kilitliyordu (Codex HIGH, r3):** 14 günü geçen bekleyen davet onay sayımında sayılıyor, aynı e-postaya yeniden davet de engelleniyordu. Davet ve onay işlemlerinde süresi dolan davetler artık "expired" yapılıyor; yayınevi yeniden davet gönderebiliyor.

İncelemelerden sonra kullanıcı isteğiyle yapılan ek düzeltmeler:
- **Hata mesajlarında İngilizce durum adı / teknik kod (UI-3, YER-1):** 409 mesajları artık ön yüzdeki Türkçe etiketleri kullanıyor (ör. "Talep “Ödeme Bekleniyor” durumundan “Talep Edildi” durumuna geçirilemez."); `(split_percent)`, `(Bearer token)`, `idempotency` gibi teknik kodlar kaldırıldı; çerçevenin İngilizce varsayılanları ("Not Found", "Method Not Allowed") Türkçeye çevriliyor. Ön yüz talep etiketleri rapordaki adlara eşitlendi ("Hak Sahipleri Onayı Bekleniyor", "Onaylandı", "Aktif"). Test: `tests/test_turkce_mesajlar.py` bütün `detail`/`ValueError` metinlerini tarar ve etiketlerin ön yüzle aynı olduğunu denetler.

### 0.6 Review notları (düzeltilmedi — Orta/Düşük önem)

Kullanıcı kuralı gereği yalnızca Kritik/Yüksek bulgular düzeltildi; aşağıdakiler bilinen not olarak bırakıldı (sonradan düzeltilenler "Düzeltildi" diye işaretli).

| # | Kaynak | Yer | Not | Önerilen düzeltme |
|---|---|---|---|---|
| R1 | BHR r1, Codex r1 | `works.py` (koşul kararı, kullanılamaz işaretleme), `reports.py` (kullanım raporu), `licensing.py` (talep oluşturma) | Görmediği kayıt için 404 yerine 403/409 dönüyor; kaydın varlığı sızıyor (Tablo 37). | Bu uçlarda görünürlük koşulu tutmazsa 404 "… bulunamadı." |
| R2 | BHR r1 | `licensing.py` ödeme | 7 günlük ödeme süresi (BR-12) yalnızca gece görevinde uygulanıyor; görev çalışmadan önce süresi geçen talep ödenebiliyor. | Ödemede `contract_accepted_at + 7 gün < şimdi` ise 409. |
| R3 | Codex r1 | migration `a1c3e5f70004` | Yükseltmeden önce `awaiting_payment` olan talepler `contract_accepted_at = NULL` alıyor; günlük görev bunları hiç zaman aşımına uğratmıyor. Pilotta veri yok; üretim verisi varsa önemli. | Migration'da `updated_at` ile doldurma. |
| R4 | BHR r1 | `reports.py` CSV | **Düzeltildi:** `=`, `+`, `-`, `@` (ayrıca tab ve satır başı) ile başlayan metin hücrelerinin başına `'` ekleniyor; sayı hücreleri değişmiyor. Test: `test_csv_export_neutralises_formula_injection`, `test_csv_safe_escapes_formula_cells`. | — |
| R5 | BHR r1 | `docker-compose.yml` | `MIGRATION_DATABASE_URL` (şema sahibi parolası) backend ve scheduler konteynerlerine de geçiyor. | Yalnızca `migrate` servisine vermek. |
| R6 | BHR r1 | `core/security.py` | Hız sınırlayıcının sözlükleri rastgele e-postalarla sınırsız büyüyebilir (tek süreç, bellek). | Süresi geçen anahtarları periyodik temizlemek / üst sınır. |
| R7 | BHR r1 | `frontend/nginx.conf` | `/docs`, `/redoc`, `/openapi.json` dışarıya açık. `/assets/` bloğu `Referrer-Policy` başlığını düşürüyor. | Üretimde dokümanları kapatmak; başlığı bloğa da eklemek. |
| R8 | Codex r1 | `scripts/db_roles.sql` | Rol, depodaki varsayılan parolayla oluşturuluyor; ardından gelen parola değişimi başarısız olursa bilinen parola kalır. | Rolü parolasız oluşturup parolayı ortamdan aynı işlemde vermek. |
| R9 | BHR r2 | `licensing.py` ücretsiz lisans denetim kaydı | `free_license: true` anahtarı gizlenmiyor (yönetici bedelin 0 olduğunu görür); serbest metin `comment`/`reason` alanlarında tutar yazılmışsa o da görünür. | `free_license`'ı gizli anahtarlara eklemek. |
| R10 | BHR r2 | `works.py` davet | Süresi dolan davetler r3 düzeltmesiyle "expired" yapılıyor; ancak süresi dolmamış bir daveti yayınevinin iptal edebileceği bir uç yok (14 gün beklemek gerekir). | Davet iptal ucu. |
| R12 | BHR r3 | `PublisherPanel.tsx` davet düğmesi | Yeni eserde paylar zaten %100 olduğundan "Yazar Davet Et" çoğu zaman 422 alır; düğme yalnızca boşta pay varken gösterilmeli. | Yanıtta boş payı döndürüp düğmeyi buna göre göstermek. |
| R13 | BHR r3 | `licensing.py` ödeme | Pay dağılımı geçersizken kartın çekilmediğini kanıtlayan ayrı bir regresyon testi yok (kod sırası doğru). | Ödeme adaptörünü izleyen bir test. |
| R14 | BHR r3 | `works.py` davet ucu | Kayıtlı bir hesabın e-postasına davet engellenmiyor (FR-4.2.8/4.2.9 yalnızca eser kaydında); bu davet kabul edilemez ve 14 gün dolana kadar onayı bekletir. | Kayıtlı e-postada yazar ise doğrudan bağlamak, değilse 422. |
| R15 | BHR r3, Codex r4 | `works.py` / `auth.py` | Davet bitiş sınırı iki yerde farklı (`<=` / `<`; mikro saniyelik pencere); `_aware` ile `auth._as_utc` aynı işi yapıyor. | Ortak yardımcı fonksiyon. |
| R16 | BHR r3 | `AuthorPanel.tsx` | Revizyon formu başka esere geçerken önerilen pay/bedel alanları sıfırlanmıyor. | Form açılış/vazgeç'te alanları sıfırlamak. |
| R11 | BHR r2 | `frontend/src/components/AuditLogSection.tsx` | Yalnızca yeni değer gösteriliyor (eski değer yok); iç içe değerler "[object Object]"; "organization" filtresi hiçbir kayda karşılık gelmiyor. | Eski → yeni gösterimi, `JSON.stringify`. |
| R17 | Codex (son iki commit: `26d9503`, `9b868ec`) | `backend/tests/test_turkce_mesajlar.py` | Mesaj tarama testi, metni bir fonksiyon çağrısıyla üretilen `detail` ifadelerinin içeriğine bakmıyor; ileride böyle yazılan bir mesaj teknik terim içerse de test geçer. Bugün bu biçimde yalnızca `works.py`'deki iki `detail=str(exc)` var; metinleri `isbn_service.py`'deki `ValueError`'lardan geliyor ve test onları ayrıca tarıyor. | Desteklenmeyen mesaj ifadelerini testte hata olarak işaretlemek. |

### 0.7 iyzico sandbox ödemesi (21.12.2026, dal `iyzico-sandbox`)

| FR / NFR / BR | Durum | Not |
|---|---|---|
| 4.7.5 | T | iyzico Checkout Form: kart iyzico sayfasına girilir; geri dönüş yalnızca `token` taşır |
| 4.7.6 | T | Başarı retrieve + imza + tutar + talep no doğrulanınca tek işlemde (`finalize_payment_success`, simülasyonla ortak). İmza formülü canlı ödenmiş işlemle doğrulandı |
| 4.7.10 | T | Ret, sayfa açıkken kesin değildir (iyzico aynı sayfada yeni kartla denemeye izin verir); token süresi dolunca "ödeme yok" kanıtıyla `failed` + neden, durum "Ödeme Bekleniyor"da kalır, yeni deneme açılır |
| 4.7.11 | T | Aynı anahtar ya da yeniden "öde" aynı sayfayı döndürür; aynı anda tek bekleyen ödeme; çift geri dönüş satır kilidi + kısmi benzersiz indeksle tek ödeme (PG testi) |
| BR-12 | T | İncelemedeki ödeme 7 gün kuralını durdurmaz; talep "Süresi Doldu" olur, kritik günlük + e-posta |
| BR-10 | T | Elle sonuçlandırma yönetici uç noktası değil, işletme betiği (`scripts/iyzico_odeme_sonuclandir.py`, gerekçe zorunlu, audit) |
| NFR-EMN-5 | T | Ödeme penceresinde "Test ortamı: gerçek para çekilmez" |
| NFR-KVKK-3 | T | iyzico'ya sabit sandbox alıcı bilgisi ve ödeme başına kimlik (`EL-ODEME-<no>`); kullanıcıdan TCKN/adres/telefon alınmaz |

Canlı sandbox gözlemleri (21.12.2026, `backend/tests/fixtures/iyzico`, maskeli): ödenmiş işlem imzalı ve
formülümüzle doğrulanıyor; reddedilen kart (10051) ve hiç ödenmemiş sayfa (5122) yanıtları **imzasız**;
iyzico reddi kendi sayfasında gösterip geri dönüş göndermiyor; tüm yanıtlar HTTP 200. Sayfa süresi dolduktan sonra (≈37 dk) ödenmiş
token hâlâ imzalı SUCCESS, reddedilen FAILURE 10051, ödenmemiş 5122 döndürüyor; 5122 ödenmiş işlemde görülmedi.
Aynı sayfada önce reddedilip sonra ödenen işlemde retrieve son denemeyi (imzalı SUCCESS) döndürüyor.

Bilinen sınırlar ve açık maddeler:
- Ret ve hata yanıtları imzasız olduğundan "başarısız" kararı imzaya değil, token süresinin dolmasına ve
  bağlamaya dayanır: 5122 bizim token'ımızla yapılan kimliği doğrulanmış sorgunun cevabıdır (yanıtta token
  yok; conversationId yalnızca yankıdır), FAILURE'da token ve basketId eşleşmelidir. Geri dönüş gelmişse
  ret kanıt sayılmaz. Ret, token süresi (35 dk) dolduktan sonra kesinleşebilir: alıcı yeniden "öde" derse
  hemen, aksi hâlde bir sonraki günlük görevde (en geç ≈24 saat).
- iyzico webhook'u yok (herkese açık HTTPS ister); kayıp geri dönüş başlatmada ve günlük görevde retrieve ile sonuçlanır.
- İade uç noktası yok: ödenmiş ama lisans açılamayan ödeme incelemeye alınır, iade iyzico panelinden yapılıp betikle `basarisiz` işaretlenir.
- "Ödemeniz alınamadı" e-postası Tablo 35'te yok; incelemedeki ödeme için verilen "e-postayla bildirilecek" sözü nedeniyle eklendi.
- **Açık (Codex r3, sahip kararıyla düzeltilmedi):** 5122 yanıtı token/sepet numarası taşımaz; "ödeme yok"
  kanıtı olarak bağlaması kendi token'ımızla yaptığımız kimliği doğrulanmış sorgudur. Ödenmiş token canlıda
  süre dolduktan sonra (≈39 dk) ve ret-sonra-başarıda imzalı SUCCESS döndürdü; geri dönüş gelmişse 5122 kanıt
  sayılmaz. Doğrulanmamış: ≈24 saat sonra ödenmiş token'ın yanıtı (günlük görevin sorduğu yaş).
- **Kapandı (BHR r4, MINOR):** betik, iyzico SUCCESS diyip imzası doğrulanamıyorsa `basarisiz`ı yalnızca
  `--iade-edildi` ile yazar (d16b839, test `test_betik_imzasi_dogrulanamayan_basarida_iadesiz_basarisiz_yazmaz`).
- **Açık (BHR r4, MINOR):** betik iyzico "ödeme yok" derken `basarili`yı reddetmiyor, doğrulanmamış SUCCESS'te paymentId'yi ve fraudStatus -1'i
  denetlemiyor; iyzico sorgu sonucunu operatöre göstermiyor. `callback_received_at` settle hata verirse
  kayboluyor. Süresi dolmuş talepte incelemede olmayan bekleyen ödeme için de "e-postayla bildirilecek" notu
  çıkıyor (o durumda e-posta gitmiyor). NIT: model → router tembel içe aktarımı; kayıp geri dönüşün "öde"de
  sonuçlanmasında `idempotent_replay=True`.
- **5126 (21.12.2026, canlı ölçüm):** "Gönderilen token üye işyerine ait değildir". iyzico belgelerinde
  (hata kodları ve Checkout Form retrieve sayfaları) tanımı yok. Anahtarlar yenilendikten sonra eski
  token'ların hepsi, ÖDENMİŞ olanlar da (ödeme 1 ve 4, önce imzalı SUCCESS), 5126 döndürdü; daha sonra açılan
  ödenmemiş ödeme 15 normal 5122 döndürdü. Ödeme 3 aynı gün önce 5122 döndürüyordu. 5126 ödeme yokluğunu göstermez, token'ın başka üye işyeri kimliğiyle
  oluşturulduğunu gösterir; bu yüzden "ödeme yok" kanıtı sayılmaz, ödeme incelemede kalır (fikstürler
  `*_anahtar_yenilendi_5126.json`). Ödenmiş token'ın ≈24 saat sonraki yanıtı hâlâ ölçülmedi (anahtar
  yenilemesi eski ölçümü bozdu).
- **Açık (5126 ile ilgili):** anahtar yenilemesinden önce açılmış bekleyen ödeme (ödeme 3) artık iyzico'ya
  sorulamıyor; eski anahtarın panelinden bakılıp betikle sonuçlandırılmalı. Betik 5126'da iyzico'nun görüşünü
  bilmediği için `basarisiz`ı `--iade-edildi` olmadan kabul ediyor; anahtar yenilenmeden önce bekleyen
  iyzico ödemeleri sonuçlandırılmalı.
- **Ölçülmedi:** 3DS bilerek başarısız olunca iyzico'nun geri dönüş gönderip göndermediği (gönderirse ödeme
  incelemeye düşer); 3DS sayfası açıkken retrieve; 1800 sn sonra sayfanın ödeme alıp almadığı.
- Şekil 12'deki `402 Ödeme alınamadı` Tablo 37 ile çelişiyor (uygulama 200 + `failed` döner); şekil güncellenecek.

### 0.8 Yedekleme ve performans ölçümleri (21.12.2026, dal `yedek-ve-olcum`)

Ayrıntılı tablolar: [olcum-sonuclari.md](olcum-sonuclari.md).

- **NFR-EMN-1 (yapıldı, bir kısmı elle):**
  - `docker-compose.yml`'a `backup` servisi eklendi: her gece 03:00 (Europe/Istanbul) `pg_dump` ile tam yedek alır, `./yedekler/eserlisans_YYYY-MM-DD_SSDD.dump` (depoya girmez).
  - 7 günden eski yedekler silinir; silme denendi.
  - **Sunucu dışı kopya otomatik değil:** README'de elle yapılacak adım olarak yazılı. Elle yapıldığı için 24 saatlik veri kaybı sınırı kopyanın düzenli alınmasına bağlı.
- **NFR-EMN-2 (denendi):** `scripts/yedekten_geri_yukle.sh` yedeği geçici bir veritabanına yükler ve tablo satır sayılarını ana veritabanıyla karşılaştırır.
  - Gerçek veride: 0,49 sn, 16/16 tablo eşit.
  - 10.000 eserli veride: 0,38 sn.
  - **Felaket kurtarma (22.12.2026, dal `arama-sql`):** README'deki "Felaket kurtarma" adımları geçici bir compose projesinde denendi. Boş veritabanından sağlıklı backend'e 12 sn sürdü, 16/16 tablo eşit çıktı; ana veritabanına dokunulmadı.
- **Ölçümler:** NFR-PER-1, NFR-KAL-3 ve NFR-PER-2 (genel API, p95 ≈ 200 ms) geliştirici bilgisayarında karşılanıyor. NFR-PER-2'de giriş karşılanmıyor (0.3).
- **NFR-PER-3 ve DB-7 (22.12.2026, dal `arama-sql`):** eser araması artık veritabanında yapılıyor.
  - 10.000 eserde süre 656–767 ms'den 3–56 ms'ye indi (p50, Mac ve 2 CPU; p95 en çok 79 ms).
  - Normalize başlık üzerinde `pg_trgm` GIN ifade dizini, sıralama için btree ifade dizini; yazar adı `work_authors`/`users` üzerinden, ISBN tam eşleşmeyle (dizin). EXPLAIN ANALYZE çıktısı [olcum-sonuclari.md](olcum-sonuclari.md)'de.
  - Davranış farkı: `q` ile ISBN'in bir parçası artık eşleşmiyor; yalnızca tam ISBN eşleşiyor (FR-4.5.3).
  - Davranış farkı: birden çok yazarlı eserde `q`, iki yazarın adına yayılan bir metinle ("Ayşe Yılmaz Mehmet") artık eşleşmiyor; her yazar ayrı aranıyor.
  - Ölçümler Mac ve her container'ı 2 CPU / 4 GB'a sınırlanmış hâlde yapıldı; pilot sunucusu (B2s) değil.
  - Betikler: `scripts/olcum/`.

---

**Özet:** Kod 27.11.2026'da raporun **v1.0** sürümüne göre yazılmış; v1.1/v1.2'de gelen değişiklikler (yayınevi onayının kaldırılması, hesap askıya alma, 10 deneme/5 dk hız sınırı, 7 günlük ödeme süresi, yeni CSV sütunları, Sistem Yöneticisi gizliliği — BR-10) koda işlenmemiş. Testler yeşil, kapsam hedefin üstünde; ama birçok "Yüksek" öncelikli ister rapora uymuyor ve `docker compose up` sistemi ayağa kaldırmıyor (yalnızca veritabanı var).

Kısaltmalar: **T** = Tam, **K** = Kısmi, **Y** = Yok. Dosya yolları `backend/app/` altındadır (aksi belirtilmedikçe). Her bulgu kod okunarak tespit edildi; ölçülenler ayrıca belirtildi.

---

## 1. Test ve derleme sonuçları (ölçüldü, 19.12.2026)

| Komut | Sonuç |
|---|---|
| `cd backend && python -m pytest -q --cov=app` (SQLite, CI ile aynı) | **70 passed**, 0 failed, 2 uyarı (Starlette deprecation) |
| Kod kapsamı (satır) | **%89** (1927 satır, 207 eksik) — hedef ≥%70 ✓ (NFR-KAL-7) |
| `cd frontend && npm ci && npm run build` | **Başarılı** (tsc + vite, 105 modül) |

Kapsamı düşük modüller: `core/email.py` %43, `services/isbn_service.py` %63, `services/payment_service.py` %79, `routers/works.py` %81, `routers/licensing.py` %82.

Not: Testler varsayılan olarak SQLite'ta koşuyor. PostgreSQL tetikleyicileri, `FOR UPDATE` satır kilidi ve pg_trgm dizini testlerde **çalıştırılmıyor**. PostgreSQL ile test koşusu yapılmadı.

---

## 2. Fonksiyonel isterler

### 4.1 Hesap Yönetimi ve Kimlik Doğrulama (Yüksek)
| FR | Durum | Kodda | Not | Test |
|---|---|---|---|---|
| 4.1.1 | T | `schemas/auth.py:43`, `routers/auth.py:104` | KVKK onayı ve zamanı kaydediliyor | test_auth_and_admin.py |
| 4.1.2 | T | `schemas/auth.py:10-13,45` | | test_auth_and_admin.py |
| 4.1.3 | T | `schemas/auth.py:32` | | — |
| 4.1.4 | T | `routers/auth.py:48-54`, DB `uq_users_email_lower` | | test_auth_and_admin.py |
| 4.1.5 | T | `core/security.py:48` | | test_auth_and_admin.py |
| 4.1.6 | **Y** | `routers/auth.py:76-81`, `api/deps.py:57-67` | Yayınevi kurumu `pending` açılıyor; Sistem Yöneticisi onayı olmadan eser kaydedilemiyor (v1.0 davranışı). Hoş geldin e-postası da onay beklediğini söylüyor (`auth.py:156-160`). | test eski davranışı doğruluyor |
| 4.1.7 | T | `scripts/seed.py:163` | Kayıt formunda `admin` rolü yok (`schemas/auth.py:35`) | — |
| 4.1.8 | K | `routers/auth.py:111-133` | Geçerli davette bağlanıyor; ancak davet kabulü işlem geçmişine ayrı yazılmıyor | test_works.py |
| 4.1.9 | **K** | `routers/auth.py:119-133` | Yanlış e-posta, süresi dolmuş ya da kullanılmış kod **sessizce yok sayılıyor**; A2 mesajı ("Davet bulunamadı, süresi doldu ya da daha önce kullanıldı.") yok | — |
| 4.1.10 | T | `core/security.py:28`, `config.py:17` | 60 dk JWT | test_auth_and_admin.py |
| 4.1.11 | T | `routers/auth.py:191,198` | "E-posta veya şifre hatalı." | — |
| 4.1.12 | **K** | `api/deps.py:37` | Askıdaki hesabın belirteci reddediliyor ✓; girişte A3 mesajı ("Hesabınız askıya alınmıştır…") yerine genel hata dönüyor (`auth.py:187`) | — |
| 4.1.13 | **K** | `core/security.py:85` | **5** deneme/5 dk; rapor **10** deneme/5 dk diyor | test_auth_and_admin.py (5'e göre) |
| 4.1.14 | **Y** | `routers/admin.py` | Yalnızca yayınevi listesi var; tüm hesapları listeleyen uç nokta yok | — |
| 4.1.15 | **Y** | `routers/admin.py:36` | Askıya alma/yeniden açma yok; yerine yayınevi onay/ret var | — |
| 4.1.16 | K | `api/deps.py:30` | Arka uç 401 ✓; ön yüz oturum ortasında 401 gelince giriş sayfasına yönlendirmiyor (`frontend/src/api/client.ts:72`) | — |
| 4.1.17 | **K** | `frontend/src/api/client.ts:4` | Belirteç `localStorage`'da; rapor (Bölüm 3.4) `sessionStorage` istiyor | — |

### 4.2 ISBN ile Eser Kaydı (Yüksek)
| FR | Durum | Kodda | Not | Test |
|---|---|---|---|---|
| 4.2.1 | T | `services/isbn_service.py:47-70` | ISBN-10 → ISBN-13 dönüşümü ✓ | test_isbn.py, test_works.py |
| 4.2.2 | T | `services/isbn_service.py:150` | Zaman aşımı 4 sn (≤5 ✓) | test_works.py |
| 4.2.3 | T | `services/isbn_service.py:175-187` | | test_works.py |
| 4.2.4 | T | `routers/works.py:251-275` | Mesaj metni rapordakiyle aynı değil ("Bu ISBN hiçbir katalogda bulunamadı.") | test_works.py |
| 4.2.5 | T | `routers/works.py:243` | 409 | test_works.py |
| 4.2.6 | K | `schemas/works.py:43` | Hiçbiri yoksa reddediliyor; **ikisi birlikte** verilirse reddedilmiyor | — |
| 4.2.7 | T | `routers/works.py:292` | 404 | — |
| 4.2.8 | **Y** | `routers/works.py:297-313` | Yazar olmayan hesaba ait e-posta reddedilmiyor, o adrese **davet gönderiliyor** | — |
| 4.2.9 | T | `routers/works.py:109-142` | 14 gün, tek kullanımlık, SHA-256 özet | test_works.py |
| 4.2.10 | T | `routers/works.py:324-333` | | test_works.py |
| 4.2.11 | K | `api/deps.py:57` | Askı değil "kurum onaylı mı" denetleniyor | — |
| 4.2.12 | T | `schemas/works.py:41,76-80` | Mesaj rapordakiyle aynı değil ("Yazarların pay oranları toplamı 100 olmalıdır.") | — |

### 4.3 İzin Seviyesi ve Lisans Koşulları (Yüksek)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.3.1 | T | `schemas/works.py:51` | Varsayılan "Kullanılamaz" ✓ |
| 4.3.2 | **K** | `schemas/works.py:52` | Üst sınır (9.999.999.999,99) ve en çok 2 ondalık denetimi yok; büyük değer DB'de 500 hatası verir |
| 4.3.3 | T | `routers/licensing.py:458` | |
| 4.3.4 | T | `schemas/works.py:54` | 1–120, varsayılan 36 |
| 4.3.5 | K | `schemas/works.py:55-63` | 2 ondalık denetimi yok |
| 4.3.6 | T | `routers/works.py:519` | |
| 4.3.7 | T | `routers/works.py:522-548` | |
| 4.3.8 | T | `models/licensing.py:31` (talep `terms_id`'ye bağlı) | |
| 4.3.9 | T | `routers/works.py:534`, DB `uq_license_terms_one_approved_per_work` + `license_terms_guard` | |

Test: test_works.py (koşul değişikliği ve sürümleme). Sınır değer testleri (0 TL, 1/120 ay, %0/%100) yok.

### 4.4 Eser Kaydının Yazar Tarafından Onayı (Yüksek)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.4.1 | K | `routers/works.py:431` | Yazar tüm eserlerini görüyor; "onay bekleyenler" süzgeci ön yüzde |
| 4.4.2 | T | `routers/works.py:645-669` | Bütün yazarlar + bekleyen davet yoksa onaylı |
| 4.4.3 | **K** | `schemas/works.py:83-91` | Açıklama zorunlu ama 5–1000 alt sınırı yok; **önerilen pay (tam sayı) ve bedel alınmıyor**, DB'de sütun yok |
| 4.4.4 | T | `routers/works.py:639-642, 688` | |
| 4.4.5 | **Y** | — | Yayınevi ekranında önerilen değerler ve %15 sonrası yayınevi tutarı yok |
| 4.4.6 | T | `routers/works.py:708-770` | |
| 4.4.7 | T | `routers/licensing.py:195-208` | Aktif lisanslara dokunulmuyor |
| 4.4.8 | T | `routers/works.py:598, 719` | 403 |
| 4.4.9 | T | `routers/works.py:608` | 409 |

UI-4: "Eserimi kullanıma kapat" için ikinci onay penceresi yok (`frontend/src/pages/AuthorPanel.tsx:112`). Test: test_works.py.

### 4.5 Eser Arama ve Görüntüleme (Yüksek)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.5.1 | K | `routers/works.py:427` | Yayınevi hesabı askıdaysa eser yine listeleniyor (BR-1) |
| 4.5.2 | T | `services/isbn_service.py:32`, `routers/works.py:449-472` | Python'da süzülüyor |
| 4.5.3 | T | `routers/works.py:439-445, 466` | |
| 4.5.4 | **Y** | `routers/works.py:447` | Başlığa göre değil **oluşturulma tarihine** göre sıralı; 50/200 sınırı yok |
| 4.5.5 | T | — | LIKE kullanılmadığı için dolaylı olarak doğru |
| 4.5.6 | **Y** | `routers/works.py:63-106` | Lisans Alıcısı yazar **e-postalarını**, yazar payını, revizyon notlarını ve davetleri görüyor |
| 4.5.7 | K | `routers/works.py:146` | Sistem Yöneticisi eser ayrıntısını görebiliyor; ayrıca yetkisiz erişim 403 dönüyor |

A1 boş sonuç mesajı ön yüzde farklı ("Arama ölçütlerine uygun lisanslanabilir eser bulunamadı."). Test: test_works.py (Türkçe arama var; sıralama/sınır/gizlilik testi yok).

### 4.6 Lisans Talebi ve Değerlendirme (Yüksek)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.6.1 | T | `schemas/licensing.py:20-23` | |
| 4.6.2 | T | `routers/licensing.py:211-218` | |
| 4.6.3 | **Y** | — | Aynı alıcının aynı esere açık/aktif talebi varken yeni talep **engellenmiyor** (BR-3) |
| 4.6.4 | T | `routers/licensing.py:222` | |
| 4.6.5 | T | `routers/licensing.py:227-234` | Tek işlemde "Talep Edildi" → "Hak Sahipleri Onayı Bekleniyor" |
| 4.6.6 | T | `routers/licensing.py:351-386` | |
| 4.6.7 | T | `routers/licensing.py:400-406` | |
| 4.6.8 | T | `schemas/licensing.py:30`, `licensing.py:388-390` | |
| 4.6.9 | T | `routers/licensing.py:344, 363-374` | 409 |
| 4.6.10 | T | `routers/licensing.py:86-89` | `SELECT … FOR UPDATE`; PostgreSQL ile test edilmedi |
| 4.6.11 | T | `routers/licensing.py:420-428` | E-posta konusunda İngilizce durum değeri (`approved`) |
| 4.6.12 | T | `routers/licensing.py:253-264` | Kurumsal adrese ✓ |

Test: test_revenue_and_licensing.py.

### 4.7 Sözleşme, Ödeme ve Gelir Paylaşımı (Yüksek)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.7.1 | K | `frontend/src/pages/BuyerPanel.tsx:836-850` | Sözleşmede **bedel** ve kullanım amacı metni yok; YAS-1 gereği hak/izin/süre/bedel ayrı ayrı gösterilmeli |
| 4.7.2 | T | `routers/licensing.py:440-489`, `schemas/licensing.py:37` | Ücretsiz lisansta şablon sürümü audit'e değil lisans kaydına yazılıyor |
| 4.7.3 | T | `routers/licensing.py:458-477` | |
| 4.7.4 | K | `routers/licensing.py:536` | A3 mesajı rapordaki gibi değil ("Bu talep ödeme beklemiyor.") |
| 4.7.5 | T | `schemas/licensing.py:48` | Kart alanı yok |
| 4.7.6 | T | `routers/licensing.py:598-682` | Ödeme + paylar + lisans + "Aktif" tek commit; DB tetikleyicisi pay toplamını denetliyor |
| 4.7.7 | T | `services/revenue_service.py:66` | %15, ROUND_HALF_UP |
| 4.7.8 | K | `services/revenue_service.py:66-95` | Toplam kuruşu kuruşuna eşit ✓; yazarlar arası kuruş farkı **son yazara** yazılıyor → **Soru 1** |
| 4.7.9 | T | `routers/licensing.py:149-167` | Başlangıç `date.today()` (sunucu saat dilimi) |
| 4.7.10 | T | `routers/licensing.py:559-596` | Mesajlarda "Ödeme alınamadı" öneki yok |
| 4.7.11 | T | `routers/licensing.py:517-534`, DB `uq_payments_one_succeeded_per_request` | |
| 4.7.12 | **K** | `routers/licensing.py:711-736` | Sistem Yöneticisi **bütün** gelir paylarını görüyor (BR-10 ihlali); listede eser adı ve lisans bedeli yok |

Test: test_revenue_and_licensing.py (B7: **24 hesaplama senaryosu**, ≥20 ✓).

### 4.8 Lisans Durumunu İzleme (Orta)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.8.1 | **K** | `routers/licensing.py:276-308` | Sistem Yöneticisi bütün talepleri görüyor |
| 4.8.2 | K | `schemas/licensing.py:123-142` | Kararlar var; yazar adı ve kullanım raporu sayısı yok |
| 4.8.3 | **K** | `routers/licensing.py:739-827` | Yalnızca aktif lisansların süresi doluyor, o da **elle** (admin uç noktası). **Günlük zamanlanmış görev yok. 7 günlük ödeme zaman aşımı yok**: durum makinesi (`licensing.py:55`) ve DB tetikleyicisi (`alembic/versions/…7317721f363f…py:102-111`) `awaiting_payment → expired` geçişine izin vermiyor. 30 gün hatırlatması her çalıştırmada tekrar gönderilir. |
| 4.8.4 | **Y** | `routers/licensing.py:134-146` | Yetkisiz kullanıcıya 404 yerine **403** dönüyor (kaydın varlığı açığa çıkıyor) |

Test: test_revenue_and_licensing.py (elle süre dolumu).

### 4.9 Kullanım Raporu Bildirme (Orta)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.9.1 | T | `routers/reports.py:84-98` | Mesaj rapordakiyle aynı değil |
| 4.9.2 | T | `schemas/reports.py:11-25`, DB kısıtları | Mesajlar rapordakiyle aynı değil (A4, A5) |
| 4.9.3 | **K** | `routers/reports.py:49-52` | Sistem Yöneticisi raporları görebiliyor |
| 4.9.4 | **K** | `routers/reports.py:268` | Sayı yalnızca rapor ucunda; talepler listesinde yok |

Test: test_reports_and_audit.py.

### 4.10 İşlem Geçmişi ve Denetim (Orta)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.10.1 | K | `core/audit.py` çağrıları | Askıya alma/yeniden açma ve davet kabulü kaydı yok |
| 4.10.2 | T | `models/audit.py:16-36` | |
| 4.10.3 | T | — | Aynı oturum/commit |
| 4.10.4 | T | `models/audit.py:39-56` (uygulama) + `forbid_modification` tetikleyicisi + `scripts/db_roles.sql:14` (veri katmanı) | |
| 4.10.5 | **K** | `routers/reports.py:171-191` | Sistem Yöneticisi eski/yeni değerlerdeki **bedel ve oranları** görüyor |
| 4.10.6 | T | `routers/reports.py:174` | En yeni başta, ≤500 |

Test: test_reports_and_audit.py (değiştirilemezlik testi `:196-201`).

### 4.11 Lisans Raporunu Dışa Aktarma (Düşük)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.11.1 | T | `routers/reports.py:194-272` | |
| 4.11.2 | **K** | `routers/reports.py:305-341` | **Yazar, lisans alıcısı, izin seviyesi** sütunları eksik; başlıklar İngilizce |
| 4.11.3 | **K** | `routers/reports.py:304, 344` | UTF-8 BOM ✓; ama ayırıcı **virgül**, ondalık **nokta**. Dosya adı `eserlisans_lisans_raporu.csv` (olması gereken `eserlisans-lisans-raporu-YYYY-AA-GG.csv`) |
| 4.11.4 | **K** | `routers/reports.py:297` | Lisans Alıcısı reddediliyor ✓, **Sistem Yöneticisi indirebiliyor** ✗ |

Test: test_reports_and_audit.py.

### 4.12 E-posta Bildirimleri (Orta)
| FR | Durum | Kodda | Not |
|---|---|---|---|
| 4.12.1 | K | çeşitli | Konu/içeriklerde İngilizce değerler (`approved`, `rejected`, rol kodu); Tablo 35'teki bağlantılar (onay sayfası, talepler sayfası, sözleşme) çoğunda yok; "Lisans aktifleşti" ücretsiz lisansta gönderilmiyor |
| 4.12.2 | T | — | |
| 4.12.3 | T | `core/email.py:23-30` | Commit sonrası, hata loglanıyor |
| 4.12.4 | T | `core/email.py:13-15` | SMTP yoksa içerik log'a |

### 4.13 Genel Hata ve Sınır Durumları
| FR | Durum | Not |
|---|---|---|
| 4.13.1 | K | Pydantic doğrulama mesajları İngilizce ve `alan: mesaj` biçiminde gösteriliyor (`frontend/src/api/client.ts:28`) |
| 4.13.2 | **Y** | Ağ hatasında "Sunucuya ulaşılamadı. Bağlantınızı kontrol edip yeniden deneyin." mesajı yok |
| 4.13.3 | T | İstek başına oturum; commit edilmeyen değişiklik geri alınır |

---

## 3. Use-case özeti (17 UC)

| UC | Ad | Durum | Ana eksik |
|---|---|---|---|
| UC-01 | Hesap Oluştur | K | Yayınevi onay bekliyor (4.1.6), davet hataları (4.1.9) |
| UC-02 | Giriş Yap | K | Hız sınırı 5≠10, A3 mesajı, sessionStorage, 401 yönlendirme |
| UC-03 | Sorunlu Hesabı Askıya Al | **Y** | Askıya alma/yeniden açma ve hesap listesi yok |
| UC-04 | ISBN ile Eser Kaydet | K | 4.2.8, 4.2.6 |
| UC-05 | Eser Kaydını Onayla | K | Revizyonda önerilen pay/bedel yok (4.4.3, 4.4.5) |
| UC-06 | Lisanslanabilir Eser Ara | K | Sıralama/sınır (4.5.4), askıdaki yayınevi (4.5.1) |
| UC-07 | Eser Bilgilerini Görüntüle | K | Alıcıya pay/e-posta sızıyor (4.5.6), admin görüyor (4.5.7) |
| UC-08 | İzin Türünü Belirle | K | Kullanıma kapatmada onay penceresi yok (UI-4) |
| UC-09 | Lisans Koşullarını Belirle | K | Bedel üst sınırı / ondalık (4.3.2, 4.3.5) |
| UC-10 | Lisans Talebi Oluştur | K | Mükerrer talep engeli yok (4.6.3) |
| UC-11 | Lisans Talebini Değerlendir | T | — |
| UC-12 | Lisans Bedelini Öde | K | Sözleşme metninde bedel yok, mesajlar; Soru 1 |
| UC-13 | Gelir Payını Görüntüle | K | Admin görüyor, eser/bedel sütunu yok |
| UC-14 | Lisans Durumunu İzle | K | Günlük görev ve 7 gün zaman aşımı yok, 403≠404, admin görüyor |
| UC-15 | Kullanım Raporu Bildir | K | Admin görüyor, talep listesinde sayı yok |
| UC-16 | İşlem Geçmişini Görüntüle | K | Admin'e bedel/oran gizlenmiyor, eksik olay türleri |
| UC-17 | Lisans Raporunu Dışa Aktar | K | Sütunlar, ayırıcı, dosya adı, admin erişimi |

---

## 4. Veritabanı (Bölüm 6.1)

| İster | Durum | Not |
|---|---|---|
| DB-1 | T | PostgreSQL 18 (`docker-compose.yml:4`) |
| DB-2 | T | **15/15 tablo var**: organizations, users, invitations, isbn_catalog, works, work_authors, license_terms, terms_approvals, license_requests, request_approvals, licenses, payments, revenue_shares, usage_reports, audit_log |
| DB-3 | T | E-posta (`lower(email)` benzersiz dizin), Yazar ID, vergi/MERSİS, eser ISBN, davet özeti (`token_hash`), lisans no, idempotency anahtarı benzersiz ✓. Kısmi benzersiz: talep başına tek başarılı ödeme ✓, eser başına tek onaylı koşul ✓ |
| DB-4 | T | Bütün FK'ler `ON DELETE RESTRICT` |
| DB-5 | K | Para NUMERIC(12,2), oran NUMERIC(5,2), gelir payı oranı NUMERIC(7,4) ✓. **Revizyon önerisi için INTEGER pay ve NUMERIC(12,2) bedel sütunları yok** |
| DB-6 | T | `timestamptz` (`database.py:24`); ön yüzde açıkça Europe/Istanbul verilmiyor (tarayıcı saati) |
| DB-7 | K | `ix_works_title_trgm` GIN dizini var ✓; ama arama Python'da yapıldığı için dizin **kullanılmıyor** (NFR-PER-3 riski) |
| DB-8 | T | Bkz. FR-4.7.6 |

Ek: `organizations.approval_status/reviewed_at/rejection_reason` v1.0'dan kalma (→ Soru 5). Şema değişikliği gerektiren işler: revizyon önerisi sütunları, `awaiting_payment → expired` tetikleyici geçişi.

---

## 5. İzlenebilirlik matrisindeki test dosyaları

| Dosya | Var mı | Test sayısı (fonksiyon) |
|---|---|---|
| test_auth_and_admin.py | ✓ | 5 |
| test_security.py | ✓ | 3 |
| test_works.py | ✓ | 4 |
| test_isbn.py | ✓ | 9 (parametrik dahil daha fazla) |
| test_revenue_and_licensing.py | ✓ | 4 (B7 parametrik: 22 + 2 senaryo) |
| test_reports_and_audit.py | ✓ | 3 |

Ek dosyalar: test_saglik.py, test_seed_data.py. Toplam toplanan test: **70** (ölçüldü).
`test_publisher_register_and_admin_approval_flow` ve `test_login_rate_limit` raporun v1.0 davranışını doğruluyor → v1.2'ye göre değişmeleri gerekecek (→ Soru 3).

---

## 6. Kritik iş kuralları

| Kural | Durum | Kanıt |
|---|---|---|
| %15 komisyon, kuruş yuvarlama (FR-4.7.7/4.7.8), ≥20 test | T / K | `revenue_service.py`; 24 senaryo geçiyor; çok yazarlı kuruş farkı → Soru 1 |
| Ödeme + gelir payı + lisans + durum tek işlemde (FR-4.7.6) | T | `licensing.py:598-682` + DB ertelenmiş tetikleyici |
| Idempotency (FR-4.7.11) | T | `licensing.py:517-534` + benzersiz anahtar |
| Satır kilidi (FR-4.6.10) | T (test edilmedi) | `licensing.py:89` |
| audit_log değiştirilemez (FR-4.10.4) | T | ORM dinleyicileri + PG tetikleyici + REVOKE |
| Günlük zaman aşımı görevi (FR-4.8.3, 7 gün / süresi dolma) | **Y / K** | Zamanlayıcı yok; 7 gün kuralı yok; süre dolumu yalnızca elle |
| ISBN-10 → ISBN-13 (FR-4.2.1) | T | `isbn_service.py:51-61` |
| Davet kodu (14 gün, tek kullanım) | K | Üretim ✓; hatalı/süresi dolmuş/başka e-posta durumları sessizce yok sayılıyor |
| Login hız sınırı (FR-4.1.13) | K | 5/5 dk (rapor 10/5 dk); bellek içi, tek süreç |
| SMTP yoksa log'a yazma (FR-4.12.4) | T | `core/email.py:13` |
| CSV biçimi (FR-4.11.3) | K | BOM ✓, ayırıcı ve ondalık yanlış |

---

## 7. Ön yüz (Şekil 5–10, UI-1 – UI-10)

Ekranlar rol bazlı sekmeli paneller olarak var: Giriş, Kayıt, Yayınevi, Yazar, Lisans Alıcısı, Sistem Yöneticisi. Şekil 5–10'daki içerik büyük ölçüde mevcut; düzen farklı.

| Kural | Durum | Not |
|---|---|---|
| UI-1 Rol menüsü | K | Solda menü yok (üst başlık + sekmeler); başlıkta ad/rol/kurum var, Yazar ID yok; 768 px davranışı yok |
| UI-2 Başlık + açıklama | K | Çoğu bölümde açıklama var, tutarlı değil |
| UI-3 Türkçe hata | K | Arka uç doğrulama mesajları İngilizce ("field: msg") |
| UI-4 Geri alınamaz işlemler | K | Ret gerekçesi zorunlu ✓; kullanıma kapatmada onay penceresi yok |
| UI-5 Boş durumlar | T | Mesajlar var; bazı metinler rapordakinden farklı |
| UI-6 "Kaydediliyor…" | K | Çoğu düğme devre dışı kalıyor; "…" yerine "..." ; sözleşme kabul düğmesi devre dışı kalmıyor |
| UI-7 TL ve tarih | T | `utils/format.ts` (tr-TR) |
| UI-8 Durum etiketi | T | Etiket + renk |
| UI-9 / UI-10 | Ölçülmedi | Lighthouse ve 360 px testi gerekiyor |

Sistem Yöneticisi paneli v1.0'a göre (yayınevi onayı + platform geliri) kurulmuş; BR-10 ile çelişiyor. Ödeme ekranında "gerçek para çekilmez" uyarısı açık değil (NFR-EMN-5). Davet bağlantısında e-posta alanı kilitlenmiyor (4.1 A1).

---

## 8. Dağıtım ve diğer NFR

- **Dockerfile ve Nginx ayarı yok.** `docker-compose.yml` yalnızca PostgreSQL'i çalıştırıyor; `docker compose up` sistemi ayağa kaldırmıyor (NFR-KAL-6, NFR-KAL-11, NFR-GUV-4 HTTPS/HSTS, Bölüm 3.4 güvenlik başlıkları: **Y**).
- DB portu dışarı açık (`55432`); sunucuda NFR-GUV-7 ile çelişir.
- JWT gizli anahtarının kodda varsayılan değeri var (`config.py:15`) ve `.env.example`'da yok (NFR-GUV-2: K).
- README yalnızca iskelet kurulumunu anlatıyor; migration, seed, admin oluşturma adımları yok.
- Yedekleme (NFR-EMN-1/2): repoda iz yok (sunucu işi).

---

## 9. Soru (Aşama 1'de soruldu; cevaplar 19.12.2026'da alındı ve uygulandı)

Cevaplar: (1) fark yayınevine — `9993c21`; (2) Compose servisi, 03:30 — `e1e41a6`, `36cbb83`; (3) testler v1.2'ye göre yeniden yazıldı, dosya adları korundu; (4) yerelde öz imzalı, pilotta DuckDNS + Let's Encrypt — `36cbb83`; (5) Alembic ile kaldırıldı — `0489c5d`.


1. **FR-4.7.8 / BR-7:** Çok yazarlı eserde yazarlar arası kuruş farkı şu an **son yazara** yazılıyor. BR-7 "yuvarlama farkı yayınevi payına yansır" diyor. Her yazar payı ayrı yuvarlanıp farkı yayınevine mi verelim, yoksa yazar havuzu sabit kalıp fark yazarlar arasında mı kalsın?
2. **FR-4.8.3 zamanlayıcı:** Yeni bağımlılık eklemeden, Compose'da her gün 03:30'da (TBD-5 varsayılanı) bir CLI betiğini çalıştıran küçük bir servis olarak kurulması uygun mu?
3. **Eski testler:** v1.0 davranışını doğrulayan testler (yayınevi onayı, 5 deneme sınırı) v1.2'ye göre yeniden yazılabilir mi? ("Var olan testi kırma" kuralıyla çelişiyor.)
4. **Yerel HTTPS:** `docker compose up` için kendinden imzalı sertifika kullanıp gerçek sertifikayı sunucuya (TBD-4) bırakalım mı?
5. **`organizations.approval_status`:** Alembic ile kaldırılsın mı, yoksa kullanılmadan kalsın mı?

---

## 10. Öncelikli yapılacaklar

Toplam tahmin ≈ 19 saat. Teslime ~1 gün kaldığı için hepsi bitmeyebilir. Öneri: önce Yüksek, sonra M1, M2 ve M7.

### Yüksek (≈ 9 sa)
| # | İş | İsterler | Süre |
|---|---|---|---|
| H1 | Yayınevi onay kapısını kaldır; admin hesap listesi + gerekçeli askıya al/yeniden aç + e-posta + audit; A3 mesajı; AdminPanel'i yeniden düzenle | 4.1.6, 4.1.12, 4.1.14, 4.1.15, 4.2.11, BR-10 | 3 sa |
| H2 | Giriş hız sınırı 10 deneme / 5 dk | 4.1.13 | 15 dk |
| H3 | Davet hataları (A2 mesajı, e-posta uyuşmazlığı), davet kabulü audit, kayıt formunda e-posta kilidi | 4.1.8, 4.1.9 | 1 sa |
| H4 | Yazar olmayan hesabın e-postasını reddet; Yazar ID + e-posta birlikte verilirse reddet | 4.2.6, 4.2.8 | 15 dk |
| H5 | Bedel üst sınırı ve 2 ondalık, oran 2 ondalık | 4.3.2, 4.3.5 | 15 dk |
| H6 | Revizyon: 5–1000 karakter, önerilen pay/bedel (migration) + yayınevine %15 sonrası tutar | 4.4.3, 4.4.5, DB-5 | 1,5 sa |
| H7 | Arama: başlığa göre sıralama, 50/200 sınırı, askıdaki yayınevi, alıcıya pay/e-posta gizleme, admin'e eser gizleme | 4.5.1, 4.5.4, 4.5.6, 4.5.7 | 1,5 sa |
| H8 | Mükerrer açık/aktif talep engeli (409) | 4.6.3, BR-3 | 30 dk |
| H9 | Gelir payı: admin'e kapat, eser/bedel ekle; ödeme mesajları ("Bu talep ödeme beklemiyor.", "Ödeme alınamadı"); sözleşmede bedel | 4.7.1, 4.7.4, 4.7.10, 4.7.12 | 45 dk |
| H10 | Kullanıma kapatmada onay penceresi | UI-4, NFR-EMN-4 | 10 dk |

### Orta (≈ 9 sa)
| # | İş | İsterler | Süre |
|---|---|---|---|
| M1 | Günlük görev: süresi dolan lisanslar + 7 gün ödeme zaman aşımı + 30 gün hatırlatması (tekrarsız); durum makinesi ve tetikleyici migration'ı | 4.8.3, BR-8, BR-12 | 2 sa |
| M2 | Talepler: admin'e kapat, görünmeyen talepte 404, yazar kararları ve rapor sayısı | 4.8.1, 4.8.2, 4.8.4, 4.9.4 | 45 dk |
| M3 | Kullanım raporu: admin'e kapat, rapordaki mesajlar | 4.9.1–4.9.3 | 30 dk |
| M4 | İşlem geçmişi: eksik olaylar, admin'e bedel/oran gizleme | 4.10.1, 4.10.5 | 45 dk |
| M5 | E-postaları Tablo 35'e göre Türkçeleştir, bağlantıları ekle | 4.12.1 | 1 sa |
| M6 | Ön yüz: sessionStorage, 401'de girişe yönlendirme, ağ hatası mesajı, Türkçe 422 mesajları (arka uç işleyici), sol menü, "…" | 4.1.16, 4.1.17, 4.13.1, 4.13.2, UI-1, UI-3, UI-6 | 2,5 sa |
| M7 | Dockerfile (arka uç + ön yüz), Nginx (80→443, HSTS, başlıklar), tam Compose, başlangıçta `alembic upgrade`, `restart`, `.env` (JWT anahtarı), README | NFR-KAL-6/10/11, NFR-GUV-2/4/7 | 2,5 sa |

### Düşük (≈ 1 sa)
| # | İş | İsterler | Süre |
|---|---|---|---|
| L1 | CSV: eksik sütunlar, Türkçe başlıklar, `;` ayırıcı, `,` ondalık, dosya adı, admin'e kapat | 4.11.2–4.11.4 | 1 sa |
