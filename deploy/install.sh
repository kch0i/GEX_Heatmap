#!/usr/bin/env bash
set -euo pipefail
umask 022

# Phase 2 installer for GEX_Heatmap:
#   - Loopback-only OpenD (127.0.0.1:11111), publish service, API server (127.0.0.1:8101)
#   - Caddy reverse proxy + static viewer with site-wide Basic Auth on 127.0.0.1:8080
#     and Unix-socket admin API (/run/caddy/admin.sock, 0700 caddy:caddy)
#   - gex-heatmap-passwd CLI in /usr/local/bin/
#   - cloudflared (official Cloudflare APT repo) using remotely-managed tunnel token
# Safe to re-run: existing verified users, healthy venv, config.json, server.env,
# Basic Auth users, custom shared Caddyfile, OpenD env/drop-ins, and cloudflared token
# are preserved.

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
GEX_HOME="${VAR_DIR}/home"
DATA_DIR="${VAR_DIR}/data"
HISTORY_DIR="${VAR_DIR}/history"
CONFIG_FILE="${VAR_DIR}/config.json"

ETC_GEX_DIR="/etc/gex_heatmap"
SERVER_ENV_FILE="${ETC_GEX_DIR}/server.env"

CADDY_DIR="/etc/caddy"
CADDY_MAIN="${CADDY_DIR}/Caddyfile"
CADDY_SITES_DIR="${CADDY_DIR}/sites"
CADDY_SITE_FILE="${CADDY_SITES_DIR}/gex_heatmap.caddy"
CADDY_AUTH_DIR="${CADDY_DIR}/auth"
CADDY_AUTH_FILE="${CADDY_AUTH_DIR}/gex_heatmap.users"
CADDY_DROPIN_DIR="/etc/systemd/system/caddy.service.d"
CADDY_DROPIN_FILE="${CADDY_DROPIN_DIR}/gex-heatmap.conf"

OPEND_DIR="/opt/opend"
OPEND_BIN="${OPEND_DIR}/FutuOpenD"
OPEND_CFG="${OPEND_DIR}/FutuOpenD.xml"
OPEND_HOME="/var/lib/opend"
OPEND_ENV="/etc/opend/opend.env"

CLOUDFLARED_BIN="/usr/bin/cloudflared"
CLOUDFLARED_TOKEN="/etc/cloudflared/token"
CLOUDFLARE_KEYRING="/usr/share/keyrings/cloudflare-main.gpg"
CLOUDFLARE_APT_LIST="/etc/apt/sources.list.d/cloudflared.list"

POLICY_RC="/usr/sbin/policy-rc.d"
POLICY_RC_ACTIVE=0
POLICY_RC_BACKUP=""

PYTHON_BIN="${PYTHON_BIN:-python3}"

TMP_APP=""
TMP_WEB=""
TMP_CADDY=""

restore_policy_rc() {
  if [ "$POLICY_RC_ACTIVE" -eq 1 ]; then
    if [ -n "$POLICY_RC_BACKUP" ] && [ -e "$POLICY_RC_BACKUP" ]; then
      mv -f "$POLICY_RC_BACKUP" "$POLICY_RC"
      POLICY_RC_BACKUP=""
    else
      rm -f "$POLICY_RC"
    fi
    POLICY_RC_ACTIVE=0
  fi
}

cleanup() {
  restore_policy_rc
  if [ -n "$TMP_APP" ]; then
    rm -rf "$TMP_APP"
  fi
  if [ -n "$TMP_WEB" ]; then
    rm -rf "$TMP_WEB"
  fi
  if [ -n "$TMP_CADDY" ]; then
    rm -rf "$TMP_CADDY"
  fi
}
trap cleanup EXIT

log() {
  printf '[install] %s\n' "$*"
}

fail() {
  printf '[install] ERROR: %s\n' "$*" >&2
  exit 1
}

ensure_service_user() {
  local user="$1"
  local expected_home="$2"

  if ! id -u "$user" >/dev/null 2>&1; then
    log "Creating system user: ${user} (home=${expected_home})"
    useradd --system --no-create-home --home-dir "$expected_home" \
      --shell /usr/sbin/nologin --user-group "$user"
    return
  fi

  local passwd_entry primary_group actual_home actual_shell
  passwd_entry="$(getent passwd "$user" || true)"
  if [ -z "$passwd_entry" ]; then
    fail "Could not read passwd entry for existing user: ${user}"
  fi
  primary_group="$(id -gn "$user")"
  actual_home="$(printf '%s' "$passwd_entry" | cut -d: -f6)"
  actual_shell="$(printf '%s' "$passwd_entry" | cut -d: -f7)"

  if [ "$primary_group" != "$user" ]; then
    fail "Existing user '${user}' has primary group '${primary_group}', expected '${user}'."
  fi
  if [ "$actual_home" != "$expected_home" ]; then
    fail "Existing user '${user}' has HOME '${actual_home}', expected '${expected_home}'. Fix with: usermod -d ${expected_home} ${user}"
  fi
  case "$actual_shell" in
    /usr/sbin/nologin|/sbin/nologin|/bin/false|/usr/bin/false) ;;
    *)
      fail "Existing user '${user}' has login shell '${actual_shell}'; refusing to reuse an interactive account."
      ;;
  esac
  log "Verified existing system user: ${user} (group=${primary_group}, home=${actual_home}, shell=${actual_shell})"
}

is_replaceable_caddyfile() {
  local file="$1"
  # Missing file -> safe to write managed Caddyfile.
  if [ ! -f "$file" ]; then
    return 0
  fi
  # Managed by GEX_Heatmap (current or previous phase-2 revision).
  if grep -Fq "# Managed by GEX_Heatmap" "$file"; then
    return 0
  fi
  # Previous phase-2 managed Caddyfile (before marker comment was added).
  if grep -Fq "auto_https off" "$file" && \
     grep -Fq "admin 127.0.0.1:2019" "$file" && \
     grep -Fq "import /etc/caddy/sites/*.caddy" "$file" && \
     [ "$(grep -Evc '^[[:space:]]*(#|$)' "$file")" -le 6 ]; then
    return 0
  fi
  # Ubuntu 26.04 package default Caddyfile (:80 serving /usr/share/caddy).
  if grep -Fq "root * /usr/share/caddy" "$file" && grep -Eq '^[[:space:]]*:80[[:space:]]*\{' "$file" && \
     ! grep -Fq "import /etc/caddy/sites/*.caddy" "$file"; then
    return 0
  fi
  return 1
}

install_caddy_without_autostart() {
  # Prevent Debian/Ubuntu postinst from starting caddy on :80 before our loopback
  # Caddyfile is in place, while preserving any pre-existing host policy-rc.d.
  if [ -e "$POLICY_RC" ]; then
    POLICY_RC_BACKUP="$(mktemp /tmp/gex-policy-rc.bak.XXXXXX)"
    cp -a "$POLICY_RC" "$POLICY_RC_BACKUP"
    cat > "$POLICY_RC" <<EOF
#!/bin/sh
case "\$1" in
  caddy|caddy.service) exit 101 ;;
esac
exec "${POLICY_RC_BACKUP}" "\$@"
EOF
  else
    cat > "$POLICY_RC" <<'EOF'
#!/bin/sh
case "$1" in
  caddy|caddy.service) exit 101 ;;
esac
exit 0
EOF
  fi
  chmod 0755 "$POLICY_RC"
  POLICY_RC_ACTIVE=1

  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y caddy

  restore_policy_rc
}

if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  fail "Python interpreter not found: ${PYTHON_BIN}. Install python3 or set PYTHON_BIN."
fi

if ! command -v systemctl >/dev/null 2>&1; then
  fail "systemctl not found. This installer requires systemd."
fi

if ! command -v ss >/dev/null 2>&1; then
  fail "ss (iproute2) not found; required to verify loopback service binding."
fi

if ! command -v apt-get >/dev/null 2>&1; then
  fail "apt-get not found. This installer targets Ubuntu with APT."
fi

# 1. Create or verify dedicated system users (no login shell, fixed HOME).
ensure_service_user gex "$GEX_HOME"
ensure_service_user opend "$OPEND_HOME"

# 2. Create runtime directories with explicit ownership and permissions.
install -d -m 0755 "$OPT_ROOT"
install -d -m 0750 -o gex -g gex "$VAR_DIR" "$DATA_DIR" "$HISTORY_DIR"
install -d -m 0700 -o gex -g gex "$GEX_HOME"
install -d -m 0700 -o opend -g opend "$OPEND_HOME"
install -d -m 0750 -o root -g gex "$ETC_GEX_DIR"

# 3. Stage only whitelisted release files with root:root ownership and safe permissions.
SRC_REAL="$(realpath "$REPO_DIR")"
DST_REAL="$(realpath -m "$APP_DIR")"
INSTALL_SRC="$APP_DIR"

if [ "$SRC_REAL" != "$DST_REAL" ]; then
  log "Staging release files from ${REPO_DIR}"
  TMP_APP="${OPT_ROOT}/app.staging.$$"
  rm -rf "$TMP_APP"
  mkdir -p "$TMP_APP"

  if [ -e "${REPO_DIR}/.git" ] && command -v git >/dev/null 2>&1; then
    # Only copy git-tracked release files so untracked local files (e.g. .env) are never copied.
    # Pass safe.directory so running under sudo on a non-root checkout does not fail.
    git -c "safe.directory=${REPO_DIR}" -C "$REPO_DIR" ls-files -z -- \
      pyproject.toml README.md LICENSE src web deploy | \
      tar -C "$REPO_DIR" --exclude='web/data' --exclude='web/data/*' \
        --null --files-from=- -cf - | \
      tar --no-same-owner --no-same-permissions -C "$TMP_APP" -xf -
  else
    release_items=()
    for candidate in pyproject.toml README.md LICENSE src web deploy; do
      if [ -e "${REPO_DIR}/${candidate}" ]; then
        release_items+=("$candidate")
      fi
    done
    if [ "${#release_items[@]}" -eq 0 ]; then
      fail "No release files found in ${REPO_DIR}."
    fi
    tar -C "$REPO_DIR" \
      --exclude='.*' \
      --exclude='__pycache__' \
      --exclude='*.pyc' \
      --exclude='web/data' \
      --exclude='web/data/*' \
      -cf - "${release_items[@]}" | \
      tar --no-same-owner --no-same-permissions -C "$TMP_APP" -xf -
  fi

  chown -R root:root "$TMP_APP"
  chmod -R u=rwX,go=rX,go-w "$TMP_APP"
  chmod 0755 \
    "${TMP_APP}/deploy/install.sh" \
    "${TMP_APP}/deploy/metrics.sh" \
    "${TMP_APP}/deploy/check-opend-config.sh" \
    "${TMP_APP}/deploy/run-server.sh" \
    "${TMP_APP}/deploy/gex-heatmap-passwd"
  INSTALL_SRC="$TMP_APP"
else
  log "Running from ${APP_DIR}; normalizing ownership and permissions"
  chown -R root:root "$APP_DIR"
  chmod -R u=rwX,go=rX,go-w "$APP_DIR"
  chmod 0755 \
    "${APP_DIR}/deploy/install.sh" \
    "${APP_DIR}/deploy/metrics.sh" \
    "${APP_DIR}/deploy/check-opend-config.sh" \
    "${APP_DIR}/deploy/run-server.sh" \
    "${APP_DIR}/deploy/gex-heatmap-passwd"
fi

# 4. Create (or repair) Python virtualenv and install package with [opend] dependency.
PY_VER="$("$PYTHON_BIN" --version 2>&1 || true)"
log "Using ${PYTHON_BIN} (${PY_VER})"

venv_healthy=0
if [ -x "${VENV_DIR}/bin/python" ] && "${VENV_DIR}/bin/python" -m pip --version >/dev/null 2>&1; then
  venv_healthy=1
fi

if [ "$venv_healthy" -eq 0 ]; then
  if [ -e "$VENV_DIR" ]; then
    log "Existing virtualenv at ${VENV_DIR} is incomplete (python or pip unusable); rebuilding"
    rm -rf "$VENV_DIR"
  else
    log "Creating virtualenv at ${VENV_DIR}"
  fi
  if ! "$PYTHON_BIN" -m venv "$VENV_DIR"; then
    fail "Failed to create virtualenv with ${PYTHON_BIN}. On Ubuntu, run: apt-get update && apt-get install -y python3-venv"
  fi
else
  log "Reusing healthy virtualenv at ${VENV_DIR}"
fi

VENV_PY_VER="$("${VENV_DIR}/bin/python" --version 2>&1 || true)"
log "Installing gex_heatmap[opend] into ${VENV_DIR} (${VENV_PY_VER})"
if ! "${VENV_DIR}/bin/python" -m pip install --no-input "${INSTALL_SRC}[opend]"; then
  cat >&2 <<EOF
[install] ERROR: pip install failed for ${INSTALL_SRC}[opend] under ${VENV_PY_VER}.
  - If this Ubuntu release ships a very new Python version without prebuilt wheels
    for numpy, scipy, exchange_calendars, or futu-api, either install build tools
    (build-essential, python3-dev) or remove ${VENV_DIR} and re-run with a supported
    Python 3.11-3.13 interpreter via PYTHON_BIN=/usr/bin/python3.12.
EOF
  exit 1
fi

chown -R root:root "$VENV_DIR"
chmod -R u=rwX,go=rX,go-w "$VENV_DIR"

# 5. Verify both gex_heatmap.publish and gex_heatmap.server entry points before switching app.
log "Verifying gex_heatmap.publish and gex_heatmap.server CLI entry points"
if ! "${VENV_DIR}/bin/python" -m gex_heatmap.publish --help >/dev/null 2>&1; then
  fail "Module gex_heatmap.publish is missing or broken in ${VENV_DIR}. Ensure you are installing a revision that includes the publish module."
fi
if ! "${VENV_DIR}/bin/python" -m gex_heatmap.server --help >/dev/null 2>&1; then
  fail "Module gex_heatmap.server is missing or broken in ${VENV_DIR}. Ensure you are installing a revision that includes the backend server module."
fi

# Switch staged app into /opt/gex_heatmap/app only after install and verification succeed.
if [ -n "$TMP_APP" ]; then
  rm -rf "$APP_DIR"
  mv "$TMP_APP" "$APP_DIR"
  TMP_APP=""
fi

# 6. Prepare static web root (/opt/gex_heatmap/web) owned by root:root with data symlink.
log "Updating static web root at ${WEB_DIR}"
TMP_WEB="${OPT_ROOT}/web.staging.$$"
rm -rf "$TMP_WEB"
mkdir -p "$TMP_WEB"
for item in "${APP_DIR}/web"/*; do
  base="$(basename "$item")"
  if [ "$base" = "data" ]; then
    continue
  fi
  cp -R --no-preserve=ownership,mode "$item" "${TMP_WEB}/${base}"
done
chown -R root:root "$TMP_WEB"
chmod -R u=rwX,go=rX,go-w "$TMP_WEB"
ln -sfn "$DATA_DIR" "${TMP_WEB}/data"
rm -rf "$WEB_DIR"
mv "$TMP_WEB" "$WEB_DIR"
TMP_WEB=""

# 7. Write default config.json and server.env only if missing.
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

if [ ! -f "$SERVER_ENV_FILE" ]; then
  log "Writing default backend env to ${SERVER_ENV_FILE}"
  cat > "$SERVER_ENV_FILE" <<'EOF'
# Space- or comma-separated allowed Origin values for PUT /api/config.
# Add your public site origin (e.g. https://gex.example.com) when enabling Cloudflare Tunnel.
GEX_ALLOWED_ORIGINS="http://127.0.0.1:8080"
EOF
  chown root:gex "$SERVER_ENV_FILE"
  chmod 0640 "$SERVER_ENV_FILE"
else
  log "Keeping existing ${SERVER_ENV_FILE}"
fi

# 8. Install gex-heatmap-passwd CLI to /usr/local/bin/.
log "Installing /usr/local/bin/gex-heatmap-passwd"
install -m 0755 -o root -g root "${APP_DIR}/deploy/gex-heatmap-passwd" /usr/local/bin/gex-heatmap-passwd

# 9. Configure journald size cap.
log "Installing journald limit config"
install -d -m 0755 /etc/systemd/journald.conf.d
install -m 0644 "${APP_DIR}/deploy/systemd/journald-gex-heatmap.conf" \
  /etc/systemd/journald.conf.d/gex-heatmap.conf
systemctl restart systemd-journald
install -m 0644 "${APP_DIR}/deploy/systemd/tmpfiles-opend-logs.conf" /etc/tmpfiles.d/opend-logs.conf

# 10. Install Caddy from Ubuntu official repository (without auto-starting on :80).
if ! command -v caddy >/dev/null 2>&1; then
  log "Installing caddy from Ubuntu official repository (auto-start suppressed until loopback config is ready)"
  install_caddy_without_autostart
else
  log "caddy is already installed ($(caddy version 2>/dev/null || echo unknown))"
fi

if ! id -u caddy >/dev/null 2>&1; then
  fail "Expected system user 'caddy' after installing caddy package."
fi

# Allow caddy to read /var/lib/gex_heatmap/data (0750 gex:gex) without loosening world permissions.
usermod -aG gex caddy

install -d -m 0755 -o root -g root "$CADDY_SITES_DIR"
install -d -m 0750 -o root -g caddy "$CADDY_AUTH_DIR"
if [ -f "$CADDY_AUTH_FILE" ] && [ ! -s "$CADDY_AUTH_FILE" ]; then
  # Remove empty file so Caddy's glob import resolves to an empty basicauth block (401 for all).
  rm -f "$CADDY_AUTH_FILE"
fi
if [ ! -f "$CADDY_AUTH_FILE" ]; then
  log "No Basic Auth account configured yet at ${CADDY_AUTH_FILE} (Caddy denies all requests with 401 until gex-heatmap-passwd is run)"
else
  log "Keeping existing Basic Auth users file at ${CADDY_AUTH_FILE}"
fi

# Stage and validate Caddy configuration BEFORE modifying /etc/caddy/ on disk.
TMP_CADDY="$(mktemp -d)"
mkdir -p "${TMP_CADDY}/sites"
if [ -d "$CADDY_SITES_DIR" ]; then
  for existing_site in "${CADDY_SITES_DIR}"/*.caddy; do
    [ -e "$existing_site" ] || continue
    if [ "$(basename "$existing_site")" = "gex_heatmap.caddy" ]; then
      continue
    fi
    cp "$existing_site" "${TMP_CADDY}/sites/"
  done
fi
cp "${APP_DIR}/deploy/caddy/gex_heatmap.caddy" "${TMP_CADDY}/sites/gex_heatmap.caddy"

replace_main_caddyfile=0
if is_replaceable_caddyfile "$CADDY_MAIN"; then
  replace_main_caddyfile=1
  sed "s|import /etc/caddy/sites/\*\.caddy|import ${TMP_CADDY}/sites/*.caddy|g" \
    "${APP_DIR}/deploy/caddy/Caddyfile" > "${TMP_CADDY}/Caddyfile"
else
  log "Preserving existing custom ${CADDY_MAIN}"
  if ! grep -Fq "import /etc/caddy/sites/*.caddy" "$CADDY_MAIN"; then
    fail "Existing custom ${CADDY_MAIN} does not include 'import /etc/caddy/sites/*.caddy'. Add that line (and a Unix-socket admin directive) before re-running."
  fi
  sed "s|import /etc/caddy/sites/\*\.caddy|import ${TMP_CADDY}/sites/*.caddy|g" \
    "$CADDY_MAIN" > "${TMP_CADDY}/Caddyfile"
fi

log "Validating staged Caddy configuration before writing to ${CADDY_DIR}"
if ! caddy validate --config "${TMP_CADDY}/Caddyfile" --adapter caddyfile >/dev/null; then
  fail "Staged Caddy configuration failed validation; existing files under ${CADDY_DIR} were not modified."
fi

if [ "$replace_main_caddyfile" -eq 1 ]; then
  install -m 0644 -o root -g root "${APP_DIR}/deploy/caddy/Caddyfile" "$CADDY_MAIN"
fi
install -m 0644 -o root -g root "${APP_DIR}/deploy/caddy/gex_heatmap.caddy" "$CADDY_SITE_FILE"
rm -rf "$TMP_CADDY"
TMP_CADDY=""

caddy validate --config "$CADDY_MAIN" --adapter caddyfile >/dev/null

# Install Caddy systemd drop-in for private 0700 /run/caddy admin socket directory.
install -d -m 0755 -o root -g root "$CADDY_DROPIN_DIR"
install -m 0644 -o root -g root "${APP_DIR}/deploy/systemd/caddy-gex-heatmap.conf" "$CADDY_DROPIN_FILE"

# 11. Install cloudflared from Cloudflare official APT repository and verify required flags.
if [ ! -x "$CLOUDFLARED_BIN" ]; then
  log "Installing cloudflared from Cloudflare official APT repository"
  if ! command -v curl >/dev/null 2>&1; then
    apt-get update
    DEBIAN_FRONTEND=noninteractive apt-get install -y curl ca-certificates
  fi
  install -d -m 0755 /usr/share/keyrings
  curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o "$CLOUDFLARE_KEYRING"
  chmod 0644 "$CLOUDFLARE_KEYRING"
  printf 'deb [signed-by=%s] https://pkg.cloudflare.com/cloudflared any main\n' "$CLOUDFLARE_KEYRING" \
    > "$CLOUDFLARE_APT_LIST"
  chmod 0644 "$CLOUDFLARE_APT_LIST"
  apt-get update
  DEBIAN_FRONTEND=noninteractive apt-get install -y cloudflared
else
  log "cloudflared is already installed at ${CLOUDFLARED_BIN} ($("$CLOUDFLARED_BIN" --version 2>/dev/null || echo unknown))"
fi

if [ ! -x "$CLOUDFLARED_BIN" ]; then
  fail "Expected executable ${CLOUDFLARED_BIN} after installing cloudflared."
fi
if ! "$CLOUDFLARED_BIN" tunnel --help 2>&1 | grep -F -- "--metrics" >/dev/null; then
  fail "${CLOUDFLARED_BIN} does not support --metrics; upgrade cloudflared from the official Cloudflare APT repository."
fi
if ! "$CLOUDFLARED_BIN" tunnel run --help 2>&1 | grep -F -- "--token-file" >/dev/null; then
  fail "${CLOUDFLARED_BIN} does not support --token-file; upgrade cloudflared from the official Cloudflare APT repository."
fi

# 12. Install phase-2 systemd units (keep any pre-existing opend.service.d/ drop-ins
#     and defer removing deprecated gex-web.service until new endpoints pass readiness checks).
if [ -f /etc/systemd/system/gex-publish.timer ] || systemctl is-active --quiet gex-publish.timer 2>/dev/null || systemctl is-enabled --quiet gex-publish.timer 2>/dev/null; then
  log "Retiring gex-publish.timer"
  systemctl disable --now gex-publish.timer
  rm -f /etc/systemd/system/gex-publish.timer
fi

log "Installing systemd unit files"
for unit in \
  opend.service \
  gex-publish.service \
  gex-server.service \
  gex-metrics.service \
  gex-metrics.timer \
  cloudflared.service; do
  install -m 0644 "${APP_DIR}/deploy/systemd/${unit}" "/etc/systemd/system/${unit}"
done

systemctl daemon-reload
systemctl enable --now gex-server.service gex-metrics.timer
systemctl enable gex-publish.service
systemctl restart gex-server.service gex-publish.service

# Explicitly restart caddy so it picks up the 'gex' supplementary group and /run/caddy drop-in.
systemctl enable caddy.service
systemctl restart caddy.service

# 13. Bounded readiness check for gex-server.service on 127.0.0.1:8101.
log "Waiting for gex-server.service on 127.0.0.1:8101"
server_ready=0
for _ in $(seq 1 20); do
  if systemctl is-active --quiet gex-server.service; then
    srv_pid="$(systemctl show -p MainPID --value gex-server.service 2>/dev/null || echo 0)"
    if [[ "$srv_pid" =~ ^[0-9]+$ ]] && [ "$srv_pid" -gt 0 ]; then
      ss_line="$(ss -H -tlnp 'sport = :8101' 2>/dev/null | grep -F "127.0.0.1:8101" | grep -F "pid=${srv_pid}," || true)"
      if [ -n "$ss_line" ]; then
        if /usr/bin/python3 -c 'import urllib.request; r = urllib.request.urlopen("http://127.0.0.1:8101/api/health", timeout=2); raise SystemExit(0 if r.status == 200 else 1)' >/dev/null 2>&1; then
          server_ready=1
          break
        fi
      fi
    fi
  fi
  sleep 0.5
done

if [ "$server_ready" -ne 1 ]; then
  fail "gex-server.service failed readiness check on 127.0.0.1:8101. Check: journalctl -u gex-server.service -n 50 --no-pager"
fi

# 14. Bounded readiness check for caddy.service on 127.0.0.1:8080:
#     - MainPID listens on 127.0.0.1:8080
#     - Unauthenticated GET / returns 401
#     - Running caddy process holds the 'gex' supplementary GID and can read DATA_DIR
log "Waiting for caddy.service on 127.0.0.1:8080"
gex_gid="$(getent group gex | cut -d: -f3)"
caddy_ready=0
caddy_pid=0
for _ in $(seq 1 20); do
  if systemctl is-active --quiet caddy.service; then
    caddy_pid="$(systemctl show -p MainPID --value caddy.service 2>/dev/null || echo 0)"
    if [[ "$caddy_pid" =~ ^[0-9]+$ ]] && [ "$caddy_pid" -gt 0 ]; then
      ss_line="$(ss -H -tlnp 'sport = :8080' 2>/dev/null | grep -F "127.0.0.1:8080" | grep -F "pid=${caddy_pid}," || true)"
      if [ -n "$ss_line" ]; then
        if /usr/bin/python3 -c 'import urllib.error, urllib.request
try:
    urllib.request.urlopen("http://127.0.0.1:8080/", timeout=2)
    raise SystemExit(1)
except urllib.error.HTTPError as e:
    raise SystemExit(0 if e.code == 401 else 1)
' >/dev/null 2>&1; then
          caddy_ready=1
          break
        fi
      fi
    fi
  fi
  sleep 0.5
done

if [ "$caddy_ready" -ne 1 ]; then
  fail "caddy.service failed readiness/auth check on 127.0.0.1:8080 (expected HTTP 401 without credentials). Check: journalctl -u caddy.service -n 50 --no-pager"
fi

if ! awk -v gid="$gex_gid" '/^Groups:/ { for (i = 2; i <= NF; i++) if ($i == gid) found = 1 } END { exit !found }' "/proc/${caddy_pid}/status" 2>/dev/null; then
  fail "Running caddy.service (pid=${caddy_pid}) does not have supplementary group 'gex' (gid=${gex_gid})."
fi
if ! runuser -u caddy -- bash -c '[ -r "$1" ] && [ -x "$1" ]' _ "$DATA_DIR"; then  # bash builtin: uutils test ignores supplementary groups
  fail "User 'caddy' cannot read/traverse ${DATA_DIR}."
fi

# 15. Only after both new endpoints (8101 and 8080) pass readiness checks, retire phase-1 gex-web.service.
if [ -f /etc/systemd/system/gex-web.service ] || systemctl is-active --quiet gex-web.service 2>/dev/null || systemctl is-enabled --quiet gex-web.service 2>/dev/null; then
  log "Retiring deprecated phase-1 gex-web.service"
  if ! systemctl disable --now gex-web.service; then
    fail "Failed to disable/stop deprecated gex-web.service."
  fi
  if systemctl is-active --quiet gex-web.service; then
    fail "Deprecated gex-web.service is still active after stop."
  fi
  rm -f /etc/systemd/system/gex-web.service
  systemctl daemon-reload
fi

# 16. Check cloudflared tunnel token (never read or printed; skip enabling if missing).
if [ -f "$CLOUDFLARED_TOKEN" ]; then
  log "Found ${CLOUDFLARED_TOKEN}; enabling cloudflared.service"
  systemctl enable --now cloudflared.service
else
  cat <<'EOF'
[install] NOTICE: /etc/cloudflared/token not found. Skipping cloudflared.service.
  Create a remotely-managed Tunnel in the Cloudflare dashboard, save the token to
  /etc/cloudflared/token (root:root, chmod 0600), and run:
    systemctl enable --now cloudflared.service
EOF
fi

# 17. Check OpenD installation and env file (never downloaded; never reads credentials).
if [ -d /etc/systemd/system/opend.service.d ] && [ -n "$(ls -A /etc/systemd/system/opend.service.d 2>/dev/null)" ]; then
  log "NOTICE: Existing drop-in(s) kept under /etc/systemd/system/opend.service.d/."
  log "  If an older drop-in overrides ExecStart=, you may remove it after verifying opend.service."
fi

if [ -x "$OPEND_BIN" ]; then
  if [ ! -f "$OPEND_CFG" ]; then
    if [ -f "${OPEND_DIR}/OpenD.xml" ]; then
      fail "Found ${OPEND_DIR}/OpenD.xml but ${OPEND_CFG} is missing. Symlink it with: ln -s ${OPEND_DIR}/OpenD.xml ${OPEND_CFG}"
    fi
    fail "Found ${OPEND_BIN} but ${OPEND_CFG} is missing. Place your OpenD XML config at ${OPEND_CFG} and re-run."
  fi
  "${APP_DIR}/deploy/check-opend-config.sh" "$OPEND_CFG"
  chown -R opend:opend "$OPEND_DIR"
  if [ ! -f "$OPEND_ENV" ]; then
    cat <<'EOF'
[install] NOTICE: /etc/opend/opend.env not found. Skipping opend.service.
  Create /etc/opend/opend.env (root:root, chmod 0600) with OPEND_LOGIN_ACCOUNT=<account>,
  complete interactive first login as user 'opend' (see deploy/README.md), then run:
    systemctl enable --now opend.service
EOF
  elif systemctl is-enabled --quiet opend.service 2>/dev/null; then
    log "Found OpenD, verified loopback config, and /etc/opend/opend.env exists."
    log "opend.service is already enabled; restart it manually if you updated OpenD or removed old drop-ins."
  else
    cat <<'EOF'
[install] OpenD binary, loopback config, and /etc/opend/opend.env are present, but opend.service was NOT started automatically.
  Complete interactive first login as user 'opend' (see deploy/README.md), then run:
    systemctl enable --now opend.service
EOF
  fi
else
  cat <<'EOF'
[install] NOTICE: OpenD not found at /opt/opend/FutuOpenD. Skipping opend.service.
  Download the official Ubuntu CLI package from Futu or moomoo, extract it to /opt/opend,
  ensure /opt/opend/FutuOpenD.xml only binds 127.0.0.1, create /etc/opend/opend.env (root 600),
  complete interactive first login, and then enable opend.service. See deploy/README.md.
EOF
fi

if [ ! -s "$CADDY_AUTH_FILE" ]; then
  log "NEXT STEP: Set your website login account before opening the web UI:"
  log "  sudo gex-heatmap-passwd"
fi

log "Installation complete. View the web UI locally via SSH tunnel:"
log "  ssh -L 8080:127.0.0.1:8080 <user>@<server>  ->  http://127.0.0.1:8080"
