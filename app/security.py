from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .db import Database
from .timeutil import iso, now_utc

COOKIE_NAME = "xxt_session"
_PHONE_RE = re.compile(r"^\+?[0-9][0-9\s\-]{4,24}$")
_EMAIL_RE = re.compile(r"^[^@\s<>,;]{1,64}@[A-Za-z0-9.\-]{2,190}\.[A-Za-z]{2,20}$")
_COOKIE_NAME_RE = re.compile(r"^[A-Za-z0-9_\-.]{1,64}$")
_COOKIE_VALUE_RE = re.compile(r"^[\x21-\x3A\x3C-\x7E]*$")


class SecretBox:
    """Fernet encryption for credentials at rest."""

    def __init__(self, data_dir: Path, configured_key: str = ""):
        if configured_key:
            self.key = configured_key.encode()
        else:
            key_file = data_dir / "secret.key"
            if key_file.exists():
                self.key = key_file.read_text(encoding="ascii").strip().encode()
            else:
                data_dir.mkdir(parents=True, exist_ok=True)
                key = Fernet.generate_key()
                key_file.write_bytes(key + b"\n")
                try:
                    key_file.chmod(0o600)
                except OSError:
                    pass
                self.key = key
        self._fernet = Fernet(self.key)

    def encrypt(self, value: str | None) -> str | None:
        if not value:
            return None
        return self._fernet.encrypt(value.encode("utf-8")).decode("ascii")

    def decrypt(self, token: str | None) -> str | None:
        if not token:
            return None
        try:
            return self._fernet.decrypt(token.encode("ascii")).decode("utf-8")
        except (InvalidToken, ValueError):
            return None


class AdminAuth:
    """In-memory scrypt verifier. The admin password itself is never persisted."""

    def __init__(self, password: str):
        self._salt = secrets.token_bytes(16)
        self._digest = self._derive(password)

    def _derive(self, password: str) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"), salt=self._salt, n=2**14, r=8, p=1, dklen=32
        )

    def verify(self, password: str) -> bool:
        if not isinstance(password, str) or len(password) > 512:
            return False
        return hmac.compare_digest(self._digest, self._derive(password))


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass
class Session:
    token_hash: str
    csrf: str
    expires_at: str
    ip: str


def create_session(db: Database, ip: str, user_agent: str,
                   days: int) -> tuple[str, Session]:
    """Create a persistent, per-device session.

    The session is remembered by the browser cookie; a new device still needs
    the admin password. There is no short 7-day/12-hour window anymore.
    """
    token = secrets.token_urlsafe(32)
    csrf = secrets.token_urlsafe(32)
    expires = now_utc() + timedelta(days=days)
    db.execute(
        "INSERT INTO sessions(token_hash, csrf, created_at, expires_at, ip, user_agent) "
        "VALUES(?, ?, ?, ?, ?, ?)",
        (hash_token(token), csrf, iso(now_utc()), iso(expires), ip[:200], user_agent[:300]),
    )
    return token, Session(hash_token(token), csrf, iso(expires) or "", ip)


def get_session(db: Database, token: str | None) -> Session | None:
    if not token or len(token) > 200:
        return None
    row = db.query_one(
        "SELECT token_hash, csrf, expires_at, ip FROM sessions WHERE token_hash=?",
        (hash_token(token),),
    )
    if not row:
        return None
    if row["expires_at"] < (iso(now_utc()) or ""):
        db.execute("DELETE FROM sessions WHERE token_hash=?", (row["token_hash"],))
        return None
    return Session(row["token_hash"], row["csrf"], row["expires_at"], row["ip"])


def revoke_session(db: Database, token: str | None) -> None:
    if token:
        db.execute("DELETE FROM sessions WHERE token_hash=?", (hash_token(token),))


def csrf_ok(session: Session, provided: str | None) -> bool:
    return bool(provided) and hmac.compare_digest(session.csrf, provided)


def check_login_rate(db: Database, ip: str) -> tuple[bool, int]:
    """Return (allowed, retry_after_seconds). Five failures per 15 minutes per IP."""
    cutoff = iso(now_utc() - timedelta(minutes=15)) or ""
    rows = db.query(
        "SELECT at FROM auth_attempts WHERE ip=? AND ok=0 AND at>=? ORDER BY at ASC",
        (ip, cutoff),
    )
    if len(rows) < 5:
        return True, 0
    from .timeutil import parse_iso

    oldest = parse_iso(rows[0]["at"])
    if oldest is None:
        return True, 0
    retry = int((oldest + timedelta(minutes=15) - now_utc()).total_seconds())
    return False, max(1, retry)


def record_login_attempt(db: Database, ip: str, ok: bool) -> None:
    db.execute(
        "INSERT INTO auth_attempts(ip, at, ok) VALUES(?, ?, ?)",
        (ip[:200], iso(now_utc()), 1 if ok else 0),
    )
    if ok:
        db.execute("DELETE FROM auth_attempts WHERE ip=? AND ok=0", (ip[:200],))


def parse_cookie_input(raw: str) -> dict[str, str]:
    """Accept Cookie header text, a JSON object, or a browser-extension JSON list."""
    raw = (raw or "").strip()
    if not raw:
        raise ValueError("请粘贴 Cookie")
    if "\r" in raw:
        raise ValueError("Cookie 中包含非法控制字符")
    if len(raw) > 16384:
        raise ValueError("Cookie 内容过长")
    items: list[tuple[str, str]] = []
    if raw.startswith("{") or raw.startswith("["):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("Cookie JSON 格式错误") from exc
        if isinstance(data, dict) and "cookies" in data:
            data = data["cookies"]
        if isinstance(data, dict):
            items = [(str(k), str(v)) for k, v in data.items()]
        elif isinstance(data, list):
            for entry in data:
                if isinstance(entry, dict) and "name" in entry and "value" in entry:
                    items.append((str(entry["name"]), str(entry["value"])))
                else:
                    raise ValueError("Cookie JSON 列表项需要包含 name/value")
        else:
            raise ValueError("无法识别的 Cookie JSON")
    else:
        for part in re.split(r"[;\n]+", raw):
            part = part.strip()
            if not part:
                continue
            if "=" not in part:
                continue
            name, value = part.split("=", 1)
            items.append((name.strip(), value.strip()))

    result: dict[str, str] = {}
    for name, value in items:
        name = name.strip().strip('"')
        value = value.strip().strip('"')
        if not _COOKIE_NAME_RE.fullmatch(name):
            raise ValueError(f"Cookie 名称不合法：{name[:32]}")
        if not _COOKIE_VALUE_RE.fullmatch(value):
            raise ValueError(f"Cookie {name} 的值包含非法字符")
        result[name] = value
    if not result:
        raise ValueError("没有解析到有效 Cookie")
    if len(result) > 64:
        raise ValueError("Cookie 数量过多")
    if not ({"_uid", "_d"} & set(result)):
        raise ValueError("Cookie 中缺少 _uid 或 _d，可能不是学习通登录态")
    return result


def mask_phone(phone: str) -> str:
    digits = re.sub(r"\s+", "", phone or "")
    if len(digits) >= 7:
        return f"{digits[:3]}****{digits[-4:]}"
    return "****"


def valid_phone(phone: str) -> bool:
    return bool(_PHONE_RE.fullmatch((phone or "").strip()))


def parse_email_list(raw: str) -> list[str]:
    parts = re.split(r"[,;\s]+", (raw or "").strip())
    result: list[str] = []
    for part in parts:
        if not part:
            continue
        if len(part) > 254 or not _EMAIL_RE.fullmatch(part):
            raise ValueError(f"邮箱地址不合法：{part[:80]}")
        if part.lower() not in {x.lower() for x in result}:
            result.append(part)
    if len(result) > 5:
        raise ValueError("每个账号最多填写 5 个收件邮箱")
    return result


def fernet_key() -> str:
    return Fernet.generate_key().decode("ascii")


def b64_key_ok(value: str) -> bool:
    try:
        return len(base64.urlsafe_b64decode(value.encode())) == 32
    except Exception:  # noqa: BLE001
        return False
