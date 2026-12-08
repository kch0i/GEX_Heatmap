#!/usr/bin/env bash
set -euo pipefail

# Validate that an OpenD XML config file only binds loopback addresses for API,
# Telnet, and WebSocket (or leaves Telnet / WebSocket disabled).
# Never reads or prints credential fields.

CFG_FILE="${1:-/opt/opend/FutuOpenD.xml}"

if [ ! -f "$CFG_FILE" ]; then
  echo "ERROR: OpenD config file not found: ${CFG_FILE}" >&2
  echo "  If using moomoo OpenD (OpenD.xml), symlink it to /opt/opend/FutuOpenD.xml." >&2
  exit 1
fi

if [ ! -r "$CFG_FILE" ]; then
  echo "ERROR: OpenD config file is not readable: ${CFG_FILE}" >&2
  exit 1
fi

/usr/bin/python3 - "$CFG_FILE" <<'PY'
import sys
import xml.etree.ElementTree as ET

cfg_path = sys.argv[1]
LOOPBACK = {"127.0.0.1", "localhost", "::1"}

try:
    tree = ET.parse(cfg_path)
except ET.ParseError as exc:
    print(f"ERROR: failed to parse OpenD XML config ({cfg_path}): {exc}", file=sys.stderr)
    sys.exit(1)

root = tree.getroot()


def tag_text(name: str) -> str:
    node = root.find(f".//{name}")
    if node is None or node.text is None:
        return ""
    return node.text.strip()


errors: list[str] = []

api_ip = tag_text("ip")
if api_ip and api_ip not in LOOPBACK:
    errors.append(f"<ip> must be loopback (127.0.0.1), found {api_ip!r}")

telnet_ip = tag_text("telnet_ip")
telnet_port = tag_text("telnet_port")
if telnet_ip and telnet_ip not in LOOPBACK:
    errors.append(f"<telnet_ip> must be loopback (127.0.0.1) or removed, found {telnet_ip!r}")
if telnet_port and not telnet_ip:
    errors.append("<telnet_port> is enabled without an explicit loopback <telnet_ip>127.0.0.1</telnet_ip>")

ws_ip = tag_text("websocket_ip")
ws_port = tag_text("websocket_port")
if ws_ip and ws_ip not in LOOPBACK:
    errors.append(f"<websocket_ip> must be loopback (127.0.0.1) or removed, found {ws_ip!r}")
if ws_port and not ws_ip:
    errors.append("<websocket_port> is enabled without an explicit loopback <websocket_ip>127.0.0.1</websocket_ip>")

if errors:
    print(f"ERROR: OpenD loopback policy check failed for {cfg_path}:", file=sys.stderr)
    for err in errors:
        print(f"  - {err}", file=sys.stderr)
    sys.exit(1)
PY
