"""Günlük zamanlanmış görev (FR-4.8.3, BR-8, BR-12; çalışma saati TBD-5: her gece 03:30).

Kullanım:
    python -m scripts.daily_jobs --once      # bir kez çalıştırır (cron ya da elle)
    python -m scripts.daily_jobs --loop      # her gün 03:30'da (Europe/Istanbul) çalışır; Compose servisi
"""
import argparse
from datetime import datetime, time, timedelta
import logging
import time as time_module

from app.core.logging import quiet_http_loggers
from app.core.turkce import ISTANBUL
from app.database import OturumFabrikasi
from app.routers.licensing import process_license_expirations

logger = logging.getLogger("eserlisans.daily_jobs")


def run_once() -> None:
    with OturumFabrikasi() as db:
        result = process_license_expirations(db)
    logger.info(
        "Günlük görev tamamlandı: %d lisans süresi doldu, %d ödeme zaman aşımı, %d hatırlatma, "
        "%d bekleyen iyzico ödemesi sonuçlandı.",
        result.expired_count,
        result.payment_timeout_count,
        result.reminded_count,
        result.iyzico_settled_count,
    )


def seconds_until(run_at: time, now: datetime) -> float:
    """Bir sonraki run_at (İstanbul saati) anına kalan saniye."""
    local_now = now.astimezone(ISTANBUL)
    target = datetime.combine(local_now.date(), run_at, tzinfo=ISTANBUL)
    if target <= local_now:
        target += timedelta(days=1)
    return (target - local_now).total_seconds()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--loop", action="store_true")
    parser.add_argument("--at", default="03:30", help="Günlük çalışma saati, SS:DD (İstanbul)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    quiet_http_loggers()  # iyzico retrieve istekleri günlüğe düşmesin (app/core/logging.py)

    if args.once:
        run_once()
        return

    run_at = time.fromisoformat(args.at)
    while True:
        wait = seconds_until(run_at, datetime.now(ISTANBUL))
        logger.info("Sonraki çalışma %s saniye sonra (%s).", int(wait), args.at)
        time_module.sleep(wait)
        try:
            run_once()
        except Exception:  # görev bir gün hata verirse servis durmasın; hata günlüğe yazılır
            logger.exception("Günlük görev başarısız oldu.")


if __name__ == "__main__":
    main()
