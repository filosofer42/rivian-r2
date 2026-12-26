# R2 log

Records a Rivian R2's battery, driving and charging to a local database and
shows them in a dashboard drawn after the car's own screen. It only reads from the car.

![The dashboard at night, with made-up data](docs/overview.png)

It uses Rivian's undocumented app API through the unofficial `rivian-python-client`, so
an update on Rivian's side can break it. This project isn't affiliated with or endorsed
by Rivian. It has been used with one R2, on Windows with WSL.

## Setup

You need Linux, a Mac, or Windows with WSL, plus git and Python 3.11 or newer.

    git clone https://github.com/filosofer42/rivian-r2.git
    cd rivian-r2
    ./start.sh

Then open http://localhost:8722. The page walks you through signing in to Rivian, your
electricity price, any gas cars to compare with, and weather. Change any of it later
with the Settings button. To look around first with made-up data, run `./start.sh demo`.

## Docker, for a home server

In the downloaded `rivian-r2` folder:

    cp .env.example .env                # set your time zone
    docker compose up -d

Then open http://localhost:8722 on that machine. Your history, sign-in and settings live
in the `r2log-data` volume, so rebuilding or updating keeps them. Don't put that volume
on a network share: the database can be damaged there. A server that's always on is the
best place for this, because the car's history is only recorded while it runs.

**From other devices.** It's closed to them at first. In `.env`, set `R2LOG_LISTEN`,
`R2LOG_HOSTS` (the names or addresses you'll type) and `R2LOG_PASSWORD`, then run
`docker compose up -d` again. The browser asks for the password; any user name works.

- Don't forward the port to the internet. To reach it away from home, use a VPN such as
  Tailscale or WireGuard, and add that name or address to `R2LOG_HOSTS`.
- The password isn't encrypted over plain http, so a reverse proxy with https (Caddy,
  Traefik, Nginx Proxy Manager) is better. Leave `R2LOG_LISTEN` alone if the proxy runs on
  the same machine, put its name in `R2LOG_HOSTS`, and have it pass the original host name.
- If the proxy has its own login, `R2LOG_PASSWORD=none` turns this one off. Only do that
  when the proxy is the only way in.

**Moving from `start.sh`.** Stop it first, since only one copy should record the car. Then,
in the folder it ran from:

    docker compose create
    docker run --rm -u root -v r2log-data:/data -v "$PWD":/from:ro --entrypoint sh r2log \
      -c 'cd /from && cp -r data .secrets config.json /data/ && chown -R 1000:1000 /data'
    docker compose up -d

## Use

    ./start.sh                          # log, and serve http://localhost:8722
    ./start.sh demo                     # try the dashboard with made-up data
    .venv/bin/python probe.py           # report what the API returns
    .venv/bin/pip install -r requirements-dev.txt && .venv/bin/python -m pytest

## In the background

    ./start.sh background

This keeps logging without a window open, and starts again when you sign in (Linux and
WSL). To check on it or stop it:

    systemctl --user status r2log
    systemctl --user restart r2log      # after changing code
    systemctl --user disable --now r2log
    journalctl --user -u r2log -f

On Windows, logging stops when WSL does, so something has to keep WSL running, such as
a scheduled task at sign-in. If the dashboard says a login is needed, open Settings and
sign in again.

It records only while it's running. Your electricity price applies to charges at the
place saved as Home in the car.

A few settings are only in `config.json`, which setup creates (`config.example.json`
shows them all):

- `charging_efficiency`: the share of wall energy that reaches the battery, about 0.8 on
  a regular outlet and 0.9 on a 240-volt charger.
- `time_of_use`: your utility's time-of-use prices. The Charging tab compares them
  with standard rates; set `active` to true to price home charges with them. The
  prices below are made up:

      "time_of_use": {
        "name": "Example Power", "active": false,
        "peak": {"from": 18, "to": 22, "weekdays_only": true},
        "holidays": ["2027-01-01"],
        "seasons": [
          {"months": [6, 7, 8, 9], "on_peak": 0.35, "off_peak": 0.08, "standard": 0.14},
          {"months": [1, 2, 3, 4, 5, 10, 11, 12], "on_peak": 0.30, "off_peak": 0.07, "standard": 0.12}
        ]
      }
- `mileage_goal`: null, or for example
  `{"from": "2026-12-20", "to": "2029-12-20", "start_miles": 0, "miles": 36000}`.

## Privacy

- The page is only reachable from the computer it runs on, unless you open it as above.
  Your history stays there.
- Your Rivian password goes straight to Rivian and is never saved.
- Weather is off unless you turn it on. It sends each drive's date to open-meteo.com with
  either one area you choose or the drive's start, rounded to about 10 km.

## How it works

- `r2log/auth.py` signs in and `r2log/settings.py` saves the choices made in setup.

- `r2log/feed.py` subscribes to an allowlist of live topics. Others are left out
  on purpose: some carry phone keys, Wi-Fi names and destinations.
- `r2log/tracker.py` turns updates into samples, charges and drives.
- `r2log/stats.py` computes what the dashboard shows. Storage is metric.
- `web/` is the Vue dashboard. It has two looks, switched in the page: the R2 look
  (`Cabin.vue`, `cabin.css`, day and night screens) and the boring version (`App.vue`, `style.css`). The Real
  world, Driving, Charging and Car tabs are shared. `web/dist` is the built page, included so nobody needs Node.js to run
  this. To change the page, run the logger and `npm run dev`, then `npm run build`.

## Private files (ignored by git)

- `.secrets/session.json`: your Rivian login session. Treat it like a car key.
- `data/r2.db`: your history, including locations. Back this one up.

## Known limits

- The R2 reports its odometer in whole kilometers. Short drives use GPS distance
  when it agrees with the odometer.
- Efficiency is worked out from battery percentage, so it's only shown for drives
  of 5 km or more.

## License

MIT, see `LICENSE`. The Hanken Grotesk font in `web/public` is under the SIL Open
Font License, see `web/public/hanken-OFL.txt`.
