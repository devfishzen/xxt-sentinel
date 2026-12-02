from __future__ import annotations

import hashlib
import json
import logging
import random
import re
import threading
import time
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

from .chaoxing import (
    AuthError,
    CaptchaRequired,
    ChaoxingClient,
    ChaoxingError,
    Course,
    HomeworkUnavailable,
    RateLimited,
    RiskControlError,
    SignatureError,
    infer_deadline,
    is_homework_pending,
)
from .config import Settings
from .db import Database
from .mailer import SmtpConfig, load_smtp_config, save_smtp_config, send_reminder_email, send_test_email
from .security import (
    SecretBox,
    mask_phone,
    parse_cookie_input,
    parse_email_list,
    valid_phone,
)
from .timeutil import (
    CN_TZ,
    in_quiet_hours,
    iso,
    now_cn,
    now_utc,
    parse_iso,
)

log = logging.getLogger("xxt.service")

DEFAULT_OFFSETS = [4320, 1440, 240, 60]
MIN_POLL_MIN = 30
MAX_POLL_MIN = 720
DEFAULT_SELECT_LIMIT = 8


def _json_offsets(raw: str | None) -> list[int]:
    """Return the configured offsets; an explicitly empty list means no reminders."""
    if raw is None or str(raw).strip() == "":
        return []
    try:
        data = json.loads(raw)
        if not isinstance(data, list):
            return list(DEFAULT_OFFSETS)
        values = sorted({int(x) for x in data if 5 <= int(x) <= 43200}, reverse=True)
        return values[:8]
    except (ValueError, TypeError, json.JSONDecodeError):
        return list(DEFAULT_OFFSETS)


def _work_key(title: str) -> str:
    return hashlib.sha256(title.strip().encode("utf-8")).hexdigest()[:24]


def _remaining_label(offset: int) -> str:
    if offset <= 0:
        return "已截止"
    if offset % 1440 == 0:
        return f"{offset // 1440} 天"
    if offset % 60 == 0:
        return f"{offset // 60} 小时"
    return f"{offset} 分钟"


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class SentinelService:
    def __init__(self, db: Database, settings: Settings, box: SecretBox):
        self.db = db
        self.settings = settings
        self.box = box
        self.wake = threading.Event()
        self._locks: dict[int, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    # ------------------------------------------------------------------ accounts

    def _lock(self, account_id: int) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(account_id, threading.Lock())

    def _account(self, account_id: int) -> dict | None:
        row = self.db.query_one("SELECT * FROM accounts WHERE id=?", (account_id,))
        if not row:
            return None
        st = self.db.query_one(
            "SELECT * FROM account_settings WHERE account_id=?", (account_id,)
        ) or {}
        row["settings"] = st
        return row

    def _row_to_public(self, row: dict, counts: dict | None = None) -> dict:
        st = row.get("settings") or {}
        counts = counts or {}
        return {
            "id": row["id"],
            "name": row["name"],
            "provider": row["provider"],
            "phone_hint": row["phone_hint"] or ("演示账号" if row["provider"] == "demo" else ""),
            "status": row["status"],
            "status_message": row["status_message"],
            "enabled": bool(row["enabled"]),
            "has_password": bool(row["password_enc"]),
            "has_cookie": bool(row["cookie_enc"]),
            "remember_password": bool(row["remember_password"]),
            "last_attempt_at": row["last_attempt_at"],
            "last_scan_at": row["last_scan_at"],
            "last_success_at": row["last_success_at"],
            "next_scan_at": row["next_scan_at"],
            "cooldown_until": row["cooldown_until"],
            "consecutive_failures": row["consecutive_failures"],
            "created_at": row["created_at"],
            "counts": counts,
            "settings": {
                "poll_interval_min": st.get("poll_interval_min", 60),
                "email_to": st.get("email_to", ""),
                "email_enabled": bool(st.get("email_enabled", 1)),
                "remind_offsets": _json_offsets(st.get("remind_offsets")),
                "dnd_start": st.get("dnd_start", "23:00"),
                "dnd_end": st.get("dnd_end", "07:30"),
                "scan_all_courses": bool(st.get("scan_all_courses", 0)),
                "max_courses": st.get("max_courses", 20),
                "include_overdue": bool(st.get("include_overdue", 0)),
            },
        }

    def list_accounts(self) -> list[dict]:
        rows = self.db.query("SELECT * FROM accounts ORDER BY id ASC")
        counts = self._counts_by_account()
        result = []
        for row in rows:
            row["settings"] = self.db.query_one(
                "SELECT * FROM account_settings WHERE account_id=?", (row["id"],)
            ) or {}
            result.append(self._row_to_public(row, counts.get(row["id"])))
        return result

    def get_account(self, account_id: int) -> dict | None:
        row = self._account(account_id)
        if not row:
            return None
        counts = self._counts_by_account().get(account_id)
        return self._row_to_public(row, counts)

    def _counts_by_account(self) -> dict[int, dict]:
        rows = self.db.query(
            "SELECT account_id, COUNT(*) AS pending, "
            "SUM(CASE WHEN deadline IS NOT NULL AND deadline < ? THEN 1 ELSE 0 END) AS overdue, "
            "SUM(CASE WHEN deadline IS NOT NULL AND deadline >= ? AND deadline <= ? THEN 1 ELSE 0 END) AS due24 "
            "FROM assignments WHERE active=1 AND completed=0 AND ignored=0 GROUP BY account_id",
            (iso(now_utc()), iso(now_utc()), iso(now_utc() + timedelta(hours=24))),
        )
        return {
            r["account_id"]: {
                "pending": r["pending"] or 0,
                "overdue": r["overdue"] or 0,
                "due_24h": r["due24"] or 0,
            }
            for r in rows
        }

    def create_account(self, *, name: str, phone: str = "", password: str = "",
                       remember_password: bool = False, cookie_text: str = "",
                       email_to: str = "", provider: str = "chaoxing") -> dict:
        name = (name or "").strip()
        if not (1 <= len(name) <= 40) or any(ch in name for ch in "\r\n\t"):
            raise ValueError("账号名称需要 1–40 个字符，且不能包含换行")
        if provider == "demo" and not self.settings.demo:
            raise ValueError("演示账号仅能在演示模式下创建")
        phone = (phone or "").strip()
        cookies = None
        if cookie_text.strip():
            cookies = parse_cookie_input(cookie_text)
        if phone and not valid_phone(phone):
            raise ValueError("手机号格式不正确")
        if provider != "demo" and not phone and not cookies:
            raise ValueError("请填写手机号或导入 Cookie")
        if provider != "demo" and not password and not cookies:
            raise ValueError("请填写学习通密码，或导入 Cookie")
        if password and len(password) > 256:
            raise ValueError("密码过长")
        email_to = ",".join(parse_email_list(email_to))
        now = iso(now_utc())
        password_enc = self.box.encrypt(password) if (password and remember_password) else None
        cookie_enc = (
            self.box.encrypt(json.dumps(cookies, ensure_ascii=False)) if cookies else None
        )
        with self.db.tx() as conn:
            cur = conn.execute(
                "INSERT INTO accounts(name, provider, phone_enc, phone_hint, password_enc, "
                "remember_password, cookie_enc, cookie_saved_at, enabled, status, status_message, "
                "created_at, updated_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?, 1, 'new', ?, ?, ?)",
                (
                    name,
                    provider,
                    self.box.encrypt(phone) if phone else None,
                    mask_phone(phone) if phone else "Cookie 登录",
                    password_enc,
                    1 if remember_password else 0,
                    cookie_enc,
                    now if cookies else None,
                    "等待首次连接" if provider == "chaoxing" else "演示账号",
                    now,
                    now,
                ),
            )
            account_id = int(cur.lastrowid)
            conn.execute(
                "INSERT INTO account_settings(account_id, email_to, email_enabled) "
                "VALUES(?, ?, ?)",
                (account_id, email_to, 1 if self.settings.email_enabled else 0),
            )
        self._log("info", "account", f"添加账号「{name}」", account_id)
        return self.get_account(account_id) or {}

    def update_account(self, account_id: int, payload: dict) -> dict:
        acct = self._account(account_id)
        if not acct:
            raise KeyError("账号不存在")
        updates: list[str] = []
        params: list[Any] = []
        now = iso(now_utc())

        if "name" in payload:
            name = str(payload["name"]).strip()
            if not (1 <= len(name) <= 40) or any(ch in name for ch in "\r\n\t"):
                raise ValueError("账号名称需要 1–40 个字符，且不能包含换行")
            updates.append("name=?")
            params.append(name)
        if "enabled" in payload:
            enabled = 1 if payload["enabled"] else 0
            updates.append("enabled=?")
            params.append(enabled)
            if enabled:
                updates.extend(["next_scan_at=?", "status=?", "status_message=?"])
                params.extend([now, "queued", "已恢复，等待扫描"])
            else:
                updates.extend(["next_scan_at=?", "status=?", "status_message=?"])
                params.extend([None, "paused", "已暂停"])
        if "phone" in payload and str(payload["phone"]).strip():
            phone = str(payload["phone"]).strip()
            if not valid_phone(phone):
                raise ValueError("手机号格式不正确")
            updates.extend(["phone_enc=?", "phone_hint=?"])
            params.extend([self.box.encrypt(phone), mask_phone(phone)])
        if "password" in payload:
            password = str(payload.get("password") or "")
            remember = bool(payload.get("remember_password", acct["remember_password"]))
            updates.append("remember_password=?")
            params.append(1 if remember else 0)
            updates.append("password_enc=?")
            params.append(self.box.encrypt(password) if (password and remember) else None)
        elif "remember_password" in payload:
            remember = bool(payload["remember_password"])
            updates.append("remember_password=?")
            params.append(1 if remember else 0)
            if not remember:
                updates.append("password_enc=?")
                params.append(None)
        if "cookie_text" in payload and str(payload.get("cookie_text") or "").strip():
            cookies = parse_cookie_input(str(payload["cookie_text"]))
            updates.extend(["cookie_enc=?", "cookie_saved_at=?"])
            params.extend([self.box.encrypt(json.dumps(cookies, ensure_ascii=False)), now])

        if updates:
            updates.append("updated_at=?")
            params.append(now)
            params.append(account_id)
            self.db.execute(
                f"UPDATE accounts SET {', '.join(updates)} WHERE id=?", params
            )

        if "settings" in payload and isinstance(payload["settings"], dict):
            self._update_settings(account_id, payload["settings"])
        self._log("info", "account", "更新账号设置", account_id)
        return self.get_account(account_id) or {}

    def _update_settings(self, account_id: int, data: dict) -> None:
        current = self.db.query_one(
            "SELECT * FROM account_settings WHERE account_id=?", (account_id,)
        ) or {}
        fields: list[str] = []
        params: list[Any] = []
        if "poll_interval_min" in data:
            value = _as_int(data["poll_interval_min"], 60)
            if not (MIN_POLL_MIN <= value <= MAX_POLL_MIN):
                raise ValueError(f"扫描间隔需在 {MIN_POLL_MIN}–{MAX_POLL_MIN} 分钟之间")
            fields.append("poll_interval_min=?")
            params.append(value)
        if "email_to" in data:
            value = ",".join(parse_email_list(str(data["email_to"] or "")))
            fields.append("email_to=?")
            params.append(value)
        if "email_enabled" in data:
            fields.append("email_enabled=?")
            params.append(1 if data["email_enabled"] else 0)
        if "remind_offsets" in data:
            raw = data["remind_offsets"]
            if not isinstance(raw, list):
                raise ValueError("提醒阈值格式错误")
            offsets = sorted({_as_int(x, 0) for x in raw if 5 <= _as_int(x, 0) <= 43200}, reverse=True)
            if raw and not offsets:
                raise ValueError("提醒阈值需在 5 分钟到 30 天之间")
            if len(offsets) > 8:
                raise ValueError("最多 8 个提醒阈值")
            fields.append("remind_offsets=?")
            params.append(json.dumps(offsets, separators=(",", ":")))
        for key in ("dnd_start", "dnd_end"):
            if key in data:
                value = str(data[key] or "")
                if value and not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                    raise ValueError("免打扰时间格式应为 HH:MM")
                fields.append(f"{key}=?")
                params.append(value)
        if "scan_all_courses" in data:
            fields.append("scan_all_courses=?")
            params.append(1 if data["scan_all_courses"] else 0)
        if "max_courses" in data:
            value = _as_int(data["max_courses"], 20)
            if not (1 <= value <= 50):
                raise ValueError("课程上限需在 1–50 之间")
            fields.append("max_courses=?")
            params.append(value)
        if "include_overdue" in data:
            fields.append("include_overdue=?")
            params.append(1 if data["include_overdue"] else 0)
        if not fields:
            return
        params.append(account_id)
        self.db.execute(
            f"UPDATE account_settings SET {', '.join(fields)} WHERE account_id=?", params
        )

    def delete_account(self, account_id: int) -> None:
        acct = self._account(account_id)
        if not acct:
            raise KeyError("账号不存在")
        self.db.execute("DELETE FROM accounts WHERE id=?", (account_id,))
        self._log("warn", "account", f"删除账号「{acct['name']}」", None)

    def save_smtp(self, payload: dict) -> dict:
        host = str(payload.get("host") or "").strip()
        user = str(payload.get("user") or "").strip()
        sender = str(payload.get("sender") or "").strip()
        default_to = ",".join(parse_email_list(str(payload.get("default_to") or "")))
        port = _as_int(payload.get("port"), 465)
        if host and not re.fullmatch(r"[A-Za-z0-9.\-]{3,190}", host):
            raise ValueError("SMTP 服务器地址不合法")
        if not (1 <= port <= 65535):
            raise ValueError("SMTP 端口不合法")
        if user and not re.fullmatch(r"[^@\s<>,;]{1,64}@[A-Za-z0-9.\-]{2,190}\.[A-Za-z]{2,20}", user):
            raise ValueError("SMTP 账号应为邮箱地址")
        if sender and not re.fullmatch(r"[^@\s<>,;]{1,64}@[A-Za-z0-9.\-]{2,190}\.[A-Za-z]{2,20}", sender):
            raise ValueError("发件人应为邮箱地址")
        password = payload.get("password")
        if password is not None and str(password) != "" and len(str(password)) > 256:
            raise ValueError("SMTP 授权码过长")
        save_smtp_config(
            self.db,
            self.box,
            host=host or "smtp.qq.com",
            port=port,
            user=user,
            password=None if password is None else str(password),
            sender=sender or user,
            use_ssl=bool(payload.get("use_ssl", True)),
            default_to=default_to,
        )
        self._log("info", "smtp", "更新 SMTP 设置")
        return self.smtp_public()

    def smtp_config(self) -> SmtpConfig:
        return load_smtp_config(self.db, self.settings, self.box)

    def smtp_public(self) -> dict:
        return self.smtp_config().public()

    def test_email(self, to: str) -> None:
        config = self.smtp_config()
        to = (to or "").strip() or config.default_to
        if not to:
            raise ValueError("请填写测试收件邮箱")
        send_test_email(config, to)
        self._log("info", "smtp", "测试邮件已发送")

    # ------------------------------------------------------------------ connection

    def _cookies(self, acct: dict) -> dict[str, str]:
        raw = self.box.decrypt(acct.get("cookie_enc"))
        if not raw:
            return {}
        try:
            data = json.loads(raw)
            return {str(k): str(v) for k, v in data.items()} if isinstance(data, dict) else {}
        except (ValueError, TypeError):
            return {}

    def _password(self, acct: dict) -> str:
        return self.box.decrypt(acct.get("password_enc")) or ""

    def _persist_cookies(self, account_id: int, client: ChaoxingClient) -> None:
        cookies = client.export_cookies()
        if not cookies:
            return
        self.db.execute(
            "UPDATE accounts SET cookie_enc=?, cookie_saved_at=?, updated_at=? WHERE id=?",
            (
                self.box.encrypt(json.dumps(cookies, ensure_ascii=False)),
                iso(now_utc()),
                iso(now_utc()),
                account_id,
            ),
        )

    def _authorized_client(self, acct: dict, password_override: str = "",
                           force_login: bool = False) -> tuple[ChaoxingClient, list[Course], str]:
        cookies = self._cookies(acct)
        password = password_override or self._password(acct)
        cookie_error: Exception | None = None
        if cookies and not force_login:
            client = ChaoxingClient(cookies)
            try:
                courses = client.fetch_courses()
                if not courses:
                    raise ChaoxingError("未解析到课程列表，学习通页面结构可能已变化")
                return client, courses, "cookie"
            except (RiskControlError, RateLimited):
                raise
            except AuthError as exc:
                cookie_error = exc
            except ChaoxingError:
                raise
        if not password:
            if cookie_error:
                raise AuthError("学习通登录态已失效，请重新输入密码或导入新的 Cookie")
            raise AuthError("账号尚未连接，请先输入密码或导入 Cookie")
        phone = self.box.decrypt(acct.get("phone_enc")) or ""
        if not phone:
            raise AuthError("缺少手机号，无法自动登录，请改用 Cookie 导入")
        client = ChaoxingClient()
        client.login(phone, password)
        courses = client.fetch_courses()
        if not courses:
            raise ChaoxingError("登录成功但未解析到课程列表")
        return client, courses, "login"

    def connect_account(self, account_id: int, password_override: str = "",
                        force_login: bool = False) -> dict:
        acct = self._account(account_id)
        if not acct:
            raise KeyError("账号不存在")
        if acct["provider"] == "demo":
            return self.get_account(account_id) or {}
        lock = self._lock(account_id)
        if not lock.acquire(blocking=False):
            raise RuntimeError("该账号正在扫描，请稍后再试")
        try:
            try:
                client, courses, via = self._authorized_client(
                    acct, password_override=password_override, force_login=force_login
                )
            except Exception as exc:
                self._set_failure(account_id, exc)
                raise
            self._persist_cookies(account_id, client)
            profile = client.profile()
            self._sync_courses(account_id, courses)
            if password_override and acct["remember_password"]:
                self.db.execute(
                    "UPDATE accounts SET password_enc=?, updated_at=? WHERE id=?",
                    (self.box.encrypt(password_override), iso(now_utc()), account_id),
                )
            label = profile.get("name") or ("Cookie 有效" if via == "cookie" else "登录成功")
            self.db.execute(
                "UPDATE accounts SET status='ok', status_message=?, last_success_at=?, "
                "next_scan_at=?, consecutive_failures=0, cooldown_until=NULL, updated_at=? WHERE id=?",
                (f"已连接 · {label}", iso(now_utc()), iso(now_utc()), iso(now_utc()), account_id),
            )
            self._log("success", "connect", f"连接成功（{label}，发现 {len(courses)} 门课程）", account_id)
            self.wake.set()
            return {
                "account": self.get_account(account_id),
                "courses": self.courses_for(account_id),
                "profile": {k: profile.get(k, "") for k in ("name", "school")},
            }
        finally:
            lock.release()

    def refresh_courses(self, account_id: int) -> list[dict]:
        acct = self._account(account_id)
        if not acct:
            raise KeyError("账号不存在")
        if acct["provider"] == "demo":
            return self.courses_for(account_id)
        lock = self._lock(account_id)
        if not lock.acquire(blocking=False):
            raise RuntimeError("该账号正在扫描，请稍后再试")
        try:
            client, courses, _ = self._authorized_client(acct)
            self._persist_cookies(account_id, client)
            self._sync_courses(account_id, courses)
            self.db.execute(
                "UPDATE accounts SET status='ok', status_message=?, updated_at=? WHERE id=?",
                (f"课程列表已更新 · {len(courses)} 门", iso(now_utc()), account_id),
            )
            return self.courses_for(account_id)
        except Exception as exc:
            self._set_failure(account_id, exc)
            raise
        finally:
            lock.release()

    def _sync_courses(self, account_id: int, courses: list[Course]) -> None:
        existing = {
            f"{r['courseid']}|{r['clazzid']}": r
            for r in self.db.query(
                "SELECT * FROM account_courses WHERE account_id=?", (account_id,)
            )
        }
        first_time = not existing
        now = iso(now_utc())
        with self.db.tx() as conn:
            for idx, course in enumerate(courses):
                selected = 1
                if first_time and idx >= DEFAULT_SELECT_LIMIT:
                    selected = 0
                old = existing.get(course.key)
                if old:
                    selected = int(old["selected"])
                    conn.execute(
                        "UPDATE account_courses SET cpi=?, name=?, teacher=?, last_seen_at=? "
                        "WHERE account_id=? AND courseid=? AND clazzid=?",
                        (
                            course.cpi,
                            course.name,
                            course.teacher,
                            now,
                            account_id,
                            course.courseid,
                            course.clazzid,
                        ),
                    )
                else:
                    conn.execute(
                        "INSERT INTO account_courses(account_id, courseid, clazzid, cpi, name, "
                        "teacher, selected, last_seen_at) VALUES(?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            account_id,
                            course.courseid,
                            course.clazzid,
                            course.cpi,
                            course.name,
                            course.teacher,
                            selected,
                            now,
                        ),
                    )

    def courses_for(self, account_id: int) -> list[dict]:
        rows = self.db.query(
            "SELECT courseid, clazzid, cpi, name, teacher, selected, last_seen_at "
            "FROM account_courses WHERE account_id=? ORDER BY selected DESC, name ASC",
            (account_id,),
        )
        for row in rows:
            row["key"] = f"{row['courseid']}|{row['clazzid']}"
            row["selected"] = bool(row["selected"])
        return rows

    def save_courses(self, account_id: int, keys: list[str], scan_all: bool) -> dict:
        acct = self._account(account_id)
        if not acct:
            raise KeyError("账号不存在")
        valid = {
            f"{r['courseid']}|{r['clazzid']}"
            for r in self.db.query(
                "SELECT courseid, clazzid FROM account_courses WHERE account_id=?",
                (account_id,),
            )
        }
        chosen = {str(k) for k in keys if str(k) in valid}
        with self.db.tx() as conn:
            conn.execute(
                "UPDATE account_courses SET selected=0 WHERE account_id=?", (account_id,)
            )
            if chosen:
                conn.executemany(
                    "UPDATE account_courses SET selected=1 WHERE account_id=? AND "
                    "courseid=? AND clazzid=?",
                    [(account_id, *key.split("|", 1)) for key in chosen],
                )
            conn.execute(
                "UPDATE account_settings SET scan_all_courses=? WHERE account_id=?",
                (1 if scan_all else 0, account_id),
            )
            if chosen or scan_all:
                conn.execute(
                    "UPDATE accounts SET status='ok', status_message=?, next_scan_at=?, "
                    "updated_at=? WHERE id=? AND status!='scanning' AND enabled=1",
                    ("课程范围已保存，等待扫描", iso(now_utc()), iso(now_utc()), account_id),
                )
            else:
                conn.execute(
                    "UPDATE accounts SET status='needs_setup', status_message=?, "
                    "next_scan_at=NULL, updated_at=? WHERE id=?",
                    ("请至少选择一门课程", iso(now_utc()), account_id),
                )
        self._log("info", "courses", f"课程范围已更新（{len(chosen)} 门）", account_id)
        self.wake.set()
        return {"account": self.get_account(account_id), "courses": self.courses_for(account_id)}

    # ------------------------------------------------------------------ scanning

    def request_scan(self, account_id: int) -> dict:
        acct = self._account(account_id)
        if not acct:
            raise KeyError("账号不存在")
        if not acct["enabled"]:
            raise ValueError("账号已暂停")
        if acct["status"] == "scanning":
            raise RuntimeError("该账号正在扫描，请稍后再试")
        last = parse_iso(acct.get("last_attempt_at"))
        if last and (now_utc() - last).total_seconds() < 90:
            wait = 90 - int((now_utc() - last).total_seconds())
            raise RuntimeError(f"刚刚扫描过，请 {max(1, wait)} 秒后再试")
        cooldown = parse_iso(acct.get("cooldown_until"))
        if cooldown and cooldown > now_utc():
            raise RuntimeError("账号处于风控冷静期，暂不扫描")
        self.db.execute(
            "UPDATE accounts SET next_scan_at=?, status='queued', status_message=?, updated_at=? "
            "WHERE id=?",
            (iso(now_utc()), "已加入扫描队列", iso(now_utc()), account_id),
        )
        self._log("info", "scan", "手动触发扫描", account_id)
        self.wake.set()
        return {"queued": True}

    def due_accounts(self, limit: int = 3) -> list[dict]:
        rows = self.db.query(
            "SELECT id FROM accounts WHERE enabled=1 AND status!='scanning' "
            "AND next_scan_at IS NOT NULL AND next_scan_at<=? "
            "ORDER BY next_scan_at ASC LIMIT ?",
            (iso(now_utc()), limit),
        )
        return rows

    def reset_stale(self) -> None:
        self.db.execute(
            "UPDATE accounts SET status='error', status_message=?, next_scan_at=?, updated_at=? "
            "WHERE status='scanning'",
            ("上次扫描被中断", iso(now_utc()), iso(now_utc())),
        )

    def scan_account(self, account_id: int, manual: bool = False) -> dict:
        lock = self._lock(account_id)
        if not lock.acquire(blocking=False):
            return {"skipped": "locked"}
        try:
            acct = self._account(account_id)
            if not acct or not acct["enabled"]:
                return {"skipped": "disabled"}
            cooldown = parse_iso(acct.get("cooldown_until"))
            if cooldown and cooldown > now_utc():
                self.db.execute(
                    "UPDATE accounts SET next_scan_at=? WHERE id=?",
                    (iso(cooldown), account_id),
                )
                return {"skipped": "cooldown"}
            if acct["provider"] == "demo":
                return self._demo_scan(account_id)
            self.db.execute(
                "UPDATE accounts SET status='scanning', status_message=?, last_attempt_at=?, "
                "updated_at=? WHERE id=?",
                ("正在读取作业列表…", iso(now_utc()), iso(now_utc()), account_id),
            )
            try:
                return self._scan_chaoxing(acct)
            except CaptchaRequired as exc:
                self._finish_failure(account_id, "captcha", str(exc), minutes=360)
            except AuthError as exc:
                has_pw = bool(acct["password_enc"])
                self._finish_failure(
                    account_id, "login_required", str(exc), minutes=60 if has_pw else 720
                )
            except RiskControlError as exc:
                until = now_utc() + timedelta(seconds=exc.cooldown_seconds)
                self.db.execute(
                    "UPDATE accounts SET status='risk_control', status_message=?, "
                    "cooldown_until=?, next_scan_at=?, updated_at=? WHERE id=?",
                    (str(exc), iso(until), iso(until), iso(now_utc()), account_id),
                )
                self._log("warn", "risk", f"进入风控冷静期：{exc}", account_id)
            except RateLimited as exc:
                until = now_utc() + timedelta(seconds=exc.retry_after)
                self.db.execute(
                    "UPDATE accounts SET status='rate_limited', status_message=?, next_scan_at=?, "
                    "updated_at=? WHERE id=?",
                    (str(exc), iso(until), iso(now_utc()), account_id),
                )
                self._log("warn", "scan", f"学习通限流，{exc.retry_after // 60} 分钟后重试", account_id)
            except Exception as exc:  # noqa: BLE001
                log.exception("scan failed account=%s", account_id)
                self._finish_failure(account_id, "error", f"扫描失败：{str(exc)[:300]}")
            return {"ok": False}
        finally:
            lock.release()

    def _scan_chaoxing(self, acct: dict) -> dict:
        account_id = acct["id"]
        st = acct["settings"]
        client, courses, via = self._authorized_client(acct)
        self._persist_cookies(account_id, client)
        self._sync_courses(account_id, courses)
        available = {c.key: c for c in courses}
        selected = self.db.query(
            "SELECT courseid, clazzid FROM account_courses WHERE account_id=? AND selected=1",
            (account_id,),
        )
        if st.get("scan_all_courses"):
            target_keys = list(available.keys())
        else:
            target_keys = [
                f"{r['courseid']}|{r['clazzid']}"
                for r in selected
                if f"{r['courseid']}|{r['clazzid']}" in available
            ]
        max_courses = max(1, min(50, _as_int(st.get("max_courses"), 20)))
        target_keys = target_keys[:max_courses]
        if not target_keys:
            self.db.execute(
                "UPDATE accounts SET status='needs_setup', status_message=?, next_scan_at=NULL, "
                "updated_at=? WHERE id=?",
                ("请选择要监控的课程", iso(now_utc()), account_id),
            )
            return {"ok": False, "reason": "no_courses"}

        present: dict[str, set[str]] = {}
        scanned = 0
        errors: list[str] = []
        for idx, key in enumerate(target_keys):
            course = available[key]
            if idx:
                time.sleep(random.uniform(1.0, 2.0))
            try:
                hw = client.fetch_homework(course)
                if not hw.get("items") and hw.get("progress") is None:
                    errors.append(f"{course.name}: 作业列表为空或解析失败，已跳过清理")
                    continue
                scanned += 1
                keys = self._upsert_homework(account_id, course, hw)
                present[course.key] = keys
            except (AuthError, RiskControlError, RateLimited):
                raise
            except (HomeworkUnavailable, SignatureError) as exc:
                errors.append(f"{course.name}: {exc}")
            except ChaoxingError as exc:
                errors.append(f"{course.name}: {exc}")
        if scanned == 0:
            raise ChaoxingError("所有课程都读取失败：" + ("；".join(errors[:3]) or "未知原因"))

        for course_key, keys in present.items():
            self._mark_absent(account_id, course_key, keys)

        detail_budget = 12
        try:
            detail_budget = self._fill_details(account_id, client, available, present, detail_budget)
        except (AuthError, RiskControlError, RateLimited):
            raise
        except Exception as exc:  # noqa: BLE001
            log.warning("detail fill failed account=%s: %s", account_id, exc)

        now = now_utc()
        interval = max(MIN_POLL_MIN, _as_int(st.get("poll_interval_min"), 60))
        jitter = random.uniform(0.92, 1.12)
        next_at = now + timedelta(minutes=max(MIN_POLL_MIN, interval * jitter))
        status_msg = f"已扫描 {scanned} 门课程"
        if errors:
            status_msg += f"，{len(errors)} 门暂不可读"
        self.db.execute(
            "UPDATE accounts SET status=?, status_message=?, last_scan_at=?, last_success_at=?, "
            "next_scan_at=?, consecutive_failures=0, cooldown_until=NULL, updated_at=? WHERE id=?",
            (
                "partial" if errors else "ok",
                status_msg,
                iso(now),
                iso(now),
                iso(next_at),
                iso(now),
                account_id,
            ),
        )
        try:
            self._evaluate_reminders(account_id, acct, set(present.keys()))
        except Exception:  # noqa: BLE001
            log.exception("reminder evaluation failed account=%s", account_id)
            self._log("error", "email", "提醒计算失败，下一轮会重试", account_id)
        self._log(
            "info" if not errors else "warn",
            "scan",
            f"扫描完成：{scanned} 门课程" + (f"，{len(errors)} 门失败" if errors else ""),
            account_id,
        )
        return {"ok": True, "courses": scanned, "errors": len(errors), "via": via}

    def _upsert_homework(self, account_id: int, course: Course, hw: dict) -> set[str]:
        now = iso(now_utc())
        present: set[str] = set()
        course_key = course.key
        for item in hw.get("items", []):
            title = (item.get("title") or "").strip()
            if not title:
                continue
            wk = _work_key(title)
            present.add(wk)
            status = (item.get("status") or "").strip()
            completed = 0 if is_homework_pending(status) else 1
            url = item.get("url") or ""
            if url:
                try:
                    parsed = urlparse(url)
                    host = (parsed.hostname or "").lower()
                    allowed = (
                        parsed.scheme == "https"
                        and (host == "chaoxing.com" or host.endswith(".chaoxing.com"))
                        and parsed.port in (None, 443)
                    )
                    if not allowed:
                        url = ""
                except ValueError:
                    url = ""
            old = self.db.query_one(
                "SELECT id FROM assignments WHERE account_id=? AND course_key=? AND work_key=?",
                (account_id, course_key, wk),
            )
            if old:
                self.db.execute(
                    "UPDATE assignments SET title=?, status=?, url=?, active=1, completed=?, "
                    "last_seen_at=? WHERE id=?",
                    (title, status, url, completed, now, old["id"]),
                )
            else:
                self.db.execute(
                    "INSERT INTO assignments(account_id, course_key, course_name, work_key, title, "
                    "status, url, active, completed, first_seen_at, last_seen_at) "
                    "VALUES(?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?)",
                    (account_id, course_key, course.name, wk, title, status, url, completed, now, now),
                )
        return present

    def _mark_absent(self, account_id: int, course_key: str, present: set[str]) -> None:
        if not present:
            self.db.execute(
                "UPDATE assignments SET active=0 WHERE account_id=? AND course_key=? AND active=1",
                (account_id, course_key),
            )
            return
        placeholders = ",".join("?" for _ in present)
        self.db.execute(
            f"UPDATE assignments SET active=0 WHERE account_id=? AND course_key=? AND active=1 "
            f"AND work_key NOT IN ({placeholders})",
            [account_id, course_key, *present],
        )

    def _fill_details(self, account_id: int, client: ChaoxingClient,
                      courses: dict[str, Course], present: dict[str, set[str]],
                      budget: int) -> int:
        if budget <= 0 or not present:
            return 0
        course_keys = list(present.keys())
        placeholders = ",".join("?" for _ in course_keys)
        rows = self.db.query(
            f"SELECT * FROM assignments WHERE account_id=? AND active=1 AND completed=0 "
            f"AND course_key IN ({placeholders}) AND url!='' AND ("
            f"detail_checked_at IS NULL OR detail_checked_at < ? OR "
            f"(deadline IS NULL AND detail_checked_at < ?)) "
            f"ORDER BY (deadline IS NULL) DESC, detail_checked_at ASC LIMIT ?",
            [
                account_id,
                *course_keys,
                iso(now_utc() - timedelta(hours=24)),
                iso(now_utc() - timedelta(hours=6)),
                budget,
            ],
        )
        used = 0
        for row in rows:
            course = courses.get(row["course_key"])
            if not course:
                continue
            if used:
                time.sleep(random.uniform(0.9, 1.7))
            used += 1
            try:
                detail = client.fetch_homework_detail(
                    {"url": row["url"], "title": row["title"]}, now=now_cn()
                )
                deadline = detail.get("deadline_dt")
                self.db.execute(
                    "UPDATE assignments SET deadline=?, deadline_source=?, detail_checked_at=? "
                    "WHERE id=?",
                    (
                        iso(deadline.astimezone(CN_TZ)) if deadline else None,
                        "detail" if deadline else "unknown",
                        iso(now_utc()),
                        row["id"],
                    ),
                )
            except (AuthError, RiskControlError, RateLimited):
                raise
            except Exception as exc:  # noqa: BLE001
                log.debug("homework detail failed id=%s: %s", row["id"], exc)
                self.db.execute(
                    "UPDATE assignments SET detail_checked_at=? WHERE id=?",
                    (iso(now_utc()), row["id"]),
                )
        return budget - used

    def _finish_failure(self, account_id: int, status: str, message: str,
                        minutes: int | None = None) -> None:
        acct = self._account(account_id)
        if not acct:
            return
        failures = int(acct["consecutive_failures"] or 0) + 1
        if minutes is None:
            base = max(MIN_POLL_MIN, _as_int(acct["settings"].get("poll_interval_min"), 60))
            minutes = min(360, base * (2 ** min(failures, 4)))
        self.db.execute(
            "UPDATE accounts SET status=?, status_message=?, consecutive_failures=?, "
            "next_scan_at=?, updated_at=? WHERE id=?",
            (
                status,
                message[:400],
                failures,
                iso(now_utc() + timedelta(minutes=minutes)),
                iso(now_utc()),
                account_id,
            ),
        )
        self._log("error", "scan", message[:400], account_id)

    def _set_failure(self, account_id: int, exc: Exception) -> None:
        if isinstance(exc, CaptchaRequired):
            self._finish_failure(account_id, "captcha", str(exc), minutes=360)
        elif isinstance(exc, AuthError):
            self._finish_failure(account_id, "login_required", str(exc), minutes=120)
        elif isinstance(exc, RiskControlError):
            until = now_utc() + timedelta(seconds=exc.cooldown_seconds)
            self.db.execute(
                "UPDATE accounts SET status='risk_control', status_message=?, cooldown_until=?, "
                "next_scan_at=?, updated_at=? WHERE id=?",
                (str(exc), iso(until), iso(until), iso(now_utc()), account_id),
            )
        elif isinstance(exc, RateLimited):
            until = now_utc() + timedelta(seconds=exc.retry_after)
            self.db.execute(
                "UPDATE accounts SET status='rate_limited', status_message=?, next_scan_at=?, "
                "updated_at=? WHERE id=?",
                (str(exc), iso(until), iso(now_utc()), account_id),
            )
        else:
            self._finish_failure(account_id, "error", f"连接失败：{str(exc)[:300]}")

    # ------------------------------------------------------------------ reminders

    def _evaluate_reminders(
        self,
        account_id: int,
        acct: dict | None = None,
        course_keys: set[str] | None = None,
    ) -> int:
        acct = acct or self._account(account_id)
        if not acct:
            return 0
        if not self.settings.email_enabled:
            return 0
        if course_keys is not None and not course_keys:
            return 0
        st = acct["settings"]
        if not st.get("email_enabled", 1):
            return 0
        now = now_cn()
        if in_quiet_hours(now, st.get("dnd_start", ""), st.get("dnd_end", "")):
            return 0
        config = self.smtp_config()
        to_raw = (st.get("email_to") or "").strip() or config.default_to
        offsets = _json_offsets(st.get("remind_offsets"))
        if not offsets:
            return 0
        horizon = now + timedelta(minutes=max(offsets) + 1440)
        sql = (
            "SELECT * FROM assignments WHERE account_id=? AND active=1 AND completed=0 "
            "AND ignored=0 AND deadline IS NOT NULL AND deadline<=?"
        )
        params: list[Any] = [account_id, iso(horizon)]
        if course_keys is not None:
            keys = sorted(course_keys)
            sql += f" AND course_key IN ({','.join('?' for _ in keys)})"
            params.extend(keys)
        sql += " ORDER BY deadline ASC"
        rows = self.db.query(sql, params)
        existing = {
            (r["assignment_id"], r["offset_min"])
            for r in self.db.query(
                "SELECT assignment_id, offset_min FROM reminders WHERE account_id=?",
                (account_id,),
            )
        }
        plans: list[dict] = []
        for row in rows:
            # Defensive check: old rows may have completed=0 with a completed
            # status if a previous scan failed before updating the flag.
            if not is_homework_pending(row["status"]):
                self.db.execute(
                    "UPDATE assignments SET completed=1 WHERE id=?", (row["id"],)
                )
                continue
            deadline = parse_iso(row["deadline"])
            if not deadline:
                continue
            remaining = int((deadline - now).total_seconds())
            if remaining <= 0:
                if not st.get("include_overdue", 0):
                    continue
                if remaining < -86400 or (row["id"], 0) in existing:
                    continue
                plans.append({"row": row, "chosen": 0, "missed": []})
                continue
            if remaining > max(offsets) * 60:
                continue
            crossed = [o for o in offsets if o * 60 >= remaining]
            if not crossed:
                continue
            chosen = min(crossed)
            missed = [o for o in offsets if o > chosen]
            if (row["id"], chosen) in existing:
                continue
            plans.append({"row": row, "chosen": chosen, "missed": missed})
        if not plans:
            return 0
        if not to_raw:
            self._warn_once(
                account_id, "no_email",
                "未配置收件邮箱，作业提醒无法发送（请在账号设置中填写）",
            )
            return 0
        if not config.configured:
            self._warn_once(
                account_id, "no_smtp",
                "SMTP 未配置完整，作业提醒无法发送（请到“提醒设置”配置 QQ 邮箱授权码）",
            )
            return 0
        recipients = parse_email_list(to_raw)
        email_rows = []
        for plan in plans:
            row = dict(plan["row"])
            row["deadline_dt"] = parse_iso(row["deadline"])
            row["milestone"] = _remaining_label(plan["chosen"])
            email_rows.append(row)
        try:
            subject = send_reminder_email(config, recipients, acct["name"], email_rows, now)
        except Exception as exc:  # noqa: BLE001
            self._log("error", "email", f"提醒邮件发送失败：{str(exc)[:240]}", account_id)
            return 0
        sent_at = iso(now_utc())
        with self.db.tx() as conn:
            for plan in plans:
                offset = plan["chosen"]
                conn.execute(
                    "INSERT OR IGNORE INTO reminders(account_id, assignment_id, offset_min, status, "
                    "email_to, subject, created_at, sent_at) VALUES(?, ?, ?, 'sent', ?, ?, ?, ?)",
                    (
                        account_id,
                        plan["row"]["id"],
                        offset,
                        ",".join(recipients),
                        subject,
                        sent_at,
                        sent_at,
                    ),
                )
                for missed in plan["missed"]:
                    conn.execute(
                        "INSERT OR IGNORE INTO reminders(account_id, assignment_id, offset_min, status, "
                        "email_to, subject, created_at) VALUES(?, ?, ?, 'superseded', ?, ?, ?)",
                        (account_id, plan["row"]["id"], missed, ",".join(recipients), subject, sent_at),
                    )
        self._log(
            "success", "email",
            f"已发送 {len(plans)} 条作业提醒到 {', '.join(recipients)}",
            account_id,
        )
        return len(plans)

    def _warn_once(self, account_id: int, kind: str, message: str) -> None:
        day = now_cn().strftime("%Y-%m-%d")
        key = f"warn:{kind}:{account_id}:{day}"
        if self.db.get_setting(key) == "1":
            return
        self.db.set_setting(key, "1")
        self._log("warn", kind, message, account_id)

    # ------------------------------------------------------------------ demo

    def seed_demo(self) -> None:
        if not self.settings.demo_seed:
            return
        if self.db.query_one("SELECT id FROM accounts LIMIT 1"):
            return
        now = now_utc()
        accounts = [
            (
                "示例账号 · 计算机",
                [
                    ("数据结构与算法", "张明", [
                        ("实验四：图的遍历与最短路径", "待提交", 2.2, "2026-11-07 18:30"),
                        ("第 6 章课后习题", "待提交", 8.0, "2026-11-08 00:30"),
                        ("课程设计开题报告", "未提交", 26.0, "2026-11-08 18:30"),
                        ("期中测验（在线）", "待提交", 74.5, "2026-11-10 18:30"),
                    ]),
                    ("计算机网络", "李雯", [
                        ("Wireshark 抓包分析", "待提交", 49.0, "2026-11-09 17:30"),
                    ]),
                    ("大学英语 III", "王敏", [
                        ("Unit 5 写作练习", "已完成", 120.0, "2026-11-12 23:59"),
                    ]),
                ],
            ),
            (
                "示例账号 · 文学",
                [
                    ("中国古代文学", "周老师", [
                        ("《诗经》读书笔记", "待提交", 6.5, "2026-11-07 23:00"),
                        ("期中论文提纲", "未提交", 53.0, "2026-11-09 21:00"),
                    ]),
                    ("现代汉语", "许老师", [
                        ("方言调查小报告", "待批阅", 100.0, "2026-11-11 18:00"),
                    ]),
                ],
            ),
        ]
        for name, courses in accounts:
            aid = self.create_account(name=name, provider="demo")["id"]
            self.db.execute(
                "UPDATE accounts SET status='ok', status_message=?, last_scan_at=?, last_success_at=?, "
                "next_scan_at=?, phone_hint='演示账号', updated_at=? WHERE id=?",
                (
                    "演示数据 · 只读",
                    iso(now - timedelta(minutes=7)),
                    iso(now - timedelta(minutes=7)),
                    iso(now + timedelta(minutes=53)),
                    iso(now),
                    aid,
                ),
            )
            for course_name, teacher, works in courses:
                cid = str(100000 + len(course_name) * 17 + aid)
                clazz = str(200000 + len(course_name) * 13)
                self.db.execute(
                    "INSERT OR REPLACE INTO account_courses(account_id, courseid, clazzid, cpi, name, "
                    "teacher, selected, last_seen_at) VALUES(?, ?, ?, '0', ?, ?, 1, ?)",
                    (aid, cid, clazz, course_name, teacher, iso(now)),
                )
                course_key = f"{cid}|{clazz}"
                for title, status, hours, display in works:
                    deadline = now + timedelta(hours=hours)
                    self.db.execute(
                        "INSERT OR REPLACE INTO assignments(account_id, course_key, course_name, "
                        "work_key, title, status, url, deadline, deadline_source, active, completed, "
                        "first_seen_at, last_seen_at, detail_checked_at) "
                        "VALUES(?, ?, ?, ?, ?, ?, ?, ?, 'demo', 1, ?, ?, ?, ?)",
                        (
                            aid,
                            course_key,
                            course_name,
                            _work_key(title),
                            title,
                            status,
                            "https://mooc1.chaoxing.com/",
                            iso(deadline),
                            0 if is_homework_pending(status) else 1,
                            iso(now - timedelta(days=2)),
                            iso(now),
                            iso(now),
                        ),
                    )
            self.db.execute(
                "INSERT INTO reminders(account_id, assignment_id, offset_min, status, email_to, "
                "subject, created_at, sent_at) SELECT ?, id, 1440, 'sent', 'demo@example.com', "
                "'【学习通】演示提醒', ?, ? FROM assignments WHERE account_id=? LIMIT 1",
                (aid, iso(now - timedelta(minutes=40)), iso(now - timedelta(minutes=40)), aid),
            )
            self._log("info", "scan", "演示账号已就绪", aid)
        self._log("info", "system", "演示数据已加载（不会连接学习通）")

    def _demo_scan(self, account_id: int) -> dict:
        now = now_utc()
        self.db.execute(
            "UPDATE accounts SET status='ok', status_message=?, last_attempt_at=?, last_scan_at=?, "
            "last_success_at=?, next_scan_at=?, updated_at=? WHERE id=?",
            (
                "演示数据 · 只读",
                iso(now),
                iso(now),
                iso(now),
                iso(now + timedelta(minutes=58)),
                iso(now),
                account_id,
            ),
        )
        return {"ok": True, "demo": True}

    # ------------------------------------------------------------------ read models

    def assignments(self, account_id: int | None = None, include_completed: bool = False) -> list[dict]:
        where = ["a.active=1"]
        params: list[Any] = []
        if not include_completed:
            where.append("a.completed=0")
            where.append("a.ignored=0")
        if account_id:
            where.append("a.account_id=?")
            params.append(account_id)
        rows = self.db.query(
            "SELECT a.*, ac.name AS account_name FROM assignments a "
            "JOIN accounts ac ON ac.id=a.account_id "
            f"WHERE {' AND '.join(where)} "
            "ORDER BY CASE WHEN a.deadline IS NULL THEN 1 ELSE 0 END, a.deadline ASC, a.id ASC "
            "LIMIT 800",
            params,
        )
        now = now_utc()
        for row in rows:
            deadline = parse_iso(row["deadline"])
            row["remaining_seconds"] = (
                int((deadline - now).total_seconds()) if deadline else None
            )
            row["is_overdue"] = bool(deadline and deadline < now)
            row["deadline_display"] = (
                deadline.astimezone(CN_TZ).strftime("%m-%d %H:%M") if deadline else "未知"
            )
            row.pop("detail_checked_at", None)
        return rows

    def events(self, limit: int = 40) -> list[dict]:
        rows = self.db.query(
            "SELECT e.*, a.name AS account_name FROM events e "
            "LEFT JOIN accounts a ON a.id=e.account_id ORDER BY e.id DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        )
        return rows

    def reminder_log(self, limit: int = 80) -> list[dict]:
        rows = self.db.query(
            "SELECT r.*, a.name AS account_name, x.course_name, x.title "
            "FROM reminders r JOIN accounts a ON a.id=r.account_id "
            "JOIN assignments x ON x.id=r.assignment_id "
            "ORDER BY r.id DESC LIMIT ?",
            (max(1, min(limit, 300)),),
        )
        for row in rows:
            row["offset_label"] = _remaining_label(row["offset_min"])
        return rows

    def stats(self) -> dict:
        now = now_utc()
        accounts = self.list_accounts()
        totals = self.db.query_one(
            "SELECT COUNT(*) AS pending, "
            "SUM(CASE WHEN deadline IS NOT NULL AND deadline < ? THEN 1 ELSE 0 END) AS overdue, "
            "SUM(CASE WHEN deadline IS NOT NULL AND deadline >= ? AND deadline <= ? THEN 1 ELSE 0 END) AS due24 "
            "FROM assignments WHERE active=1 AND completed=0 AND ignored=0",
            (iso(now), iso(now), iso(now + timedelta(hours=24))),
        ) or {}
        midnight = now_cn().replace(hour=0, minute=0, second=0, microsecond=0)
        reminders_today = self.db.query_one(
            "SELECT COUNT(*) AS n FROM reminders WHERE status='sent' AND sent_at>=?",
            (iso(midnight),),
        ) or {"n": 0}
        next_scan = min(
            [a["next_scan_at"] for a in accounts if a["next_scan_at"]],
            default=None,
        )
        return {
            "accounts_total": len(accounts),
            "accounts_enabled": sum(1 for a in accounts if a["enabled"]),
            "accounts_ok": sum(1 for a in accounts if a["status"] in ("ok", "partial")),
            "accounts_attention": sum(
                1 for a in accounts if a["status"] in ("login_required", "captcha", "error", "risk_control", "needs_setup")
            ),
            "pending": totals.get("pending") or 0,
            "overdue": totals.get("overdue") or 0,
            "due_24h": totals.get("due24") or 0,
            "reminders_today": reminders_today.get("n") or 0,
            "next_scan_at": next_scan,
        }

    def _log(self, level: str, kind: str, message: str, account_id: int | None = None) -> None:
        self.db.log(level, kind, message, account_id)


class Scheduler:
    """Single sequential worker. One account at a time, never parallel bursts."""

    def __init__(self, service: SentinelService):
        self.service = service
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="xxt-scheduler", daemon=True)
        self._last_prune = 0.0

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self.service.wake.set()

    def _run(self) -> None:
        # Let the web process finish starting before touching the network.
        time.sleep(2.5)
        while not self._stop.is_set():
            try:
                if time.time() - self._last_prune > 3600:
                    self.service.db.prune()
                    self._last_prune = time.time()
                for row in self.service.due_accounts(limit=2):
                    if self._stop.is_set():
                        break
                    self.service.scan_account(row["id"])
                    # Stagger accounts so two accounts never create one burst.
                    if not self._stop.is_set():
                        self.service.wake.wait(random.uniform(18, 32))
                        self.service.wake.clear()
            except Exception:  # noqa: BLE001
                log.exception("scheduler loop error")
            self.service.wake.wait(12)
            self.service.wake.clear()
