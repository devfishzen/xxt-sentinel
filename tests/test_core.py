from datetime import datetime

import pytest

from app.chaoxing import (
    _allowed_url,
    infer_deadline,
    is_homework_pending,
    parse_homework_detail,
    parse_courses,
)
from app.config import Settings
from app.db import Database
from app.mailer import SmtpConfig, load_smtp_config, save_smtp_config, send_reminder_email
from app.security import AdminAuth, SecretBox, parse_cookie_input
from app.timeutil import CN_TZ, in_quiet_hours, now_cn


def test_infer_deadline_same_semester():
    now = datetime(2026, 11, 7, 16, 0, tzinfo=CN_TZ)
    deadline = infer_deadline("11-09 21:00", "11-01 08:00", now)
    assert deadline is not None
    assert deadline.year == 2026
    assert deadline.month == 11


def test_infer_deadline_cross_year():
    now = datetime(2026, 12, 28, 10, 0, tzinfo=CN_TZ)
    deadline = infer_deadline("01-05 23:59", "12-20 08:00", now)
    assert deadline is not None
    assert deadline.year == 2027


def test_infer_deadline_overdue_keeps_year():
    now = datetime(2026, 11, 7, 16, 0, tzinfo=CN_TZ)
    deadline = infer_deadline("09-08 18:00", "09-01 08:00", now)
    assert deadline is not None
    assert deadline.year == 2026
    assert deadline < now


def test_parse_homework_detail():
    html = """
    <html><body>作业详情
      <h2>实验四 图的遍历</h2>
      题量: 3 满分: 100
      作答时间: 06-21 18:51 至 07-01 18:51
      智能分析 68 分
    </body></html>
    """
    detail = parse_homework_detail(html)
    assert detail["question_count"] == 3
    assert detail["full_score"] == 100
    assert detail["start_time"] == "06-21 18:51"
    assert detail["deadline"] == "07-01 18:51"
    assert detail["score"] == "68"


def test_parse_courses():
    html = (
        '<a href="stucoursemiddle?courseid=123&clazzid=456&cpi=789">'
        '<span class="course-name" title="数据结构">数据结构</span>'
        '<p class="line2 color3" title="张老师">张老师</p></a>'
    )
    courses = parse_courses(html)
    assert len(courses) == 1
    assert courses[0].name == "数据结构"
    assert courses[0].teacher == "张老师"
    assert courses[0].key == "123|456"


def test_cookie_parser_header_and_json():
    assert parse_cookie_input("_uid=1; _d=abc") == {"_uid": "1", "_d": "abc"}
    parsed = parse_cookie_input('[{"name":"_uid","value":"2"},{"name":"uf","value":"x"}]')
    assert parsed["_uid"] == "2"


def test_cookie_parser_rejects_missing_login_cookie():
    with pytest.raises(ValueError):
        parse_cookie_input("foo=bar")


def test_cookie_parser_rejects_header_injection():
    with pytest.raises(ValueError):
        parse_cookie_input("_uid=1\r\n_d=abc")


def test_secret_box_roundtrip(tmp_path):
    box = SecretBox(tmp_path)
    token = box.encrypt("机密值")
    assert token and token != "机密值"
    assert box.decrypt(token) == "机密值"
    other = SecretBox(tmp_path / "other")
    assert other.decrypt(token) is None


def test_admin_auth():
    auth = AdminAuth("a-very-long-password")
    assert auth.verify("a-very-long-password")
    assert not auth.verify("wrong")


def test_quiet_hours_cross_midnight():
    assert in_quiet_hours(datetime(2026, 1, 1, 23, 30), "23:00", "07:30")
    assert in_quiet_hours(datetime(2026, 1, 1, 6, 30), "23:00", "07:30")
    assert not in_quiet_hours(datetime(2026, 1, 1, 12, 0), "23:00", "07:30")


def test_smtp_config_roundtrip(tmp_path):
    db = Database(tmp_path / "sentinel.db")
    db.init()
    box = SecretBox(tmp_path)
    settings = Settings(data_dir=tmp_path, admin_password="test-password-12345")
    save_smtp_config(
        db,
        box,
        host="smtp.example.com",
        port=2525,
        user="sender@example.com",
        password="auth-code",
        sender="sender@example.com",
        use_ssl=False,
        default_to="to@example.com",
    )
    config = load_smtp_config(db, settings, box)
    assert config.host == "smtp.example.com"
    assert config.port == 2525
    assert config.password == "auth-code"
    assert config.use_ssl is False
    assert config.default_to == "to@example.com"


def test_reminder_email_escapes_user_content(monkeypatch):
    captured = {}

    def fake_send(config, recipients, subject, text, html_body):
        captured.update(
            {"config": config, "to": recipients, "subject": subject, "text": text, "html": html_body}
        )

    monkeypatch.setattr("app.mailer._send", fake_send)
    config = SmtpConfig("smtp.qq.com", 465, "me@qq.com", "secret", "me@qq.com", True, "")
    subject = send_reminder_email(
        config,
        ["me@qq.com"],
        "我的账号",
        [
            {
                "course_name": "课程 <b>",
                "title": "<script>alert(1)</script>",
                "deadline_dt": now_cn(),
                "status": "待提交",
                "url": "https://mooc1.chaoxing.com/task?x=1",
            }
        ],
    )
    assert "1 项作业即将截止" in subject
    assert "<script>" not in captured["html"]
    assert "&lt;script&gt;" in captured["html"]
    assert "课程 &lt;b&gt;" in captured["html"]
    assert "[课程 <b>]" in captured["text"]
    assert captured["to"] == ["me@qq.com"]


def test_completed_status_variants_are_not_pending():
    assert is_homework_pending("未交")
    assert is_homework_pending("未提交")
    assert is_homework_pending("已过期")
    assert not is_homework_pending("已完成")
    assert not is_homework_pending("已 完成")
    assert not is_homework_pending("待批阅")
    assert not is_homework_pending("已交")
    assert not is_homework_pending("已交卷")
    assert not is_homework_pending("已作答")
    assert not is_homework_pending("已通过")


def test_url_allowlist():
    assert _allowed_url("https://mooc1.chaoxing.com/mooc-ans/work/task?x=1")
    with pytest.raises(Exception):
        _allowed_url("https://evil.example.com/")
    with pytest.raises(Exception):
        _allowed_url("http://mooc1.chaoxing.com/")
    with pytest.raises(Exception):
        _allowed_url("https://chaoxing.com.evil.example/")
