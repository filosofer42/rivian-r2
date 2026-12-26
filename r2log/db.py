"""SQLite storage. Everything is metric; times are epoch milliseconds."""

import os
import sqlite3
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS samples (
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL,
  soc REAL, capacity_kwh REAL, range_km REAL, odometer_m REAL,
  lat REAL, lon REAL, altitude_m REAL, speed_ms REAL,
  gear TEXT, power_state TEXT, charger_state TEXT, connection TEXT,
  charge_kw REAL, cabin_c REAL, outside_c REAL, battery_c REAL, wh_per_km REAL,
  climate TEXT
);
CREATE INDEX IF NOT EXISTS samples_ts ON samples(ts);
CREATE TABLE IF NOT EXISTS charges (
  id INTEGER PRIMARY KEY, start INTEGER NOT NULL, last_active INTEGER, end INTEGER,
  start_soc REAL, end_soc REAL, start_odometer_m REAL, capacity_kwh REAL,
  energy_kwh REAL, range_added_km REAL, minutes REAL, max_kw REAL,
  place TEXT, lat REAL, lon REAL, price REAL, currency TEXT, free INTEGER,
  partial INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS drives (
  id INTEGER PRIMARY KEY, start INTEGER NOT NULL, parked INTEGER, end INTEGER,
  start_soc REAL, end_soc REAL, start_odometer_m REAL, end_odometer_m REAL,
  gps_m REAL NOT NULL DEFAULT 0, capacity_kwh REAL,
  start_lat REAL, start_lon REAL, end_lat REAL, end_lon REAL,
  outside_c REAL, partial INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, field TEXT NOT NULL, value TEXT
);
CREATE INDEX IF NOT EXISTS changes_field ON changes(field, ts);
"""


# Columns added since the first version, for databases made before them
ADDED = {
    "samples": {
        "climate": "TEXT", "battery_min_c": "REAL", "battery_max_c": "REAL",
        "drive_mode": "TEXT", "slowdown": "TEXT",
        "tire_fl": "REAL", "tire_fr": "REAL", "tire_rl": "REAL", "tire_rr": "REAL",
    },
    "charges": {
        "pack_kwh": "REAL", "thermal_kwh": "REAL", "system_kwh": "REAL",
        "outlets_kwh": "REAL", "paid": "REAL", "tag": "TEXT", "note": "TEXT",
    },
    "drives": {"wind_ms": "REAL", "tag": "TEXT", "note": "TEXT"},
}


def connect(path: Path) -> sqlite3.Connection:
    """Open the database, readable only by this user: it holds your locations."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.close(os.open(path, os.O_CREAT | os.O_RDWR, 0o600))
    db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.executescript(SCHEMA)
    for table, columns in ADDED.items():
        have = {r["name"] for r in db.execute(f"PRAGMA table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {kind}")
    return db


def insert(db: sqlite3.Connection, table: str, row: dict) -> int:
    cols = ", ".join(row)
    marks = ", ".join("?" * len(row))
    return db.execute(
        f"INSERT INTO {table} ({cols}) VALUES ({marks})", list(row.values())
    ).lastrowid


def update(db: sqlite3.Connection, table: str, row: dict) -> None:
    fields = {k: v for k, v in row.items() if k != "id"}
    sets = ", ".join(f"{k}=?" for k in fields)
    db.execute(f"UPDATE {table} SET {sets} WHERE id=?", [*fields.values(), row["id"]])
