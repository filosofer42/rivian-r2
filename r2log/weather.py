"""Optional: outside temperature and wind for each drive, from Open-Meteo.

The R2 doesn't report outside temperature. This is off unless it's turned on in
setup, because it sends a date and a rough position (rounded to 0.1 degrees, about
10 km) to an outside service: where the drive started, or always the same chosen area.
"""

import asyncio
import logging
import re
import time
from datetime import datetime, timezone

import aiohttp

from . import settings

log = logging.getLogger("r2log")
URL = "https://api.open-meteo.com/v1/forecast"
SEARCH = "https://geocoding-api.open-meteo.com/v1/search"
MAX_AGE = 80 * 86_400_000  # the service keeps about three months


async def find_place(text: str) -> dict | None:
    """A ZIP code or town, as {"name", "lat", "lon"} rounded to about 10 km."""
    town, _, rest = (part.strip() for part in text.partition(","))
    params = {"name": town, "count": "10"}
    if zip_code := re.fullmatch(r"(\d{5})(-\d{4})?", town):
        params |= {"name": zip_code[1], "countryCode": "US"}
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as http:
        async with http.get(SEARCH, params=params) as response:
            response.raise_for_status()
            found = (await response.json()).get("results") or []
    if not found:
        return None
    wanted = rest.lower()
    best = next((r for r in found if wanted and wanted in (
        r.get("admin1", "").lower(), r.get("country", "").lower(), r.get("country_code", "").lower())), found[0])
    parts = [best["name"], best.get("admin1"), None if best.get("country_code") == "US" else best.get("country")]
    return {"name": ", ".join(dict.fromkeys(p for p in parts if p)),
            "lat": round(best["latitude"], 1), "lon": round(best["longitude"], 1)}


async def fill(db, now: int, place: dict | None = None) -> None:
    """With `place`, asks about that area for every drive and sends no car positions."""
    rows = db.execute(
        "SELECT id, start, end, start_lat, start_lon FROM drives WHERE end IS NOT NULL"
        " AND outside_c IS NULL AND (start_lat IS NOT NULL OR ?) AND start>? ORDER BY id DESC LIMIT 50",
        (place is not None, now - MAX_AGE)).fetchall()
    timeout = aiohttp.ClientTimeout(total=20)
    async with aiohttp.ClientSession(timeout=timeout) as http:
        for r in rows:
            middle = (r["start"] + r["end"]) / 2000
            day = datetime.fromtimestamp(middle, timezone.utc).strftime("%Y-%m-%d")
            lat, lon = (place["lat"], place["lon"]) if place else (r["start_lat"], r["start_lon"])
            params = {
                "latitude": f"{lat:.1f}", "longitude": f"{lon:.1f}",
                "hourly": "temperature_2m,wind_speed_10m", "start_date": day, "end_date": day,
                "timeformat": "unixtime", "wind_speed_unit": "ms",
            }
            async with http.get(URL, params=params) as response:
                response.raise_for_status()
                hourly = (await response.json())["hourly"]
            i = min(range(len(hourly["time"])), key=lambda i: abs(hourly["time"][i] - middle))
            db.execute("UPDATE drives SET outside_c=?, wind_ms=? WHERE id=?",
                       (hourly["temperature_2m"][i], hourly["wind_speed_10m"][i], r["id"]))


async def run(db, load) -> None:
    """`load` reads the settings, so a change applies without a restart."""
    while True:
        config = load()
        mode = settings.weather_mode(config)
        place = config.get("place") if mode == "area" else None
        if mode == "car" or place:
            try:
                await fill(db, int(time.time() * 1000), place)
            except (aiohttp.ClientError, OSError, KeyError, ValueError, TypeError,
                    asyncio.TimeoutError) as err:
                # The request's address holds the position, so log only the kind
                log.warning("Couldn't get the weather (%s)", type(err).__name__)
        await asyncio.sleep(600)
