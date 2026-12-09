"""Serve local health and configuration JSON behind the web server."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import re
from threading import Lock
from urllib.parse import urlsplit

from ._storage import (
    CONFIG_SCHEMA, DEFAULT_CONFIG, config_errors, read_config_raw, validate_config, write_json,
)

MAX_BODY = 16 * 1024


def parse_allowed_origin(value: str) -> str:
    message = "Expected an HTTP(S) origin with no path, query or fragment"
    if not re.fullmatch(r"https?://(?:[a-z0-9.-]+|\[[0-9a-f:.]+\])(?::[0-9]{1,5})?", value):
        raise argparse.ArgumentTypeError(message)
    try:
        port = urlsplit(value).port
    except ValueError as exc:
        raise argparse.ArgumentTypeError(message) from exc
    default_port = 443 if value.startswith("https:") else 80
    if port is not None and (port == default_port or not value.endswith(f":{port}")):
        raise argparse.ArgumentTypeError("Use the browser's port format and omit the default port")
    return value


def reject_constant(_value: str) -> None:
    raise ValueError("Non-finite constants are not valid JSON")


def _sanitize_json_value(value: object) -> object:
    if type(value) is float and not math.isfinite(value):
        return None
    if isinstance(value, list):
        return [_sanitize_json_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _sanitize_json_value(item) for key, item in value.items()}
    return value


class ApiServer(ThreadingHTTPServer):
    def __init__(self, port: int, config: Path, data: Path, allowed_origins: list[str]):
        self.config_path = config
        self.health_path = data / "health.json"
        self.allowed_origins = frozenset(allowed_origins)
        self.config_lock = Lock()
        super().__init__(("127.0.0.1", port), ApiHandler)


class ApiHandler(BaseHTTPRequestHandler):
    server: ApiServer
    timeout = 10

    def parse_request(self):
        if not super().parse_request():
            return False
        allow = ("GET", "HEAD", "PUT") if self.path == "/api/config" else ("GET", "HEAD")
        if self.command not in allow:
            self.respond(405, {"error": "Method not allowed"}, allow=", ".join(allow))
            return False
        return True

    def respond(self, status: int, data: dict, *, allow: str | None = None) -> None:
        try:
            body = json.dumps(data, allow_nan=False).encode("utf-8")
        except (ValueError, RecursionError) as exc:
            self.log_error("Could not encode API state (%s)", type(exc).__name__)
            status = 500
            body = b'{"error":"Could not encode API state"}'
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        if allow:
            self.send_header("Allow", allow)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        try:
            if self.path == "/api/config":
                raw = read_config_raw(self.server.config_path)
                errors = config_errors(raw)
                if errors:
                    # Only return known schema keys with JSON-serializable values; unknown keys appear only in errors.
                    known = {key: _sanitize_json_value(raw[key]) for key in CONFIG_SCHEMA if key in raw}
                    config = DEFAULT_CONFIG | known
                else:
                    config = validate_config(raw)
                data = {"config": config, "limits": CONFIG_SCHEMA, "errors": errors}
            elif self.path == "/api/health":
                try:
                    text = self.server.health_path.read_text(encoding="utf-8")
                except FileNotFoundError:
                    data = {"available": False}
                else:
                    data = json.loads(text, parse_constant=reject_constant)
                    if not isinstance(data, dict):
                        raise ValueError("Expected a health object")
                data["server_time_utc"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
            else:
                self.respond(404, {"error": "Unknown API route"})
                return
        except (OSError, ValueError, RecursionError) as exc:
            self.log_error("Could not read API state (%s)", type(exc).__name__)
            self.respond(500, {"error": "Could not read API state"})
            return
        self.respond(200, data)

    do_HEAD = do_GET

    def do_PUT(self):
        origins = self.headers.get_all("Origin", [])
        content_types = self.headers.get_all("Content-Type", [])
        if (
            self.headers.get_all("X-GEX-Request") != ["1"]
            or len(content_types) != 1
            or content_types[0].split(";", 1)[0].strip().lower() != "application/json"
            or len(origins) != 1
            or origins[0] not in self.server.allowed_origins
        ):
            self.respond(403, {"error": "Invalid configuration request headers"})
            return

        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not re.fullmatch(r"[0-9]+", lengths[0]):
            self.respond(400, {"error": "Expected one Content-Length header"})
            return
        digits = lengths[0].lstrip("0") or "0"
        if len(digits) > len(str(MAX_BODY)) or int(digits) > MAX_BODY:
            self.respond(413, {"error": "Configuration body exceeds 16 KB"})
            return

        size = int(digits)
        body = self.rfile.read(size)
        try:
            if len(body) != size:
                raise ValueError("Incomplete body")
            requested = json.loads(body.decode("utf-8"), parse_constant=reject_constant)
        except (ValueError, RecursionError):
            self.respond(400, {"error": "Expected a complete UTF-8 JSON body"})
            return
        if not isinstance(requested, dict):
            self.respond(400, {"error": "Configuration must be a JSON object"})
            return
        missing = sorted(CONFIG_SCHEMA.keys() - requested.keys())
        if missing:
            self.respond(400, {"error": f"Configuration missing required keys: {', '.join(missing)}"})
            return

        with self.server.config_lock:
            status, result = self.save_config(requested)
        self.respond(status, result)

    def save_config(self, requested: dict) -> tuple[int, dict]:
        path = self.server.config_path
        try:
            read_config_raw(path)
        except (OSError, ValueError, RecursionError) as exc:
            self.log_error("Could not read current configuration (%s)", type(exc).__name__)
            return 500, {"error": "Could not read current configuration"}
        try:
            saved = validate_config(requested)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        try:
            write_json(path, saved)
        except OSError as exc:
            self.log_error("Could not save configuration (%s)", type(exc).__name__)
            return 500, {"error": "Could not save configuration"}
        return 200, saved


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--port", default=8101, type=int)
    parser.add_argument("--allowed-origin", required=True, action="append", type=parse_allowed_origin)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    with ApiServer(args.port, args.config, args.data, args.allowed_origin) as server:
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
