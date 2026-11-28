from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .config import Settings, load_settings
from .db import Database
from .security import (
    COOKIE_NAME,
    AdminAuth,
    SecretBox,
    check_login_rate,
    create_session,
    csrf_ok,
    get_session,
    record_login_attempt,
    revoke_session,
    Session,
)
from .service import Scheduler, SentinelService
from .timeutil import now_utc

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
log = logging.getLogger("xxt.web")

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = Field(min_length=1, max_length=512)
    # Kept for older clients. Authentication now creates a persistent
    # per-device session; the password is still required on a new device.
    remember: bool = True


class AccountIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=40)
    phone: str = ""
    password: str = ""
    remember_password: bool = False
    cookie_text: str = ""
    email_to: str = ""
    connect: bool = True


class AccountPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    phone: str | None = None
    password: str | None = None
    remember_password: bool | None = None
    cookie_text: str | None = None
    enabled: bool | None = None
    settings: dict[str, Any] | None = None


class ConnectIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: str = ""
    force_login: bool = False


class CoursesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    keys: list[str] = Field(default_factory=list, max_length=100)
    scan_all: bool = False


class SmtpIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: str = "smtp.qq.com"
    port: int = 465
    user: str = ""
    password: str | None = None
    sender: str = ""
    use_ssl: bool = True
    default_to: str = ""


class TestMailIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    to: str = ""


def get_service(request: Request) -> SentinelService:
    return request.app.state.service


def require_session(request: Request) -> Session:
    session = get_session(request.app.state.db, request.cookies.get(COOKIE_NAME))
    if not session:
        raise HTTPException(status_code=401, detail="登录已过期，请重新登录")
    request.state.session = session
    return session


def require_csrf(request: Request, session: Session = Depends(require_session)) -> Session:
    if not csrf_ok(session, request.headers.get("X-CSRF-Token")):
        raise HTTPException(status_code=403, detail="CSRF 校验失败，请刷新页面")
    return session


def client_ip(request: Request) -> str:
    return (request.client.host if request.client else "") or "unknown"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings: Settings = load_settings()
    db = Database(settings.database_path)
    db.init()
    box = SecretBox(settings.data_dir, settings.secret_key)
    auth = AdminAuth(settings.admin_password)
    service = SentinelService(db, settings, box)
    service.reset_stale()
    service.seed_demo()
    scheduler = Scheduler(service)
    app.state.settings = settings
    app.state.db = db
    app.state.box = box
    app.state.auth = auth
    app.state.service = service
    app.state.scheduler = scheduler
    scheduler.start()
    log.info(
        "XXT Sentinel %s started data_dir=%s demo=%s",
        settings.version,
        settings.data_dir,
        settings.demo,
    )
    yield
    scheduler.stop()


app = FastAPI(
    title="XXT Sentinel",
    version="1.0.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

_ALLOWED_HOSTS = [h.strip() for h in os.environ.get("XXT_ALLOWED_HOSTS", "*").split(",") if h.strip()]
if _ALLOWED_HOSTS and _ALLOWED_HOSTS != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=_ALLOWED_HOSTS)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    length = request.headers.get("content-length")
    if length:
        try:
            if int(length) > 1_100_000:
                return JSONResponse({"detail": "请求体过大"}, status_code=413)
        except ValueError:
            return JSONResponse({"detail": "Content-Length 不合法"}, status_code=400)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    response.headers["X-Permitted-Cross-Domain-Policies"] = "none"
    response.headers["X-Robots-Tag"] = "noindex, nofollow"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
        "form-action 'self'; object-src 'none'"
    )
    if request.url.path not in ("/healthz",) and not request.url.path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store"
    if request.app.state.settings.cookie_secure:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.get("/healthz")
def healthz(request: Request):
    return {
        "ok": True,
        "version": request.app.state.settings.version,
        "time": now_utc().isoformat(timespec="seconds"),
    }


def _login_response(request: Request):
    settings: Settings = request.app.state.settings
    return templates.TemplateResponse(
        request,
        "login.html",
        {
            "app_name": settings.app_name,
            "version": settings.version,
            "demo": settings.demo,
        },
    )


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    # Canonical login URL is "/", so the address bar never gains a route path.
    return RedirectResponse("/", status_code=303)


@app.post("/api/login")
def api_login(payload: LoginIn, request: Request, response: Response):
    settings: Settings = request.app.state.settings
    db: Database = request.app.state.db
    ip = client_ip(request)
    allowed, retry = check_login_rate(db, ip)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"尝试次数过多，请 {max(1, retry // 60)} 分钟后再试",
            headers={"Retry-After": str(retry)},
        )
    if not request.app.state.auth.verify(payload.password):
        record_login_attempt(db, ip, False)
        db.log("warn", "auth", f"管理面板登录失败（IP {ip}）")
        raise HTTPException(status_code=401, detail="密码错误")
    record_login_attempt(db, ip, True)
    token, session = create_session(
        db,
        ip,
        request.headers.get("user-agent", ""),
        settings.device_days,
    )
    max_age = settings.device_days * 86400
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=max_age,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    db.log("info", "auth", "管理面板登录成功")
    return {"ok": True, "csrf": session.csrf}


@app.post("/api/logout")
def api_logout(request: Request, response: Response, session: Session = Depends(require_csrf)):
    settings: Settings = request.app.state.settings
    revoke_session(request.app.state.db, request.cookies.get(COOKIE_NAME))
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
    )
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    session = get_session(request.app.state.db, request.cookies.get(COOKIE_NAME))
    if not session:
        # Serve the login form at "/" itself; do not append /login or a hash route.
        return _login_response(request)
    settings: Settings = request.app.state.settings
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "app_name": settings.app_name,
            "version": settings.version,
            "demo": settings.demo,
            "csrf": session.csrf,
        },
    )


@app.get("/api/state")
def api_state(request: Request, session: Session = Depends(require_session),
              service: SentinelService = Depends(get_service)):
    accounts = service.list_accounts()
    courses = {str(a["id"]): service.courses_for(a["id"]) for a in accounts}
    settings: Settings = request.app.state.settings
    return {
        "accounts": accounts,
        "courses": courses,
        "assignments": service.assignments(),
        "events": service.events(40),
        "reminders": service.reminder_log(60),
        "stats": service.stats(),
        "smtp": service.smtp_public(),
        "meta": {
            "version": settings.version,
            "demo": settings.demo,
            "now": now_utc().isoformat(timespec="seconds"),
            "csrf": session.csrf,
        },
    }


@app.post("/api/accounts")
def create_account(payload: AccountIn, request: Request,
                   session: Session = Depends(require_csrf),
                   service: SentinelService = Depends(get_service)):
    try:
        acct = service.create_account(
            name=payload.name,
            phone=payload.phone,
            password=payload.password,
            remember_password=payload.remember_password,
            cookie_text=payload.cookie_text,
            email_to=payload.email_to,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    warning = ""
    connected = False
    if payload.connect and acct:
        try:
            service.connect_account(
                acct["id"], password_override=payload.password, force_login=False
            )
            connected = True
        except Exception as exc:  # noqa: BLE001
            warning = str(exc)[:300]
    fresh = service.get_account(acct["id"])
    return {
        "account": fresh,
        "courses": service.courses_for(acct["id"]),
        "connected": connected,
        "warning": warning,
    }


@app.patch("/api/accounts/{account_id}")
def patch_account(account_id: int, payload: AccountPatch, request: Request,
                  session: Session = Depends(require_csrf),
                  service: SentinelService = Depends(get_service)):
    data = payload.model_dump(exclude_unset=True)
    try:
        account = service.update_account(account_id, data)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账号不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"account": account}


@app.delete("/api/accounts/{account_id}")
def delete_account(account_id: int, request: Request,
                   session: Session = Depends(require_csrf),
                   service: SentinelService = Depends(get_service)):
    try:
        service.delete_account(account_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账号不存在") from exc
    return {"ok": True}


@app.post("/api/accounts/{account_id}/connect")
def connect_account(account_id: int, payload: ConnectIn, request: Request,
                    session: Session = Depends(require_csrf),
                    service: SentinelService = Depends(get_service)):
    try:
        result = service.connect_account(
            account_id,
            password_override=payload.password,
            force_login=payload.force_login,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账号不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)[:300]) from exc
    return result


@app.post("/api/accounts/{account_id}/discover")
def discover_courses(account_id: int, request: Request,
                     session: Session = Depends(require_csrf),
                     service: SentinelService = Depends(get_service)):
    try:
        courses = service.refresh_courses(account_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账号不存在") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=str(exc)[:300]) from exc
    return {"courses": courses}


@app.post("/api/accounts/{account_id}/courses")
def save_courses(account_id: int, payload: CoursesIn, request: Request,
                 session: Session = Depends(require_csrf),
                 service: SentinelService = Depends(get_service)):
    try:
        return service.save_courses(account_id, payload.keys, payload.scan_all)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账号不存在") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/accounts/{account_id}/scan")
def scan_now(account_id: int, request: Request,
             session: Session = Depends(require_csrf),
             service: SentinelService = Depends(get_service)):
    try:
        return service.request_scan(account_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="账号不存在") from exc
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/smtp")
def save_smtp(payload: SmtpIn, request: Request,
              session: Session = Depends(require_csrf),
              service: SentinelService = Depends(get_service)):
    try:
        return service.save_smtp(payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/smtp/test")
def test_smtp(payload: TestMailIn, request: Request,
              session: Session = Depends(require_csrf),
              service: SentinelService = Depends(get_service)):
    try:
        service.test_email(payload.to)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=502, detail=f"邮件发送失败：{str(exc)[:240]}") from exc
    return {"ok": True}


@app.exception_handler(Exception)
async def unhandled_exception(request: Request, exc: Exception):
    log.exception("unhandled error %s %s", request.method, request.url.path)
    if request.url.path.startswith("/api/"):
        return JSONResponse({"detail": "服务内部错误，请查看容器日志"}, status_code=500)
    return JSONResponse({"detail": "服务内部错误"}, status_code=500)
