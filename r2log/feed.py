"""Connects the vehicle's live feed to the tracker. Reads only, never commands."""

import asyncio
import json
import logging
import time

from rivian import Rivian, parallax
from rivian.exceptions import RivianApiException, RivianUnauthenticated

from probe import SESSION, describe

from .tracker import Tracker

log = logging.getLogger("r2log")

# An allowlist, because other topics carry phone-key material, Wi-Fi names and
# navigation destinations that shouldn't be received or stored
TOPICS = [
    "body.closures.states",
    "body.locks.states",
    "body.trailer.state",
    "body.wipers.fluid_level",
    "charging.session.notification",
    "charging.session.status",
    "charging.session.power",
    "charging.session.soc_slider",
    "charging.session.time_estimation",
    "comfort.cabin.cabin_preconditioning_status",
    "comfort.cabin.cabin_temperatures",
    "comfort.cabin.hvac_settings_status",
    "comfort.cabin.defrost_defog_status",
    "comfort.cabin.pet_mode_status",
    "dynamics.tires.state",
    "dynamics.vehicle.drive_mode",
    "dynamics.vehicle.efficiency",
    "dynamics.vehicle.gear",
    "dynamics.vehicle.gnss",
    "dynamics.vehicle.location",
    "dynamics.vehicle.odometer",
    "dynamics.vehicle.range",
    "energy.high_voltage.battery_state",
    "energy.low_voltage.battery_state",
    "energy_edge_compute.graphs.cold_weather_soc",
    "energy_edge_compute.graphs.charge_session_breakdown",
    "energy_edge_compute.graphs.parked_energy_distributions",
    "ota.deployment.state",
    "security.video_monitoring.state",
    "vehicle.power.state",
]


RENAME_CHECK = 6 * 3600  # seconds between looks for a new name in the Rivian app


def now_ms() -> int:
    return int(time.time() * 1000)


async def find_vehicle(client: Rivian) -> dict:
    response = await client.get_user_information()
    user = ((await response.json()).get("data") or {}).get("currentUser") or {}
    vehicles = user.get("vehicles") or []
    if not vehicles:
        raise RivianApiException("no vehicle on this account")
    return next((v for v in vehicles if "R2" in str((v.get("vehicle") or {}).get("model"))), vehicles[0])


def session_version() -> int | None:
    """Changes whenever a login saves a new session."""
    return SESSION.stat().st_mtime_ns if SESSION.exists() else None


class Feed:
    def __init__(self, tracker: Tracker) -> None:
        self.tracker = tracker
        self.status = "starting"
        self.detail = ""
        self.vehicle: str | None = None  # model, once connected
        self.name: str | None = None  # from the Rivian app
        self.last_message: int | None = None  # when the vehicle sent its latest

    def on_message(self, message: dict) -> None:
        data = ((message.get("payload") or {}).get("data") or {}).get("parallaxMessages")
        if not data or data.get("rvm") not in TOPICS:
            return
        update = parallax.decode_parallax_subscription_message(message)
        if not update:
            return
        now = now_ms()
        sent = update.pop("timestamp", None)
        sent_ms = min(now, int(sent.timestamp() * 1000)) if sent else now
        self.last_message = max(self.last_message or 0, sent_ms)
        try:
            self.tracker.apply(update, now, now - sent_ms)
        except Exception:
            log.exception("Couldn't record a %s update", data["rvm"])

    async def run(self) -> None:
        """Stay connected until cancelled, pausing while a new login is needed."""
        wait = 60
        while True:
            started = time.monotonic()
            login = session_version()
            try:
                await self._session()
            except RivianUnauthenticated:
                self.status = "needs_login"
                self.detail = "Sign in to Rivian again in Settings to keep logging."
                log.error("Rivian login needed. %s", self.detail)
                # Retrying a refused login could get the account locked
                while session_version() == login:
                    await asyncio.sleep(3)
                self.status, self.detail = "starting", ""
                continue
            except (RivianApiException, OSError) as err:
                self.status, self.detail = "reconnecting", describe(err)
            except Exception as err:
                log.exception("Unexpected error")
                self.status, self.detail = "reconnecting", type(err).__name__
            if time.monotonic() - started > 600:
                wait = 60
            log.warning("Disconnected (%s); retrying in %ss", self.detail, wait)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 900)

    async def _session(self) -> None:
        if not SESSION.exists():
            raise RivianUnauthenticated("not logged in")
        async with Rivian(request_timeout=30, **json.loads(SESSION.read_text())) as client:
            vehicle = await find_vehicle(client)
            self.name, named = vehicle.get("name") or None, time.monotonic()
            self.vehicle = str((vehicle.get("vehicle") or {}).get("model") or "Rivian")
            self.tracker.connected(now_ms())
            unsubscribe = await client.subscribe_for_parallax_messages(
                vehicle["id"], self.on_message, TOPICS,
                on_error=lambda m: log.warning("The feed reported an error"),
            )
            if not unsubscribe:
                if client.ws_unauthenticated:
                    raise RivianUnauthenticated("live feed refused the session")
                raise RivianApiException("couldn't open the live feed")
            self.status, self.detail = "logging", ""
            log.info("Connected; logging.")
            # The library reconnects by itself; watch for when it gives up
            while True:
                await asyncio.sleep(15)
                self.tracker.tick(now_ms())
                if client.ws_unauthenticated:
                    raise RivianUnauthenticated("session expired")
                monitor = client._ws_monitor
                if monitor is None or monitor.monitor is None or monitor.monitor.done():
                    raise RivianApiException("the live feed stopped")
                if time.monotonic() - named > RENAME_CHECK:
                    named = time.monotonic()
                    try:
                        self.name = (await find_vehicle(client)).get("name") or None
                    except Exception as err:  # only a name, so never worth dropping the feed for
                        log.info("Couldn't check the car's name (%s)", type(err).__name__)
