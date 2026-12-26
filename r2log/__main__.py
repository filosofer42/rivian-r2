"""python -m r2log [run|login|demo]"""

import argparse
import asyncio
import fcntl
import logging
import os
import sys

import uvicorn
from rivian import Rivian
from rivian.exceptions import RivianApiException

import probe

from . import db as store
from . import access, settings
from .app import DIST, create_app
from .feed import Feed
from .tracker import Tracker


async def login() -> None:
    async with Rivian(request_timeout=30) as client:
        await probe.login(client)


def main() -> None:
    parser = argparse.ArgumentParser(prog="r2log", description="Rivian R2 data logger")
    parser.add_argument("action", nargs="?", default="run", choices=["run", "login", "demo"])
    parser.add_argument("--port", type=int, default=8722)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # The library's own logs can include raw responses
    logging.getLogger("rivian").setLevel(logging.CRITICAL + 1)

    try:
        hosts, password = access.read(os.environ)
    except ValueError as err:
        sys.exit(str(err))
    if args.action == "login":
        try:
            asyncio.run(login())
        except RivianApiException as err:
            sys.exit(f"Login failed: {probe.clean(probe.describe(err))}")
        return

    feed, config = None, probe.HOME / "config.json"
    if args.action == "demo":
        from .demo import fill

        path = probe.HOME / "data" / "demo.db"
        for suffix in ("", "-wal", "-shm"):
            path.with_name(path.name + suffix).unlink(missing_ok=True)
        db = store.connect(path)
        tracker = Tracker(db)
        db.execute("BEGIN")
        fill(tracker)
        db.execute("COMMIT")
        config = probe.HOME / "data" / "demo-config.json"
        if not config.exists():
            settings.save(config, {
                "home_price_per_kwh": 0.16, "currency": "USD", "charging_efficiency": 0.9,
                "gas_cars": [{"name": "Hybrid", "mpg": 50}, {"name": "Pickup", "mpg": 20}],
                "gas_prices": [{"from": "2026-01-01", "price": 3.25}]})
    else:
        db = store.connect(probe.HOME / "data" / "r2.db")
        lock = open(probe.HOME / "data" / "r2.lock", "w")  # noqa: SIM115 - held until exit
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("The logger is already running.")
        tracker = Tracker(db)
        feed = Feed(tracker)
    if not DIST.exists():
        print("The dashboard isn't built yet: cd web && npm install && npm run build")
    print(f"Dashboard: http://localhost:{args.port}")
    uvicorn.run(create_app(db, tracker, feed, config, hosts, password),
                host=os.environ.get("R2LOG_BIND") or "127.0.0.1", port=args.port,
                log_level="warning")


main()
