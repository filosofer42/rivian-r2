#!/usr/bin/env bash
# Installs what's needed the first time, then starts R2 log.
#   ./start.sh               log, and serve http://localhost:8722
#   ./start.sh demo          look around with made-up data
#   ./start.sh background    keep logging in the background (Linux and WSL)
set -euo pipefail
cd "$(dirname "$0")"

if [ ! -x .venv/bin/python ]; then
  python=""
  for p in python3.14 python3.13 python3.12 python3.11 python3; do
    if command -v "$p" >/dev/null && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then python=$p; break; fi
  done
  if [ -z "$python" ]; then
    echo "R2 log needs Python 3.11 or newer."
    echo "  Ubuntu or WSL:  sudo apt install python3.11 python3.11-venv"
    echo "  Mac:            brew install python@3.13"
    exit 1
  fi
  echo "Setting up. This takes about a minute, only the first time."
  if ! "$python" -m venv .venv; then
    rm -rf .venv
    echo "Python couldn't create its folder. On Ubuntu or WSL, run: sudo apt install $("$python" -c 'import sys; print("python%d.%d-venv" % sys.version_info[:2])')"
    exit 1
  fi
fi
if ! cmp -s requirements.txt .venv/installed.txt; then
  .venv/bin/python -m pip install --quiet --disable-pip-version-check -r requirements.txt
  cp requirements.txt .venv/installed.txt
fi

if [ "${1:-}" = background ]; then
  if ! systemctl --user show-environment >/dev/null 2>&1; then
    echo "Background mode needs systemd. Without it, run ./start.sh and leave the window open."
    exit 1
  fi
  units="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
  mkdir -p "$units"
  rm -f "$units/r2log.service"  # may be a link; never write through it
  cat > "$units/r2log.service" <<UNIT
[Unit]
Description=Rivian R2 data logger and dashboard
StartLimitIntervalSec=0

[Service]
WorkingDirectory=$PWD
ExecStart="$PWD/.venv/bin/python" -m r2log
Restart=always
RestartSec=30
UMask=0077

[Install]
WantedBy=default.target
UNIT
  systemctl --user daemon-reload
  systemctl --user enable r2log
  systemctl --user restart r2log
  echo "R2 log is running in the background: http://localhost:8722"
  echo "To stop it: systemctl --user disable --now r2log"
  exit 0
fi
exec .venv/bin/python -m r2log "$@"
