"""Turns the vehicle's stream of partial updates into samples, charges and drives.

No network code: feed it decoded updates with `apply` and call `tick` regularly.
"""

import math
import sqlite3

from . import db as store

MIN = 60_000
CHARGING = {"charging_active", "smart_charging_active"}
MOVING = {"drive", "reverse"}

SAMPLE_BUSY = 15_000  # while driving or charging
SAMPLE_IDLE = 5 * MIN
PARK_GRACE = 5 * MIN  # a shorter stop is part of the same drive
SILENT_DRIVE = 60 * MIN  # lost contact mid-drive
FRESH = 10 * MIN

# sample column -> vehicle field
COLUMNS = {
    "soc": "batteryLevel",
    "capacity_kwh": "batteryCapacity",
    "range_km": "distanceToEmpty",
    "odometer_m": "vehicleMileage",
    "lat": "lat",
    "lon": "lon",
    "altitude_m": "gnssAltitude",
    "speed_ms": "gnssSpeed",
    "gear": "gearStatus",
    "power_state": "powerState",
    "charger_state": "chargerState",
    "connection": "connectionState",
    "cabin_c": "cabinClimateInteriorTemperature",
    "outside_c": "cabinClimateExteriorTemperature",
    "battery_c": "batteryTempMid",
    "wh_per_km": "vehicleEfficiency",
    "climate": "cabinPreconditioningStatus",
    "battery_min_c": "batteryTempMin",
    "battery_max_c": "batteryTempMax",
    "drive_mode": "driveMode",
    "slowdown": "chargerDerateStatus",
    "tire_fl": "tirePressureFrontLeft",
    "tire_fr": "tirePressureFrontRight",
    "tire_rl": "tirePressureRearLeft",
    "tire_rr": "tirePressureRearRight",
}
EVENTS = {"gearStatus", "chargerState", "connectionState", "cabinPreconditioningStatus"}
# Readings whose every change is kept, beyond the regular samples
WATCHED = {
    "otaCurrentVersion", "otaAvailableVersion", "otaStatus", "driveMode",
    "chargerDerateStatus", "chargingFaultChime", "defrostDefogStatus", "petModeStatus",
    "trailerStatus", "twelveVoltBatteryHealth", "wiperFluidState", "gearGuardVideoStatus",
    "batteryHvThermalEvent", "powerState",
}
WATCHED_ENDINGS = ("Closed", "Locked")  # doors, windows, frunk, liftgate


def watched(field: str) -> bool:
    return (
        field in WATCHED
        or field.endswith(WATCHED_ENDINGS)
        or (field.startswith("tirePressureStatus") and "Valid" not in field)
    )
CLIMATE_ON = {"initiate", "active", "complete_maintain"}


def meters_between(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 12_742_000 * math.asin(math.sqrt(a))


def normalize(update: dict) -> dict:
    """Drop missing values and the zeros that mean "not sent"; flatten location."""
    out = {k: v for k, v in update.items() if v is not None and k != "timestamp"}
    location = out.pop("gnssLocation", None)
    if location and (location["latitude"] or location["longitude"]):
        out["lat"], out["lon"] = location["latitude"], location["longitude"]
    for key in ("batteryCapacity", "vehicleMileage", "batteryLevel"):
        if not out.get(key, 1):
            del out[key]
    return out


class Tracker:
    def __init__(self, db: sqlite3.Connection) -> None:
        self.db = db
        self.state: dict = {}
        self.connected_at = 0
        self.last_change = 0
        self.last_sample = 0
        self.dirty = False
        self.recorded = {
            r["field"]: (r["value"], r["ts"])
            for r in db.execute("SELECT field, value, ts, max(id) FROM changes GROUP BY field")
        }
        self.charge = self._open_row("charges")
        self.drive = self._open_row("drives")
        if self.drive:
            row = db.execute("SELECT max(ts) FROM samples").fetchone()
            self.last_change = max(row[0] or 0, self.drive["start"])

    def _open_row(self, table: str) -> dict | None:
        row = self.db.execute(
            f"SELECT * FROM {table} WHERE end IS NULL ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def connected(self, ts: int) -> None:
        """The feed (re)connected and is about to resend current values."""
        self.connected_at = ts

    def apply(self, update: dict, ts: int, age: int = 0) -> None:
        """Merge an update received at `ts` that the vehicle sent `age` ms earlier."""
        if self.drive and ts - self.last_change > SILENT_DRIVE:
            self._close_drive(self.drive["parked"] or self.last_change)
        update = normalize(update)
        changed = {k for k, v in update.items() if self.state.get(k) != v}
        before = (self.state.get("lat"), self.state.get("lon"))
        self.state.update(update)
        if changed:
            self.last_change = ts
            self.dirty = True
        for key in filter(watched, update):
            value = str(update[key])
            if self.recorded.get(key, (None,))[0] != value:
                store.insert(self.db, "changes", {"ts": ts, "field": key, "value": value})
                self.recorded[key] = (value, ts)
        self._track_charge(update, ts)
        self._track_drive(update, changed, before, ts, age)
        self._sample(ts, force=bool(changed & EVENTS))

    def tick(self, ts: int) -> None:
        """Time-based work: end a parked drive and write any pending sample."""
        if self.drive:
            parked = self.drive["parked"]
            if parked and ts - parked >= PARK_GRACE:
                self._close_drive(parked)
            elif ts - self.last_change > SILENT_DRIVE:
                self._close_drive(parked or self.last_change)
        self._sample(ts)

    @property
    def charging(self) -> bool:
        return (
            self.state.get("chargerState") in CHARGING
            and self.state.get("connectionState") != "disconnected"
        )

    @property
    def climate_on(self) -> bool | None:
        """Whether the cabin is being heated or cooled remotely; None if unknown."""
        status = self.state.get("cabinPreconditioningStatus")
        return None if status is None else status in CLIMATE_ON

    def _joined_midway(self, ts: int) -> bool:
        return ts - self.connected_at < MIN

    # --- samples

    def _sample(self, ts: int, force: bool = False) -> None:
        if not self.dirty or self.state.get("batteryLevel") is None:
            return
        gap = SAMPLE_BUSY if self.charging or self.drive else SAMPLE_IDLE
        if not force and ts - self.last_sample < gap:
            return
        row = {col: self.state.get(key) for col, key in COLUMNS.items()}
        # The vehicle doesn't resend power as 0 when charging stops
        row["charge_kw"] = self.state.get("power") if self.charging else 0
        store.insert(self.db, "samples", {"ts": ts, **row})
        self.last_sample = ts
        self.dirty = False

    # --- charging: one row per plug-in, however often charging pauses

    def _track_charge(self, update: dict, ts: int) -> None:
        s = self.state
        if c := self.charge:
            start, now = c["start_odometer_m"], s.get("vehicleMileage")
            moved = start is not None and now is not None and now - start >= 2000
            if s.get("connectionState") == "disconnected" or moved:
                self._close_charge()
        if not self.charge and self.charging:
            row = {
                "start": ts,
                "last_active": ts,
                "start_soc": s.get("batteryLevel"),
                "max_kw": 0,
                "partial": int(self._joined_midway(ts)),
            }
            row["id"] = store.insert(self.db, "charges", row)
            self.charge = dict(
                self.db.execute("SELECT * FROM charges WHERE id=?", (row["id"],)).fetchone()
            )
            # Totals received earlier belong to this charge only if it was already
            # running when we connected; otherwise they're the previous charge's
            if row["partial"]:
                update = s
        if not (c := self.charge):
            return
        for col, key in (
            ("energy_kwh", "totalChargedEnergy"),
            ("range_added_km", "rangeAddedThisSession"),
            ("minutes", "activeChargingTime"),
            ("price", "currentPrice"),
            ("currency", "currentCurrency"),
            ("free", "isFreeSession"),
            ("pack_kwh", "packEnergy"),
            ("thermal_kwh", "thermalEnergy"),
            ("system_kwh", "systemEnergy"),
            ("outlets_kwh", "outletsEnergy"),
        ):
            if key in update:
                c[col] = update[key]
        for col, key in (
            ("start_soc", "batteryLevel"),
            ("start_odometer_m", "vehicleMileage"),
            ("lat", "lat"),
            ("lon", "lon"),
        ):
            if c[col] is None:
                c[col] = s.get(key)
        c["place"] = s.get("knownLocation") or c["place"]
        c["capacity_kwh"] = s.get("batteryCapacity") or c["capacity_kwh"]
        if self.charging:
            c["last_active"] = ts
            c["end_soc"] = s.get("batteryLevel")
            if "power" in update:
                c["max_kw"] = max(c["max_kw"] or 0, update["power"])
        store.update(self.db, "charges", c)

    def _close_charge(self) -> None:
        c, self.charge = self.charge, None
        gained = (c["end_soc"] or 0) - (c["start_soc"] or 0)
        if not c["energy_kwh"] and gained <= 0:
            self.db.execute("DELETE FROM charges WHERE id=?", (c["id"],))
            return
        c["end"] = c["last_active"]
        store.update(self.db, "charges", c)

    # --- drives

    def _track_drive(self, update, changed, before, ts, age) -> None:
        s = self.state
        moving = s.get("gearStatus") in MOVING
        if not self.drive:
            # An old gear message is resent on connecting; don't start a drive on it
            fresh = age < FRESH and (
                "gearStatus" in update or update.get("gnssSpeed", 0) > 2
            )
            if not (moving and fresh):
                return
            row = {
                "start": ts,
                "start_soc": s.get("batteryLevel"),
                "start_odometer_m": s.get("vehicleMileage"),
                "partial": int(self._joined_midway(ts)),
            }
            row["id"] = store.insert(self.db, "drives", row)
            self.drive = dict(
                self.db.execute("SELECT * FROM drives WHERE id=?", (row["id"],)).fetchone()
            )
        d = self.drive
        for col, key in (
            ("start_soc", "batteryLevel"),
            ("start_odometer_m", "vehicleMileage"),
            ("start_lat", "lat"),
            ("start_lon", "lon"),
        ):
            if d[col] is None:
                d[col] = s.get(key)
        for col, key in (
            ("end_soc", "batteryLevel"),
            ("end_odometer_m", "vehicleMileage"),
            ("end_lat", "lat"),
            ("end_lon", "lon"),
            ("outside_c", "cabinClimateExteriorTemperature"),
            ("capacity_kwh", "batteryCapacity"),
        ):
            d[col] = s.get(key, d[col])
        if moving and changed & {"lat", "lon"} and None not in before:
            d["gps_m"] += meters_between(*before, s["lat"], s["lon"])
        if moving:
            d["parked"] = None
        elif s.get("gearStatus") == "park" and not d["parked"]:
            d["parked"] = ts
        store.update(self.db, "drives", d)
        if d["parked"] and (
            ts - d["parked"] >= PARK_GRACE
            or self.charging
            or s.get("powerState") == "sleep"
        ):
            self._close_drive(d["parked"])

    def _close_drive(self, end: int) -> None:
        d, self.drive = self.drive, None
        odometer = (d["end_odometer_m"] or 0) - (d["start_odometer_m"] or 0)
        if odometer <= 0 and d["gps_m"] < 200:  # moved in the driveway
            self.db.execute("DELETE FROM drives WHERE id=?", (d["id"],))
            return
        d["end"] = end
        store.update(self.db, "drives", d)
