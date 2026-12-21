#!/usr/bin/env bash
# Yedekten geri yükleme denemesi (NFR-EMN-2). Yedeği AYRI ve geçici bir veritabanına yükler; ana veritabanına
# (eserlisans) dokunmaz. Sonra her tablonun satır sayısını ana veritabanıyla karşılaştırır, süreyi ölçer.
#
# Kullanım (depo kökünde, docker compose çalışırken):
#   scripts/yedekten_geri_yukle.sh yedekler/eserlisans_2026-12-21_0300.dump          # geçici DB kalır
#   scripts/yedekten_geri_yukle.sh yedekler/eserlisans_2026-12-21_0300.dump --sil    # sonunda silinir
#
# Çıkış kodu: 0 = geri yükleme tamam ve sayılar eşit; 1 = hata ya da fark var.
# Not: yedek alındıktan sonra ana veritabanına yazılan satırlar fark olarak görünür (beklenen durum).
set -euo pipefail

ANA_DB=eserlisans
yedek=${1:-}
sil=${2:-}
if [[ -z "$yedek" || ! -f "$yedek" ]]; then
    echo "Kullanım: $0 <yedek.dump> [--sil]   (dosya bulunamadı: '${yedek}')" >&2
    exit 1
fi
hedef="eserlisans_geri_$(date +%Y%m%d_%H%M%S)"
if [[ "$hedef" == "$ANA_DB" ]]; then  # savunma: ana veritabanına asla yüklenmez
    echo "Hedef ana veritabanı olamaz." >&2
    exit 1
fi

# Milisaniye: GNU date %N verir; macOS date vermez, perl her ikisinde de var
simdi_ms() { perl -MTime::HiRes=time -e 'printf "%d\n", time * 1000'; }
psql_db() { docker compose exec -T db psql -U eserlisans -d "$1" -v ON_ERROR_STOP=1 -At "${@:2}"; }

# Her tablonun gerçek satır sayısı (istatistik değil, count(*))
SAYIM_SQL="SELECT table_name || '|' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I',
  table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables
  WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"

echo "Yedek      : $yedek ($(du -h "$yedek" | cut -f1))"
echo "Geçici DB  : $hedef"
baslangic=$(simdi_ms)
docker compose exec -T db createdb -U eserlisans "$hedef"
docker compose exec -T db pg_restore -U eserlisans -d "$hedef" --exit-on-error < "$yedek"
sure=$(( $(simdi_ms) - baslangic ))
echo "Geri yükleme süresi: $((sure / 1000)).$(printf '%03d' $((sure % 1000))) sn (veritabanı oluşturma + pg_restore)"

ana=$(psql_db "$ANA_DB" -c "$SAYIM_SQL")
geri=$(psql_db "$hedef" -c "$SAYIM_SQL")
printf '\n%-32s %10s %10s  %s\n' "Tablo" "Ana DB" "Geri yük." "Durum"
fark=0
while IFS='|' read -r tablo sayi; do
    g=$(grep -E "^${tablo}\|" <<<"$geri" | cut -d'|' -f2 || true)
    durum="eşit"
    if [[ "$g" != "$sayi" ]]; then durum="FARK"; fark=$((fark + 1)); fi
    printf '%-32s %10s %10s  %s\n' "$tablo" "$sayi" "${g:-yok}" "$durum"
done <<<"$ana"
echo
echo "Tablo sayısı: ana $(wc -l <<<"$ana" | tr -d ' '), geri yüklenen $(wc -l <<<"$geri" | tr -d ' '); farklı tablo: $fark"

if [[ "$sil" == "--sil" ]]; then
    docker compose exec -T db dropdb -U eserlisans "$hedef"
    echo "Geçici veritabanı silindi: $hedef"
else
    echo "Geçici veritabanı duruyor. Silmek için: docker compose exec db dropdb -U eserlisans $hedef"
fi
[[ "$fark" -eq 0 && "$(wc -l <<<"$ana")" -eq "$(wc -l <<<"$geri")" ]]
