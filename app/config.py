from __future__ import annotations

import os
import secrets
from dataclasses import dataclass, field


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    database_url: str = field(default_factory=lambda: _env("DATABASE_URL", "sqlite:///./taskflow.db"))
    jwt_secret: str = field(default_factory=lambda: _env("JWT_SECRET", "") or secrets.token_urlsafe(32))
    access_ttl_minutes: int = field(default_factory=lambda: int(_env("ACCESS_TTL_MINUTES", "15")))
    refresh_ttl_days: int = field(default_factory=lambda: int(_env("REFRESH_TTL_DAYS", "14")))
    rate_limit_per_minute: int = field(default_factory=lambda: int(_env("RATE_LIMIT_PER_MINUTE", "120")))
    login_rate_limit_per_minute: int = field(default_factory=lambda: int(_env("LOGIN_RATE_LIMIT_PER_MINUTE", "10")))
    cors_origins: list[str] = field(default_factory=lambda: [o for o in _env("CORS_ORIGINS", "").split(",") if o])
