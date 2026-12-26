#!/usr/bin/env python3
"""Read-only check of what Rivian's unofficial API returns for your vehicle.

Only reads data: never sends a vehicle command. Run it in your own terminal:

    .venv/bin/python probe.py            # log in if needed, then probe
    .venv/bin/python probe.py --logout   # delete the saved session file

The report hides your VIN, IDs, location, and driver names.
"""

import argparse
import asyncio
import getpass
import json
import logging
import os
import re
import sys
from collections import Counter
from pathlib import Path

import aiohttp
from rivian import Rivian, parallax
from rivian.const import (
    VEHICLE_STATE_PROPERTIES,
    VEHICLE_STATES_SUBSCRIPTION_ONLY_PROPERTIES,
)
from rivian.exceptions import (
    RivianApiException,
    RivianInvalidOTP,
    RivianSchemaError,
    RivianUnauthenticated,
)
from rivian.rivian import BASE_HEADERS

ROOT = Path(__file__).resolve().parent
HOME = Path(os.environ.get("R2LOG_HOME") or ROOT)  # where private files are kept
SESSION = HOME / ".secrets" / "session.json"
REPORT = ROOT / "probe-report.txt"
CHARGING_URL = "https://rivian.com/api/gql/chrg/user/graphql"

# Reported as present or empty, never by value
PRIVATE = {
    "geoLocation", "gnssLocation", "gnssError", "gnssAltitude", "gnssBearing",
    "gnssSpeed", "activeDriverName",
}
KEY_FIELDS = [
    "batteryLevel", "batteryCapacity", "batteryLimit", "distanceToEmpty",
    "vehicleMileage", "chargerState", "chargerStatus", "timeToEndOfCharge",
    "powerState", "gearStatus", "gnssLocation", "cabinClimateInteriorTemperature",
    "tirePressureStatusFrontLeft", "otaCurrentVersion",
]
BAD_FIELD = re.compile(r'Cannot query field \\?["\']([A-Za-z0-9_]+)')

lines: list[str] = []
secrets: set[str] = set()


def clean(text) -> str:
    """Remove known identifiers, email addresses and VIN-shaped strings."""
    text = str(text)
    for secret in sorted(secrets, key=len, reverse=True):
        text = text.replace(secret, "[hidden]")
    text = re.sub(r"[^\s@'\"]+@[^\s@'\"]+", "[email]", text)
    return re.sub(r"\b[A-HJ-NPR-Z0-9]{17}\b", "[vin]", text)


def out(text="") -> None:
    text = clean(text)
    print(text)
    lines.append(text)


def describe(err: Exception) -> str:
    """Error class plus the server's messages and codes, not the whole response."""
    found = []
    for arg in err.args:
        if isinstance(arg, dict):
            for e in arg.get("errors") or []:
                code = (e.get("extensions") or {}).get("code")
                found.append(f"{e.get('message')} ({code})")
        elif isinstance(arg, str):
            found.append(arg)
    return f"{type(err).__name__}: {'; '.join(found)[:400]}"


def has_value(item) -> bool:
    if item is None:
        return False
    if isinstance(item, dict):
        if "value" in item:
            return item["value"] not in (None, "")
        return any(v is not None for k, v in item.items() if k != "timeStamp")
    return True


def show(name: str, item) -> str:
    if not has_value(item):
        return "(empty)"
    if name in PRIVATE:
        return "present (hidden)"
    return str(item.get("value", item) if isinstance(item, dict) else item)


# --- session ---------------------------------------------------------------

def save_session(client: Rivian) -> None:
    SESSION.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    SESSION.parent.chmod(0o700)
    data = {
        "user_session_token": client.user_session_token,
        "csrf_token": client._csrf_token,
        "app_session_token": client._app_session_token,
    }
    SESSION.unlink(missing_ok=True)
    fd = os.open(SESSION, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)


async def login(client: Rivian) -> None:
    if not sys.stdin.isatty():
        sys.exit("Not logged in. Run this in your own terminal so you can type "
                 "your password privately.")
    print("Log in to Rivian (sent only to rivian.com; the password is not saved)")
    email = input("Email: ").strip()
    secrets.add(email)
    password = getpass.getpass("Password: ")
    await client.create_csrf_token()
    await client.authenticate(email, password)
    for left in (2, 1, 0):
        if not client.otp_needed:
            break
        code = input("Verification code: ").strip()
        try:
            await client.validate_otp(email, code)
        except RivianInvalidOTP:
            if not left:
                raise
            print("That code wasn't accepted, try again.")
    save_session(client)
    print("Logged in.\n")


# --- checks ----------------------------------------------------------------

async def find_vehicle(client: Rivian) -> str | None:
    response = await client.get_user_information(include_configuration=True)
    user = ((await response.json()).get("data") or {}).get("currentUser") or {}
    vehicles = user.get("vehicles") or []
    out("== Vehicles ==")
    chosen = None
    for v in vehicles:
        info = v.get("vehicle") or {}
        for value in (v.get("id"), v.get("vin"), v.get("name"), info.get("id"),
                      (v.get("vas") or {}).get("vasVehicleId")):
            if value and len(value) > 2:
                secrets.add(value)
        model = info.get("model")
        config = info.get("mobileConfiguration") or {}
        trim = (config.get("trimOption") or {}).get("optionName")
        drive = (config.get("driveSystemOption") or {}).get("optionName")
        out(f"- {info.get('modelYear')} {model} | trim: {trim} | drive: {drive} | "
            f"state: {v.get('state')} | roles: {v.get('roles')}")
        features = (info.get("vehicleState") or {}).get("supportedFeatures") or []
        counts = Counter(f.get("status") for f in features)
        out(f"  supported features: {dict(counts)}")
        if chosen is None or "R2" in str(model).upper():
            chosen = v.get("id")
    if not vehicles:
        out("None on this account.")
    out()
    return chosen


async def check_state(client: Rivian, vehicle_id: str) -> tuple[dict, set[str]]:
    """Query every known field, dropping any the server says don't exist."""
    wanted, rejected = set(VEHICLE_STATE_PROPERTIES), set()
    state: dict = {}
    out("== Snapshot ==")
    for _ in range(6):
        try:
            response = await client.get_vehicle_state(vehicle_id, set(wanted))
        except RivianSchemaError as err:
            bad = set(BAD_FIELD.findall(json.dumps(err.args, default=str))) & wanted
            if not bad:
                out(f"FAILED: {describe(err)}")
                break
            rejected |= bad
            wanted -= bad
            await asyncio.sleep(1)
            continue
        except RivianApiException as err:
            out(f"FAILED: {describe(err)}")
            break
        state = ((await response.json()).get("data") or {}).get("vehicleState") or {}
        break
    else:
        out("FAILED: the server kept rejecting fields.")
    filled = sorted(k for k in wanted if has_value(state.get(k)))
    empty = sorted(wanted - set(filled))
    out(f"{len(filled)} with values, {len(empty)} empty, {len(rejected)} rejected")
    out("\nKey fields:")
    for name in KEY_FIELDS:
        out(f"  {name}: {'(rejected)' if name in rejected else show(name, state.get(name))}")
    out("\nOther fields with values:")
    for name in filled:
        if name not in KEY_FIELDS:
            out(f"  {name}: {show(name, state[name])}")
    out(f"\nEmpty: {', '.join(empty) or 'none'}")
    out(f"Rejected: {', '.join(sorted(rejected)) or 'none'}\n")
    return state, rejected


async def check_live(client: Rivian, vehicle_id: str, rejected: set[str], seconds: int):
    live: dict = {}
    topics: dict[str, set[str]] = {}
    counts: Counter = Counter()
    errors: list[str] = []

    def on_state(msg):
        counts["state"] += 1
        update = ((msg.get("payload") or {}).get("data") or {}).get("vehicleState")
        live.update({k: v for k, v in (update or {}).items() if v is not None})

    def on_parallax(msg):
        counts["parallax"] += 1
        data = ((msg.get("payload") or {}).get("data") or {}).get("parallaxMessages")
        if not data:
            return
        decoded = parallax.decode_parallax_subscription_message(msg)
        keys = topics.setdefault(data.get("rvm") or "?", set())
        if decoded is None:
            keys.add("(no decoder)")
        else:
            keys.update(k for k, v in decoded.items() if v is not None and k != "timestamp")

    def on_error(msg):
        payload = msg.get("payload")
        for e in payload if isinstance(payload, list) else [payload]:
            errors.append(str(e.get("message") if isinstance(e, dict) else e)[:300])

    out(f"== Live feed ({seconds}s) ==")
    fields = (VEHICLE_STATE_PROPERTIES | VEHICLE_STATES_SUBSCRIPTION_ONLY_PROPERTIES) - rejected
    a = await client.subscribe_for_vehicle_updates(
        vehicle_id, on_state, fields, on_error=on_error)
    b = await client.subscribe_for_parallax_messages(
        vehicle_id, on_parallax, on_error=on_error)
    if a or b:
        print(f"Listening for {seconds} seconds...")
        await asyncio.sleep(seconds)
    for unsubscribe in (a, b):
        if unsubscribe:
            await unsubscribe()
    out(f"State feed: {'connected' if a else 'FAILED'}, {counts['state']} messages, "
        f"{sum(map(has_value, live.values()))} fields with values")
    for name in sorted(VEHICLE_STATES_SUBSCRIPTION_ONLY_PROPERTIES):
        out(f"  {name}: {show(name, live.get(name))}")
    out(f"\nDetail feed: {'connected' if b else 'FAILED'}, {counts['parallax']} messages, "
        f"{len(topics)} topics (field names only)")
    for topic, keys in sorted(topics.items()):
        out(f"  {topic}: {', '.join(sorted(keys)) or '(empty)'}")
    for error in dict.fromkeys(errors):
        out(f"  error: {error}")
    out()


async def check_history(client: Rivian) -> None:
    """Past charging sessions. The client library has no call for this."""
    out("== Charging history (experimental) ==")
    query = (
        "query getCompletedSessionSummaries { getCompletedSessionSummaries { "
        "chargerType currencyCode paidTotal startInstant endInstant totalEnergyKwh "
        "rangeAddedKm vendor isPublic isHomeCharger } }"
    )
    headers = {**BASE_HEADERS, "U-Sess": client.user_session_token}
    body = {"operationName": "getCompletedSessionSummaries", "query": query,
            "variables": {}}
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15)) as s:
            async with s.post(CHARGING_URL, json=body, headers=headers) as r:
                data = await r.json(content_type=None)
                status = r.status
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        out(f"Inconclusive: {type(err).__name__}\n")
        return
    data = data if isinstance(data, dict) else {}
    sessions = (data.get("data") or {}).get("getCompletedSessionSummaries")
    if sessions is None:
        messages = [str(e.get("message"))[:200] for e in data.get("errors") or []]
        out(f"Inconclusive: HTTP {status} {messages}\n")
        return
    out(f"Works: {len(sessions)} past sessions")
    if sessions:
        filled = Counter(k for s in sessions for k, v in s.items() if v is not None)
        out(f"  fields filled: {dict(filled)}")
    out()


async def probe(seconds: int) -> int:
    saved = json.loads(SESSION.read_text()) if SESSION.exists() else {}
    async with Rivian(request_timeout=30, **saved) as client:
        if not saved:
            await login(client)
        try:
            vehicle_id = await find_vehicle(client)
        except RivianUnauthenticated:
            if not saved:
                raise
            print("The saved session has expired.")
            client._user_session_token = ""
            await login(client)
            vehicle_id = await find_vehicle(client)
        if not vehicle_id:
            return 1
        state, rejected = await check_state(client, vehicle_id)
        await check_live(client, vehicle_id, rejected, seconds)
        await check_history(client)
        needed = ["batteryLevel", "distanceToEmpty", "vehicleMileage", "chargerState"]
        missing = [n for n in needed if not has_value(state.get(n))]
        out("== Result ==")
        out("The basics for a logger are all there." if not missing
            else f"Missing from the snapshot: {', '.join(missing)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Read-only Rivian API check")
    parser.add_argument("--logout", action="store_true", help="delete the saved session")
    parser.add_argument("--seconds", type=int, default=45, help="live feed listening time")
    args = parser.parse_args()
    if args.logout:
        SESSION.unlink(missing_ok=True)
        print("Saved session deleted from this computer.")
        return 0
    # The library's own logs can include raw responses
    logging.getLogger("rivian").setLevel(logging.CRITICAL + 1)
    try:
        return asyncio.run(probe(args.seconds))
    except RivianApiException as err:
        out(f"Stopped: {describe(err)}")
        return 1
    except KeyboardInterrupt:
        print("\nCancelled.")
        return 130
    finally:
        if lines:
            REPORT.write_text("\n".join(lines) + "\n")
            print(f"\nReport saved to {REPORT}")


if __name__ == "__main__":
    sys.exit(main())
