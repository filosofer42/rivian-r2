"""Opening the dashboard to other devices."""

import pytest
from fastapi.testclient import TestClient

from r2log import access
from r2log import db as store
from r2log.app import create_app
from r2log.tracker import Tracker


def test_only_this_computer_by_default():
    assert access.read({}) == (["localhost", "127.0.0.1"], None)


def test_other_devices_need_a_password():
    with pytest.raises(ValueError, match="R2LOG_PASSWORD"):
        access.read({"R2LOG_HOSTS": "homelab"})
    with pytest.raises(ValueError, match="R2LOG_PASSWORD"):
        access.read({"R2LOG_LISTEN": "0.0.0.0"})
    assert access.read({"R2LOG_LISTEN": "127.0.0.1"})[1] is None
    with pytest.raises(ValueError):
        access.read({"R2LOG_HOSTS": "*", "R2LOG_PASSWORD": "x"})
    assert access.read({"R2LOG_HOSTS": " Homelab, 10.0.0.5 ", "R2LOG_PASSWORD": "x"}) == (
        ["localhost", "127.0.0.1", "homelab", "10.0.0.5"], "x")
    assert access.read({"R2LOG_HOSTS": "homelab", "R2LOG_PASSWORD": "none"})[1] is None


def test_password_covers_everything(tmp_path, monkeypatch):
    async def at_once(_): pass
    monkeypatch.setattr(access.asyncio, "sleep", at_once)
    tracker = Tracker(store.connect(tmp_path / "t.db"))
    app = create_app(tracker.db, tracker, None, tmp_path / "c.json", ["localhost", "homelab"], "pass:wörd")
    page = TestClient(app, base_url="http://homelab:8722")
    for path in ("/", "/api/dashboard", "/api/setup", "/api/export/samples.csv", "/index.html", "//healthz", "/healthz/"):
        assert page.get(path, follow_redirects=False).status_code in (401, 307), path
        assert page.get(path).status_code == 401 or path.startswith("/healthz"), path
    assert page.post("/api/setup/settings", json={}, headers={"x-r2log": "1"}).status_code == 401
    assert page.get("/healthz").json() == {"ok": True}
    for icon in ("/favicon.ico", "/icon.svg", "/apple-touch-icon.png"):
        assert page.get(icon).headers["content-type"].startswith("image/")
    for wrong in ("Basic !!!", "Bearer x", "Basic " + "eDp4", ""):
        assert page.get("/api/setup", headers={"authorization": wrong}).status_code == 401
    good = {"authorization": "Basic " + __import__("base64").b64encode("me:pass:wörd".encode()).decode()}
    assert page.get("/api/dashboard", headers=good).status_code == 200
    assert page.get("/api/dashboard", headers={**good, "host": "evil.example"}).status_code == 400
