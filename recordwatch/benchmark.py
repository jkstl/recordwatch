"""Benchmark tracking helpers for RecordWatch backtests."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional


def _load_results(path: Path) -> Dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _summarize_results(payload: Dict[str, Any], label: Optional[str] = None) -> Dict[str, Any]:
    return {
        "label": label or payload.get("model_name") or "unknown",
        "created_at": payload.get("created_at") or datetime.now(timezone.utc).isoformat(),
        "metrics": payload.get("metrics") or {},
        "settings": payload.get("settings") or {},
    }


def _compare_metrics(current: Dict[str, Any], baseline: Dict[str, Any]) -> Dict[str, float]:
    deltas: Dict[str, float] = {}
    for key, value in (current.get("metrics") or {}).items():
        if not isinstance(value, (int, float)):
            continue
        base_value = (baseline.get("metrics") or {}).get(key)
        if isinstance(base_value, (int, float)):
            deltas[key] = value - base_value
    return deltas


def _append_history(history_path: Path, entry: Dict[str, Any]) -> None:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    with history_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(entry))
        handle.write("\n")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Append a backtest summary to a benchmark history file.")
    parser.add_argument("--results", required=True, help="Path to backtest results JSON.")
    parser.add_argument(
        "--history",
        default="benchmarks/history.jsonl",
        help="Path to JSONL history file to append.",
    )
    parser.add_argument("--label", default=None, help="Optional label for this benchmark run.")
    parser.add_argument(
        "--baseline",
        default=None,
        help="Optional path to a baseline backtest results JSON for comparison output.",
    )
    parser.add_argument(
        "--no-append",
        action="store_true",
        help="Skip writing to history (comparison only).",
    )

    args = parser.parse_args(argv)
    results_path = Path(args.results)
    history_path = Path(args.history)

    current_results = _summarize_results(_load_results(results_path), label=args.label)
    if args.baseline:
        baseline_results = _summarize_results(_load_results(Path(args.baseline)))
        deltas = _compare_metrics(current_results, baseline_results)
        if deltas:
            print("Metric deltas vs baseline:")
            for key, value in deltas.items():
                print(f"- {key}: {value:+.4f}")
        else:
            print("No comparable numeric metrics found for baseline comparison.")

    if not args.no_append:
        _append_history(history_path, current_results)
        print(f"Appended benchmark to {history_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
