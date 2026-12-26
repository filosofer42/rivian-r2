"""Reads the database into what the dashboard shows (metric; the page converts)."""

import sqlite3
import time
from datetime import datetime, timedelta

from . import insights

DAY = 86_400_000
MAX_POINTS = 600
KM_PER_MILE = 1.609344
MIN_EFFICIENCY_KM = 5  # shorter drives are lost in the battery's 0.1% steps


def local_day(ts: int) -> str:
    return datetime.fromtimestamp(ts / 1000).strftime("%Y-%m-%d")


def _charge(row: sqlite3.Row, config: dict, db: sqlite3.Connection | None = None) -> dict:
    c = dict(row)
    c["estimated"] = False
    if not c["energy_kwh"] and None not in (c["start_soc"], c["end_soc"], c["capacity_kwh"]):
        c["energy_kwh"] = (c["end_soc"] - c["start_soc"]) / 100 * c["capacity_kwh"]
        c["estimated"] = True
    rate = config.get("home_price_per_kwh")
    c["cost"] = None
    plan = config.get("time_of_use")
    if c["paid"] is not None:  # entered by hand
        c["cost"], c["currency"] = c["paid"], config.get("currency")
    elif c["price"] is not None:
        c["cost"] = c["price"]
        c["currency"] = c["currency"] or config.get("currency")
    elif c["place"] == "home":
        # Rivian calls home charging "free", so this comes before that flag
        if rate is not None and c["energy_kwh"] is not None:
            c["cost"], c["currency"] = c["energy_kwh"] * rate, config.get("currency")
        if db and plan and plan.get("active"):
            planned = insights.rate_plan_cost(db, c, plan)
            if planned is not None:
                c["cost"], c["currency"] = planned, config.get("currency")
    elif c["free"]:
        c["cost"], c["currency"] = 0, config.get("currency")
    return c


def _drive(row: sqlite3.Row) -> dict:
    d = dict(row)
    odometer = max(0, (d["end_odometer_m"] or 0) - (d["start_odometer_m"] or 0))
    # The R2 reports whole kilometers, so GPS is finer for short drives, as long
    # as it agrees with the odometer
    gps = d["gps_m"]
    use_gps = odometer < 16_000 and abs(gps - odometer) <= 1000
    d["km"] = (gps if use_gps else odometer) / 1000
    d["kwh"] = None
    if None not in (d["start_soc"], d["end_soc"], d["capacity_kwh"]):
        d["kwh"] = (d["start_soc"] - d["end_soc"]) / 100 * d["capacity_kwh"]
    good = d["kwh"] and d["kwh"] > 0 and d["km"] >= MIN_EFFICIENCY_KM
    d["km_per_kwh"] = d["km"] / d["kwh"] if good else None
    return d


def gas_price(config: dict, ts: int) -> float | None:
    """The price in force that day; drives before the first entry use the first."""
    prices = sorted(config.get("gas_prices") or [], key=lambda p: p["from"])
    day = local_day(ts)
    return next((p["price"] for p in reversed(prices) if p["from"] <= day),
                prices[0]["price"] if prices else None)


def _compare(drives: list[dict], average: float | None, config: dict) -> list[dict]:
    """Adds each drive's electricity cost and what the gas cars would have cost.

    Electricity is at the home price, including energy lost while charging.
    Returns the totals per car, over the drives that could be priced.
    """
    cars = config.get("gas_cars") or []
    rate, kept = config.get("home_price_per_kwh"), config.get("charging_efficiency") or 1
    totals = [{**car, "gas": 0, "electric": 0, "drives": 0} for car in cars]
    for d in drives:
        # Short drives are lost in the battery's steps, so they use the average
        d["cost_estimated"] = d["km_per_kwh"] is None
        kwh = d["km"] / average if d["cost_estimated"] and average else d["kwh"]
        if d["cost_estimated"] and not average:
            kwh = None
        d["cost"] = None if None in (kwh, rate) else kwh / kept * rate
        price = gas_price(config, d["start"])
        d["gas"] = [None if price is None else d["km"] / KM_PER_MILE / car["mpg"] * price
                    for car in cars]
        for total, gas in zip(totals, d["gas"]):
            if gas is not None and d["cost"] is not None:
                total["gas"] += gas
                total["electric"] += d["cost"]
                total["drives"] += 1
    return totals


def _thin(rows: list[dict]) -> list[dict]:
    """At most about MAX_POINTS rows, keeping the last."""
    step = max(1, -(-len(rows) // MAX_POINTS))
    kept = rows[::step]
    if rows and kept[-1] is not rows[-1]:
        kept.append(rows[-1])
    return kept


def _daily(db, since: int, now: int, charges: list, drives: list) -> list[dict]:
    odometer: dict[str, list] = {}
    for ts, low, high in db.execute(
        "SELECT min(ts), min(odometer_m), max(odometer_m) FROM samples"
        " WHERE odometer_m IS NOT NULL GROUP BY strftime('%Y-%m-%d', ts/1000, 'unixepoch', 'localtime')"
        " ORDER BY 1"
    ):
        odometer[local_day(ts)] = [low, high]
    if not odometer:
        return []
    first = max(since, int(datetime.fromisoformat(min(odometer)).timestamp() * 1000))
    # Midday steps, so a clock change can't skip or repeat a day
    day = datetime.fromtimestamp(first / 1000).replace(hour=12, minute=0)
    last = local_day(now)
    before = [v[1] for k, v in odometer.items() if k < day.strftime("%Y-%m-%d")]
    previous = max(before) if before else None
    days = []
    while (key := day.strftime("%Y-%m-%d")) <= last:
        km = 0
        if key in odometer:
            low, high = odometer[key]
            km = (high - (low if previous is None else previous)) / 1000
            previous = high
        good = [d for d in drives if d["km_per_kwh"] and local_day(d["start"]) == key]
        used = sum(d["kwh"] for d in good)
        days.append({
            "day": key,
            "km": km,
            "charged_kwh": sum(
                c["energy_kwh"] or 0 for c in charges if local_day(c["start"]) == key
            ),
            "km_per_kwh": sum(d["km"] for d in good) / used if used else None,
        })
        day += timedelta(days=1)
    return days


def period_start(days: int, now: int) -> int:
    """Whole local days, today included; 0 means everything."""
    midnight = datetime.fromtimestamp(now / 1000).replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - timedelta(days=days - 1)).timestamp() * 1000) if days else 0


def sessions(db: sqlite3.Connection, config: dict, since: int) -> tuple[list, list, list]:
    """Charges and drives since then, newest first, and the gas comparison."""
    charges = [_charge(r, config, db) for r in db.execute(
        "SELECT * FROM charges WHERE start>=? ORDER BY start DESC", (since,))]
    drives = [_drive(r) for r in db.execute(
        "SELECT * FROM drives WHERE start>=? ORDER BY start DESC", (since,))]
    for d in drives:
        d.update(insights.drive_summary(db, d))
    # Over all drives, so a drive's cost doesn't change with the period shown
    ever = [d for d in map(_drive, db.execute("SELECT * FROM drives")) if d["km_per_kwh"]]
    average = sum(d["km"] for d in ever) / sum(d["kwh"] for d in ever) if ever else None
    return charges, drives, _compare(drives, average, config)


def dashboard(db: sqlite3.Connection, config: dict, days: int, now: int | None = None) -> dict:
    now = now or int(time.time() * 1000)
    since = period_start(days, now)
    charges, drives, gas_cars = sessions(db, config, since)
    battery = [dict(r) for r in db.execute(
        "SELECT ts, soc, range_km FROM samples WHERE ts>=? ORDER BY ts", (since,))]
    # Median-like stability: one average per day
    capacity = [dict(r) for r in db.execute(
        "SELECT min(ts) ts, avg(capacity_kwh) kwh FROM samples"
        " WHERE ts>=? AND capacity_kwh IS NOT NULL"
        " GROUP BY strftime('%Y-%m-%d', ts/1000, 'unixepoch', 'localtime') ORDER BY 1", (since,))]
    daily = _daily(db, since, now, charges, drives)
    good = [d for d in drives if d["km_per_kwh"]]
    used = sum(d["kwh"] for d in good)
    costs = [c["cost"] for c in charges if c["cost"] is not None]
    hidden = ("lat", "lon", "start_lat", "start_lon", "end_lat", "end_lon")
    for row in charges + drives:
        for key in hidden:
            row.pop(key, None)
    return {
        "battery": _thin(battery),
        "capacity": capacity,
        "daily": daily,
        "charges": charges,
        "drives": drives,
        "gas_cars": gas_cars,
        "gas_price": gas_price(config, now),
        "priced": config.get("home_price_per_kwh") is not None,
        "totals": {
            "km": sum(d["km"] for d in daily),
            "charged_kwh": sum(d["charged_kwh"] for d in daily),
            "km_per_kwh": sum(d["km"] for d in good) / used if used else None,
            "cost": sum(costs) if costs else None,
            "costed": len(costs),
            "charges": len(charges),
            "drives": len(drives),
        },
    }


def report(db: sqlite3.Connection, config: dict, days: int, now: int | None = None) -> dict:
    """The slower analysis behind the other tabs."""
    now = now or int(time.time() * 1000)
    since = period_start(days, now)
    charges, drives, cars = sessions(db, config, 0)
    recent = [c for c in charges if c["start"] >= since]
    return {
        "drain": insights.drain(db, since),
        "soc_range": insights.soc_range(db, since),
        "tires": insights.tires(db, since),
        "months": insights.months(db, charges, drives, cars),
        "software": insights.software(db),
        "pace": insights.pace(db, config, now),
        "plan_set": bool(config.get("time_of_use")),
        "plan": insights.compare_plan(db, recent, config.get("time_of_use")),
        "best_drives": [
            {k: d[k] for k in ("id", "start", "km", "km_per_kwh", "max_kmh", "climb_m")}
            for d in drives if d["end"]
        ],
        "logged_since": db.execute("SELECT min(ts) FROM samples").fetchone()[0],
    }
