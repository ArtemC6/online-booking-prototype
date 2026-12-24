import os
from dataclasses import dataclass


def _flag(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    db_path: str = "data/booking.sqlite3"
    # Тестовый код подтверждения из условия задачи; SMS не отправляются.
    test_otp_code: str = "0000"
    session_days: int = 30
    cookie_secure: bool = False
    # На сколько дней вперёд открыта запись.
    booking_horizon_days: int = 14
    # По умолчанию события уходят во встроенную имитацию внешней системы (/mock/webhook).
    webhook_url: str = "http://127.0.0.1:8000/mock/webhook"
    webhook_secret: str = "dev-webhook-secret"
    webhook_worker_enabled: bool = True
    webhook_poll_seconds: float = 1.0
    webhook_max_attempts: int = 6
    webhook_timeout_seconds: float = 5.0
    enable_mock: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=os.getenv("DB_PATH", cls.db_path),
            cookie_secure=_flag("COOKIE_SECURE", cls.cookie_secure),
            booking_horizon_days=int(os.getenv("BOOKING_HORIZON_DAYS", cls.booking_horizon_days)),
            webhook_url=os.getenv("WEBHOOK_URL", cls.webhook_url),
            webhook_secret=os.getenv("WEBHOOK_SECRET", cls.webhook_secret),
            webhook_worker_enabled=_flag("WEBHOOK_WORKER", cls.webhook_worker_enabled),
            webhook_max_attempts=int(os.getenv("WEBHOOK_MAX_ATTEMPTS", cls.webhook_max_attempts)),
            enable_mock=_flag("ENABLE_MOCK", cls.enable_mock),
        )
