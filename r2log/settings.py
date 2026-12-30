"""The choices in config.json that the setup page can change."""

import json
import os
from datetime import date
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field


class Car(BaseModel):
    name: str = Field(min_length=1, max_length=30)
    mpg: float = Field(gt=0, le=200)


class Position(BaseModel):
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)


class Settings(BaseModel):
    car_name: str | None = Field(None, max_length=30)  # instead of the Rivian app's
    price: float | None = Field(None, ge=0, le=5)
    gas_price: float | None = Field(None, gt=0, le=50)
    cars: list[Car] = Field([], max_length=4)
    weather: Literal["off", "area", "car"] = "off"
    area: str | None = Field(None, max_length=80)  # ZIP code or town, when it's new
    position: Position | None = None  # from the browser, instead of `area`


def load(path: Path) -> dict:
    return json.loads(path.read_text()) if path.exists() else {}


def weather_mode(config: dict) -> str:
    """Older files say true for the car's own position."""
    value = config.get("weather")
    return {True: "car", "car": "car", "area": "area"}.get(value, "off") if value else "off"


def shown(config: dict, gas_price: float | None) -> dict:
    """What the setup page starts from. The area is only named, never located."""
    return {
        "car_name": config.get("car_name"),
        "price": config.get("home_price_per_kwh"),
        "gas_price": gas_price,
        "cars": config.get("gas_cars") or [],
        "weather": weather_mode(config),
        "area": (config.get("place") or {}).get("name"),
    }


def merge(config: dict, new: Settings, place: dict | None, today: str | None = None) -> dict:
    """Keeps everything the page doesn't cover, and earlier gas prices."""
    today = today or date.today().isoformat()
    out = {"currency": "USD", "charging_efficiency": 0.9, **config}
    out["car_name"] = (new.car_name or "").strip() or None
    out["home_price_per_kwh"] = new.price
    out["gas_cars"] = [c.model_dump() for c in new.cars]
    out["weather"] = False if new.weather == "off" else new.weather
    if place:
        out["place"] = place
    prices = sorted(out.get("gas_prices") or [], key=lambda p: p["from"])
    current = next((p["price"] for p in reversed(prices) if p["from"] <= today), None)
    if new.gas_price is not None and new.gas_price != current:
        prices = [p for p in prices if p["from"] != today] + [{"from": today, "price": new.gas_price}]
    out["gas_prices"] = sorted(prices, key=lambda p: p["from"])
    return out


def save(path: Path, config: dict) -> None:
    path.parent.mkdir(exist_ok=True)
    temp = path.with_name(path.name + ".new")
    temp.unlink(missing_ok=True)
    with os.fdopen(os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
        json.dump(config, f, indent=2)
        f.write("\n")
    temp.replace(path)
