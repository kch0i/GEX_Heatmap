#!/usr/bin/env bash
set -euo pipefail

# Append one CSV row of host and GEX service metrics.
# Override paths or systemctl binary via environment variables when testing locally.
DATA_DIR="${GEX_DATA_DIR:-/var/lib/gex_heatmap}"
METRICS_FILE="${GEX_METRICS_FILE:-${DATA_DIR}/metrics.csv}"
MAX_BYTES="${GEX_METRICS_MAX_BYTES:-20971520}"
PUBLISH_UNIT="${GEX_PUBLISH_UNIT:-gex-publish.service}"
SYSTEMCTL_BIN="${GEX_SYSTEMCTL_BIN:-systemctl}"

HEADER="utc_time,mem_total_kb,mem_available_kb,swap_used_kb,root_avail_gib,opend_rss_kb,caddy_rss_kb,server_rss_kb,cloudflared_rss_kb,publish_duration_ms,publish_result,publish_exit_code,data_dir_mib"

mkdir -p "$(dirname "$METRICS_FILE")"

# Rotate when existing file exceeds MAX_BYTES (default 20 MB) OR has an outdated header
# (e.g. upgrading from the 10-column phase-1 schema to the 13-column phase-2 schema).
if [ -f "$METRICS_FILE" ]; then
  rotate_needed=0
  file_size=$(stat -c '%s' "$METRICS_FILE" 2>/dev/null || echo 0)
  if [ "$file_size" -gt "$MAX_BYTES" ]; then
    rotate_needed=1
  elif [ -s "$METRICS_FILE" ]; then
    IFS= read -r existing_header < "$METRICS_FILE" || existing_header=""
    if [ "$existing_header" != "$HEADER" ]; then
      rotate_needed=1
    fi
  fi
  if [ "$rotate_needed" -eq 1 ]; then
    mv -f "$METRICS_FILE" "${METRICS_FILE}.1"
  fi
fi

if [ ! -s "$METRICS_FILE" ]; then
  printf '%s\n' "$HEADER" > "$METRICS_FILE"
fi

utc_time=$(date -u '+%Y-%m-%dT%H:%M:%SZ')

# Memory and swap from /proc/meminfo (in kB).
mem_total_kb="NA"
mem_available_kb="NA"
swap_total_kb=""
swap_free_kb=""
if [ -r /proc/meminfo ]; then
  while read -r key val _; do
    case "$key" in
      MemTotal:) mem_total_kb="$val" ;;
      MemAvailable:) mem_available_kb="$val" ;;
      SwapTotal:) swap_total_kb="$val" ;;
      SwapFree:) swap_free_kb="$val" ;;
    esac
  done < /proc/meminfo
fi

if [ -n "$swap_total_kb" ] && [ -n "$swap_free_kb" ]; then
  swap_used_kb=$((swap_total_kb - swap_free_kb))
else
  swap_used_kb="NA"
fi

# Root filesystem available space in GiB (2 decimal places).
root_avail_kb=$(df -Pk / | awk 'NR==2 {print $4}')
if [ -n "$root_avail_kb" ]; then
  root_avail_gib=$(awk -v kb="$root_avail_kb" 'BEGIN { printf "%.2f", kb / 1048576 }')
else
  root_avail_gib="NA"
fi

# Sum VmRSS (kB) for OpenD, Caddy, gex_heatmap.server, and cloudflared via /proc.
opend_rss_total=0
opend_found=0
caddy_rss_total=0
caddy_found=0
server_rss_total=0
server_found=0
cloudflared_rss_total=0
cloudflared_found=0

read_proc_rss() {
  local status_file="$1"
  if [ -r "$status_file" ]; then
    awk '/^VmRSS:/ {print $2; exit}' "$status_file" 2>/dev/null || true
  fi
}

for comm_file in /proc/[0-9]*/comm; do
  [ -r "$comm_file" ] || continue
  read -r proc_name < "$comm_file" 2>/dev/null || continue
  proc_dir="${comm_file%/comm}"
  status_file="${proc_dir}/status"
  case "$proc_name" in
    FutuOpenD|OpenD)
      rss_val=$(read_proc_rss "$status_file")
      if [ -n "$rss_val" ]; then
        opend_rss_total=$((opend_rss_total + rss_val))
        opend_found=1
      fi
      ;;
    caddy)
      rss_val=$(read_proc_rss "$status_file")
      if [ -n "$rss_val" ]; then
        caddy_rss_total=$((caddy_rss_total + rss_val))
        caddy_found=1
      fi
      ;;
    cloudflared)
      rss_val=$(read_proc_rss "$status_file")
      if [ -n "$rss_val" ]; then
        cloudflared_rss_total=$((cloudflared_rss_total + rss_val))
        cloudflared_found=1
      fi
      ;;
    python*)
      cmdline_file="${proc_dir}/cmdline"
      if [ -r "$cmdline_file" ] && tr '\0' ' ' < "$cmdline_file" 2>/dev/null | grep -F "gex_heatmap.server" >/dev/null; then
        rss_val=$(read_proc_rss "$status_file")
        if [ -n "$rss_val" ]; then
          server_rss_total=$((server_rss_total + rss_val))
          server_found=1
        fi
      fi
      ;;
  esac
done

opend_rss_kb="NA"
[ "$opend_found" -eq 1 ] && opend_rss_kb="$opend_rss_total"
caddy_rss_kb="NA"
[ "$caddy_found" -eq 1 ] && caddy_rss_kb="$caddy_rss_total"
server_rss_kb="NA"
[ "$server_found" -eq 1 ] && server_rss_kb="$server_rss_total"
cloudflared_rss_kb="NA"
[ "$cloudflared_found" -eq 1 ] && cloudflared_rss_kb="$cloudflared_rss_total"

# Last completed gex-publish.service duration, result, and exit code / signal.
# Validate the whole tuple so an in-progress run is never recorded as success/0.
publish_duration_ms="NA"
publish_result="NA"
publish_exit_code="NA"
if command -v "$SYSTEMCTL_BIN" >/dev/null 2>&1; then
  sys_out=$("$SYSTEMCTL_BIN" show "$PUBLISH_UNIT" \
    -p LoadState \
    -p ActiveState \
    -p SubState \
    -p ExecMainStartTimestampMonotonic \
    -p ExecMainExitTimestampMonotonic \
    -p ExecMainCode \
    -p ExecMainStatus \
    -p Result 2>/dev/null || true)
  if [ -n "$sys_out" ]; then
    load_state=""
    active_state=""
    sub_state=""
    start_us="0"
    exit_us="0"
    exec_code=""
    raw_result=""
    raw_status=""
    while IFS='=' read -r k v; do
      case "$k" in
        LoadState) load_state="$v" ;;
        ActiveState) active_state="$v" ;;
        SubState) sub_state="$v" ;;
        ExecMainStartTimestampMonotonic) start_us="$v" ;;
        ExecMainExitTimestampMonotonic) exit_us="$v" ;;
        ExecMainCode) exec_code="$v" ;;
        ExecMainStatus) raw_status="$v" ;;
        Result) raw_result="$v" ;;
      esac
    done <<< "$sys_out"

    if [ "$load_state" = "loaded" ] && [[ "$start_us" =~ ^[0-9]+$ ]] && [ "$start_us" -gt 0 ]; then
      is_running=0
      case "$active_state" in
        activating|deactivating|reloading) is_running=1 ;;
      esac
      case "$sub_state" in
        start|start-pre|start-post|running|stop|stop-sigterm|stop-sigkill) is_running=1 ;;
      esac
      if ! [[ "$exit_us" =~ ^[0-9]+$ ]] || [ "$exit_us" -eq 0 ] || [ "$exit_us" -lt "$start_us" ]; then
        is_running=1
      fi

      if [ "$is_running" -eq 1 ]; then
        publish_duration_ms="NA"
        publish_result="running"
        publish_exit_code="NA"
      else
        publish_duration_ms=$(( (exit_us - start_us) / 1000 ))
        [ -n "$raw_result" ] && publish_result="$raw_result"
        case "$exec_code" in
          1)
            # CLD_EXITED: normal process exit code.
            [ -n "$raw_status" ] && publish_exit_code="$raw_status"
            ;;
          2|3)
            # CLD_KILLED / CLD_DUMPED: terminated by signal.
            [ -n "$raw_status" ] && publish_exit_code="sig:${raw_status}"
            ;;
          "")
            publish_exit_code="NA"
            ;;
          *)
            [ -n "$raw_status" ] && publish_exit_code="code${exec_code}:${raw_status}"
            ;;
        esac
      fi
    fi
  fi
fi

# Total disk usage of DATA_DIR in MiB (2 decimal places).
if [ -d "$DATA_DIR" ]; then
  data_dir_kb=$(du -sk "$DATA_DIR" 2>/dev/null | awk '{print $1}')
  if [ -n "$data_dir_kb" ]; then
    data_dir_mib=$(awk -v kb="$data_dir_kb" 'BEGIN { printf "%.2f", kb / 1024 }')
  else
    data_dir_mib="NA"
  fi
else
  data_dir_mib="NA"
fi

printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
  "$utc_time" \
  "$mem_total_kb" \
  "$mem_available_kb" \
  "$swap_used_kb" \
  "$root_avail_gib" \
  "$opend_rss_kb" \
  "$caddy_rss_kb" \
  "$server_rss_kb" \
  "$cloudflared_rss_kb" \
  "$publish_duration_ms" \
  "$publish_result" \
  "$publish_exit_code" \
  "$data_dir_mib" >> "$METRICS_FILE"
