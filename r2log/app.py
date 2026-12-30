"""Local web server: the dashboard page and one JSON endpoint."""

import asyncio
import contextlib
import csv
import io
import sqlite3
import time
from datetime import date
from pathlib import Path
from typing import Literal

import aiohttp
import probe
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Response
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr

from . import access, insights, settings, stats, sun, weather
from . import db as store
from .auth import SignIn, SignInError
from .feed import Feed
from .tracker import Tracker

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "web" / "dist"
CURRENT = {
    "soc": "batteryLevel", "limit": "batteryLimit", "capacity_kwh": "batteryCapacity",
    "range_km": "distanceToEmpty", "odometer_m": "vehicleMileage",
    "charger_state": "chargerState", "connection": "connectionState",
    "minutes_left": "timeToEndOfCharge", "gear": "gearStatus",
    "power_state": "powerState", "cabin_c": "cabinClimateInteriorTemperature",
    "outside_c": "cabinClimateExteriorTemperature", "battery_c": "batteryTempMid",
    "software": "otaCurrentVersion", "climate": "cabinPreconditioningStatus",
    "climate_target_c": "hvacTargetTemperature",
}


# Shown on the Car tab as reported
CAR = [
    "driveMode", "gearGuardVideoStatus", "defrostDefogStatus", "petModeStatus",
    "trailerStatus", "rearHitchStatus", "twelveVoltBatteryHealth", "wiperFluidState",
    "otaCurrentVersion", "otaStatus", "otaAvailableVersion", "otaDownloadProgress",
    "otaInstallProgress", "batteryTempMin", "batteryTempMax", "coldWeatherSocBlue",
    "coldRangeImpact", *(f"tirePressure{part}{corner}" for part in ("", "Status")
                         for corner in ("FrontLeft", "FrontRight", "RearLeft", "RearRight")),
]
EXPORTS = ("drives", "charges", "samples", "changes")


class Edit(BaseModel):
    """What can be changed by hand; only the fields sent are touched."""
    tag: str | None = Field(None, max_length=40)
    note: str | None = Field(None, max_length=500)
    paid: float | None = Field(None, ge=0, le=10_000)


class Account(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: SecretStr = Field(min_length=1, max_length=200)


class Code(BaseModel):
    code: str = Field(min_length=1, max_length=20)


class Area(BaseModel):
    area: str = Field(min_length=2, max_length=80)


def ours(x_r2log: str = Header()) -> None:
    """Other websites can't send this header, so they can't make changes."""


async def look_up(area: str) -> dict:
    try:
        place = await weather.find_place(area)
    except (aiohttp.ClientError, OSError, KeyError, ValueError, asyncio.TimeoutError):
        raise HTTPException(502, "Couldn't look that up just now. Try again in a minute.") from None
    if not place:
        raise HTTPException(404, "Couldn't find that place. Try a 5-digit ZIP code or just the town's name.")
    return place


def create_app(db: sqlite3.Connection, tracker: Tracker, feed: Feed | None,
               config_path: Path = probe.HOME / "config.json", hosts: list[str] = access.LOCAL,
               password: str | None = None) -> FastAPI:
    """`feed` is None in demo mode."""
    sign_in = SignIn()

    def load_config() -> dict:
        return settings.load(config_path)

    def whereabouts(config: dict) -> dict | None:
        """For sunset only, and only used here: the chosen area, or where the car last was."""
        if config.get("place") or not feed:
            return config.get("place")
        row = db.execute("SELECT lat, lon FROM samples WHERE lat IS NOT NULL"
                         " ORDER BY id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    @contextlib.asynccontextmanager
    async def lifespan(_app):
        tasks = [
            asyncio.create_task(feed.run()),
            asyncio.create_task(weather.run(db, load_config)),
        ] if feed else []
        yield
        for task in tasks:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await sign_in.close()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    # async, so it shares the one database connection's thread with the logger
    @app.get("/api/dashboard")
    async def dashboard(days: int = Query(30, ge=0, le=3650)):
        state = tracker.state
        config = load_config()
        current = {k: state.get(v) for k, v in CURRENT.items()}
        current["charging"] = tracker.charging
        current["climate_on"] = tracker.climate_on
        current["charge_kw"] = state.get("power") if tracker.charging else 0
        current["parked_24h"] = state.get("parkedEnergyLast24Hours")
        if current["soc"] is None:  # not heard from yet: show the last sample
            row = db.execute("SELECT * FROM samples ORDER BY id DESC LIMIT 1").fetchone()
            if row:
                for key in set(current) & set(row.keys()):
                    current[key] = row[key]
                current["charge_kw"] = 0
        last = db.execute("SELECT max(ts) FROM samples").fetchone()[0]
        now = int(time.time() * 1000)
        heard = (feed and feed.last_message) or last
        return {
            "attention": insights.attention(state, tracker.recorded, now, heard),
            "car": {k: state[k] for k in CAR if state.get(k) is not None}
                   | {k: v for k, v in state.items() if k.endswith(("Closed", "Locked"))},
            "status": feed.status if feed else "demo",
            "detail": feed.detail if feed else "",
            "last_update": heard,
            "name": config.get("car_name") or (feed.name if feed else None),
            "current": current,
            "dark": sun.is_down(now, whereabouts(config)),
            **stats.dashboard(db, config, days),
        }

    @app.get("/api/report")
    async def report(days: int = Query(30, ge=0, le=3650)):
        return stats.report(db, load_config(), days)

    @app.get("/api/timeline/{day}")
    async def day_timeline(day: date):
        return insights.timeline(db, day.isoformat(), int(time.time() * 1000))

    @app.get("/api/{table}/{row_id}/detail")
    async def detail(table: Literal["drives", "charges"], row_id: int):
        find = insights.drive_detail if table == "drives" else insights.charge_detail
        if (found := find(db, row_id)) is None:
            raise HTTPException(404)
        return found

    @app.middleware("http")
    async def guard(request, call_next):
        """Checks the password, if there is one. Also, another site can't show this page inside its own and trick clicks out of you."""
        if request.url.path not in access.OPEN and not await access.allowed(
                request.headers.get("authorization", ""), password):
            response = Response("Password needed", 401, {"WWW-Authenticate": 'Basic realm="R2 log"'})
        else:
            response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        return response

    # Stops other websites from reading this through a renamed host
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=hosts)

    @app.get("/healthz")
    async def healthz():
        return {"ok": True}

    @app.get("/api/setup")
    async def setup():
        config = load_config()
        signed_in = feed is None or probe.SESSION.exists()
        return {
            "needed": not signed_in or (feed is not None and not config_path.exists()),
            "signed_in": signed_in,
            "waiting_for_code": sign_in.waiting,
            "status": feed.status if feed else "demo",
            "vehicle": feed.vehicle if feed else None,
            "name": feed.name if feed else None,
            "settings": settings.shown(config, stats.gas_price(config, int(time.time() * 1000))),
        }

    async def signing_in(step) -> dict:
        if feed is None:
            step.close()
            raise HTTPException(409, "Signing in is off while showing made-up data.")
        try:
            done = await step
        except SignInError as err:
            raise HTTPException(400, str(err)) from None
        if done and feed.status == "needs_login":
            feed.status, feed.detail = "starting", ""
        return {"done": bool(done)}

    @app.post("/api/setup/login", dependencies=[Depends(ours)])
    async def login(body: Account):
        return await signing_in(sign_in.start(body.email.strip(), body.password.get_secret_value()))

    @app.post("/api/setup/code", dependencies=[Depends(ours)])
    async def code(body: Code):
        return await signing_in(sign_in.finish(body.code.strip()))

    @app.post("/api/setup/resend", dependencies=[Depends(ours)])
    async def resend():
        return await signing_in(sign_in.resend())

    @app.post("/api/setup/area", dependencies=[Depends(ours)])
    async def area(body: Area):
        return {"name": (await look_up(body.area))["name"]}

    @app.post("/api/setup/settings", dependencies=[Depends(ours)])
    async def save_settings(body: settings.Settings):
        config, place = load_config(), None
        if body.weather == "area":
            if body.position:
                place = {"name": "Your location", "lat": round(body.position.lat, 1),
                         "lon": round(body.position.lon, 1)}
            elif body.area:
                place = await look_up(body.area)
            elif not config.get("place"):
                raise HTTPException(400, "Enter a ZIP code or town for the weather, or choose another option.")
        settings.save(config_path, settings.merge(config, body, place))
        return {"ok": True}

    @app.patch("/api/{table}/{row_id}", dependencies=[Depends(ours)])
    async def edit(table: Literal["drives", "charges"], row_id: int, body: Edit):
        fields = body.model_dump(exclude_unset=True)
        if table == "drives" and "paid" in fields:
            raise HTTPException(422)
        if not db.execute(f"SELECT 1 FROM {table} WHERE id=?", (row_id,)).fetchone():
            raise HTTPException(404)
        for key in ("tag", "note"):
            if key in fields:
                fields[key] = (fields[key] or "").strip() or None
        if fields:
            store.update(db, table, {"id": row_id, **fields})
            # The tracker rewrites the session it's in the middle of
            current = tracker.charge if table == "charges" else tracker.drive
            if current and current["id"] == row_id:
                current.update(fields)
        return {"ok": True}

    @app.get("/api/export/{table}.csv")
    async def export(table: str):
        if table not in EXPORTS:
            raise HTTPException(404)
        if table in ("drives", "charges"):
            charges, drives, cars = stats.sessions(db, load_config(), 0)
            rows = drives if table == "drives" else charges
            for d in drives:
                for car, gas in zip(cars, d.pop("gas")):
                    d[f"gas_{car['name']}"] = gas
        else:
            rows = [dict(r) for r in db.execute(f"SELECT * FROM {table} ORDER BY id")]
        out = io.StringIO()
        if rows:
            writer = csv.DictWriter(out, rows[0].keys())
            writer.writeheader()
            for r in rows:
                # A leading = + - or @ would run as a formula in a spreadsheet
                writer.writerow({k: f"'{v}" if isinstance(v, str) and v[:1] in "=+-@" and v else v
                                 for k, v in r.items()})
        return Response(out.getvalue(), media_type="text/csv", headers={
            "Content-Disposition": f'attachment; filename="r2-{table}.csv"'})

    if DIST.exists():
        app.mount("/", StaticFiles(directory=DIST, html=True))
    return app
