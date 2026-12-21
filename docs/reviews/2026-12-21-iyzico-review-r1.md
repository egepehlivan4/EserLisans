# Brutally Honest Review — iyzico sandbox (round 1)

**Date:** 2026-12-21
**Target:** `git diff main..20dae7f` (dal `iyzico-sandbox`)
**Type:** code
**Context read:** plan dosyası, `alembic/versions/20261120_1656_7317721f363f_db_guards_and_trgm_indexes.py` (payments_guard)
**Verdict:** REVISE
**Coverage:** checked 24 functions; not_checked: gerçek iyzico davranışı (hiç denenmemiş token'ın retrieve yanıtı "kesin" mi; reddedilen kart Checkout Form'da geri dönüş gönderip token'ı tüketiyor mu; retrieve imza alan sırası) — canlı erişim yok, `.env` okunmadı; testler çalıştırılmadı
**Open list:** payments_iyzico.py:197-200 kesin olmayan FAILED — r1; payments_iyzico.py:197-200 başarısızlık imzasız — r1; tests/test_iyzico_odeme.py:194-198 imza formülü kendini doğruluyor — r1

## Findings

### MAJOR
- **payments_iyzico.py:197-200 (+:387 final=True)** (class: iyzico'nun çektiği ya da hâlâ çekebileceği ödeme kalıcı FAILED yazılıyor; payments_guard satırı değiştirilemez yapıyor; instances: :197-200 ödenmemiş/3DS sürmekte olan token; :158-171 imza formülü yanlışsa her gerçek başarı; :172-174 fraudStatus 0; :176-183 talep artık ödeme beklemiyor; licensing.py:937-950 7 gün kuralı taze bekleyen ödemesi olan talebi Süresi Doldu yapıyor) — sahte FAILED + değiştirilemez satır + ikinci ödeme ⇒ çift tahsilat riski.
  - Fix: FAILED yalnızca imzalı ve eşleşen paymentStatus=FAILURE ya da is_stale ise; diğerleri beklemede. Doğrulama uyuşmazlığı / fraudStatus 0 → beklemede + audit + CRITICAL log. Zaman aşımı sorgusu bekleyen ödemesi olan talepleri dışlasın. Testler eklenmeli.
- **payments_iyzico.py:197-200** (class: "Her sonuç retrieve + imza ile doğrulansın" — başarısız sonuç imzasız yazılıyor; instances: only this one, grep `retrieve_signature_ok\|_verification_problems`) — imzasız hata gövdesi ya da başka ödemeye ait FAILURE sonuç sayılıyor.
  - Fix: imza + conversationId + token eşleşmesi; aksi hâlde stale değilse beklemede; karar yolu için parametreli test.
- **tests/test_iyzico_odeme.py:194-198, :58-66** (class: testler yanlış retrieve imza formülünü yakalayamaz; instances: only this one, grep `_hex(\|_as_str`) — taklit, üretim yardımcısıyla imzalıyor.
  - Fix: kayıtlı canlı ödenmiş yanıtı fikstür yap; o gelene dek uyuşmazlıkta beklemede bırak.

### MINOR / NIT
- MINOR payments_iyzico.py:408-412 — uzlaştırmada ödeme başına hata yalıtımı yok; licensing.py:871 "Tek veritabanı işleminde" artık yanlış.
- MINOR payments_iyzico.py:278-286 — iyzico sayfasını kapatan alıcı 35 dk 409 alır, sayfaya dönemez (adres saklanmıyor).
- MINOR BuyerPanel.tsx:155-165 — sonuç mesajı yalnızca URL'den; "yeniden deneyebilirsiniz" bilinmeyen token ve süresi dolmuş talep için yanlış.
- MINOR tests/test_iyzico_odeme.py:540-545 — simülasyon modu testi bekleyen ödeme olmadan koruma kolunu sınamıyor.
- MINOR payments_iyzico.py:340-353 — yeniden kilit sonrası PENDING kontrolü yok; JSON gövdesi dict değilse AttributeError.
- NIT licensing.py:712 — iyzico 409'u idempotency tekrarından önce.
- NIT payments_iyzico.py:399-405 — sorgu mod kontrolünden önce.

## Blocked
- yazar/sahip | Kart 5528790000000008 ile uçtan uca bir sandbox ödemesi yapıp ham retrieve yanıtını (imzalı) fikstür olarak saklamak | EKSIKLER 0.7; canlı testler yalnızca ödenmemiş token'ı kapsıyor
- yazar/sahip | Hiç denenmemiş ve reddedilmiş token için retrieve yanıtını ve geri dönüşten sonra token'ın hâlâ ödenebilir olup olmadığını sandbox'ta görmek | Bulgu 1'deki "kesin" kararı için

## Summary

Temel tesisat sağlam: kart sunucuya gelmiyor, alıcı verisi sabit, sağlayıcıyı istemci seçemiyor, geri dönüş yönlendirmesi sabit adrese, ödeme sayfası her iki katmanda https *.iyzipay.com ile sınırlı; PG iki geri dönüş testi kilidin ikinci retrieve'u ve ikinci ödemeyi engellediğini gösteriyor. Zayıf yer durum makinesi: "kesin" kararı fazla aceleci ve FAILED payments_guard altında geri alınamaz. Ödenmemiş ama hâlâ ödenebilir token, 3DS sürerken gelen durum, fraudStatus 0, yanlış olabilecek imza formülü ya da alıcı iyzico sayfasındayken dolan 7 gün; her biri çekilmiş parayı FAILED kaydedip ikinci ödemeye yol açabilir. Başarısız sonuçlar kullanıcının açıkça istediği imza denetimini atlıyor; taklit üretim yardımcısıyla imzaladığı için testler yanlış formülü yakalayamaz.
