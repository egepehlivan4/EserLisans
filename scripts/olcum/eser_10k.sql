-- NFR-PER-3: GEÇİCİ ölçüm veritabanına :adet eser ekler (ana veritabanında ÇALIŞTIRMAYIN; arama_10k.sh çağırır).
-- Mevcut "lisanslanabilir" eserler şablon alınır: her yeni eser bir şablonun yayınevini, yazarlarını, onaylı
-- lisans koşullarını ve yazar onaylarını kopyalar; başlıklar Türkçe kelimelerden üretilir, ISBN 97899 ile başlar.
\set ON_ERROR_STOP on
BEGIN;

CREATE TEMP TABLE sablon AS
SELECT w.id, row_number() OVER (ORDER BY w.id) AS sira,
       (SELECT t.id FROM license_terms t WHERE t.work_id = w.id AND t.status = 'approved'
         ORDER BY t.version_no DESC LIMIT 1) AS terms_id
FROM works w
WHERE w.status = 'licensable';
DELETE FROM sablon WHERE terms_id IS NULL;
SELECT count(*) AS sablon_eser FROM sablon;

CREATE TEMP TABLE yeni AS
SELECT g,
       s.id AS sablon_id,
       s.terms_id,
       '97899' || lpad(g::text, 8, '0') AS isbn,
       initcap((ARRAY['deniz','kuş','şehir','gölge','ırmak','çiçek','ağaç','yıldız','rüzgâr','ışık','dağ','göl',
                      'öykü','yol','kapı','ev','gece','sabah','bahar','güz','kış','yaz','ay','güneş','toprak',
                      'taş','bulut','yağmur','kum','ateş'])[1 + (g % 30)]) || ' ' ||
       (ARRAY['ve','ile','gibi','için','kadar','sonra','önce'])[1 + (g / 30 % 7)] || ' ' ||
       (ARRAY['Anılar','Masallar','Şiirler','Denemeler','Mektuplar','Günlükler','Söylenceler','Notlar','Yolculuk',
              'Sessizlik','Çocukluk','Göç','Özlem','Umut','Düş','İz','Ses','Renk','Zaman','Bellek','Kıyı',
              'Sınır','Uzak','Yakın','Eski','Yeni','Son','İlk','Öte','Beri'])[1 + (g / 210 % 30)] || ' ' || g AS title
FROM generate_series(1, :adet) AS g
JOIN sablon s ON s.sira = 1 + (g % (SELECT count(*) FROM sablon));

INSERT INTO works (isbn, title, publisher_org_id, publication_year, language_code, category, metadata_source,
                   status, registered_by_user_id)
SELECT y.isbn, y.title, w.publisher_org_id, w.publication_year, w.language_code, w.category, 'manual',
       'licensable', w.registered_by_user_id
FROM yeni y JOIN works w ON w.id = y.sablon_id;

INSERT INTO work_authors (work_id, author_id, split_percent)
SELECT nw.id, wa.author_id, wa.split_percent
FROM yeni y JOIN works nw ON nw.isbn = y.isbn JOIN work_authors wa ON wa.work_id = y.sablon_id;

INSERT INTO license_terms (work_id, version_no, permission_level, fee_amount, currency, duration_months,
                           author_share_pct, publisher_share_pct, status, proposed_by_user_id)
SELECT nw.id, 1, t.permission_level, t.fee_amount, t.currency, t.duration_months, t.author_share_pct,
       t.publisher_share_pct, 'approved', t.proposed_by_user_id
FROM yeni y JOIN works nw ON nw.isbn = y.isbn JOIN license_terms t ON t.id = y.terms_id;

INSERT INTO terms_approvals (terms_id, author_id, decision)
SELECT nt.id, a.author_id, a.decision
FROM yeni y
JOIN works nw ON nw.isbn = y.isbn
JOIN license_terms nt ON nt.work_id = nw.id AND nt.version_no = 1
JOIN terms_approvals a ON a.terms_id = y.terms_id;

COMMIT;
ANALYZE;
SELECT count(*) AS toplam_eser, count(*) FILTER (WHERE status = 'licensable') AS lisanslanabilir FROM works;
