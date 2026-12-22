#!/usr/bin/env bash
# ==============================================================================
# Lean Oracle Cloud VM deployment script for `nse-trader`
# - Installs isolated app under /opt/nse-trader (zero coupling to other apps)
# - Syncs only a lean rolling 450-day window (~7-8 MB SQLite DB) from Yahoo Finance
# - Runs ONCE per weekday at 10:15 UTC (3:45 PM IST) via systemd oneshot timer
# - Uses 0 MB RAM while idle; capped at Nice=10 and MemoryMax=300M during runs
# ==============================================================================
set -euo pipefail

APP_DIR="${NSE_APP_DIR:-/opt/nse-trader}"
REPO_DIR="${APP_DIR}/repo"
DATA_DIR="${APP_DIR}/data"
DB_PATH="${DATA_DIR}/nse_trader.db"
RUN_USER="${NSE_RUN_USER:-${SUDO_USER:-$(whoami)}}"
PYTHON_VERSION="${NSE_PYTHON:-3.11}"
STRATEGY="${NSE_STRATEGY:-hv_trend}"
CAPITAL="${NSE_CAPITAL:-50000}"
MAX_POSITIONS="${NSE_MAX_POSITIONS:-3}"
ROLLING_DAYS="${NSE_ROLLING_DAYS:-450}"
AUTO_FILL="${NSE_AUTO_FILL:-true}"
INITIAL_SYNC=true

while [[ $# -gt 0 ]]; do
    case "$1" in
        --strategy)
            STRATEGY="$2"
            shift 2
            ;;
        --capital)
            CAPITAL="$2"
            shift 2
            ;;
        --max-positions)
            MAX_POSITIONS="$2"
            shift 2
            ;;
        --rolling-days)
            ROLLING_DAYS="$2"
            shift 2
            ;;
        --auto-fill)
            AUTO_FILL=true
            shift
            ;;
        --no-auto-fill)
            AUTO_FILL=false
            shift
            ;;
        --skip-initial-sync)
            INITIAL_SYNC=false
            shift
            ;;
        *)
            echo "ERROR: Unknown argument: $1" >&2
            exit 2
            ;;
    esac
done

run_as_user() {
    if [[ "$(id -u)" -eq 0 ]]; then
        sudo -H -u "${RUN_USER}" "$@"
    elif [[ "$(whoami)" == "${RUN_USER}" ]]; then
        "$@"
    else
        sudo -H -u "${RUN_USER}" "$@"
    fi
}

RUN_HOME="$(getent passwd "${RUN_USER}" | cut -d: -f6)"
UV_BIN=""
if command -v uv >/dev/null 2>&1; then
    UV_BIN="$(command -v uv)"
elif [[ -x "${RUN_HOME}/.local/bin/uv" ]]; then
    UV_BIN="${RUN_HOME}/.local/bin/uv"
elif [[ -x "/usr/local/bin/uv" ]]; then
    UV_BIN="/usr/local/bin/uv"
else
    echo "ERROR: 'uv' not found on PATH or at ${RUN_HOME}/.local/bin/uv." >&2
    exit 1
fi

echo "======================================================================"
echo "  Deploying lean nse-trader on Oracle Cloud VM"
echo "  App Dir      : ${APP_DIR}"
echo "  Strategy     : ${STRATEGY} (INR ${CAPITAL}, ${MAX_POSITIONS} slots)"
echo "  Rolling DB   : ${ROLLING_DAYS} days (${DB_PATH})"
echo "  Schedule     : Mon-Fri 10:15 UTC (3:45 PM IST)"
echo "======================================================================"

echo "[1/4] Preparing isolated directories..."
sudo mkdir -p "${APP_DIR}" "${REPO_DIR}" "${DATA_DIR}"
sudo chown -R "${RUN_USER}:${RUN_USER}" "${APP_DIR}"

echo "[2/4] Installing lean runtime package into ${APP_DIR}/.venv via uv..."
if [[ ! -x "${APP_DIR}/.venv/bin/python" ]]; then
    run_as_user "${UV_BIN}" venv "${APP_DIR}/.venv" --python "${PYTHON_VERSION}"
fi
run_as_user "${UV_BIN}" pip install --python "${APP_DIR}/.venv/bin/python" -e "${REPO_DIR}"

echo "[3/4] Writing daily post-close & 30-min intraday watch runners and systemd timers..."
cat > "${APP_DIR}/run_daily.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
NSE_BIN="${APP_DIR}/.venv/bin/nse"
DB_PATH="${DB_PATH}"
LOG_FILE="${DATA_DIR}/last_scan.txt"

{
    echo "=== nse-trader daily run: \$(date -u '+%Y-%m-%dT%H:%M:%SZ') ==="
    "\${NSE_BIN}" sync --db "\${DB_PATH}" --rolling-days ${ROLLING_DAYS} --batch-size 20
    echo ""
    "\${NSE_BIN}" scan --db "\${DB_PATH}" --strategy "${STRATEGY}" --capital ${CAPITAL} --max-positions ${MAX_POSITIONS}
    echo ""
    "\${NSE_BIN}" paper status --db "\${DB_PATH}" --capital ${CAPITAL}
} | tee "\${LOG_FILE}"
EOF
chmod +x "${APP_DIR}/run_daily.sh"
chown "${RUN_USER}:${RUN_USER}" "${APP_DIR}/run_daily.sh"

AUTO_FILL_ARG=""
if [[ "${AUTO_FILL}" == "true" ]]; then
    AUTO_FILL_ARG="--auto-fill"
fi

cat > "${APP_DIR}/run_watch.sh" <<EOF
#!/usr/bin/env bash
set -euo pipefail
NSE_BIN="${APP_DIR}/.venv/bin/nse"
DB_PATH="${DB_PATH}"
LOG_FILE="${DATA_DIR}/last_watch.txt"

{
    echo "=== nse-trader 30m watch: \$(date -u '+%Y-%m-%dT%H:%M:%SZ') ==="
    "\${NSE_BIN}" watch --db "\${DB_PATH}" --strategy "${STRATEGY}" --capital ${CAPITAL} ${AUTO_FILL_ARG}
} | tee "\${LOG_FILE}"
EOF
chmod +x "${APP_DIR}/run_watch.sh"
chown "${RUN_USER}:${RUN_USER}" "${APP_DIR}/run_watch.sh"

sudo tee /etc/systemd/system/nse-trader-daily.service >/dev/null <<EOF
[Unit]
Description=nse-trader Daily Post-Close NSE Sync & Paper Scanner
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=${RUN_USER}
Group=${RUN_USER}
WorkingDirectory=${APP_DIR}
EnvironmentFile=-${APP_DIR}/.env
Environment="PYTHONUNBUFFERED=1"
Environment="PYTHONIOENCODING=utf-8"
Nice=10
IOSchedulingClass=idle
MemoryMax=300M
TimeoutStartSec=300
ExecStart=${APP_DIR}/run_daily.sh
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/nse-trader-daily.timer >/dev/null <<'EOF'
[Unit]
Description=Run nse-trader Daily Post-Close Scan (Mon-Fri 10:15 UTC / 3:45 PM IST)

[Timer]
OnCalendar=Mon..Fri *-*-* 10:15:00 UTC
Persistent=true
RandomizedDelaySec=60
Unit=nse-trader-daily.service

[Install]
WantedBy=timers.target
EOF

sudo tee /etc/systemd/system/nse-trader-watch.service >/dev/null <<EOF
[Unit]
Description=nse-trader 30-Min Intraday Stop-Loss & Auto-Paper Watcher
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User=${RUN_USER}
Group=${RUN_USER}
WorkingDirectory=${APP_DIR}
EnvironmentFile=-${APP_DIR}/.env
Environment="PYTHONUNBUFFERED=1"
Environment="PYTHONIOENCODING=utf-8"
Nice=10
IOSchedulingClass=idle
MemoryMax=200M
TimeoutStartSec=90
ExecStart=${APP_DIR}/run_watch.sh
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

sudo tee /etc/systemd/system/nse-trader-watch.timer >/dev/null <<'EOF'
[Unit]
Description=Run nse-trader 30-Min Stop & Trailing-Stop Watch (Mon-Fri 9:30 AM - 3:30 PM IST)

[Timer]
OnCalendar=Mon..Fri *-*-* 04,05,06,07,08,09:00,30:00 UTC
OnCalendar=Mon..Fri *-*-* 10:00:00 UTC
Persistent=false
RandomizedDelaySec=15
Unit=nse-trader-watch.service

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now nse-trader-daily.timer nse-trader-watch.timer

if [[ "${INITIAL_SYNC}" == "true" ]]; then
    echo "[4/4] Running initial lean ${ROLLING_DAYS}-day sync & dry-run scan..."
    run_as_user "${APP_DIR}/.venv/bin/nse" sync --db "${DB_PATH}" --rolling-days "${ROLLING_DAYS}" --batch-size 20
    run_as_user "${APP_DIR}/.venv/bin/nse" scan --db "${DB_PATH}" --strategy "${STRATEGY}" --capital "${CAPITAL}" --max-positions "${MAX_POSITIONS}" --dry-run
    du -h "${DB_PATH}"
else
    echo "[4/4] Skipped initial sync (--skip-initial-sync)."
fi

echo "======================================================================"
echo "  nse-trader deployment complete!"
sudo systemctl list-timers --no-pager 'nse-trader-*.timer'
echo "======================================================================"
