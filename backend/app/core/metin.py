"""Serbest metin girdileri için ortak temizlik."""
import re
from typing import Annotated

from pydantic import BeforeValidator

# Unicode kontrol karakterleri (Cc: U+0000–U+001F ve U+007F–U+009F; CR, LF, TAB, NUL dahil) ile
# satır/paragraf ayırıcıları (U+2028, U+2029). E-posta başlığına ya da tek satırlık alanlara
# girerse satır kırar (BULGU-2).
_KONTROL = re.compile("[\x00-\x1f\x7f-\x9f\u2028\u2029]+")


def kontrol_karakterlerini_temizle(text: str) -> str:
    """Art arda gelen kontrol karakterlerini tek boşlukla değiştirir, baştaki/sondaki boşluğu atar."""
    return _KONTROL.sub(" ", text).strip()


def _temizle_str(value: object) -> object:
    return kontrol_karakterlerini_temizle(value) if isinstance(value, str) else value


# Tek satırlık serbest metin alanı: doğrulamadan önce kontrol karakterleri temizlenir
# (uzunluk sınırları temizlenmiş değere uygulanır).
TekSatirMetin = Annotated[str, BeforeValidator(_temizle_str)]
