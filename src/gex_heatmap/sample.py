"""Write the reproducible JSON files served by the static web sample."""

import argparse
import json
from pathlib import Path

from .core import compute
from .synthetic import make_snapshot

AS_OF_UTC = "2026-11-23T18:00:00Z"
SAMPLES = (("US.SPY", 690.35, 21), ("US.QQQ", 615.72, 57))


def write_samples(out: Path) -> None:
    """生成两个计算结果及网页使用的索引，输出稳定的 UTF-8 JSON。"""
    out.mkdir(parents=True, exist_ok=True)

    def write(filename, data):
        content = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        (out / filename).write_text(content + "\n", encoding="utf-8", newline="\n")

    index = []
    for symbol, spot, seed in SAMPLES:
        snapshot = make_snapshot(symbol, spot, AS_OF_UTC, seed)
        filename = f"{symbol}.json"
        write(filename, compute(snapshot))
        index.append({
            "symbol": symbol,
            "file": filename,
            "coverage_warn": snapshot["params"]["coverage_warn"],
        })
    write("index.json", index)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    write_samples(parser.parse_args().out)


if __name__ == "__main__":
    main()
