from __future__ import annotations

import html
import smtplib
import ssl
from dataclasses import dataclass
from datetime import datetime
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from urllib.parse import urlparse

from .config import Settings
from .db import Database
from .security import SecretBox, parse_email_list
from .timeutil import CN_TZ, human_remaining


@dataclass
class SmtpConfig:
    host: str
    port: int
    user: str
    password: str
    sender: str
    use_ssl: bool
    default_to: str

    @property
    def configured(self) -> bool:
        return bool(self.host and self.user and self.password)

    def public(self) -> dict:
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "sender": self.sender,
            "use_ssl": self.use_ssl,
            "default_to": self.default_to,
            "has_password": bool(self.password),
            "configured": self.configured,
        }


def load_smtp_config(db: Database, settings: Settings, box: SecretBox) -> SmtpConfig:
    stored_user = db.get_setting("smtp_user", "")
    stored_pass = box.decrypt(db.get_setting("smtp_password_enc", "")) or ""
    host = settings.smtp_host or db.get_setting("smtp_host", "smtp.qq.com")
    try:
        port = int(settings.smtp_port or db.get_setting("smtp_port", "465"))
    except ValueError:
        port = 465
    user = settings.smtp_user or stored_user
    password = settings.smtp_password or stored_pass
    sender = db.get_setting("smtp_sender", "") or user
    use_ssl = db.get_setting("smtp_ssl", "1") != "0"
    default_to = settings.email_to or db.get_setting("smtp_default_to", "")
    return SmtpConfig(host, port, user, password, sender, use_ssl, default_to)


def save_smtp_config(db: Database, box: SecretBox, *, host: str, port: int, user: str,
                     password: str | None, sender: str, use_ssl: bool, default_to: str) -> None:
    db.set_setting("smtp_host", host.strip())
    db.set_setting("smtp_port", str(port))
    db.set_setting("smtp_user", user.strip())
    db.set_setting("smtp_sender", sender.strip() or user.strip())
    db.set_setting("smtp_ssl", "1" if use_ssl else "0")
    db.set_setting("smtp_default_to", default_to.strip())
    if password is not None and password != "":
        db.set_setting("smtp_password_enc", box.encrypt(password) or "")
    if password == "":
        db.set_setting("smtp_password_enc", "")


def _send(config: SmtpConfig, to: list[str], subject: str, text: str, html_body: str) -> None:
    if not config.configured:
        raise RuntimeError("SMTP 未配置完整（服务器、账号、授权码）")
    recipients = parse_email_list(",".join(to))
    sender_addr = (config.sender or config.user).replace("\r", "").replace("\n", "").strip()
    subject = " ".join(str(subject).splitlines()).strip()
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = formataddr(("学习通作业哨兵", sender_addr))
    msg["To"] = ", ".join(recipients)
    msg["Date"] = formatdate(localtime=True)
    domain = sender_addr.rsplit("@", 1)[-1] if "@" in sender_addr else "xxt-sentinel.local"
    msg["Message-ID"] = make_msgid(domain=domain)
    msg["Auto-Submitted"] = "auto-generated"
    msg.set_content(text, subtype="plain", charset="utf-8")
    msg.add_alternative(html_body, subtype="html", charset="utf-8")

    context = ssl.create_default_context()
    if config.use_ssl:
        with smtplib.SMTP_SSL(config.host, config.port, timeout=20, context=context) as smtp:
            smtp.login(config.user, config.password)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(config.host, config.port, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls(context=context)
            smtp.ehlo()
            smtp.login(config.user, config.password)
            smtp.send_message(msg)


def send_test_email(config: SmtpConfig, to: str) -> None:
    recipients = parse_email_list(to)
    if not recipients:
        raise ValueError("请填写测试收件邮箱")
    subject = "学习通作业哨兵 · 测试邮件"
    text = (
        "这是一封来自 XXT Sentinel 的测试邮件。\n\n"
        "如果你收到它，说明 QQ 邮箱 SMTP 配置可用。\n"
        "本服务只读取学习通作业列表，不会提交作业。\n"
    )
    html_body = (
        "<div style=\"font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif;"
        "max-width:560px;margin:0 auto;padding:28px;color:#17201c\">"
        "<h2 style=\"margin:0 0 12px\">SMTP 配置成功</h2>"
        "<p style=\"line-height:1.7;color:#4b5a52\">这是一封来自 <b>XXT Sentinel</b> 的测试邮件。"
        "收到它说明 QQ 邮箱 SMTP 配置可用。</p>"
        "<p style=\"font-size:13px;color:#7b877f\">本服务只读取学习通作业列表，不会提交作业。</p>"
        "</div>"
    )
    _send(config, recipients, subject, text, html_body)


def send_reminder_email(config: SmtpConfig, to: list[str], account_name: str,
                        rows: list[dict], now: datetime | None = None) -> str:
    recipients = parse_email_list(",".join(to))
    if not recipients:
        raise ValueError("该账号未配置收件邮箱")
    now = now or datetime.now(CN_TZ)
    n = len(rows)
    subject = f"【学习通】{account_name} · {n} 项作业即将截止"
    lines = [
        "学习通作业哨兵提醒",
        f"账号：{account_name}",
        "",
        f"以下 {n} 项作业即将截止：",
    ]
    for i, row in enumerate(rows, 1):
        deadline = row.get("deadline_dt")
        when = deadline.astimezone(CN_TZ).strftime("%Y-%m-%d %H:%M") if deadline else "未知"
        course_name = row.get("course") or row.get("course_name") or "未知课程"
        lines.extend(
            [
                "",
                f"{i}. [{course_name}] {row.get('title', '')}",
                f"   截止：{when}（{human_remaining(deadline, now)}）",
                f"   状态：{row.get('status', '未知')}",
            ]
        )
        if row.get("url"):
            lines.append(f"   打开：{row['url']}")
    lines.extend(
        [
            "",
            "——",
            "本邮件由自建只读监控服务发送，不会提交或修改任何作业。",
            "请以学习通页面显示的截止时间为准。",
        ]
    )
    text = "\n".join(lines)

    trs = []
    for row in rows:
        deadline = row.get("deadline_dt")
        when = deadline.astimezone(CN_TZ).strftime("%Y-%m-%d %H:%M") if deadline else "未知"
        remaining = human_remaining(deadline, now)
        link = row.get("url") or ""
        title = html.escape(str(row.get("title", "")))
        course_name = row.get("course") or row.get("course_name") or "未知课程"
        course = html.escape(str(course_name))
        link_ok = False
        if link:
            try:
                parsed = urlparse(link)
                host = (parsed.hostname or "").lower()
                link_ok = (
                    parsed.scheme == "https"
                    and (host == "chaoxing.com" or host.endswith(".chaoxing.com"))
                )
            except ValueError:
                link_ok = False
        if link_ok:
            title_html = (
                f'<a href="{html.escape(link, quote=True)}" style="color:#b94324;'
                f'text-decoration:none">{title}</a>'
            )
        else:
            title_html = title
        trs.append(
            "<tr>"
            f'<td style="padding:12px 10px;border-bottom:1px solid #eee6d8;color:#7b877f">{course}</td>'
            f'<td style="padding:12px 10px;border-bottom:1px solid #eee6d8;font-weight:600">{title_html}</td>'
            f'<td style="padding:12px 10px;border-bottom:1px solid #eee6d8;white-space:nowrap">{when}</td>'
            f'<td style="padding:12px 10px;border-bottom:1px solid #eee6d8;color:#b94324;white-space:nowrap">{html.escape(remaining)}</td>'
            "</tr>"
        )
    html_body = f"""\
<div style="background:#f4f1ea;padding:24px 12px;font-family:-apple-system,Segoe UI,Microsoft YaHei,sans-serif;color:#17201c">
  <div style="max-width:680px;margin:0 auto;background:#fffdf8;border:1px solid #e5ddcf;border-radius:14px;overflow:hidden">
    <div style="padding:24px 26px;border-bottom:1px solid #eee6d8">
      <div style="font-size:12px;letter-spacing:.12em;color:#8b6f5a;text-transform:uppercase">XXT Sentinel · 只读监控</div>
      <h2 style="margin:8px 0 4px;font-size:22px">还有 {n} 项作业即将截止</h2>
      <div style="color:#5f6d64;font-size:14px">账号：{html.escape(account_name)}</div>
    </div>
    <table style="width:100%;border-collapse:collapse;font-size:14px">
      <thead><tr style="text-align:left;color:#7b877f;font-size:12px">
        <th style="padding:10px">课程</th><th style="padding:10px">作业</th>
        <th style="padding:10px">截止</th><th style="padding:10px">剩余</th>
      </tr></thead>
      <tbody>{''.join(trs)}</tbody>
    </table>
    <div style="padding:18px 26px;color:#7b877f;font-size:12px;line-height:1.7">
      本邮件由自建只读监控服务发送，不会提交或修改任何作业。<br>
      请以学习通页面显示的截止时间为准。
    </div>
  </div>
</div>"""
    _send(config, recipients, subject, text, html_body)
    return subject
