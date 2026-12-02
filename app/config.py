from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _split_hosts(raw: str) -> list[str]:
    return [h.strip() for h in raw.split(",") if h.strip()]


@dataclass(frozen=True)
class Settings:
    app_name: str = "XXT Sentinel"
    version: str = __version__
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("XXT_DATA_DIR", "/data")))
    admin_password: str = field(default_factory=lambda: os.environ.get("XXT_ADMIN_PASSWORD", ""))
    secret_key: str = field(default_factory=lambda: os.environ.get("XXT_SECRET_KEY", ""))
    cookie_secure: bool = field(default_factory=lambda: _env_bool("XXT_COOKIE_SECURE", False))
    allowed_hosts: list[str] = field(default_factory=lambda: _split_hosts(os.environ.get("XXT_ALLOWED_HOSTS", "*")))
    demo: bool = field(default_factory=lambda: _env_bool("XXT_DEMO", False))
    demo_seed: bool = field(default_factory=lambda: _env_bool("XXT_DEMO_SEED", False))
    email_enabled: bool = field(default_factory=lambda: _env_bool("XXT_EMAIL_ENABLED", True))
    bind_host: str = field(default_factory=lambda: os.environ.get("XXT_BIND", "0.0.0.0"))
    port: int = field(default_factory=lambda: int(os.environ.get("XXT_PORT", "8080")))
    # Browser cookies are capped at 400 days; this is the device-memory window.
    device_days: int = field(default_factory=lambda: int(os.environ.get("XXT_DEVICE_DAYS", "400")))

    smtp_host: str = field(default_factory=lambda: os.environ.get("XXT_SMTP_HOST", ""))
    smtp_port: int = field(default_factory=lambda: int(os.environ.get("XXT_SMTP_PORT", "0")))
    smtp_user: str = field(default_factory=lambda: os.environ.get("XXT_SMTP_USER", ""))
    smtp_password: str = field(default_factory=lambda: os.environ.get("XXT_SMTP_PASSWORD", ""))
    email_to: str = field(default_factory=lambda: os.environ.get("XXT_EMAIL_TO", ""))

    @property
    def database_path(self) -> Path:
        return self.data_dir / "sentinel.db"

    def validate(self) -> None:
        if not self.admin_password or len(self.admin_password) < 12:
            raise RuntimeError(
                "XXT_ADMIN_PASSWORD 未设置或少于 12 位。请在 .env 中设置一个强密码后再启动。"
            )
        if not (30 <= self.device_days <= 400):
            raise RuntimeError("XXT_DEVICE_DAYS 需在 30–400 天之间")
        if self.secret_key:
            # Fernet key must be 32 url-safe base64 bytes; fail early with a clear message.
            import base64

            try:
                raw = base64.urlsafe_b64decode(self.secret_key.encode())
                if len(raw) != 32:
                    raise ValueError
            except Exception as exc:  # noqa: BLE001
                raise RuntimeError("XXT_SECRET_KEY 格式错误，应为 Fernet.generate_key() 的输出") from exc


def load_settings() -> Settings:
    settings = Settings()
    settings.validate()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
