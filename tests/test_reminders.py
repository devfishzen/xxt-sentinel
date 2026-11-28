import json
from datetime import timedelta

from app.config import Settings
from app.db import Database
from app.mailer import SmtpConfig
from app.security import SecretBox
from app.service import SentinelService
from app.timeutil import iso, now_utc


def make_service(tmp_path):
    db = Database(tmp_path / "sentinel.db")
    db.init()
    settings = Settings(
        data_dir=tmp_path,
        admin_password="test-password-12345",
        demo=True,
        demo_seed=False,
    )
    return SentinelService(db, settings, SecretBox(tmp_path))


def add_assignment(svc, account_id, deadline):
    svc.db.execute(
        "INSERT INTO assignments(account_id, course_key, course_name, work_key, title, status, "
        "url, deadline, deadline_source, active, completed, first_seen_at, last_seen_at, "
        "detail_checked_at) VALUES(?, 'c1|k1', '测试课程', 'w1', '测试作业', '待提交', "
        "'', ?, 'test', 1, 0, ?, ?, ?)",
        (
            account_id,
            iso(deadline),
            iso(now_utc()),
            iso(now_utc()),
            iso(now_utc()),
        ),
    )
    return svc.db.query_one("SELECT id FROM assignments WHERE account_id=?", (account_id,))["id"]


def test_reminder_threshold_and_dedupe(tmp_path, monkeypatch):
    svc = make_service(tmp_path)
    account = svc.create_account(name="测试账号", provider="demo")
    aid = account["id"]
    svc.db.execute(
        "UPDATE account_settings SET email_to='me@qq.com', email_enabled=1, "
        "remind_offsets=?, dnd_start='', dnd_end='' WHERE account_id=?",
        (json.dumps([4320, 1440, 240, 60]), aid),
    )
    assignment_id = add_assignment(svc, aid, now_utc() + timedelta(hours=2))
    svc.smtp_config = lambda: SmtpConfig("smtp.qq.com", 465, "me@qq.com", "secret", "me@qq.com", True, "")
    calls = []

    def fake_send(config, to, account_name, rows, now):
        calls.append((to, rows))
        return "测试主题"

    monkeypatch.setattr("app.service.send_reminder_email", fake_send)
    sent = svc._evaluate_reminders(aid)
    assert sent == 1
    assert calls[0][1][0]["milestone"] == "4 小时"
    rows = svc.db.query("SELECT offset_min, status FROM reminders WHERE assignment_id=?", (assignment_id,))
    statuses = {r["offset_min"]: r["status"] for r in rows}
    assert statuses[240] == "sent"
    assert statuses[1440] == "superseded"
    assert statuses[4320] == "superseded"
    assert 60 not in statuses

    # Same threshold does not send again.
    assert svc._evaluate_reminders(aid) == 0
    assert len(calls) == 1

    # Moving inside the next threshold sends exactly one more reminder.
    svc.db.execute(
        "UPDATE assignments SET deadline=? WHERE id=?",
        (iso(now_utc() + timedelta(minutes=30)), assignment_id),
    )
    assert svc._evaluate_reminders(aid) == 1
    assert calls[-1][1][0]["milestone"] == "1 小时"


def test_completed_status_is_never_reminded_even_if_flag_is_stale(tmp_path, monkeypatch):
    svc = make_service(tmp_path)
    account = svc.create_account(name="已完成", provider="demo")
    aid = account["id"]
    svc.db.execute(
        "UPDATE account_settings SET email_to='me@qq.com', email_enabled=1, "
        "remind_offsets='[4320,1440,240,60]', dnd_start='', dnd_end='' WHERE account_id=?",
        (aid,),
    )
    assignment_id = add_assignment(svc, aid, now_utc() + timedelta(hours=2))
    svc.db.execute(
        "UPDATE assignments SET status='已完成', completed=0 WHERE id=?",
        (assignment_id,),
    )
    called = []
    svc.smtp_config = lambda: SmtpConfig(
        "smtp.qq.com", 465, "me@qq.com", "secret", "me@qq.com", True, ""
    )
    monkeypatch.setattr(
        "app.service.send_reminder_email",
        lambda *args, **kwargs: called.append(1) or "subject",
    )
    assert svc._evaluate_reminders(aid) == 0
    assert called == []
    row = svc.db.query_one(
        "SELECT completed FROM assignments WHERE id=?", (assignment_id,)
    )
    assert row["completed"] == 1


def test_empty_offsets_disables_reminders(tmp_path):
    svc = make_service(tmp_path)
    account = svc.create_account(name="空提醒", provider="demo")
    aid = account["id"]
    svc.db.execute(
        "UPDATE account_settings SET email_to='me@qq.com', email_enabled=1, "
        "remind_offsets='[]', dnd_start='', dnd_end='' WHERE account_id=?",
        (aid,),
    )
    add_assignment(svc, aid, now_utc() + timedelta(hours=2))
    assert svc._evaluate_reminders(aid) == 0
    assert svc.db.query("SELECT id FROM reminders WHERE account_id=?", (aid,)) == []
