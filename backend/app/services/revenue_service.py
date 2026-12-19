"""Gelir paylaşımı ve kuruş yuvarlama hesaplama servisi (SCRUM-91: BFR-25, B7)."""
from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_HALF_UP

from app.config import ayarlar

_KURUS = Decimal("0.01")
_PCT4 = Decimal("0.0001")
_HUNDRED = Decimal("100")


def _q2(value: Decimal) -> Decimal:
    return value.quantize(_KURUS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class AuthorShareAllocation:
    author_id: int
    split_percent: Decimal
    effective_share_percent: Decimal
    amount: Decimal


@dataclass(frozen=True)
class RevenueBreakdown:
    total_amount: Decimal
    platform_share_percent: Decimal
    platform_amount: Decimal
    publisher_share_percent: Decimal
    publisher_amount: Decimal
    author_allocations: list[AuthorShareAllocation]


def calculate_revenue_shares(
    *,
    total_amount: Decimal,
    author_share_pct: Decimal,
    publisher_share_pct: Decimal,
    author_splits: list[tuple[int, Decimal]],
    commission_rate: Decimal | None = None,
) -> RevenueBreakdown:
    """Lisans bedelini %15 platform komisyonu ve sözleşme oranlarına göre kuruşuna kadar bölüştürür.

    Yuvarlama kuralı (karar_ve_kurallar.md):
    1. platform = round(toplam * komisyon_orani, 2)
    2. yazar_havuzu = round((toplam - platform) * (author_share_pct / 100), 2)
    3. her yazar = round(yazar_havuzu * split_percent / 100, 2)
    4. yayinevi = toplam - platform - sum(yazarlar)
    Çoklu yazarda bölmeden doğan kuruş farkı yayınevi payına yansır (FR-4.7.8, BR-7).
    """
    rate = commission_rate if commission_rate is not None else ayarlar().komisyon_orani
    total = _q2(Decimal(total_amount))
    author_pct = Decimal(author_share_pct)
    publisher_pct = Decimal(publisher_share_pct)

    if total <= Decimal("0"):
        raise ValueError("Ödeme tutarı sıfırdan büyük olmalıdır.")
    if author_pct < 0 or publisher_pct < 0 or author_pct + publisher_pct != _HUNDRED:
        raise ValueError("Yazar ve yayınevi oranlarının toplamı 100 olmalıdır.")
    if not author_splits:
        raise ValueError("En az bir yazar payı belirtilmelidir.")

    splits_sum = sum((Decimal(sp) for _, sp in author_splits), Decimal("0"))
    if splits_sum != _HUNDRED:
        raise ValueError("Yazar pay oranlarının (split_percent) toplamı 100 olmalıdır.")

    platform_amount = _q2(total * rate)
    distributable = total - platform_amount
    author_pool = _q2(distributable * author_pct / _HUNDRED)

    net_ratio = Decimal("1") - rate
    platform_share_percent = (rate * _HUNDRED).quantize(_PCT4, rounding=ROUND_HALF_UP)
    publisher_share_percent = (net_ratio * publisher_pct).quantize(_PCT4, rounding=ROUND_HALF_UP)

    allocations: list[AuthorShareAllocation] = []
    for author_id, raw_split in author_splits:
        split_pct = Decimal(raw_split)
        eff_pct = (net_ratio * author_pct * split_pct / _HUNDRED).quantize(
            _PCT4, rounding=ROUND_HALF_UP
        )
        amount = _q2(author_pool * split_pct / _HUNDRED)
        allocations.append(
            AuthorShareAllocation(
                author_id=author_id,
                split_percent=split_pct,
                effective_share_percent=eff_pct,
                amount=amount,
            )
        )

    # Yarım kuruş yukarı yuvarlama, çok küçük bedellerde yazar toplamını havuzun üstüne çıkarabilir
    # (örn. havuz 0,03, iki yazar 0,02 + 0,02). Fazlalık kuruş kuruş o anda en büyük paydan düşülür
    # (eşitlikte sıradaki son yazardan);
    # böylece yazarlar havuzu aşmaz ve hiçbir pay negatif olmaz (DB: ck_revenue_shares_amount_nonnegative).
    excess = sum((a.amount for a in allocations), Decimal("0.00")) - author_pool
    while excess > 0:
        i = max(range(len(allocations)), key=lambda k: (allocations[k].amount, k))
        allocations[i] = replace(allocations[i], amount=allocations[i].amount - _KURUS)
        excess -= _KURUS
    if any(a.amount < 0 for a in allocations):
        raise ValueError("Yazar payı negatif olamaz.")

    # Yayınevi kalan tutarı alır: bütün payların toplamı bedele kuruşu kuruşuna eşittir (BR-7).
    publisher_amount = total - platform_amount - sum((a.amount for a in allocations), Decimal("0.00"))

    return RevenueBreakdown(
        total_amount=total,
        platform_share_percent=platform_share_percent,
        platform_amount=platform_amount,
        publisher_share_percent=publisher_share_percent,
        publisher_amount=publisher_amount,
        author_allocations=allocations,
    )


def publisher_amount_for(
    *, fee_amount: Decimal, author_share_pct: Decimal, commission_rate: Decimal | None = None
) -> Decimal:
    """Verilen bedel ve yazar payıyla yapılacak bir lisansta yayınevine düşecek tutar (FR-4.4.5).

    Tek yazarlı hesaptır (bedel − komisyon − yazar havuzu); çoklu yazarda havuzun bölünmesinden
    doğan kuruş farkı yayınevine eklendiğinden gerçek tutar birkaç kuruş fazla olabilir.
    """
    rate = commission_rate if commission_rate is not None else ayarlar().komisyon_orani
    total = _q2(Decimal(fee_amount))
    platform_amount = _q2(total * rate)
    author_pool = _q2((total - platform_amount) * Decimal(author_share_pct) / _HUNDRED)
    return total - platform_amount - author_pool
