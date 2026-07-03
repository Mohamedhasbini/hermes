from pathlib import Path

import pytest


@pytest.fixture
def client(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HERMES_PROVIDER", "anthropic")
    monkeypatch.setenv("HERMES_MODEL", "claude-sonnet-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy")
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret")
    monkeypatch.setenv("HERMES_WEB_PASSWORD", "correct-horse")
    monkeypatch.delenv("HERMES_WEB_ALLOW_NO_AUTH", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("HERMES_WORKSPACE", str(tmp_path / "workspace"))

    from hermes.web.app import create_app

    app = create_app()
    app.config["TESTING"] = True
    with app.test_client() as test_client:
        yield test_client


def test_health_does_not_require_auth(client):
    resp = client.get("/health")
    assert resp.status_code == 200


def test_root_redirects_to_login_when_unauthenticated(client):
    resp = client.get("/")
    assert resp.status_code == 302
    assert "/login" in resp.headers["Location"]


def test_api_requires_auth(client):
    resp = client.get("/api/skills")
    assert resp.status_code == 401


def test_login_wrong_password_rejected(client):
    resp = client.post("/login", data={"password": "nope"})
    assert resp.status_code == 401


def test_login_correct_password_grants_access(client):
    resp = client.post("/login", data={"password": "correct-horse"})
    assert resp.status_code == 302

    resp = client.get("/api/skills")
    assert resp.status_code == 200
    assert resp.get_json() == []


def test_missing_flask_secret_key_fails_closed(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HERMES_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy")
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    monkeypatch.setenv("HERMES_WEB_PASSWORD", "x")
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))

    from hermes.web.app import create_app

    with pytest.raises(RuntimeError):
        create_app()


def test_missing_password_fails_closed(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("HERMES_PROVIDER", "anthropic")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test-dummy")
    monkeypatch.setenv("FLASK_SECRET_KEY", "test-secret")
    monkeypatch.delenv("HERMES_WEB_PASSWORD", raising=False)
    monkeypatch.delenv("HERMES_WEB_ALLOW_NO_AUTH", raising=False)
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "home"))

    from hermes.web.app import create_app

    with pytest.raises(RuntimeError):
        create_app()
