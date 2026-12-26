import asyncio
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from r2log import db as store
from r2log import demo, insights, stats, weather
from r2log.app import create_app
from r2log.tracker import MIN, Tracker

HOUR = 60 * MIN
T0 = int(datetime(2026, 12, 1, 9).timestamp() * 1000)  # a Tuesday
BASE = {"batteryLevel": 80.0, "batteryCapacity": 88.0, "vehicleMileage": 100_000,
        "gearStatus": "park", "connectionState": "disconnected",
        "chargerState": "charging_ready", "powerState": "standby"}
PLAN = {"name": "P", "peak": {"from": 18, "to": 22, "weekdays_only": True}, "holidays": [],
        "seasons": [{"months": list(range(1, 13)), "on_peak": 0.3, "off_peak": 0.1, "standard": 0.2}]}


@pytest.fixture
def db(tmp_path):
    return store.connect(tmp_path / "t.db")


@pytest.fixture
def t(db):
    tracker = Tracker(db)
    tracker.apply(BASE, T0)
    return tracker


@pytest.fixture
def client(db):
    tracker = Tracker(db)
    db.execute("BEGIN")
    demo.fill(tracker)
    db.execute("COMMIT")
    return TestClient(create_app(db, tracker, None), base_url="http://localhost")


def test_changes_are_kept_once_and_across_restarts(db, t):
    for state in ("locked", "locked", "unlocked"):
        t.apply({"doorFrontLeftLocked": state, "tirePressureStatusValidRearLeft": "invalid"}, T0 + MIN)
    Tracker(db).apply({"doorFrontLeftLocked": "unlocked"}, T0 + HOUR)
    rows = db.execute("SELECT field, value FROM changes WHERE field LIKE '%L%ed' OR field LIKE 'tire%'")
    assert [tuple(r) for r in rows] == [("doorFrontLeftLocked", "locked"), ("doorFrontLeftLocked", "unlocked")]


def test_drain_is_split_and_ignores_charging(db, t):
    t.apply({"batteryLevel": 79.0, "powerState": "sleep"}, T0 + HOUR)
    t.apply({"batteryLevel": 78.5}, T0 + 11 * HOUR)
    t.apply({"connectionState": "connected", "chargerState": "charging_active", "power": 1.4}, T0 + 12 * HOUR)
    t.apply({"batteryLevel": 85.0}, T0 + 15 * HOUR)
    by = insights.drain(db, 0)["by"]
    assert by["awake"]["soc"] == pytest.approx(1) and by["awake"]["hours"] == pytest.approx(1)
    assert by["asleep"]["soc"] == pytest.approx(0.5) and by["asleep"]["hours"] == pytest.approx(10)
    assert set(by) == {"awake", "asleep"}


def test_timeline_covers_the_day(db, t):
    t.apply({"powerState": "sleep", "batteryLevel": 79.9}, T0 + HOUR)
    t.apply({"gearStatus": "drive", "powerState": "go"}, T0 + 8 * HOUR)
    parts = insights.timeline(db, "2026-12-01", T0 + 9 * HOUR)
    assert [p["state"] for p in parts] == ["awake", "asleep", "driving"]
    assert parts[-1]["end"] == T0 + 9 * HOUR
    assert insights.timeline(db, "2026-11-30", T0 + 9 * HOUR) == []


def test_time_of_use_follows_when_energy_went_in(db, t):
    start = T0 + 8 * HOUR  # 5 PM: one hour off peak, then one on peak
    t.apply({"connectionState": "connected", "chargerState": "charging_active",
             "power": 10.0, "knownLocation": "home"}, start)
    for i in range(1, 25):
        t.apply({"batteryLevel": 80 + i / 10, "power": 10.0, "totalChargedEnergy": 20 * i / 24}, start + 5 * i * MIN)
    row = db.execute("SELECT * FROM charges").fetchone()
    config = {"home_price_per_kwh": 0.5, "time_of_use": {**PLAN, "active": True}}
    assert stats._charge(row, config, db)["cost"] == pytest.approx(20 * 0.2)
    assert stats._charge(row, {"home_price_per_kwh": 0.5, "time_of_use": PLAN}, db)["cost"] == pytest.approx(10)
    holiday = {**PLAN, "holidays": ["2026-12-01"], "peak": {**PLAN["peak"], "to": 23}}
    assert insights.rate_plan_cost(db, dict(row), holiday) == pytest.approx(2)
    found = insights.compare_plan(db, [stats._charge(row, {}, db)], PLAN)
    assert found["peak_share"] == pytest.approx(0.5) and found["standard"] == pytest.approx(4)


def test_drive_summary_ignores_altitude_noise(db, t):
    t.apply({"gearStatus": "drive", "gnssSpeed": 10.0, "gnssAltitude": 1000.0}, T0 + HOUR)
    for i, alt in enumerate([1001, 999, 1010, 1009, 1020, 1000], 1):
        t.apply({"gnssAltitude": alt, "gnssSpeed": 10.0 + i, "driveMode": "sport",
                 "vehicleMileage": 100_000 + i * 1000}, T0 + HOUR + i * MIN)
    d = stats._drive(db.execute("SELECT * FROM drives").fetchone())
    s = insights.drive_summary(db, d)
    assert (s["climb_m"], s["descent_m"], s["mode"]) == (20, 20, "sport")
    assert s["max_kmh"] == pytest.approx(57.6) and s["avg_kmh"] == pytest.approx(60)


def test_attention():
    now = T0 + HOUR
    state = {"gearStatus": "park", "doorRearLeftClosed": "ajar", "knownLocation": "unknown",
             "tirePressureStatusFrontLeft": "warning_soft", "otaStatus": "ready_to_download",
             "otaAvailableVersion": "2027.1.0"}
    recorded = {"doorRearLeftClosed": ("ajar", T0), "doorFrontLeftLocked": ("unlocked", T0)}
    texts = [a["text"] for a in insights.attention(state, recorded, now, now)]
    assert texts == ["Front left tire: low pressure", "Rear left door is ajar",
                     "Unlocked while parked away from home",
                     "Software update 2027.1.0: ready to download"]
    assert insights.attention({**BASE, "knownLocation": "home"}, recorded, now, now) == []
    assert insights.attention({}, {}, now, None) == []


def test_mileage_goal(db, t):
    t.apply({"vehicleMileage": 100_000 + 1_609_344}, T0 + 20 * stats.DAY)
    goal = {"from": "2026-12-01", "to": "2027-12-01", "start_miles": 0, "miles": 10_000}
    p = insights.pace(db, {"mileage_goal": goal}, T0 + 20 * stats.DAY)
    assert p["km_per_day"] == pytest.approx(80.4672)
    assert p["goal"]["ahead_km"] > 0 and p["goal"]["budget_km_day"] < 80


def test_report_and_details(client):
    report = client.get("/api/report?days=30").json()
    assert report["months"] and report["software"][0]["version"] == "demo"
    assert report["drain"]["by"] and report["soc_range"]
    body = client.get("/api/dashboard?days=0").json()
    drive = client.get(f"/api/drives/{body['drives'][0]['id']}/detail").json()
    assert drive["points"][0].keys() == {"ts", "kmh", "altitude_m", "soc", "x", "y"}
    charge = client.get(f"/api/charges/{body['charges'][0]['id']}/detail").json()
    assert len(charge["points"]) > 5
    assert client.get("/api/drives/99999/detail").status_code == 404
    assert client.get("/api/samples/1/detail").status_code == 422
    assert client.get("/api/timeline/nonsense").status_code == 422


def test_edits_need_the_header_and_stick(client, db):
    row = db.execute("SELECT id FROM charges LIMIT 1").fetchone()["id"]
    url = f"/api/charges/{row}"
    assert client.patch(url, json={"paid": 4.5}).status_code == 422
    ok = client.patch(url, json={"paid": 4.5, "tag": " Trip "}, headers={"x-r2log": "1"})
    assert ok.status_code == 200
    client.patch(url, json={"note": "hi"}, headers={"x-r2log": "1"})
    c = next(c for c in client.get("/api/dashboard?days=0").json()["charges"] if c["id"] == row)
    assert (c["cost"], c["tag"], c["note"]) == (4.5, "Trip", "hi")
    assert client.patch("/api/drives/1", json={"paid": 1}, headers={"x-r2log": "1"}).status_code == 422
    assert client.patch(url, json={"paid": -1}, headers={"x-r2log": "1"}).status_code == 422


def test_editing_the_current_charge_survives_the_tracker(db, t):
    t.apply({"connectionState": "connected", "chargerState": "charging_active", "power": 1.4}, T0 + HOUR)
    client = TestClient(create_app(db, t, None), base_url="http://localhost")
    client.patch("/api/charges/1", json={"note": "x"}, headers={"x-r2log": "1"})
    t.apply({"batteryLevel": 81.0}, T0 + 2 * HOUR)
    assert db.execute("SELECT note FROM charges").fetchone()[0] == "x"


def test_export(client):
    text = client.get("/api/export/drives.csv").text
    assert text.startswith("id,start,") and len(text.splitlines()) > 5
    assert client.get("/api/export/sqlite_master.csv").status_code == 404


def test_weather_is_off_by_default_and_rounds_the_position(db, t, monkeypatch):
    db.execute("INSERT INTO drives (start, end, start_lat, start_lon) VALUES (?,?,?,?)",
               (T0, T0 + HOUR, 39.73921, -104.99031))
    asked = []

    class Reply:
        async def __aenter__(self): return self
        async def __aexit__(self, *a): pass
        def raise_for_status(self): pass
        async def json(self):
            h = T0 // 1000
            return {"hourly": {"time": [h - 7200, h + 1800], "temperature_2m": [1, -3],
                               "wind_speed_10m": [2, 5]}}

    monkeypatch.setattr(weather.aiohttp.ClientSession, "get",
                        lambda self, url, params: asked.append(params) or Reply())
    asyncio.run(weather.fill(db, T0 + 2 * HOUR))
    assert tuple(db.execute("SELECT outside_c, wind_ms FROM drives").fetchone()) == (-3, 5)
    assert (asked[0]["latitude"], asked[0]["longitude"]) == ("39.7", "-105.0")
    from r2log.app import ROOT
    assert json.loads((ROOT / "config.example.json").read_text())["weather"] is False
