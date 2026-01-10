"""Historical backtesting utilities for RecordWatch.

Expected input JSON format:

[
  {
    "game_id": "0022400001",
    "player_id": 123,
    "target_total": 30,
    "final_points": 28,
    "events": [ ... play-by-play events ... ]
  }
]

Each game can optionally provide:
- "snapshot_times": list of seconds remaining for snapshot evaluation.
- "play_by_play" / "pbp" if using a raw payload (will be normalized).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import argparse
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from .ingest import extract_play_by_play_events, normalize_play_by_play_events, parse_play_by_play_events
from .realtime import estimate_remaining_possessions
from .simulator import GameContext, simulate_points_probability


@dataclass(frozen=True)
class HistoricalGame:
    game_id: str
    player_id: int
    target_total: int
    events: List[Dict[str, Any]]
    final_points: Optional[int] = None
    snapshot_times: Optional[List[int]] = None


@dataclass(frozen=True)
class BacktestSample:
    game_id: str
    player_id: int
    target_total: int
    time_remaining_sec: int
    current_points: int
    predicted_probability: float
    actual_outcome: int
    score_difference: int
    remaining_possessions: int


@dataclass(frozen=True)
class CalibrationBin:
    lower: float
    upper: float
    count: int
    avg_predicted: float
    actual_rate: float


@dataclass(frozen=True)
class BacktestResults:
    model_name: str
    created_at: str
    metrics: Dict[str, float]
    calibration_bins: List[CalibrationBin]
    samples: List[BacktestSample]
    settings: Dict[str, Any]


def _load_payload(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def _coerce_games(payload: Any) -> List[HistoricalGame]:
    if isinstance(payload, dict):
        payload = payload.get("games") or payload.get("data") or []
    if not isinstance(payload, list):
        return []

    games: List[HistoricalGame] = []
    for raw in payload:
        if not isinstance(raw, dict):
            continue
        game_id = str(raw.get("game_id") or raw.get("gameId") or "")
        player_id = raw.get("player_id") or raw.get("playerId")
        target_total = raw.get("target_total") or raw.get("targetTotal")
        if not game_id or player_id is None or target_total is None:
            continue

        events = raw.get("events") or raw.get("play_by_play") or raw.get("pbp") or []
        if not isinstance(events, list):
            events = extract_play_by_play_events(events)

        games.append(
            HistoricalGame(
                game_id=game_id,
                player_id=int(player_id),
                target_total=int(target_total),
                events=events,
                final_points=raw.get("final_points") or raw.get("finalPoints"),
                snapshot_times=raw.get("snapshot_times") or raw.get("snapshotTimes"),
            )
        )
    return games


def _infer_final_points(events: Iterable[Dict[str, Any]], player_id: int) -> int:
    final_points = 0
    for event in normalize_play_by_play_events(events):
        if event.get("player_id") == player_id and isinstance(event.get("points_total"), int):
            final_points = max(final_points, int(event["points_total"]))
    return final_points


def _brier_score(predictions: Sequence[float], outcomes: Sequence[int]) -> float:
    if not predictions:
        return 0.0
    total = 0.0
    for p, y in zip(predictions, outcomes):
        total += (p - y) ** 2
    return total / len(predictions)


def _log_loss(predictions: Sequence[float], outcomes: Sequence[int], eps: float = 1e-6) -> float:
    if not predictions:
        return 0.0
    total = 0.0
    for p, y in zip(predictions, outcomes):
        clipped = min(max(p, eps), 1.0 - eps)
        total += y * -1.0 * math.log(clipped) + (1 - y) * -1.0 * math.log(1.0 - clipped)
    return total / len(predictions)


def _calibration_bins(predictions: Sequence[float], outcomes: Sequence[int], bins: int = 10) -> List[CalibrationBin]:
    if not predictions or bins <= 0:
        return []
    buckets: List[List[int]] = [[] for _ in range(bins)]
    pred_buckets: List[List[float]] = [[] for _ in range(bins)]

    for p, y in zip(predictions, outcomes):
        idx = min(int(p * bins), bins - 1)
        buckets[idx].append(y)
        pred_buckets[idx].append(p)

    results: List[CalibrationBin] = []
    for i in range(bins):
        preds = pred_buckets[i]
        outcomes_bucket = buckets[i]
        if preds:
            avg_pred = sum(preds) / len(preds)
            actual_rate = sum(outcomes_bucket) / len(outcomes_bucket)
            count = len(preds)
        else:
            avg_pred = 0.0
            actual_rate = 0.0
            count = 0
        results.append(
            CalibrationBin(
                lower=i / bins,
                upper=(i + 1) / bins,
                count=count,
                avg_predicted=avg_pred,
                actual_rate=actual_rate,
            )
        )
    return results


def run_backtest(
    games: Sequence[HistoricalGame],
    snapshot_times: Sequence[int],
    *,
    model_name: str = "baseline",
    player_usage: float = 0.20,
    p_make_on_attempt: float = 0.45,
    attempt_three_prob: float = 0.35,
    sims: int = 20000,
    calibration_bins: int = 10,
) -> BacktestResults:
    samples: List[BacktestSample] = []
    predictions: List[float] = []
    outcomes: List[int] = []

    for game in games:
        game_snapshot_times = list(game.snapshot_times or snapshot_times)
        if not game_snapshot_times:
            continue

        final_points = game.final_points
        if final_points is None:
            final_points = _infer_final_points(game.events, game.player_id)

        actual_outcome = 1 if final_points >= game.target_total else 0
        snapshots = parse_play_by_play_events(game.events, game.player_id, game_snapshot_times)
        for snapshot in snapshots:
            time_remaining_sec = int(snapshot.get("time_remaining_sec") or 0)
            remaining_possessions = estimate_remaining_possessions(time_remaining_sec)
            context = GameContext(
                score_margin=int(snapshot.get("score_difference") or 0),
                seconds_remaining=time_remaining_sec,
                on_court_player_ids=tuple(snapshot.get("on_court_player_ids") or []),
            )
            probability = simulate_points_probability(
                current_points=int(snapshot.get("current_points") or 0),
                remaining_possessions=remaining_possessions,
                target_total=game.target_total,
                player_usage=player_usage,
                p_make_on_attempt=p_make_on_attempt,
                attempt_three_prob=attempt_three_prob,
                context=context,
                sims=sims,
            )
            samples.append(
                BacktestSample(
                    game_id=game.game_id,
                    player_id=game.player_id,
                    target_total=game.target_total,
                    time_remaining_sec=time_remaining_sec,
                    current_points=int(snapshot.get("current_points") or 0),
                    predicted_probability=probability,
                    actual_outcome=actual_outcome,
                    score_difference=int(snapshot.get("score_difference") or 0),
                    remaining_possessions=remaining_possessions,
                )
            )
            predictions.append(probability)
            outcomes.append(actual_outcome)

    metrics = {
        "brier_score": _brier_score(predictions, outcomes),
        "log_loss": _log_loss(predictions, outcomes),
        "sample_count": len(predictions),
    }
    calibration = _calibration_bins(predictions, outcomes, bins=calibration_bins)

    settings = {
        "player_usage": player_usage,
        "p_make_on_attempt": p_make_on_attempt,
        "attempt_three_prob": attempt_three_prob,
        "sims": sims,
        "calibration_bins": calibration_bins,
        "snapshot_times": list(snapshot_times),
    }
    return BacktestResults(
        model_name=model_name,
        created_at=datetime.now(timezone.utc).isoformat(),
        metrics=metrics,
        calibration_bins=calibration,
        samples=samples,
        settings=settings,
    )


def _serialize_results(results: BacktestResults) -> Dict[str, Any]:
    return {
        "model_name": results.model_name,
        "created_at": results.created_at,
        "metrics": results.metrics,
        "settings": results.settings,
        "calibration_bins": [asdict(b) for b in results.calibration_bins],
        "samples": [asdict(sample) for sample in results.samples],
    }


def _parse_snapshot_times(raw: str) -> List[int]:
    if not raw:
        return []
    parts = [part.strip() for part in raw.split(",")]
    times: List[int] = []
    for part in parts:
        if not part:
            continue
        try:
            times.append(int(part))
        except ValueError:
            continue
    return times


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Backtest RecordWatch predictions on historical games.")
    parser.add_argument("--input", required=True, help="Path to JSON file with historical games.")
    parser.add_argument("--output", default="backtest_results.json", help="Where to write backtest results.")
    parser.add_argument(
        "--snapshot-times",
        default="2880,2160,1440,720,360,180,60",
        help="Comma-separated seconds remaining for snapshot evaluation.",
    )
    parser.add_argument("--model-name", default="baseline", help="Label to store with backtest results.")
    parser.add_argument("--player-usage", type=float, default=0.20, help="Player usage rate.")
    parser.add_argument("--p-make-on-attempt", type=float, default=0.45, help="Shot make probability.")
    parser.add_argument("--attempt-three-prob", type=float, default=0.35, help="3PT attempt share.")
    parser.add_argument("--sims", type=int, default=20000, help="Monte Carlo samples per snapshot.")
    parser.add_argument("--calibration-bins", type=int, default=10, help="Bins for calibration summary.")

    args = parser.parse_args(argv)
    input_path = Path(args.input)
    output_path = Path(args.output)

    payload = _load_payload(input_path)
    games = _coerce_games(payload)
    snapshot_times = _parse_snapshot_times(args.snapshot_times)

    results = run_backtest(
        games,
        snapshot_times,
        model_name=args.model_name,
        player_usage=args.player_usage,
        p_make_on_attempt=args.p_make_on_attempt,
        attempt_three_prob=args.attempt_three_prob,
        sims=args.sims,
        calibration_bins=args.calibration_bins,
    )

    output_payload = _serialize_results(results)
    output_path.write_text(json.dumps(output_payload, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
