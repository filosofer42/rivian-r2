"""Deeper analysis for the dashboard's other tabs (metric; the page converts)."""

import json
import math
import sqlite3
from datetime import datetime, timedelta

from . import stats
from .tracker import CLIMATE_ON, CHARGING, MOVING, meters_between

HOUR = 3_600_000
QUIET = 3 * HOUR  # an awake car reports more often than this
CLIMB = 3  # meters; smaller wiggles are GPS noise
MOVING_MS = 1  # slower counts as standing still

_drive_cache: dict[tuple, dict] = {}
_peak_cache: dict[tuple, list] = {}


def state_of(row) -> str:
    if row["gear"] in MOVING:
        return "driving"
    if (row["charge_kw"] or 0) > 0 or (
        row["charger_state"] in CHARGING and row["connection"] == "connected"
    ):
        return "charging"
    if row["climate"] in CLIMATE_ON:
        return "climate"
    if row["connection"] == "connected":
        return "plugged_in"
    return "asleep" if row["power_state"] == "sleep" else "awake"


def timeline(db: sqlite3.Connection, day: str, now: int) -> list[dict]:
    """What the car was doing through one local day, with the battery level."""
    midnight = datetime.fromisoformat(day)
    start = int(midnight.timestamp() * 1000)
    end = min(now, int((midnight + timedelta(days=1)).timestamp() * 1000))
    before = db.execute(
        "SELECT * FROM samples WHERE ts<? ORDER BY ts DESC LIMIT 1", (start,)
    ).fetchone()
    rows = db.execute("SELECT * FROM samples WHERE ts>=? AND ts<? ORDER BY ts", (start, end))
    out: list[dict] = []

    def add(state, a, b, soc_a, soc_b):
        if b <= a:
            return
        if out and out[-1]["state"] == state:
            out[-1]["end"], out[-1]["end_soc"] = b, soc_b
        else:
            out.append({"state": state, "start": a, "end": b,
                        "start_soc": soc_a, "end_soc": soc_b})

    previous = before
    for row in [*rows, None]:
        until = row["ts"] if row else end
        if previous:
            state = state_of(previous)
            if until - previous["ts"] > QUIET and state != "asleep":
                state = "no_data"
            add(state, max(start, previous["ts"]), until,
                previous["soc"], row["soc"] if row else previous["soc"])
        previous = row
    return out


def drain(db: sqlite3.Connection, since: int) -> dict:
    """Charge lost while parked and unplugged, by what the car was doing."""
    by: dict[str, dict] = {}
    days: dict[str, float] = {}
    a = None
    for b in db.execute(
        "SELECT * FROM samples WHERE ts>=? AND connection IS NOT 'connected'"
        " AND gear NOT IN ('drive', 'reverse') ORDER BY id", (since,)
    ):
        if a and b["id"] == a["id"] + 1 and a["odometer_m"] == b["odometer_m"]:
            lost = (a["soc"] or 0) - (b["soc"] or 0)
            if lost > -0.5:  # more means it charged while nobody was listening
                kwh = lost / 100 * (a["capacity_kwh"] or 0)
                part = by.setdefault(state_of(a), {"hours": 0, "soc": 0, "kwh": 0})
                part["hours"] += (b["ts"] - a["ts"]) / HOUR
                part["soc"] += lost
                part["kwh"] += kwh
                if state_of(a) != "climate":
                    day = stats.local_day(a["ts"])
                    days[day] = days.get(day, 0) + kwh
        a = b
    return {"by": by, "daily": [{"day": d, "kwh": max(0, k)} for d, k in sorted(days.items())]}


def drive_summary(db: sqlite3.Connection, drive: dict) -> dict:
    """Speeds, climb and mode, from the readings taken during the drive."""
    key = (id(db), drive["id"], drive["end"])
    if key in _drive_cache:
        return _drive_cache[key]
    rows = db.execute(
        "SELECT ts, speed_ms, altitude_m, drive_mode FROM samples"
        " WHERE ts BETWEEN ? AND ? ORDER BY ts",
        (drive["start"], drive["end"] or drive["start"] + 24 * HOUR)).fetchall()
    speeds = [r["speed_ms"] for r in rows if r["speed_ms"] is not None]
    moving = sum(
        b["ts"] - a["ts"] for a, b in zip(rows, rows[1:])
        if (a["speed_ms"] or 0) > MOVING_MS or (b["speed_ms"] or 0) > MOVING_MS
    ) / HOUR
    up = down = 0.0
    level = None
    for r in rows:
        if r["altitude_m"] is None:
            continue
        if level is None:
            level = r["altitude_m"]
        step = r["altitude_m"] - level
        if abs(step) >= CLIMB:
            up, down = up + max(0, step), down + max(0, -step)
            level = r["altitude_m"]
    modes = [r["drive_mode"] for r in rows if r["drive_mode"]]
    out = {
        "max_kmh": max(speeds) * 3.6 if speeds else None,
        "avg_kmh": drive["km"] / moving if moving > 0.02 else None,
        "climb_m": up if level is not None else None,
        "descent_m": down if level is not None else None,
        "mode": max(set(modes), key=modes.count) if modes else None,
    }
    if drive["end"]:
        _drive_cache[key] = out
    return out


def drive_detail(db: sqlite3.Connection, drive_id: int) -> dict | None:
    d = db.execute("SELECT * FROM drives WHERE id=?", (drive_id,)).fetchone()
    if not d:
        return None
    rows = db.execute(
        "SELECT ts, lat, lon, speed_ms, altitude_m, soc FROM samples"
        " WHERE ts BETWEEN ? AND ? ORDER BY ts",
        (d["start"], d["end"] or d["start"] + 24 * HOUR)).fetchall()
    rows = stats._thin(rows)
    placed = [r for r in rows if r["lat"] is not None]
    points = []
    for r in rows:
        p = {"ts": r["ts"], "kmh": None if r["speed_ms"] is None else r["speed_ms"] * 3.6,
             "altitude_m": r["altitude_m"], "soc": r["soc"], "x": None, "y": None}
        if r["lat"] is not None:
            # Meters from the start, so the page never handles real coordinates
            o = placed[0]
            p["x"] = meters_between(o["lat"], o["lon"], o["lat"], r["lon"]) * math.copysign(1, r["lon"] - o["lon"])
            p["y"] = meters_between(o["lat"], o["lon"], r["lat"], o["lon"]) * math.copysign(1, r["lat"] - o["lat"])
        points.append(p)
    return {"points": points}


def charge_detail(db: sqlite3.Connection, charge_id: int) -> dict | None:
    c = db.execute("SELECT * FROM charges WHERE id=?", (charge_id,)).fetchone()
    if not c:
        return None
    rows = db.execute(
        "SELECT ts, soc, charge_kw, battery_c, slowdown FROM samples"
        " WHERE ts BETWEEN ? AND ? ORDER BY ts", (c["start"], c["last_active"])).fetchall()
    slow: list[dict] = []
    for a, b in zip(rows, rows[1:]):
        if a["slowdown"] in (None, "none"):
            continue
        if slow and slow[-1]["reason"] == a["slowdown"] and slow[-1]["end"] == a["ts"]:
            slow[-1]["end"] = b["ts"]
        else:
            slow.append({"reason": a["slowdown"], "start": a["ts"], "end": b["ts"]})
    return {
        "points": [dict(r) for r in stats._thin(rows)],
        "slowdowns": [s for s in slow if s["end"] - s["start"] >= 60_000],
        "breakdown": {k: c[f"{k}_kwh"] for k in ("pack", "thermal", "system", "outlets")},
    }


def split_by_rate(db: sqlite3.Connection, charge, plan: dict) -> list[dict]:
    """The share of a charge's energy in each season and on or off peak."""
    key = (id(db), charge["id"], charge["last_active"], json.dumps(plan["peak"]))
    if key in _peak_cache:
        return _peak_cache[key]
    peak, holidays = plan["peak"], set(plan.get("holidays") or [])
    shares: dict[tuple, float] = {}
    rows = db.execute(
        "SELECT ts, charge_kw FROM samples WHERE ts BETWEEN ? AND ? ORDER BY ts",
        (charge["start"], charge["last_active"] or charge["start"])).fetchall()
    for a, b in zip(rows, rows[1:]):
        t = datetime.fromtimestamp(a["ts"] / 1000)
        on = (peak["from"] <= t.hour < peak["to"]
              and (not peak.get("weekdays_only") or t.weekday() < 5)
              and t.strftime("%Y-%m-%d") not in holidays)
        energy = (a["charge_kw"] or 0) * min(b["ts"] - a["ts"], HOUR / 4)
        shares[t.month, on] = shares.get((t.month, on), 0) + energy
    total = sum(shares.values())
    if not total:
        return []
    out = [{"month": m, "peak": on, "share": v / total} for (m, on), v in shares.items()]
    if len(_peak_cache) > 5000:
        _peak_cache.clear()
    _peak_cache[key] = out
    return out


def rate_plan_cost(db, charge: dict, plan: dict, standard: bool = False) -> float | None:
    parts = split_by_rate(db, charge, plan)
    if not parts or not charge["energy_kwh"]:
        return None
    cost = 0.0
    for p in parts:
        season = next(s for s in plan["seasons"] if p["month"] in s["months"])
        rate = season["standard"] if standard else season["on_peak" if p["peak"] else "off_peak"]
        cost += charge["energy_kwh"] * p["share"] * rate
    return cost


def compare_plan(db, charges: list[dict], plan: dict | None) -> dict | None:
    """The same home charging on the time-of-use plan and on standard rates."""
    if not plan:
        return None
    out = {"name": plan.get("name", ""), "time_of_use": 0, "standard": 0, "charges": 0, "peak_share": 0}
    energy = 0
    for c in charges:
        if c["place"] != "home" or c["price"] is not None:
            continue
        cost = rate_plan_cost(db, c, plan)
        if cost is None:
            continue
        out["time_of_use"] += cost
        out["standard"] += rate_plan_cost(db, c, plan, standard=True)
        out["charges"] += 1
        energy += c["energy_kwh"]
        out["peak_share"] += c["energy_kwh"] * sum(
            p["share"] for p in split_by_rate(db, c, plan) if p["peak"])
    if not energy:
        return None
    out["peak_share"] /= energy
    return out


def months(db, charges: list[dict], drives: list[dict], cars: list[dict]) -> list[dict]:
    """Totals per calendar month over everything logged, newest first."""
    out: dict[str, dict] = {}
    previous = None
    for r in db.execute(
        "SELECT strftime('%Y-%m', ts/1000, 'unixepoch', 'localtime') month,"
        " min(odometer_m) low, max(odometer_m) high FROM samples"
        " WHERE odometer_m IS NOT NULL GROUP BY 1 ORDER BY 1"
    ):
        out[r["month"]] = {
            "month": r["month"], "drives": 0, "charged_kwh": 0, "cost": 0, "used": 0,
            "good_km": 0, "saved": [0] * len(cars),
            "km": (r["high"] - (r["low"] if previous is None else previous)) / 1000,
        }
        previous = r["high"]
    for c in charges:
        if m := out.get(stats.local_day(c["start"])[:7]):
            m["charged_kwh"] += c["energy_kwh"] or 0
            m["cost"] += c["cost"] or 0
    for d in drives:
        if not (m := out.get(stats.local_day(d["start"])[:7])):
            continue
        m["drives"] += 1
        if d["km_per_kwh"]:
            m["used"] += d["kwh"]
            m["good_km"] += d["km"]
        for i, gas in enumerate(d["gas"]):
            if None not in (gas, d["cost"]):
                m["saved"][i] += gas - d["cost"]
    for m in out.values():
        used, km = m.pop("used"), m.pop("good_km")
        m["km_per_kwh"] = km / used if used else None
    return [*reversed(out.values())]


def software(db) -> list[dict]:
    rows = db.execute(
        "SELECT ts, value FROM changes WHERE field='otaCurrentVersion' ORDER BY ts").fetchall()
    ends = [r["ts"] for r in rows[1:]] + [None]
    return [{"version": r["value"], "since": r["ts"], "until": e, "first": i == 0}
            for i, (r, e) in enumerate(zip(rows, ends))][::-1]


def tires(db, since: int) -> list[dict]:
    """Daily average pressure (bar) per corner."""
    return [dict(r) for r in db.execute(
        "SELECT min(ts) ts, avg(tire_fl) fl, avg(tire_fr) fr, avg(tire_rl) rl, avg(tire_rr) rr"
        " FROM samples WHERE ts>=? AND tire_fl IS NOT NULL"
        " GROUP BY strftime('%Y-%m-%d', ts/1000, 'unixepoch', 'localtime') ORDER BY 1", (since,))]


def soc_range(db, since: int) -> list[dict]:
    return [dict(r) for r in db.execute(
        "SELECT min(ts) ts, min(soc) low, max(soc) high FROM samples"
        " WHERE ts>=? AND soc IS NOT NULL"
        " GROUP BY strftime('%Y-%m-%d', ts/1000, 'unixepoch', 'localtime') ORDER BY 1", (since,))]


def pace(db, config: dict, now: int) -> dict | None:
    """Progress against a mileage allowance, such as a lease."""
    row = db.execute(
        "SELECT min(ts) a, max(ts) b, min(odometer_m) low, max(odometer_m) high"
        " FROM samples WHERE odometer_m IS NOT NULL").fetchone()
    if row["high"] is None:
        return None
    days = (row["b"] - row["a"]) / stats.DAY
    per_day = (row["high"] - row["low"]) / 1000 / days if days >= 14 else None
    out = {"km_per_day": per_day, "logged_days": days, "goal": None}
    if goal := config.get("mileage_goal"):
        start = datetime.fromisoformat(goal["from"]).timestamp() * 1000
        end = datetime.fromisoformat(goal["to"]).timestamp() * 1000
        used = row["high"] / 1000 - goal.get("start_miles", 0) * stats.KM_PER_MILE
        limit = goal["miles"] * stats.KM_PER_MILE
        left = max(0, (end - now) / stats.DAY)
        out["goal"] = {
            "limit_km": limit, "used_km": used, "until": end,
            "ahead_km": used - limit * min(1, max(0, (now - start) / (end - start))),
            "budget_km_day": (limit - used) / left if left else None,
            "projected_km": used + per_day * left if per_day else None,
        }
    return out


NAMES = {
    "doorFrontLeft": "Driver's door", "doorFrontRight": "Front passenger door",
    "doorRearLeft": "Rear left door", "doorRearRight": "Rear right door",
    "closureFrunk": "Frunk", "closureLiftgate": "Liftgate", "closureTailgate": "Tailgate",
    "windowFrontLeft": "Front left window", "windowFrontRight": "Front right window",
    "windowRearLeft": "Rear left window", "windowRearRight": "Rear right window",
    "windowRear": "Rear glass",
}


def attention(state: dict, recorded: dict, now: int, last_heard: int | None) -> list[dict]:
    """Things worth a look, worst first."""
    out = []

    def add(level, text):
        out.append({"level": level, "text": text})

    if state.get("batteryHvThermalEvent") == "detected":
        add("bad", "The car reports a battery thermal event. Follow the car's own instructions.")
    corners = {"FrontLeft": "Front left", "FrontRight": "Front right",
               "RearLeft": "Rear left", "RearRight": "Rear right"}
    for corner, name in corners.items():
        status = state.get(f"tirePressureStatus{corner}")
        if status and status.startswith("warning"):
            add("bad", f"{name} tire: {'puncture warning' if 'puncture' in status else 'low pressure'}")
    if state.get("twelveVoltBatteryHealth") == "low":
        add("bad", "The 12V battery is low")
    if (state.get("chargingFaultChime") or "none") != "none":
        add("bad", "Charging problem: " + state["chargingFaultChime"].replace("_", " "))
    parked = state.get("gearStatus") == "park"
    for key, name in NAMES.items():
        value, since = recorded.get(f"{key}Closed", (None, now))
        if parked and state.get(f"{key}Closed") in ("open", "ajar") and now - since > 600_000:
            add("warn", f"{name} is {value}")
    doors = [recorded.get(f"{k}Locked", (None, now)) for k in NAMES if k.startswith("door")]
    unlocked = [since for value, since in doors if value == "unlocked"]
    if parked and unlocked and now - min(unlocked) > 600_000 and state.get("knownLocation") != "home":
        add("warn", "Unlocked while parked away from home")
    if state.get("wiperFluidState") in ("low", "empty"):
        add("warn", f"Washer fluid is {state['wiperFluidState']}")
    if (state.get("batteryLevel") or 100) < 20 and state.get("connectionState") != "connected":
        add("warn", "Battery is under 20% and not plugged in")
    status = state.get("otaStatus") or "idle"
    if status not in ("idle", "install_success"):
        version = state.get("otaAvailableVersion")
        add("info", f"Software update{f' {version}' if version else ''}: {status.replace('_', ' ')}")
    if last_heard and now - last_heard > 24 * HOUR:
        add("warn", "The car hasn't reported for over a day")
    return out
