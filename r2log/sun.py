"""Whether it's dark out, for the dashboard's night screen."""

import math
from datetime import datetime, timezone


def is_down(ts: int, place: dict | None) -> bool:
    """`place` is {"lat", "lon"}; without it, night is 7 pm to 7 am local time."""
    if not place:
        return not 7 <= datetime.fromtimestamp(ts / 1000).hour < 19
    t = datetime.fromtimestamp(ts / 1000, timezone.utc)
    tilt = math.radians(-23.44 * math.cos(2 * math.pi * (t.timetuple().tm_yday + 10) / 365))
    angle = math.radians((t.hour + t.minute / 60 - 12) * 15 + place["lon"])
    lat = math.radians(place["lat"])
    height = math.sin(lat) * math.sin(tilt) + math.cos(lat) * math.cos(tilt) * math.cos(angle)
    return height < math.sin(math.radians(-0.8))
