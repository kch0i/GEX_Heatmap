#!/usr/bin/env bash
set -euo pipefail

# Append one CSV row of host and GEX service metrics.
# Override paths via environment variables when testing locally.
DATA_DIR="${GEX_DATA_DIR:-/var/lib/gex_heatmap}"
METRICS_FILE="${GEX_METRICS_FILE:-${DATA_DIR}/metrics.csv}"
MAX_BYTES="${GEX_METRICS_MAX_BYTES:-20971520}"
PUBLISH_UNIT="${GEX_PUBLISH_UNIT:-gex-publish.service}"

HEADER="utc_time,mem_total_kb,mem_available_kb,swap_used_kb,root_avail_gb,opend_rss_kb,publish_duration_ms,publish_result,publish_exit_code,data_dir_mb"

mkdir -p "$(dirname "$METRICS_FILE")"

# Rotate once when file exceeds MAX_BYTES (default 20 MB), keeping only .1.
if [ -f "$METRICS_FILE" ]; then
  file_size=$(stat -c '%s' "$METRICS_FILE" 2>/dev/null || echo 0)
  if [ "$file_size" -gt "$MAX_BYTES" ]; then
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

# Root filesystem available space in GB (binary GiB, 2 decimal places).
root_avail_kb=$(df -Pk / | awk 'NR==2 {print $4}')
if [ -n "$root_avail_kb" ]; then
  root_avail_gb=$(awk -v kb="$root_avail_kb" 'BEGIN { printf "%.2f", kb / 1048576 }')
else
  root_avail_gb="NA"
fi

# Sum VmRSS (kB) of FutuOpenD / OpenD processes via /proc (no extra dependencies).
opend_rss_total=0
opend_found=0
for comm_file in /proc/[0-9]*/comm; do
  [ -r "$comm_file" ] || continue
  read -r proc_name < "$comm_file" 2>/dev/null || continue
  case "$proc_name" in
    FutuOpenD|OpenD)
      status_file="${comm_file%/comm}/status"
      if [ -r "$status_file" ]; then
        rss_val=$(awk '/^VmRSS:/ {print $2; exit}' "$status_file" 2>/dev/null || true)
        if [ -n "$rss_val" ]; then
          opend_rss_total=$((opend_rss_total + rss_val))
          opend_found=1
        fi
      fi
      ;;
  esac
done

if [ "$opend_found" -eq 1 ]; then
  opend_rss_kb="$opend_rss_total"
else
  opend_rss_kb="NA"
fi

# Last gex-publish.service duration and exit status via systemctl show.
publish_duration_ms="NA"
publish_result="NA"
publish_exit_code="NA"
if command -v systemctl >/dev/null 2>&1; then
  sys_out=$(systemctl show "$PUBLISH_UNIT" \
    -p LoadState \
    -p ExecMainStartTimestampMonotonic \
    -p ExecMainExitTimestampMonotonic \
    -p Result \
    -p ExecMainStatus 2>/dev/null || true)
  if [ -n "$sys_out" ]; then
    load_state=""
    start_us=0
    exit_us=0
    raw_result=""
    raw_status=""
    while IFS='=' read -r k v; do
      case "$k" in
        LoadState) load_state="$v" ;;
        ExecMainStartTimestampMonotonic) start_us="$v" ;;
        ExecMainExitTimestampMonotonic) exit_us="$v" ;;
        Result) raw_result="$v" ;;
        ExecMainStatus) raw_status="$v" ;;
      esac
    done <<< "$sys_out"
    if [ "$load_state" = "loaded" ] && [ "${start_us:-0}" -gt 0 ]; then
      [ -n "$raw_result" ] && publish_result="$raw_result"
      [ -n "$raw_status" ] && publish_exit_code="$raw_status"
      if [ "${exit_us:-0}" -ge "${start_us:-0}" ]; then
        publish_duration_ms=$(( (exit_us - start_us) / 1000 ))
      fi
    fi
  fi
fi

# Total disk usage of DATA_DIR in MB (2 decimal places).
if [ -d "$DATA_DIR" ]; then
  data_dir_kb=$(du -sk "$DATA_DIR" 2>/dev/null | awk '{print $1}')
  if [ -n "$data_dir_kb" ]; then
    data_dir_mb=$(awk -v kb="$data_dir_kb" 'BEGIN { printf "%.2f", kb / 1024 }')
  else
    data_dir_mb="NA"
  fi
else
  data_dir_mb="NA"
fi

printf '%s,%s,%s,%s,%s,%s,%s,%s,%s,%s\n' \
  "$utc_time" \
  "$mem_total_kb" \
  "$mem_available_kb" \
  "$swap_used_kb" \
  "$root_avail_gb" \
  "$opend_rss_kb" \
  "$publish_duration_ms" \
  "$publish_result" \
  "$publish_exit_code" \
  "$data_dir_mb" >> "$METRICS_FILE"
