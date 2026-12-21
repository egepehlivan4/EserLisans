#!/usr/bin/env bash
# NFR-PER-3: 10.000 eserli GEÇİCİ veritabanında arama süresi. Ana veritabanına (eserlisans) dokunmaz.
#   1. En yeni yedek (ya da verilen dosya) eserlisans_olcum_10k adlı geçici veritabanına yüklenir.
#   2. eser_10k.sql ile OLCUM_ESER_ADEDI (varsayılan 10000) eser eklenir.
#   3. arama_10k.py backend container'ında bu veritabanına karşı aramaları ölçer.
#   4. Geçici veritabanı silinir (--birak verilirse kalır).
# Kullanım (depo kökünde, docker compose çalışırken; önce bir yedek gerekir):
#   scripts/olcum/arama_10k.sh [yedekler/eserlisans_....dump] [--birak]
set -euo pipefail
cd "$(dirname "$0")/../.."

GECICI=eserlisans_olcum_10k
ADET=${OLCUM_ESER_ADEDI:-10000}
yedek="" ; birak=""
for a in "$@"; do
    if [[ "$a" == "--birak" ]]; then birak=1; else yedek=$a; fi
done
yedek=${yedek:-$(ls -t yedekler/eserlisans_*.dump 2>/dev/null | head -1)}
if [[ -z "$yedek" || ! -f "$yedek" ]]; then
    echo "Yedek bulunamadı. Önce: docker compose exec backup sh /betikler/yedekle.sh --simdi" >&2
    exit 1
fi

temizle() { [[ -n "$birak" ]] || docker compose exec -T db dropdb -U eserlisans --if-exists "$GECICI"; }
trap temizle EXIT

echo "Yedek: $yedek -> $GECICI, eklenecek eser: $ADET"
docker compose exec -T db dropdb -U eserlisans --if-exists "$GECICI"
docker compose exec -T db createdb -U eserlisans "$GECICI"
docker compose exec -T db pg_restore -U eserlisans -d "$GECICI" --exit-on-error < "$yedek"
docker compose exec -T db psql -U eserlisans -d "$GECICI" -q -v adet="$ADET" -f - < scripts/olcum/eser_10k.sql
docker compose exec -T -e OLCUM_DB="$GECICI" -e OLCUM_TEKRAR="${OLCUM_TEKRAR:-20}" backend python - \
    < scripts/olcum/arama_10k.py
