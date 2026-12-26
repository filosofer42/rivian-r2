"""Made-up data for trying the dashboard, run through the real tracker."""

import math
import random
import time

from .tracker import MIN, Tracker

HOUR = 60 * MIN


def fill(tracker: Tracker, days: int = 45, now: int | None = None) -> None:
    rnd = random.Random(2)
    now = now or int(time.time() * 1000)
    ts = now - days * 24 * HOUR
    cap, soc, odo, lat = 88.4, 80.0, 60_000.0, 0.0
    a = tracker.apply
    a({"batteryLevel": soc, "batteryCapacity": cap, "vehicleMileage": odo,
       "distanceToEmpty": 420, "gearStatus": "park", "connectionState": "disconnected",
       "chargerState": "charging_ready", "batteryLimit": 85, "otaCurrentVersion": "demo",
       "driveMode": "everyday", "twelveVoltBatteryHealth": "normal", "wiperFluidState": "low",
       "gearGuardVideoStatus": "enabled", "chargerDerateStatus": "none",
       "batteryTempMin": 16.0, "batteryTempMax": 20.0,
       **{f"{d}{x}": v for d in ("doorFrontLeft", "doorFrontRight", "doorRearLeft",
                                 "doorRearRight", "closureFrunk", "closureLiftgate")
          for x, v in (("Closed", "closed"), ("Locked", "locked"))},
       "cabinClimateInteriorTemperature": 20.0, "batteryTempMid": 18.0,
       "gnssLocation": {"latitude": lat, "longitude": 0.0}}, ts)

    def drive(ts, km, kwh_km):
        nonlocal soc, odo, lat
        a({"gearStatus": "drive", "powerState": "go", "knownLocation": "unknown",
           "driveMode": rnd.choice(["everyday", "everyday", "sport"]),
           **{f"tirePressure{c}": 3.3 + rnd.uniform(-0.05, 0.05)
              for c in ("FrontLeft", "FrontRight", "RearLeft", "RearRight")}}, ts)
        true = odo
        for i in range(int(km)):
            ts += MIN
            true += 1000
            odo = true
            soc -= kwh_km / cap * 100
            lat += 1 / 111.19
            a({"vehicleMileage": odo, "batteryLevel": round(soc, 1),
               "distanceToEmpty": round(soc * 5.2),
               "gnssSpeed": 9 + min(i, 14) + rnd.uniform(-2, 2),
               "gnssAltitude": 1300 + 60 * math.sin(i / 6),
               "gnssLocation": {"latitude": lat, "longitude": 0.001 + math.sin(i / 9) / 40}}, ts)
        a({"gearStatus": "park"}, ts)
        tracker.tick(ts + 6 * MIN)
        a({"powerState": "sleep"}, ts + 7 * MIN)
        return ts + 7 * MIN

    def charge(ts, kw, target, place, price=None):
        nonlocal soc
        a({"connectionState": "connected", "knownLocation": place}, ts)
        a({"chargerState": "charging_active", "power": kw}, ts + MIN)
        added, minutes = 0.0, 0
        while soc < target:
            ts += 5 * MIN
            minutes += 5
            now_kw = kw if soc < 60 or kw < 20 else kw * (1.3 - soc / 100)
            added += now_kw / 12
            soc = min(target, soc + now_kw / 12 / cap * 100 * 0.93)
            update = {"batteryLevel": round(soc, 1), "power": round(now_kw, 1),
                      "distanceToEmpty": round(soc * 5.2), "totalChargedEnergy": added,
                      "activeChargingTime": minutes, "isFreeSession": price is None,
                      "packEnergy": added * 0.93, "thermalEnergy": added * 0.05,
                      "systemEnergy": added * 0.02,
                      "chargerDerateStatus": "nearing_toc" if kw > 20 and soc > 65 else "none",
                      "rangeAddedThisSession": added * 5}
            if price:
                update |= {"currentPrice": round(added * price, 2), "currentCurrency": "USD"}
            a(update, ts)
        a({"chargerState": "charging_complete"}, ts)
        a({"connectionState": "disconnected", "chargerState": "charging_ready"}, ts + HOUR)
        return ts + HOUR

    for day in range(days):
        base = now - (days - day) * 24 * HOUR
        cap = round(88.4 - day * 0.006 + rnd.uniform(-0.05, 0.05), 2)
        out = round(16 - day * 0.4 + rnd.uniform(-4, 4), 1)
        a({"batteryCapacity": cap, "cabinClimateExteriorTemperature": out}, base)
        if rnd.random() < 0.15:
            continue
        km = rnd.choice([12, 18, 24, 35, 60, 130])
        rate = 0.19 + max(0, 15 - out) * 0.002 + rnd.uniform(-0.01, 0.015)
        end = drive(base + 2 * HOUR, km, rate)
        if soc < 30:
            end = charge(end + 5 * MIN, 180, 75, "unknown", 0.48)
        elif soc < 60 or rnd.random() < 0.2:
            end = charge(end + HOUR, 11, 85, "home")
    a({"parkedEnergyLast24Hours": {"totalEnergy": 0.9, "gearGuardEnergy": 0.3}}, now)
    tracker.tick(now)
