"""Realtime utilities for live play-by-play streaming and state tracking."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, Iterable, Iterator, List, Optional, Set
import time

from .ingest import (
    extract_play_by_play_events,
    extract_substitution,
    normalize_play_by_play_events,
)
from .nba_client import NBAClient
from .models import PlayerPossessionRates
from .simulator import ContextTuning, GameContext, simulate_points_probability


@dataclass
class GameState:
    home_score: int = 0
    away_score: int = 0
    on_court_player_ids: Set[int] = field(default_factory=set)
    player_points: Dict[int, int] = field(default_factory=dict)
    possessions: int = 0

    def apply_event(self, event: Dict[str, object], name_to_id: Dict[str, int]) -> None:
        score_home = event.get("score_home")
        score_away = event.get("score_away")
        if isinstance(score_home, int):
            self.home_score = score_home
        if isinstance(score_away, int):
            self.away_score = score_away

        entering_id, leaving_id = extract_substitution(event, name_to_id)
        if entering_id:
            self.on_court_player_ids.add(entering_id)
        if leaving_id and leaving_id in self.on_court_player_ids:
            self.on_court_player_ids.remove(leaving_id)

        player_id = event.get("player_id")
        points_total = event.get("points_total")
        if isinstance(player_id, int) and isinstance(points_total, int):
            self.player_points[player_id] = points_total

        if event.get("is_turnover") or event.get("is_made_shot") or event.get("is_missed_shot"):
            self.possessions += 1

    @property
    def score_margin(self) -> int:
        return self.home_score - self.away_score

    def get_player_points(self, player_id: int) -> int:
        return self.player_points.get(player_id, 0)


def estimate_remaining_possessions(seconds_remaining: int, pace_per_minute: float = 4.5) -> int:
    return max(0, int(round(seconds_remaining / 60.0 * pace_per_minute)))


def _event_identity(event: Dict[str, object]) -> str:
    event_id = event.get("event_id")
    if event_id is not None:
        return str(event_id)
    return "|".join(
        [
            str(event.get("period")),
            str(event.get("clock")),
            str(event.get("description")),
            str(event.get("player_id")),
        ]
    )


def _collect_name_mappings(events: Iterable[Dict[str, object]], name_to_id: Dict[str, int]) -> None:
    for ev in events:
        player_id = ev.get("player_id")
        player_name = ev.get("player_name")
        if isinstance(player_id, int) and isinstance(player_name, str) and player_name:
            normalized = "".join(ch for ch in player_name.lower() if ch.isalpha())
            name_to_id[normalized] = player_id


def stream_probability_updates(
    game_id: str,
    player_id: int,
    target_total: int = 30,
    poll_interval: float = 15.0,
    client: Optional[NBAClient] = None,
    player_usage: float = 0.20,
    p_make_on_attempt: float = 0.45,
    attempt_three_prob: float = 0.35,
    player_rates: PlayerPossessionRates | None = None,
    context_tuning: ContextTuning | None = None,
    sims: int = 20000,
) -> Iterator[Dict[str, object]]:
    """Yield timestamped probability updates for a live game.

    This generator polls play-by-play and updates a simple GameState.
    """
    nba_client = client or NBAClient()
    state = GameState()
    seen_events: Set[str] = set()
    name_to_id: Dict[str, int] = {}

    while True:
        payload = nba_client.get_play_by_play(game_id=game_id)
        raw_events = extract_play_by_play_events(payload)
        normalized_events = normalize_play_by_play_events(raw_events)
        _collect_name_mappings(normalized_events, name_to_id)

        new_events: List[Dict[str, object]] = []
        for ev in normalized_events:
            identity = _event_identity(ev)
            if identity in seen_events:
                continue
            seen_events.add(identity)
            new_events.append(ev)

        new_events.sort(key=lambda e: e.get("seconds_remaining", 0), reverse=True)
        for ev in new_events:
            state.apply_event(ev, name_to_id)

        seconds_remaining = 0
        if normalized_events:
            seconds_remaining = int(normalized_events[0].get("seconds_remaining") or 0)

        remaining_possessions = estimate_remaining_possessions(seconds_remaining)
        context = GameContext(
            score_margin=state.score_margin,
            seconds_remaining=seconds_remaining,
            on_court_player_ids=tuple(state.on_court_player_ids),
        )
        probability = simulate_points_probability(
            current_points=state.get_player_points(player_id),
            remaining_possessions=remaining_possessions,
            target_total=target_total,
            player_usage=player_usage,
            p_make_on_attempt=p_make_on_attempt,
            attempt_three_prob=attempt_three_prob,
            player_rates=player_rates,
            context=context,
            context_tuning=context_tuning,
            sims=sims,
        )

        yield {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "game_id": game_id,
            "player_id": player_id,
            "current_points": state.get_player_points(player_id),
            "probability": probability,
            "score_margin": state.score_margin,
            "on_court_player_ids": sorted(state.on_court_player_ids),
            "seconds_remaining": seconds_remaining,
        }

        time.sleep(poll_interval)
