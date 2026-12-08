#!/usr/bin/env bash
set -euo pipefail

# Phase 1 installer for GEX_Heatmap (loopback-only services, SSH tunnel access).
# Safe to re-run: existing users, directories, venv, and config.json are preserved.

if [ "${EUID}" -ne 0 ]; then
  echo "ERROR: deploy/install.sh must be run as root (e.g. sudo bash deploy/install.sh)." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

OPT_ROOT="/opt/gex_heatmap"
APP_DIR="${OPT_ROOT}/app"
VENV_DIR="${OPT_ROOT}/venv"
WEB_DIR="${OPT_ROOT}/web"
VAR_DIR="/var/lib/gex_heatmap"
DATA_DIR="${VAR_DIR}/data"
HISTORY_DIR="${VAR_DIR}/history"
CONFIG_FILE="${VAR_DIR}/config.json"

OPEND_DIR="/opt/opend"
OPEND_BIN="${OPEND_DIR}/FutuOpenD"
OPEND_HOME="/var/lib/opend"

PYTHON_BIN="${PYTHON_BIN:-python3}"

log() {
  printf '[install] %s\n' "$*"
}

fail() {
  printf '[install] ERROR: %s\n' "$*" >&2
  exit 1
}

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  fail "Python interpreter not found: ${PYTHON_BIN}. Install python3 or set PYTHON_BIN."
fi

if ! command -v systemctl >/dev/null 2>&1; then
  fail "systemctl not found. This installer requires systemd."
fi

# 1. Create system users (no login shell).
if ! id -u gex >/dev/null 2>&1; then
  log "Creating system user: gex"
  useradd --system --no-create-home --home-dir "$VAR_DIR" --shell /usr/sbin/nologin --user-group gex
else
  log "System user gex already exists"
fi

if ! id -u opend >/dev/null 2>&1; then
  log "Creating system user: opend"
  useradd --system --create-home --home-dir "$OPEND_HOME" --shell /usr/sbin/nologin --user-group opend
else
  log "System user opend already exists"
fi

# 2. Create directories with explicit ownership and permissions.
install -d -m 0755 "$OPT_ROOT" "$WEB_DIR"
install -d -m 0750 -o gex -g gex "$VAR_DIR" "$DATA_DIR" "$HISTORY_DIR"
install -d -m 0700 -o opend -g opend "$OPEND_HOME"

# 3. Copy repository into /opt/gex_heatmap/app (skip if already running from there).
SRC_REAL="$(realpath "$REPO_DIR")"
DST_REAL="$(realpath -m "$APP_DIR")"
if [ "$SRC_REAL" != "$DST_REAL" ]; then
  log "Copying repository to ${APP_DIR}"
  TMP_APP="${OPT_ROOT}/app.staging.$$"
  rm -rf "$TMP_APP"
  mkdir -p "$TMP_APP"
  tar -C "$REPO_DIR" \
    --exclude='.git' \
    --exclude='.venv' \
    --exclude='__pycache__' \
    --exclude='*.pyc' \
    --exclude='web/data' \
    -cf - . | tar -C "$TMP_APP" -xf -
  rm -rf "$APP_DIR"
  mv "$TMP_APP" "$APP_DIR"
else
  log "Running from ${APP_DIR}; skipping repository copy"
fi

chmod 0755 "${APP_DIR}/deploy/install.sh" "${APP_DIR}/deploy/metrics.sh"

# 4. Create Python virtualenv and install package with OpenD client dependency.
PY_VER="$("$PYTHON_BIN" --version 2>&1 || true)"
log "Using ${PYTHON_BIN} (${PY_VER})"

if [ ! -x "${VENV_DIR}/bin/python" ]; then
  log "Creating virtualenv at ${VENV_DIR}"
  if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
    fail "Failed to create virtualenv with ${PYTHON_BIN}. On Ubuntu, run: apt-get update && apt-get install -y python3-venv"
  fi
else
  log "Virtualenv already exists at ${VENV_DIR}"
fi

VENV_PY_VER="$("${VENV_DIR}/bin/python" --version 2>&1 || true)"
log "Installing gex_heatmap[opend] into ${VENV_DIR} (${VENV_PY_VER})"
if ! "${VENV_DIR}/bin/pip" install --no-input "${APP_DIR}[opend]"; then
  cat >&2 <<EOF
[install] ERROR: pip install failed for ${APP_DIR}[opend] under ${VENV_PY_VER}.
  - If this Ubuntu release ships a very new Python version without prebuilt wheels
    for numpy, scipy, exchange_calendars, or futu-api, either install build tools
    (build-essential, python3-dev) or point PYTHON_BIN to a supported Python 3.11-3.13
    interpreter, remove ${VENV_DIR}, and re-run this script.
EOF
  exit 1
fi

# 5. Prepare static web root (/opt/gex_heatmap/web) with data -> /var/lib/gex_heatmap/data.
log "Updating static web root at ${WEB_DIR}"
for item in "${APP_DIR}/web"/*; do
  base="$(basename "$item")"
  if [ "$base" = "data" ]; then
    continue
  fi
  rm -rf "${WEB_DIR:?}/${base}"
  cp -a "$item" "${WEB_DIR}/${base}"
done
if [ -d "${WEB_DIR}/data" ] && [ ! -L "${WEB_DIR}/data" ]; then
  rm -rf "${WEB_DIR}/data"
fi
ln -sfn "$DATA_DIR" "${WEB_DIR}/data"

# 6. Write default config.json only if missing.
if [ ! -f "$CONFIG_FILE" ]; then
  log "Writing default config to ${CONFIG_FILE}"
  cat > "$CONFIG_FILE" <<'EOF'
{
  "symbols": ["US.SPY", "US.QQQ"]
}
EOF
  chown gex:gex "$CONFIG_FILE"
  chmod 0640 "$CONFIG_FILE"
else
  log "Keeping existing ${CONFIG_FILE}"
fi

# 7. Configure journald size cap.
log "Installing journald limit config"
install -d -m 0755 /etc/systemd/journald.conf.d
install -m 0644 "${APP_DIR}/deploy/systemd/journald-gex-heatmap.conf" \
  /etc/systemd/journald.conf.d/gex-heatmap.conf
systemctl restart systemd-journald

# 8. Install and enable systemd units (all bound to 127.0.0.1).
log "Installing systemd unit files"
for unit in \
  opend.service \
  gex-publish.service \
  gex-publish.timer \
  gex-web.service \
  gex-metrics.service \
  gex-metrics.timer; do
  install -m 0644 "${APP_DIR}/deploy/systemd/${unit}" "/etc/systemd/system/${unit}"
done

systemctl daemon-reload
systemctl enable --now gex-web.service gex-publish.timer gex-metrics.timer
systemctl restart gex-web.service

# 9. Check OpenD installation (never downloaded automatically; never handles credentials).
if [ -x "$OPEND_BIN" ]; then
  chown -R opend:opend "$OPEND_DIR"
  log "Found OpenD at ${OPEND_BIN}"
  if systemctl is-enabled --quiet opend.service 2>/dev/null; then
    log "opend.service is already enabled; restart it manually if you updated OpenD."
  else
    cat <<'EOF'
[install] OpenD binary is present, but opend.service was NOT started automatically.
  Complete interactive first login as user 'opend' (see deploy/README.md), then run:
    systemctl enable --now opend.service
EOF
  fi
else
  cat <<'EOF'
[install] NOTICE: OpenD not found at /opt/opend/FutuOpenD. Skipping opend.service.
  Download the official Ubuntu CLI package from Futu or moomoo, extract it to /opt/opend,
  verify <ip>127.0.0.1</ip> in FutuOpenD.xml, complete interactive first login,
  and then enable opend.service. See deploy/README.md for full steps.
EOF
fi

log "Installation complete. View the web UI via SSH tunnel:"
log "  ssh -L 8100:127.0.0.1:8100 <user>@<server>  ->  http://127.0.0.1:8100"
