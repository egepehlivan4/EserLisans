"""Ödeme sağlayıcı adaptör katmanı (SCRUM-90: BFR-21, BFR-22)."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from decimal import Decimal
import secrets

from app.models.enums import PaymentFailureReason


@dataclass(frozen=True)
class PaymentChargeResult:
    succeeded: bool
    provider_reference: str | None = None
    failure_reason: PaymentFailureReason | None = None
    error_message: str | None = None


_FAILURE_MESSAGES: dict[PaymentFailureReason, str] = {
    PaymentFailureReason.INSUFFICIENT_FUNDS: "Ödeme reddedildi: yetersiz bakiye.",
    PaymentFailureReason.INVALID_CARD: "Ödeme reddedildi: hatalı kart bilgisi.",
    PaymentFailureReason.SUSPECTED_FRAUD: "Ödeme reddedildi: şüpheli işlem uyarısı.",
    PaymentFailureReason.PROVIDER_ERROR: "Ödeme sağlayıcısına ulaşılamadı, lütfen tekrar deneyin.",
}


class PaymentAdapter(ABC):
    """Eşzamanlı ödeme adaptörü (dahili simülasyon, BFR-21)."""

    @abstractmethod
    def charge(
        self,
        *,
        request_id: int,
        amount: Decimal,
        currency: str,
        idempotency_key: str,
        simulation_scenario: str = "success",
    ) -> PaymentChargeResult:
        raise NotImplementedError


class InternalSimulationAdapter(PaymentAdapter):
    """Dahili güvenli ödeme simülasyonu (kart bilgisi saklanmaz)."""

    def charge(
        self,
        *,
        request_id: int,
        amount: Decimal,
        currency: str,
        idempotency_key: str,
        simulation_scenario: str = "success",
    ) -> PaymentChargeResult:
        if simulation_scenario == "success":
            return PaymentChargeResult(
                succeeded=True,
                provider_reference=f"SIM-{request_id}-{secrets.token_hex(6).upper()}",
            )

        try:
            reason = PaymentFailureReason(simulation_scenario)
        except ValueError:
            reason = PaymentFailureReason.PROVIDER_ERROR

        return PaymentChargeResult(
            succeeded=False,
            provider_reference=f"SIM-FAIL-{secrets.token_hex(4).upper()}",
            failure_reason=reason,
            error_message=_FAILURE_MESSAGES[reason],
        )


def get_payment_adapter() -> PaymentAdapter:
    """Eşzamanlı /pay yalnızca dahili simülasyonla çalışır. iyzico sandbox iki aşamalıdır (Checkout Form:
    başlat → iyzico sayfası → geri dönüş → sorgula) ve ayrı uç noktalardadır; sağlayıcıyı istemci değil
    sunucu ayarı (ODEME_SAGLAYICI) seçer."""
    return InternalSimulationAdapter()