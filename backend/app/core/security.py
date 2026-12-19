"""Kimlik doğrulama yardımcıları: Argon2, JWT, giriş hız sınırı ve Yazar Kodu."""
from collections import defaultdict, deque
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
import secrets
import time
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError
import jwt

from app.config import ayarlar

_password_hasher = PasswordHasher()


def hash_password(plain_password: str) -> str:
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    try:
        return _password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def create_access_token(user_id: int, role: str) -> tuple[str, int]:
    """Kısa ömürlü JWT erişim belirteci ve geçerlilik süresini (saniye) döndürür."""
    cfg = ayarlar()
    now = datetime.now(timezone.utc)
    expires_delta = timedelta(minutes=cfg.jwt_sure_dakika)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_gizli_anahtar, algorithm=cfg.jwt_algoritma)
    return token, int(expires_delta.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    cfg = ayarlar()
    return jwt.decode(token, cfg.jwt_gizli_anahtar, algorithms=[cfg.jwt_algoritma])


def generate_author_code() -> str:
    """Örnek: YAZ-A1B2C3D4"""
    return f"YAZ-{secrets.token_hex(4).upper()}"


class LoginRateLimiter:
    """IP–e-posta çifti için giriş hız sınırı (FR-4.1.13).

    5 dakika içinde 10 başarısız denemeden sonra çift 5 dakika boyunca engellenir.
    Bellek içidir; tek uygulama süreciyle çalışan pilot için yeterlidir.
    """

    def __init__(
        self,
        max_attempts: int = 10,
        window_seconds: int = 300,
        block_seconds: int = 300,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.max_attempts = max_attempts
        self.window_seconds = window_seconds
        self.block_seconds = block_seconds
        self._clock = clock
        self._attempts: dict[str, deque[float]] = defaultdict(deque)
        self._blocked_until: dict[str, float] = {}

    def _prune(self, key: str, now: float) -> deque[float]:
        bucket = self._attempts[key]
        cutoff = now - self.window_seconds
        while bucket and bucket[0] < cutoff:
            bucket.popleft()
        return bucket

    def is_limited(self, key: str) -> bool:
        until = self._blocked_until.get(key)
        if until is None:
            return False
        if self._clock() < until:
            return True
        self._blocked_until.pop(key, None)
        return False

    def record_failure(self, key: str) -> None:
        now = self._clock()
        bucket = self._prune(key, now)
        bucket.append(now)
        if len(bucket) >= self.max_attempts:
            self._blocked_until[key] = now + self.block_seconds
            bucket.clear()

    def reset(self, key: str) -> None:
        self._attempts.pop(key, None)
        self._blocked_until.pop(key, None)

    def clear_all(self) -> None:
        self._attempts.clear()
        self._blocked_until.clear()


login_rate_limiter = LoginRateLimiter()
