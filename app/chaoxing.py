# -*- coding: utf-8 -*-
"""Read-only Chaoxing/Xuexitong client.

The request flow and page parsers are adapted from the MIT-licensed
`DanMo661/xuexitong-cli` project (client.py, commit 74b843a, verified by its
author against real accounts in 2026-09/10).  This module deliberately keeps
only the login, course-list, homework-list and homework-detail read paths.
No submit / sign-in / answer / download / write endpoint is implemented.
"""
from __future__ import annotations

import base64
import html as html_mod
import re
import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

import requests
from Crypto.Cipher import AES
from Crypto.Util.Padding import pad
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from .timeutil import CN_TZ, now_cn

TIMEOUT = (6.0, 22.0)
MAX_BODY = 6 * 1024 * 1024
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
AES_KEY = AES_IV = b"u2oh6Vu^HWe4_AES"

URL_LOGIN = "https://passport2.chaoxing.com/fanyalogin"
URL_BASE = "https://i.chaoxing.com/base"
URL_COURSELIST = "https://mooc2-ans.chaoxing.com/mooc2-ans/visit/courselistdata"
URL_STUMIDDLE = "https://mooc1.chaoxing.com/visit/stucoursemiddle"
URL_WORKLIST = "https://mooc1.chaoxing.com/mooc2/work/list"

LOGIN_MARKERS = ("passport2.chaoxing.com/login",)
ANTISPIDER_MARKERS = ("antispider", "访问过于频繁", "请输入验证码", "人机验证")

_DONE_MARKS = (
    "已完成",
    "已提交",
    "已交",       # 已交 / 已交卷
    "已作答",
    "待批阅",
    "已批阅",
    "已批改",
    "已评分",
    "已通过",
    "已验收",
    "已结束",
    "已关闭",
)


class ChaoxingError(RuntimeError):
    pass


class AuthError(ChaoxingError):
    pass


class CaptchaRequired(AuthError):
    pass


class RiskControlError(ChaoxingError):
    def __init__(self, message: str, cooldown_seconds: int = 6 * 3600):
        super().__init__(message)
        self.cooldown_seconds = cooldown_seconds


class RateLimited(ChaoxingError):
    def __init__(self, message: str, retry_after: int = 900):
        super().__init__(message)
        self.retry_after = retry_after


class HomeworkUnavailable(ChaoxingError):
    pass


class SignatureError(ChaoxingError):
    pass


@dataclass
class Course:
    courseid: str
    clazzid: str
    cpi: str
    name: str
    teacher: str = ""

    @property
    def key(self) -> str:
        return f"{self.courseid}|{self.clazzid}"

    def as_dict(self) -> dict:
        return {
            "courseid": self.courseid,
            "clazzid": self.clazzid,
            "cpi": self.cpi,
            "name": self.name,
            "teacher": self.teacher,
            "key": self.key,
        }


def aes_encrypt(text: str) -> str:
    cipher = AES.new(AES_KEY, AES.MODE_CBC, AES_IV)
    return base64.b64encode(cipher.encrypt(pad(text.encode("utf-8"), 16))).decode()


def strip_tags(text: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", " ", text)
    text = re.sub(r"<[^>]+>", " ", text)
    return html_mod.unescape(" ".join(text.split()))


def hidden_value(page_html: str, input_id: str) -> str:
    m = re.search(r'id="%s"[^>]*value="([^"]*)"' % input_id, page_html) or re.search(
        r'value="([^"]*)"[^>]*id="%s"' % input_id, page_html
    )
    return html_mod.unescape(m.group(1)) if m else ""


def parse_courses(html: str) -> list[Course]:
    courses: list[Course] = []
    seen: set[tuple[str, str, str]] = set()
    for m in re.finditer(r"stucoursemiddle\?courseid=(\d+)&clazzid=(\d+)&cpi=(\d+)", html):
        cid, clazz, cpi = m.groups()
        if (cid, clazz, cpi) in seen:
            continue
        seen.add((cid, clazz, cpi))
        seg = html[m.end() : m.end() + 2500]
        nm = re.search(r'course-name[^>]*title="([^"]+)"', seg)
        tp = re.search(r'<p class="line2 color3"[^>]*title="([^"]+)"', seg)
        teacher = tp.group(1).strip() if tp else ""
        if not teacher:
            for pm in re.finditer(r'<p class="overHidden2"[^>]*>([^<]{2,15})</p>', seg):
                txt = pm.group(1).strip()
                if txt and txt != (nm.group(1) if nm else ""):
                    teacher = txt
                    break
        courses.append(
            Course(
                cid,
                clazz,
                cpi,
                html_mod.unescape(nm.group(1)) if nm else "未命名课程",
                html_mod.unescape(teacher),
            )
        )
    return courses


def parse_homework_detail(html: str) -> dict:
    text = strip_tags(html)
    out: dict[str, Any] = {
        "title": None,
        "question_count": None,
        "full_score": None,
        "start_time": None,
        "deadline": None,
        "score": None,
    }
    m = re.search(r"题量[:：]", text)
    if m:
        head = text[: m.start()]
        k = head.rfind("作业详情")
        if k >= 0:
            title = head[k + 4 :].strip()
            if title:
                out["title"] = title
    m = re.search(r"题量[:：]\s*(\d+)", text)
    if m:
        out["question_count"] = int(m.group(1))
    m = re.search(r"满分[:：]\s*(\d+)", text)
    if m:
        out["full_score"] = int(m.group(1))
    m = re.search(
        r"作答时间[:：]\s*(\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})\s*至\s*"
        r"(\d{1,2}-\d{1,2}\s+\d{1,2}:\d{2})",
        text,
    )
    if m:
        out["start_time"], out["deadline"] = m.group(1), m.group(2)
    m = re.search(r"智能分析\s*(\d+(?:\.\d+)?)\s*分", text) or re.search(
        r"(?:得分|总评|成绩|批阅)[:：]?\s*(\d+(?:\.\d+)?)\s*分", text
    )
    if m:
        out["score"] = m.group(1)
    return out


def is_homework_pending(status: str) -> bool:
    # Normalize whitespace so "已 完成" and "已交 " are still recognized.
    s = re.sub(r"\s+", "", status or "")
    return not any(mark in s for mark in _DONE_MARKS)


def _parse_mdhm(raw: str) -> tuple[int, int, int, int] | None:
    m = re.match(r"(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{2})", str(raw or "").strip())
    if not m:
        return None
    return tuple(int(x) for x in m.groups())  # type: ignore[return-value]


def _candidate(now: datetime, month: int, day: int, hh: int, mm: int, year: int) -> datetime | None:
    try:
        return datetime(year, month, day, hh, mm, tzinfo=CN_TZ)
    except ValueError:
        return None


def infer_deadline(deadline_raw: str | None, start_raw: str | None = None,
                   now: datetime | None = None) -> datetime | None:
    """Fill the missing year using the closest plausible start/deadline pair.

    Chaoxing's detail page only prints ``MM-DD HH:MM``.  The assignment start
    time is the best anchor: pick the start year closest to now, then make the
    deadline fall on/after the start.
    """
    now = now or now_cn()
    d = _parse_mdhm(deadline_raw or "")
    if not d:
        return None
    s = _parse_mdhm(start_raw or "")
    if s:
        starts: list[datetime] = []
        for year in (now.year - 1, now.year, now.year + 1):
            c = _candidate(now, s[0], s[1], s[2], s[3], year)
            if c:
                starts.append(c)
        if starts:
            start = min(starts, key=lambda c: abs((c - now).total_seconds()))
            deadline = _candidate(now, d[0], d[1], d[2], d[3], start.year)
            if deadline and deadline < start - timedelta(days=1):
                deadline = _candidate(now, d[0], d[1], d[2], d[3], start.year + 1)
            if deadline:
                return deadline

    candidates: list[datetime] = []
    for year in (now.year - 1, now.year, now.year + 1):
        c = _candidate(now, d[0], d[1], d[2], d[3], year)
        if c:
            candidates.append(c)
    if not candidates:
        return None
    return min(candidates, key=lambda c: abs((c - now).total_seconds()))


def _allowed_url(url: str) -> str:
    """Only HTTPS Chaoxing hosts; prevents an assignment URL from becoming SSRF."""
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    elif url.startswith("/"):
        url = urljoin("https://mooc1.chaoxing.com", url)
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https":
        raise ChaoxingError("拒绝非 HTTPS 链接")
    if not (host == "chaoxing.com" or host.endswith(".chaoxing.com")):
        raise ChaoxingError("拒绝非学习通域名的链接")
    if parsed.port not in (None, 443):
        raise ChaoxingError("拒绝非标准端口的链接")
    return url


class ChaoxingClient:
    """One account, one long-lived HTTP session. GET-only after login."""

    def __init__(self, cookies: dict[str, str] | None = None, timeout: tuple[float, float] = TIMEOUT):
        self.timeout = timeout
        self.session = self._build_session()
        self._base_html: str | None = None
        self._courses_cache: list[Course] | None = None
        self._courses_at = 0.0
        self._hw_cache: dict[str, tuple[float, dict]] = {}
        if cookies:
            self.load_cookies(cookies)

    @staticmethod
    def _build_session() -> requests.Session:
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": UA,
                "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.6",
                "Cache-Control": "no-cache",
            }
        )
        retry = Retry(
            total=1,
            backoff_factor=1.2,
            status_forcelist=(502, 503, 504),
            allowed_methods=frozenset(["GET"]),
            respect_retry_after_header=True,
        )
        adapter = HTTPAdapter(max_retries=retry, pool_connections=2, pool_maxsize=2)
        s.mount("https://", adapter)
        return s

    # ---------------- cookies ----------------

    def load_cookies(self, cookies: dict[str, str]) -> None:
        for name, value in cookies.items():
            self.session.cookies.set(name, value, domain=".chaoxing.com", path="/")
        self._base_html = None
        self._courses_cache = None

    def export_cookies(self) -> dict[str, str]:
        return {
            c.name: c.value
            for c in self.session.cookies
            if "chaoxing.com" in (c.domain or "") and c.value
        }

    def has_session_cookie(self) -> bool:
        names = {c.name for c in self.session.cookies}
        return bool({"_uid", "_d"} & names)

    # ---------------- HTTP ----------------

    def _read(self, resp: requests.Response) -> str:
        if resp.history:
            for h in resp.history:
                location = h.headers.get("Location", "")
                if location and "chaoxing.com" not in location and not location.startswith("/"):
                    raise ChaoxingError("学习通返回了外部跳转，已拒绝")
        try:
            final = _allowed_url(resp.url)
        except ChaoxingError:
            raise
        chunks: list[bytes] = []
        total = 0
        for chunk in resp.iter_content(65536):
            if not chunk:
                continue
            total += len(chunk)
            if total > MAX_BODY:
                resp.close()
                raise ChaoxingError("学习通响应过大，已中止")
            chunks.append(chunk)
        body = b"".join(chunks)
        resp.close()
        text = body.decode("utf-8", errors="replace")
        lowered = text[:5000].lower()
        if "antispider" in final.lower() or any(x in lowered for x in ANTISPIDER_MARKERS):
            raise RiskControlError("触发学习通风控/人机验证，已停止本轮扫描", 6 * 3600)
        if any(marker in final for marker in LOGIN_MARKERS) or re.search(
            r"<title>\s*用户登录\s*</title>", text[:3000]
        ):
            raise AuthError("学习通登录态已失效")
        return text

    def _get(self, url: str, params: dict | None = None) -> str:
        safe = _allowed_url(url)
        try:
            resp = self.session.get(
                safe, params=params, timeout=self.timeout, allow_redirects=True
            )
        except requests.RequestException as exc:
            raise ChaoxingError(f"网络请求失败：{exc.__class__.__name__}") from exc
        if resp.status_code == 429:
            retry_after = resp.headers.get("Retry-After", "900")
            try:
                retry_after_n = int(str(retry_after).strip())
            except ValueError:
                retry_after_n = 900
            resp.close()
            raise RateLimited("学习通限流（HTTP 429）", max(60, min(retry_after_n, 7200)))
        if resp.status_code >= 400:
            code = resp.status_code
            resp.close()
            if code in (401, 403):
                raise AuthError(f"学习通拒绝访问（HTTP {code}）")
            raise ChaoxingError(f"学习通返回 HTTP {code}")
        return self._read(resp)

    # ---------------- auth ----------------

    def login(self, phone: str, password: str) -> dict:
        if not phone or not password:
            raise AuthError("请填写手机号和密码")
        if len(phone) > 32 or len(password) > 256:
            raise AuthError("账号或密码长度异常")
        data = {
            "fid": "-1",
            "uname": aes_encrypt(phone),
            "password": aes_encrypt(password),
            "refer": "https%3A%2F%2Fi.chaoxing.com",
            "t": "true",
            "forbidotherlogin": "0",
            "validate": "",
            "doubleFactorLogin": "0",
            "independentId": "0",
        }
        try:
            resp = self.session.post(URL_LOGIN, data=data, timeout=self.timeout, allow_redirects=True)
        except requests.RequestException as exc:
            raise ChaoxingError(f"登录网络错误：{exc.__class__.__name__}") from exc
        if resp.status_code == 429:
            raise RateLimited("登录请求过于频繁", 1800)
        if resp.status_code != 200:
            raise ChaoxingError(f"登录接口返回 HTTP {resp.status_code}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise ChaoxingError("登录响应不是 JSON，接口可能已变更") from exc
        if body.get("status") is True:
            self._base_html = None
            self._courses_cache = None
            return body
        msg = str(body.get("msg2") or body.get("msg") or "登录失败")
        if "验证码" in msg or "验证" in msg:
            raise CaptchaRequired("学习通要求验证码/二次验证，请改用 Cookie 导入")
        raise AuthError(f"登录失败：{msg}")

    def check_session(self) -> dict:
        text = self._get(URL_BASE)
        self._base_html = text
        return parse_profile(text)

    def profile(self) -> dict:
        """Parse profile from the already-fetched base page (no extra request)."""
        return parse_profile(self._base_html or "")

    # ---------------- courses ----------------

    def fetch_courses(self, refresh: bool = False) -> list[Course]:
        now = time.time()
        if not refresh and self._courses_cache is not None and now - self._courses_at < 300:
            return self._courses_cache
        base = self._base_html or self._get(URL_BASE)
        self._base_html = base
        m = re.search(r'"fid"\s*:\s*"?(\d+)"?', base) or re.search(r"var fid = '(\d+)'", base)
        fid = m.group(1) if m else "427"
        text = self._get(
            URL_COURSELIST,
            params={
                "courseType": 1,
                "courseFid": fid,
                "courseTeacherid": 0,
                "courseOrderBy": 0,
            },
        )
        self._courses_cache = parse_courses(text)
        self._courses_at = now
        return self._courses_cache

    # ---------------- homework ----------------

    def fetch_homework(self, course: Course, refresh: bool = False) -> dict:
        now = time.time()
        cached = self._hw_cache.get(course.key)
        if not refresh and cached and now - cached[0] < 90:
            return cached[1]
        page = self._get(
            URL_STUMIDDLE,
            params={
                "courseid": course.courseid,
                "clazzid": course.clazzid,
                "cpi": course.cpi,
                "ismooc2": 1,
                "v": 2,
            },
        )
        work_enc = hidden_value(page, "workEnc")
        openc = hidden_value(page, "openc")
        page_enc = hidden_value(page, "enc")
        if not work_enc:
            raise HomeworkUnavailable("课程未开放作业或页面结构已变化（缺少 workEnc）")
        text = self._get(
            URL_WORKLIST,
            params={
                "courseId": course.courseid,
                "classId": course.clazzid,
                "cpi": course.cpi,
                "ut": "s",
                "openc": openc,
                "enc": work_enc,
                "t": int(time.time() * 1000),
                "stuenc": page_enc,
                "isdisplaytable": 2,
            },
        )
        if "没有此页面访问权限" in text:
            raise SignatureError("作业页签名校验失败（动态 enc）")
        m_prog = re.search(r"<span>(\d+)/(\d+)</span>\s*</div>\s*</div>", text)
        items = re.findall(
            r'<li onclick="goTask\(this\);" data="([^"]+)"[\s\S]*?'
            r'<p class="overHidden2 fl">([^<]+)</p>[\s\S]*?<p class="status fl">([^<]*)</p>',
            text,
        )
        result = {
            "progress": (int(m_prog.group(1)), int(m_prog.group(2))) if m_prog else None,
            "items": [
                {
                    "index": i + 1,
                    "title": html_mod.unescape(t.strip()),
                    "status": html_mod.unescape(s.strip()),
                    "url": html_mod.unescape(unquote(u)),
                }
                for i, (u, t, s) in enumerate(items)
            ],
        }
        self._hw_cache[course.key] = (now, result)
        return result

    def fetch_homework_detail(self, item: dict, now: datetime | None = None) -> dict:
        url = _allowed_url(item.get("url", ""))
        text = self._get(url)
        detail = parse_homework_detail(text)
        detail["deadline_dt"] = infer_deadline(
            detail.get("deadline"), detail.get("start_time"), now=now
        )
        detail["title"] = detail.get("title") or item.get("title") or ""
        return detail


def parse_profile(base_html: str) -> dict:
    name = re.search(r'aria-label="账号：([^"<]{1,30})"', base_html) or re.search(
        r"账号：([^<\s]{1,30})", base_html
    )
    school = re.search(r'id="siteName"[^>]*title="([^"]+)"', base_html)
    uid = re.search(r"var uid =\s*'?(\d+)'?", base_html)
    fid = re.search(r'"fid"\s*:\s*"?(\d+)"?', base_html) or re.search(
        r"var fid = '(\d+)'", base_html
    )
    return {
        "name": html_mod.unescape(name.group(1)) if name else "",
        "school": html_mod.unescape(school.group(1)) if school else "",
        "uid": uid.group(1) if uid else "",
        "fid": fid.group(1) if fid else "",
    }
