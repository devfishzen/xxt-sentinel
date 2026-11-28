from datetime import timedelta

from app.chaoxing import Course, RiskControlError
from app.config import Settings
from app.db import Database
from app.security import SecretBox
from app.service import SentinelService
from app.timeutil import iso, now_utc


class FakeClient:
    def __init__(self):
        self.hw_calls = 0
        self.detail_calls = 0

    def fetch_homework(self, course, refresh=False):
        self.hw_calls += 1
        return {
            "progress": (1, 2),
            "items": [
                {
                    "index": 1,
                    "title": f"{course.name} 作业一",
                    "status": "待提交",
                    "url": "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task?workId=1",
                },
                {
                    "index": 2,
                    "title": f"{course.name} 作业二",
                    "status": "已完成",
                    "url": "https://mooc1.chaoxing.com/mooc-ans/mooc2/work/task?workId=2",
                },
            ],
        }

    def fetch_homework_detail(self, item, now=None):
        self.detail_calls += 1
        return {
            "title": item["title"],
            "deadline": "11-20 23:59",
            "deadline_dt": now + timedelta(days=3),
        }

    def export_cookies(self):
        return {"_uid": "1", "_d": "fake"}

    def profile(self):
        return {"name": "测试用户", "school": "测试学校"}


def make_service(tmp_path):
    db = Database(tmp_path / "sentinel.db")
    db.init()
    settings = Settings(
        data_dir=tmp_path,
        admin_password="test-password-12345",
        demo=False,
        demo_seed=False,
    )
    return SentinelService(db, settings, SecretBox(tmp_path))


def test_scan_creates_assignments_and_skips_completed(tmp_path, monkeypatch):
    svc = make_service(tmp_path)
    account = svc.create_account(name="扫描测试", phone="13800138000", password="dummy")
    aid = account["id"]
    svc.db.execute(
        "UPDATE account_settings SET email_enabled=0 WHERE account_id=?", (aid,)
    )
    courses = [
        Course("111", "222", "0", "数据结构", "张老师"),
        Course("333", "444", "0", "计算机网络", "李老师"),
    ]
    fake = FakeClient()

    def authorized(acct, password_override="", force_login=False):
        return fake, courses, "cookie"

    monkeypatch.setattr(svc, "_authorized_client", authorized)
    monkeypatch.setattr("app.service.time.sleep", lambda _: None)

    result = svc.scan_account(aid)
    assert result["ok"] is True
    rows = svc.db.query(
        "SELECT * FROM assignments WHERE account_id=? ORDER BY title", (aid,)
    )
    assert len(rows) == 4
    assert sum(1 for r in rows if r["completed"] == 0) == 2
    assert all(r["deadline"] is not None for r in rows if r["completed"] == 0)
    assert fake.hw_calls == 2
    assert fake.detail_calls == 2

    account = svc.get_account(aid)
    assert account["status"] == "ok"
    assert account["counts"]["pending"] == 2

    # A second scan within the detail cache window does not refetch details.
    result = svc.scan_account(aid)
    assert result["ok"] is True
    assert fake.detail_calls == 2


def test_risk_control_sets_cooldown(tmp_path, monkeypatch):
    svc = make_service(tmp_path)
    account = svc.create_account(name="风控测试", phone="13800138001", password="dummy")
    aid = account["id"]

    def authorized(acct, password_override="", force_login=False):
        raise RiskControlError("触发风控", cooldown_seconds=600)

    monkeypatch.setattr(svc, "_authorized_client", authorized)
    svc.scan_account(aid)
    row = svc.db.query_one("SELECT status, cooldown_until FROM accounts WHERE id=?", (aid,))
    assert row["status"] == "risk_control"
    assert row["cooldown_until"] > iso(now_utc())
