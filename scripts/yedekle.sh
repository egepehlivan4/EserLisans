#!/bin/sh
# Veritabanı tam yedeği (NFR-EMN-1). docker-compose "backup" servisinde çalışır:
#   --dongu  her gün YEDEK_SAATI'nde (varsayılan 03:00, Europe/Istanbul) yedek alır
#   --simdi  hemen bir yedek alır:  docker compose exec backup sh /betikler/yedekle.sh --simdi
# Dosya: /yedekler/eserlisans_YYYY-MM-DD_SSDD.dump (pg_dump özel biçim; pg_restore ile açılır).
# Başarılı yedekten sonra YEDEK_SAKLAMA_GUN günden (varsayılan 7) eski yedekler silinir.
# Yedekler kişisel veri içerir: dosyalar yalnızca sahibine okunur (umask 077).
set -eu

YEDEK_DIZINI=${YEDEK_DIZINI:-/yedekler}
YEDEK_SAATI=${YEDEK_SAATI:-03:00}
SAKLAMA_GUN=${YEDEK_SAKLAMA_GUN:-7}

yedek_al() {
    umask 077
    ad="eserlisans_$(date +%Y-%m-%d_%H%M).dump"
    gecici="$YEDEK_DIZINI/.$ad.yaziliyor"
    # Yarım kalan yedek asıl adla görünmesin: önce geçici dosyaya yazılır, bitince adlandırılır
    if ! pg_dump -h db -U eserlisans -d eserlisans -Fc -f "$gecici"; then
        rm -f "$gecici"
        echo "$(date -Is) HATA: yedek alınamadı" >&2
        return 1
    fi
    mv "$gecici" "$YEDEK_DIZINI/$ad"
    echo "$(date -Is) yedek alındı: $ad ($(du -h "$YEDEK_DIZINI/$ad" | cut -f1))"
    # Yalnızca yeni yedek başarılıysa eskiler silinir
    find "$YEDEK_DIZINI" -maxdepth 1 -name 'eserlisans_*.dump' -mmin +$((SAKLAMA_GUN * 24 * 60)) \
        -exec echo "$(date -Is) eski yedek silindi:" {} \; -delete
}

case "${1:-}" in
    --simdi)
        yedek_al
        ;;
    --dongu)
        echo "$(date -Is) yedekleme servisi başladı: her gün $YEDEK_SAATI ($TZ), saklama $SAKLAMA_GUN gün"
        while true; do
            simdi=$(date +%s)
            hedef=$(date -d "today $YEDEK_SAATI" +%s)
            [ "$simdi" -lt "$hedef" ] || hedef=$(date -d "tomorrow $YEDEK_SAATI" +%s)
            echo "$(date -Is) sonraki yedek: $(date -d "@$hedef" -Is)"
            sleep $((hedef - simdi))
            yedek_al || true  # bir günün hatası servisi durdurmasın; hata günlükte
        done
        ;;
    *)
        echo "Kullanım: $0 --dongu | --simdi" >&2
        exit 2
        ;;
esac
