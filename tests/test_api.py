import pytest
from starlette.testclient import TestClient

from app.main import app

PASSWORD = "test-password-12345"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("XXT_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("XXT_ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setenv("XXT_DEMO", "true")
    monkeypatch.setenv("XXT_DEMO_SEED", "true")
    monkeypatch.setenv("XXT_ALLOWED_HOSTS", "*")
    with TestClient(app) as test_client:
        yield test_client


def login(client):
    response = client.post("/api/login", json={"password": PASSWORD, "remember": False})
    assert response.status_code == 200, response.text
    return response.json()["csrf"]


def test_health_and_login_page(client):
    assert client.get("/healthz").json()["ok"] is True
    page = client.get("/")
    assert page.status_code == 200
    assert "进入监控面板" in page.text
    # Canonical login page has no extra path; /login redirects back to /.
    redirect = client.get("/login", follow_redirects=False)
    assert redirect.status_code == 303
    assert redirect.headers["location"] == "/"


def test_state_requires_login(client):
    assert client.get("/api/state").status_code == 401


def test_login_and_dashboard(client):
    response = client.post("/api/login", json={"password": PASSWORD, "remember": False})
    assert response.status_code == 200
    assert "Max-Age=34560000" in response.headers["set-cookie"]
    csrf = response.json()["csrf"]
    assert csrf
    state = client.get("/api/state")
    assert state.status_code == 200
    data = state.json()
    assert len(data["accounts"]) == 2
    assert data["stats"]["pending"] >= 1
    assert data["meta"]["csrf"] == csrf
    page = client.get("/")
    assert page.status_code == 200
    assert 'id="view-root"' in page.text
    assert "Content-Security-Policy" in page.headers


def test_csrf_required_for_mutation(client):
    login(client)
    response = client.patch("/api/accounts/1", json={"enabled": False})
    assert response.status_code == 403


def test_update_settings_and_validation(client):
    csrf = login(client)
    headers = {"X-CSRF-Token": csrf}
    response = client.patch(
        "/api/accounts/1",
        headers=headers,
        json={
            "settings": {
                "poll_interval_min": 30,
                "email_to": "me@qq.com",
                "remind_offsets": [4320, 240, 60],
                "dnd_start": "23:00",
                "dnd_end": "07:30",
            }
        },
    )
    assert response.status_code == 200, response.text
    account = response.json()["account"]
    assert account["settings"]["poll_interval_min"] == 30
    assert account["settings"]["remind_offsets"] == [4320, 240, 60]

    bad = client.patch(
        "/api/accounts/1",
        headers=headers,
        json={"settings": {"poll_interval_min": 5}},
    )
    assert bad.status_code == 400

    cleared = client.patch(
        "/api/accounts/1",
        headers=headers,
        json={"settings": {"remind_offsets": []}},
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["account"]["settings"]["remind_offsets"] == []


def test_create_account_requires_credentials(client):
    csrf = login(client)
    response = client.post(
        "/api/accounts",
        headers={"X-CSRF-Token": csrf},
        json={"name": "新账号", "connect": False},
    )
    assert response.status_code == 400


def test_logout_revokes_session(client):
    csrf = login(client)
    assert client.post("/api/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.get("/api/state").status_code == 401


def test_login_rate_limit(tmp_path, monkeypatch):
    monkeypatch.setenv("XXT_DATA_DIR", str(tmp_path / "rate"))
    monkeypatch.setenv("XXT_ADMIN_PASSWORD", PASSWORD)
    monkeypatch.setenv("XXT_DEMO", "false")
    monkeypatch.setenv("XXT_DEMO_SEED", "false")
    with TestClient(app) as rate_client:
        for _ in range(5):
            assert rate_client.post("/api/login", json={"password": "wrong"}).status_code == 401
        limited = rate_client.post("/api/login", json={"password": "wrong"})
        assert limited.status_code == 429
        assert "Retry-After" in limited.headers
