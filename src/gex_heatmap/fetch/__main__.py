"""CLI entry point: `python -m gex_heatmap.fetch --symbol US.SPY --out <path>`."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Sequence

from gex_heatmap.core import compute
from gex_heatmap.fetch.opend import FetchError, fetch_snapshot, open_quote_client


def _find_git_root(path: Path) -> Path | None:
    """Return the enclosing git repository root (directory containing `.git`), or None."""
    current = path.resolve()
    if not current.is_dir():
        current = current.parent
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def validate_output_path(out_path: str | Path) -> Path:
    """Resolve `out_path` and reject paths inside any git repository."""
    resolved = Path(out_path).expanduser().resolve()

    # Check if the target path itself lies inside any git repository
    target_repo = _find_git_root(resolved)
    if target_repo is not None:
        raise ValueError(
            f"Refusing to write market data inside git repository {target_repo}: {resolved}"
        )

    # Also check against this package's own repository root (defense in depth)
    pkg_repo = _find_git_root(Path(__file__).resolve())
    if pkg_repo is not None:
        try:
            resolved.relative_to(pkg_repo)
        except ValueError:
            pass
        else:
            raise ValueError(
                f"Refusing to write market data inside package repository {pkg_repo}: {resolved}"
            )

    return resolved


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m gex_heatmap.fetch",
        description="Fetch option chain snapshots from a local OpenD quote instance.",
    )
    parser.add_argument("--symbol", required=True, help="Underlying symbol, e.g. US.SPY or US.QQQ")
    parser.add_argument(
        "--out",
        required=True,
        help="Output JSON path (must be outside any git repository)",
    )
    parser.add_argument(
        "--max-expiries",
        type=int,
        default=10,
        help="Maximum number of nearest expiration dates to fetch (default: 10)",
    )
    parser.add_argument(
        "--compute",
        action="store_true",
        help="Run GEX calculation core and write gex_result_v1 instead of chain_snapshot_v1",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Local OpenD host (127.0.0.1, localhost, or ::1 only)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=11111,
        help="Local OpenD port (default: 11111)",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        out_path = validate_output_path(args.out)
    except ValueError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    started = time.monotonic()
    try:
        client = open_quote_client(host=args.host, port=args.port)
    except (ValueError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    try:
        snapshot = fetch_snapshot(client, args.symbol, max_expiries=args.max_expiries)
    except (FetchError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if hasattr(client, "close"):
            client.close()

    try:
        payload = compute(snapshot) if args.compute else snapshot
    except ValueError as exc:
        print(f"Error computing GEX result: {exc}", file=sys.stderr)
        return 1

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    elapsed = time.monotonic() - started
    schema = payload["schema"]
    contracts_count = len(snapshot["contracts"])
    print(
        f"Wrote {schema} for {args.symbol} ({contracts_count} contracts, {elapsed:.2f}s) to {out_path}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
