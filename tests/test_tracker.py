import base64
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from rivian.parallax.proto import charging_pb2, energy_pb2

from r2log import demo, stats
from r2log import db as store
from r2log.app import create_app
from r2log.feed import TOPICS, Feed
from r2log.tracker import MIN, Tracker

T0 = int(datetime(2026, 12, 1, 9).timestamp() * 1000)
BASE = {
    "batteryLevel": 50.0, "batteryCapacity": 88.0, "vehicleMileage": 100_000,
    "gearStatus": "park", "connectionState": "disconnected",
    "chargerState": "charging_ready", "distanceToEmpty": 250,
}


@pytest.fixture
def db(tmp_path):
    return store.connect(tmp_path / "x" / "t.db")


@pytest.fixture
def t(db):
    tracker = Tracker(db)
    tracker.apply(BASE, T0)
    return tracker


def rows(db, table):
    return [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY id")]


def plug_and_charge(t, ts, soc=60.0, kwh=9.5):
    t.apply({"connectionState": "connected", "chargerState": "charging_active"}, ts)
    t.apply({"power": 11.0}, ts + MIN)
    t.apply({"batteryLevel": soc, "totalChargedEnergy": kwh}, ts + 50 * MIN)


def test_charge_with_a_pause_is_one_session(db, t):
    plug_and_charge(t, T0 + 10 * MIN)
    t.apply({"chargerState": "charging_scheduled"}, T0 + 61 * MIN)
    t.apply({"chargerState": "charging_active"}, T0 + 90 * MIN)
    t.apply({"batteryLevel": 70.0, "totalChargedEnergy": 19.0}, T0 + 120 * MIN)
    t.apply({"chargerState": "charging_complete"}, T0 + 121 * MIN)
    t.apply({"connectionState": "disconnected"}, T0 + 600 * MIN)
    (c,) = rows(db, "charges")
    assert (c["start_soc"], c["end_soc"], c["energy_kwh"], c["max_kw"]) == (50, 70, 19, 11)
    assert c["end"] == T0 + 120 * MIN  # when charging stopped, not when unplugged


def test_previous_charge_total_is_not_reused(db, t):
    t.apply({"totalChargedEnergy": 40.0}, T0 + MIN)
    t.apply({"connectionState": "connected", "chargerState": "charging_active"}, T0 + 5 * MIN)
    assert rows(db, "charges")[0]["energy_kwh"] is None


def test_joining_a_running_charge_keeps_its_total(db):
    t = Tracker(db)
    t.connected(T0)
    t.apply({"totalChargedEnergy": 12.0, "batteryLevel": 55.0}, T0 + 1)
    t.apply({"connectionState": "connected", "chargerState": "charging_active"}, T0 + 2)
    (c,) = rows(db, "charges")
    assert c["energy_kwh"] == 12 and c["partial"] == 1


def test_restart_mid_charge_continues_the_row(db, t):
    plug_and_charge(t, T0 + 10 * MIN)
    t2 = Tracker(db)
    t2.connected(T0 + 70 * MIN)
    t2.apply({"connectionState": "connected", "chargerState": "charging_active",
              "batteryLevel": 65.0, "vehicleMileage": 100_000}, T0 + 70 * MIN)
    (c,) = rows(db, "charges")
    assert c["start_soc"] == 50 and c["end_soc"] == 65


def test_replug_elsewhere_while_logger_was_off_is_a_new_charge(db, t):
    plug_and_charge(t, T0 + 10 * MIN)
    t2 = Tracker(db)
    t2.apply({"connectionState": "connected", "chargerState": "charging_active",
              "batteryLevel": 40.0, "vehicleMileage": 150_000}, T0 + 900 * MIN)
    a, b = rows(db, "charges")
    assert a["end"] == T0 + 60 * MIN and b["end"] is None and b["start_soc"] == 40


def go(t, ts, km, soc):
    t.apply({"gearStatus": "drive"}, ts)
    t.apply({"vehicleMileage": t.state["vehicleMileage"] + km * 1000,
             "batteryLevel": soc}, ts + 20 * MIN)
    t.apply({"gearStatus": "park"}, ts + 20 * MIN)


def test_short_stop_stays_in_one_drive(db, t):
    go(t, T0 + 10 * MIN, 20, 46.0)
    go(t, T0 + 33 * MIN, 20, 42.0)
    t.tick(T0 + 60 * MIN)
    (d,) = rows(db, "drives")
    assert d["end"] == T0 + 53 * MIN
    result = stats._drive(db.execute("SELECT * FROM drives").fetchone())
    assert result["km"] == 40 and result["kwh"] == pytest.approx(7.04)


def test_old_gear_message_does_not_start_a_drive(db):
    t = Tracker(db)
    t.apply({**BASE, "gearStatus": "drive"}, T0, age=3 * 60 * MIN)
    assert rows(db, "drives") == []


def test_driveway_shuffle_is_dropped(db, t):
    go(t, T0 + 10 * MIN, 0, 50.0)
    t.tick(T0 + 60 * MIN)
    assert rows(db, "drives") == []


def test_silent_drive_closes_at_last_contact(db, t):
    t.apply({"gearStatus": "drive"}, T0 + 10 * MIN)
    t.apply({"vehicleMileage": 110_000}, T0 + 20 * MIN)
    t.tick(T0 + 100 * MIN)
    assert rows(db, "drives")[0]["end"] == T0 + 20 * MIN


def test_charge_power_is_zero_once_stopped(db, t):
    plug_and_charge(t, T0 + 10 * MIN)
    t.apply({"chargerState": "charging_complete"}, T0 + 70 * MIN)
    assert rows(db, "samples")[-1]["charge_kw"] == 0


def test_idle_samples_are_throttled(db, t):
    for i in range(20):
        t.apply({"cabinClimateInteriorTemperature": 20 + i / 10}, T0 + i * 1000)
    assert len(rows(db, "samples")) == 1
    t.tick(T0 + 6 * MIN)
    assert len(rows(db, "samples")) == 2


def test_unsent_zero_values_are_ignored(t):
    t.apply({"batteryCapacity": 0.0, "gnssLocation": {"latitude": 0.0, "longitude": 0.0}}, T0)
    assert t.state["batteryCapacity"] == 88 and "lat" not in t.state


@pytest.mark.parametrize("place,free,price,rate,expected", [
    ("home", True, None, 0.10, 0.95),
    ("home", True, None, None, None),
    ("unknown", False, 4.5, 0.10, 4.5),
    ("unknown", True, None, 0.10, 0),
    ("unknown", False, None, 0.10, None),
])
def test_cost(db, t, place, free, price, rate, expected):
    plug_and_charge(t, T0 + 10 * MIN)
    t.apply({"knownLocation": place, "isFreeSession": free, "currentPrice": price}, T0 + 61 * MIN)
    row = db.execute("SELECT * FROM charges").fetchone()
    cost = stats._charge(row, {"home_price_per_kwh": rate})["cost"]
    assert cost == (None if expected is None else pytest.approx(expected))


def test_daily_distance_includes_drives_missed_overnight(db, t):
    day = 24 * 60 * MIN
    t.apply({"vehicleMileage": 130_000}, T0 + 60 * MIN)
    t.tick(T0 + 70 * MIN)
    t.apply({"vehicleMileage": 180_000}, T0 + 2 * day)
    daily = stats.dashboard(db, {}, 0, T0 + 2 * day)["daily"]
    assert [d["km"] for d in daily] == [30, 0, 50]
    assert [d["km"] for d in stats.dashboard(db, {}, 1, T0 + 2 * day)["daily"]] == [50]


def message(rvm, proto, ts=T0):
    payload = base64.b64encode(proto.SerializeToString()).decode()
    return {"payload": {"data": {"parallaxMessages": {
        "rvm": rvm, "payload": payload, "timestamp": ts}}}}


def test_feed_decodes_real_message_format(db):
    feed = Feed(Tracker(db))
    battery = energy_pb2.BatteryState()
    battery.charge_state.soc, battery.charge_state.pack_energy = 85.2, 88.345
    feed.on_message(message("energy.high_voltage.battery_state", battery))
    feed.on_message(message("charging.session.power", charging_pb2.SessionPower(power=7.5)))
    feed.on_message(message("device_table.vas_keyper.devices", battery))
    feed.on_message({"payload": {}})
    assert feed.tracker.state["batteryLevel"] == 85.2 and feed.tracker.state["power"] == 7.5
    assert feed.last_message == T0
    assert rows(db, "samples")[0]["soc"] == 85.2


def test_topics_are_known_and_not_sensitive():
    from rivian import parallax
    assert set(TOPICS) <= set(parallax.PARALLAX_RVMS)
    assert not [x for x in TOPICS if x.startswith(("device_table", "vehicle.network", "navigation"))]


def test_api_with_demo_data(db):
    tracker = Tracker(db)
    db.execute("BEGIN")
    demo.fill(tracker)
    db.execute("COMMIT")
    client = TestClient(create_app(db, tracker, None), base_url="http://localhost")
    body = client.get("/api/dashboard?days=30").json()
    assert body["status"] == "demo" and len(body["daily"]) == 30
    assert body["charges"] and body["drives"] and len(body["battery"]) <= 601
    assert all(3 < d["km_per_kwh"] < 7 for d in body["drives"] if d["km_per_kwh"])
    assert "lat" not in client.get("/api/dashboard").text.replace("late", "")
    assert client.get("/api/dashboard", headers={"host": "evil.example"}).status_code == 400


def test_climate_changes_are_recorded(db, t):
    assert t.climate_on is None
    t.apply({"cabinPreconditioningStatus": "active"}, T0 + 1000)
    assert t.climate_on
    t.apply({"cabinPreconditioningStatus": "undefined"}, T0 + 2000)
    assert t.climate_on is False
    assert [r["climate"] for r in rows(db, "samples")] == [None, "active", "undefined"]


def test_older_database_gains_the_climate_column(tmp_path):
    old = store.connect(tmp_path / "o.db")
    old.execute("ALTER TABLE samples DROP COLUMN climate")
    old.close()
    row = store.connect(tmp_path / "o.db").execute("SELECT count(climate) FROM samples")
    assert row.fetchone()[0] == 0


def test_database_is_private(tmp_path):
    store.connect(tmp_path / "d" / "p.db")
    assert (tmp_path / "d" / "p.db").stat().st_mode & 0o77 == 0


def test_gas_comparison():
    start = T0
    config = {"home_price_per_kwh": 0.16, "charging_efficiency": 0.8,
              "gas_cars": [{"name": "A", "mpg": 50}, {"name": "B", "mpg": 20}],
              "gas_prices": [{"from": "2026-12-02", "price": 4}, {"from": "2026-11-01", "price": 3}]}
    long = {"start": start, "km": 160.9344, "kwh": 40, "km_per_kwh": 4.02336}
    short = {"start": start + 24 * 60 * MIN, "km": 1.609344, "kwh": 9, "km_per_kwh": None}
    totals = stats._compare([long, short], 1.609344 * 2, config)
    assert long["cost"] == pytest.approx(8) and long["gas"] == pytest.approx([6, 15])
    assert short["cost"] == pytest.approx(0.1) and short["gas"] == pytest.approx([0.08, 0.2])
    assert [x["gas"] - x["electric"] for x in totals] == pytest.approx([-2.02, 7.1])


def test_gas_comparison_without_settings(db, t):
    data = stats.dashboard(db, {}, 0, T0)
    assert data["gas_cars"] == [] and data["gas_price"] is None
