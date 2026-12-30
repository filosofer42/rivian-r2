"""The setup page's side of the server, against a stand-in for Rivian."""

import asyncio
import json
import logging

import pytest
from fastapi.testclient import TestClient
from rivian import exceptions as errors

import probe
from r2log import auth, settings, weather
from r2log import db as store
from r2log.app import create_app
from r2log.feed import Feed
from r2log.tracker import Tracker

OURS = {"x-r2log": "1"}
PASSWORD = "hunter2-secret"


class Rivian:
    error = None
    needs_code = False
    closed = 0

    def __init__(self, **_):
        self.otp_needed = False
        self.user_session_token = "u"
        self._csrf_token, self._app_session_token = "c", "a"

    async def create_csrf_token(self): pass

    async def authenticate(self, email, password):
        if self.error:
            raise self.error
        self.otp_needed = self.needs_code

    async def validate_otp(self, email, code):
        if code != "123456":
            raise errors.RivianInvalidOTP(400, {})

    async def resend_otp(self): pass

    async def close(self):
        Rivian.closed += 1


@pytest.fixture
def page(tmp_path, monkeypatch):
    monkeypatch.setattr(probe, "SESSION", tmp_path / "s" / "session.json")
    monkeypatch.setattr(auth, "Rivian", Rivian)
    for name, value in (("error", None), ("needs_code", False), ("closed", 0)):
        monkeypatch.setattr(Rivian, name, value)
    tracker = Tracker(store.connect(tmp_path / "t.db"))
    feed = Feed(tracker)
    feed.status = "needs_login"
    client = TestClient(create_app(tracker.db, tracker, feed, tmp_path / "config.json"),
                        base_url="http://localhost", headers=OURS)
    client.config = tmp_path / "config.json"
    client.feed = feed
    return client


def login(page):
    return page.post("/api/setup/login", json={"email": "a@b.co", "password": PASSWORD})


def test_first_run_from_sign_in_to_finished(page, monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(Rivian, "needs_code", True)
    assert page.get("/api/setup").json()["needed"]
    assert login(page).json() == {"done": False}
    assert not probe.SESSION.exists() and page.get("/api/setup").json()["waiting_for_code"]
    wrong = page.post("/api/setup/code", json={"code": "000000"})
    assert wrong.status_code == 400 and "code" in wrong.json()["detail"]
    assert page.post("/api/setup/resend").json() == {"done": False}
    assert page.post("/api/setup/code", json={"code": " 123456 "}).json() == {"done": True}
    assert probe.SESSION.stat().st_mode & 0o77 == 0 and page.feed.status == "starting"
    state = page.get("/api/setup").json()
    assert state["signed_in"] and state["needed"]  # the choices are still to come
    assert page.post("/api/setup/settings", json={}).json() == {"ok": True}
    assert not page.get("/api/setup").json()["needed"]
    assert Rivian.closed == 1
    kept = caplog.text + "".join(p.read_text(errors="ignore") for p in page.config.parent.rglob("*") if p.is_file())
    assert PASSWORD not in kept and "a@b.co" not in kept


@pytest.mark.parametrize("error, says", [
    (errors.RivianInvalidCredentials(400, {}), "email and password"),
    (errors.RivianTemporarilyLockedError(400, {}), "locked"),
    (errors.RivianApiRateLimitError(400, {}), "slow down"),
    (errors.RivianApiException("x"), "internet"),
])
def test_refused_sign_ins_are_explained(page, monkeypatch, error, says):
    monkeypatch.setattr(Rivian, "error", error)
    answer = login(page)
    assert answer.status_code == 400 and says in answer.json()["detail"]
    assert Rivian.closed == 1 and not page.get("/api/setup").json()["waiting_for_code"]


def test_a_late_code_starts_over(page, monkeypatch):
    monkeypatch.setattr(Rivian, "needs_code", True)
    login(page)
    monkeypatch.setattr(auth, "CODE_LIFE", 0)
    assert "timed out" in page.post("/api/setup/code", json={"code": "123456"}).json()["detail"]


def test_other_websites_cannot_use_it(page):
    for path in ("login", "code", "resend", "area", "settings"):
        bare = TestClient(page.app, base_url="http://localhost")
        assert bare.post(f"/api/setup/{path}", json={}).status_code == 422
    assert page.get("/api/setup").headers["x-frame-options"] == "DENY"


def test_saving_keeps_the_rest_and_old_gas_prices():
    old = {"time_of_use": {"name": "T"}, "charging_efficiency": 0.8, "gas_prices": [{"from": "2026-01-01", "price": 3}]}
    new = settings.Settings(price=0.2, gas_price=4, cars=[{"name": "A", "mpg": 30}])
    out = settings.merge(old, new, None, "2026-06-01")
    assert out["time_of_use"] == {"name": "T"} and out["charging_efficiency"] == 0.8
    assert out["gas_prices"] == [{"from": "2026-01-01", "price": 3}, {"from": "2026-06-01", "price": 4}]
    again = settings.merge(out, new, None, "2026-07-01")
    assert again["gas_prices"] == out["gas_prices"]  # unchanged, so no new entry
    fixed = settings.merge(out, new.model_copy(update={"gas_price": 5}), None, "2026-06-01")
    assert [p["price"] for p in fixed["gas_prices"]] == [3, 5]


def test_weather_choices(page, monkeypatch):
    async def find(text):
        return {"name": "Denver, Colorado", "lat": 39.7, "lon": -105.0} if text == "80202" else None

    monkeypatch.setattr(weather, "find_place", find)
    save = lambda **k: page.post("/api/setup/settings", json=k)
    assert save(weather="area").status_code == 400
    assert save(weather="area", area="nowhere").status_code == 404 and not page.config.exists()
    assert page.post("/api/setup/area", json={"area": "80202"}).json() == {"name": "Denver, Colorado"}
    assert save(weather="area", area="80202").status_code == 200
    assert save(weather="area").status_code == 200  # keeps the saved place
    shown = page.get("/api/setup").text
    assert "Denver" in shown and "39.7" not in shown and "105" not in shown
    save(weather="area", position={"lat": 40.12345, "lon": -100.98765})
    assert json.loads(page.config.read_text())["place"] == {"name": "Your location", "lat": 40.1, "lon": -101.0}
    assert page.config.stat().st_mode & 0o77 == 0


def test_weather_for_an_area_never_sends_the_cars_position(tmp_path, monkeypatch):
    db = store.connect(tmp_path / "t.db")
    now = 1_796_000_000_000
    db.execute("INSERT INTO drives (start, end, start_lat, start_lon) VALUES (?,?,39.7,-104.9)", (now, now + 1000))
    db.execute("INSERT INTO drives (start, end) VALUES (?,?)", (now, now + 1000))
    asked = []

    class Reply:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        def raise_for_status(self): pass
        async def json(self):
            return {"hourly": {"time": [now // 1000], "temperature_2m": [4], "wind_speed_10m": [1]}}

    monkeypatch.setattr(weather.aiohttp.ClientSession, "get", lambda self, url, params: asked.append(params) or Reply())
    asyncio.run(weather.fill(db, now + 5000, {"name": "x", "lat": 35.1, "lon": -90.0}))
    assert [(a["latitude"], a["longitude"]) for a in asked] == [("35.1", "-90.0")] * 2


def test_older_weather_setting_still_means_the_car():
    assert [settings.weather_mode({"weather": w}) for w in (True, False, None, "area", "car", "?")] == [
        "car", "off", "off", "area", "car", "off"]


def test_finding_places(monkeypatch):
    asked = []
    results = [{"name": "Aurora", "admin1": "Illinois", "country": "United States", "country_code": "US", "latitude": 41.76, "longitude": -88.32},
               {"name": "Aurora", "admin1": "Colorado", "country": "United States", "country_code": "US", "latitude": 39.73, "longitude": -104.83}]

    class Reply:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        def raise_for_status(self): pass
        async def json(self): return {"results": results}

    monkeypatch.setattr(weather.aiohttp.ClientSession, "get", lambda self, url, params: asked.append(params) or Reply())
    assert asyncio.run(weather.find_place("Aurora, Colorado")) == {"name": "Aurora, Colorado", "lat": 39.7, "lon": -104.8}
    assert asyncio.run(weather.find_place("Aurora"))["name"] == "Aurora, Illinois"
    asyncio.run(weather.find_place("80010-1234"))
    assert asked[0] == {"name": "Aurora", "count": "10"} and asked[2] == {"name": "80010", "count": "10", "countryCode": "US"}


def test_the_cars_name(page):
    name = lambda: page.get("/api/dashboard").json()["name"]
    assert name() is None
    page.feed.name = "Skipper"
    assert name() == "Skipper" and page.get("/api/setup").json()["name"] == "Skipper"
    page.post("/api/setup/settings", json={"car_name": " Rio Grande "})
    assert name() == "Rio Grande" and page.get("/api/setup").json()["settings"]["car_name"] == "Rio Grande"
    page.post("/api/setup/settings", json={"car_name": "  "})
    assert name() == "Skipper"
