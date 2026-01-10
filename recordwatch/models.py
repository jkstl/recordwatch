"""Parameter estimation helpers for player-specific possession models."""
from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Dict, Iterable, List, Tuple

from .ingest import extract_play_by_play_events, normalize_play_by_play_events
from .nba_client import NBAClient


@dataclass(frozen=True)
class PlayerPossessionRates:
    """Per-possession rates for a player.

    Rates for turnovers/FG2/FG3/FT trips are conditional on the player ending
    a possession (usage). Percentages are conditional make probabilities.
    """

    usage: float
    turnover_rate: float
    fg2_rate: float
    fg3_rate: float
    ft_trip_rate: float
    fg2_pct: float
    fg3_pct: float
    ft_pct: float
    ft_fta_per_trip: float = 2.0

    def normalized(self) -> "PlayerPossessionRates":
        total = self.turnover_rate + self.fg2_rate + self.fg3_rate + self.ft_trip_rate
        if total <= 0:
            return self
        return PlayerPossessionRates(
            usage=min(max(self.usage, 0.0), 1.0),
            turnover_rate=self.turnover_rate / total,
            fg2_rate=self.fg2_rate / total,
            fg3_rate=self.fg3_rate / total,
            ft_trip_rate=self.ft_trip_rate / total,
            fg2_pct=min(max(self.fg2_pct, 0.0), 1.0),
            fg3_pct=min(max(self.fg3_pct, 0.0), 1.0),
            ft_pct=min(max(self.ft_pct, 0.0), 1.0),
            ft_fta_per_trip=max(self.ft_fta_per_trip, 1.0),
        )


@dataclass(frozen=True)
class PlayerTotals:
    games: int
    minutes: float
    fga: float
    fg3a: float
    fgm: float
    fg3m: float
    fta: float
    ftm: float
    tov: float

    @property
    def fg2a(self) -> float:
        return max(0.0, self.fga - self.fg3a)

    @property
    def fg2m(self) -> float:
        return max(0.0, self.fgm - self.fg3m)

    @property
    def player_possessions(self) -> float:
        return self.fga + 0.44 * self.fta + self.tov


@dataclass(frozen=True)
class CalibrationReport:
    rates: PlayerPossessionRates
    observed: Dict[str, float]
    expected: Dict[str, float]
    warnings: List[str]


def _safe_float(value: Any) -> float:
    try:
        return float(value)
    except Exception:
        return 0.0


def _extract_rows(dataset: Dict[str, Any]) -> Tuple[List[str], List[List[Any]]]:
    headers = dataset.get("headers") or dataset.get("Headers") or []
    rows = dataset.get("rowSet") or dataset.get("rows") or []
    return list(headers), list(rows)


def _extract_game_log_rows(payload: Any) -> List[Dict[str, Any]]:
    if isinstance(payload, dict):
        if "resultSets" in payload and isinstance(payload["resultSets"], list):
            headers, rows = _extract_rows(payload["resultSets"][0])
        elif "resultSet" in payload and isinstance(payload["resultSet"], dict):
            headers, rows = _extract_rows(payload["resultSet"])
        elif "data_sets" in payload and isinstance(payload["data_sets"], list):
            headers, rows = _extract_rows(payload["data_sets"][0])
        else:
            return []
    else:
        return []
    return [dict(zip(headers, row)) for row in rows]


def _summarize_game_logs(rows: List[Dict[str, Any]]) -> PlayerTotals:
    totals = {
        "MIN": 0.0,
        "FGA": 0.0,
        "FG3A": 0.0,
        "FGM": 0.0,
        "FG3M": 0.0,
        "FTA": 0.0,
        "FTM": 0.0,
        "TOV": 0.0,
    }
    for row in rows:
        for key in totals:
            totals[key] += _safe_float(row.get(key))
    return PlayerTotals(
        games=len(rows),
        minutes=totals["MIN"],
        fga=totals["FGA"],
        fg3a=totals["FG3A"],
        fgm=totals["FGM"],
        fg3m=totals["FG3M"],
        fta=totals["FTA"],
        ftm=totals["FTM"],
        tov=totals["TOV"],
    )


def _estimate_ft_fta_per_trip(play_by_play_payloads: Iterable[Any], player_id: int) -> float:
    trip_totals = 0
    trips = 0
    for payload in play_by_play_payloads:
        events = normalize_play_by_play_events(extract_play_by_play_events(payload))
        for event in events:
            if not event.get("is_free_throw") or event.get("player_id") != player_id:
                continue
            description = str(event.get("description") or "")
            match = re.search(r"(\d)\s*of\s*(\d)", description)
            if match:
                attempt_num = int(match.group(1))
                total_attempts = int(match.group(2))
                if attempt_num == 1:
                    trips += 1
                    trip_totals += total_attempts
    if trips == 0:
        return 2.0
    return max(1.0, trip_totals / trips)


def estimate_player_possession_rates(
    client: NBAClient,
    player_id: int,
    season: str = "2024-25",
    team_possessions_per_game: float = 100.0,
    play_by_play_payloads: Iterable[Any] | None = None,
) -> Tuple[PlayerPossessionRates, PlayerTotals]:
    payload = client.get_player_game_log(player_id=player_id, season=season)
    rows = _extract_game_log_rows(payload)
    totals = _summarize_game_logs(rows)
    if totals.games == 0:
        raise ValueError("No game log rows returned for player.")

    team_possessions_on_court = team_possessions_per_game * (totals.minutes / (48.0 * totals.games))
    player_possessions = totals.player_possessions
    usage = player_possessions / team_possessions_on_court if team_possessions_on_court > 0 else 0.0

    ft_fta_per_trip = 2.0
    if play_by_play_payloads is not None:
        ft_fta_per_trip = _estimate_ft_fta_per_trip(play_by_play_payloads, player_id)

    ft_trips = totals.fta / ft_fta_per_trip if ft_fta_per_trip > 0 else 0.0

    turnover_rate = totals.tov / player_possessions if player_possessions > 0 else 0.0
    fg2_rate = totals.fg2a / player_possessions if player_possessions > 0 else 0.0
    fg3_rate = totals.fg3a / player_possessions if player_possessions > 0 else 0.0
    ft_trip_rate = ft_trips / player_possessions if player_possessions > 0 else 0.0

    fg2_pct = totals.fg2m / totals.fg2a if totals.fg2a > 0 else 0.0
    fg3_pct = totals.fg3m / totals.fg3a if totals.fg3a > 0 else 0.0
    ft_pct = totals.ftm / totals.fta if totals.fta > 0 else 0.0

    rates = PlayerPossessionRates(
        usage=usage,
        turnover_rate=turnover_rate,
        fg2_rate=fg2_rate,
        fg3_rate=fg3_rate,
        ft_trip_rate=ft_trip_rate,
        fg2_pct=fg2_pct,
        fg3_pct=fg3_pct,
        ft_pct=ft_pct,
        ft_fta_per_trip=ft_fta_per_trip,
    ).normalized()

    return rates, totals


def validate_possession_rates(
    rates: PlayerPossessionRates,
    totals: PlayerTotals,
    tolerance: float = 0.05,
) -> CalibrationReport:
    player_possessions = totals.player_possessions
    if player_possessions <= 0:
        raise ValueError("Cannot validate rates without player possessions.")

    ft_trips = totals.fta / rates.ft_fta_per_trip if rates.ft_fta_per_trip > 0 else 0.0
    observed = {
        "turnover_rate": totals.tov / player_possessions,
        "fg2_rate": totals.fg2a / player_possessions,
        "fg3_rate": totals.fg3a / player_possessions,
        "ft_trip_rate": ft_trips / player_possessions,
        "fg2_pct": totals.fg2m / totals.fg2a if totals.fg2a > 0 else 0.0,
        "fg3_pct": totals.fg3m / totals.fg3a if totals.fg3a > 0 else 0.0,
        "ft_pct": totals.ftm / totals.fta if totals.fta > 0 else 0.0,
    }
    expected = {
        "turnover_rate": rates.turnover_rate,
        "fg2_rate": rates.fg2_rate,
        "fg3_rate": rates.fg3_rate,
        "ft_trip_rate": rates.ft_trip_rate,
        "fg2_pct": rates.fg2_pct,
        "fg3_pct": rates.fg3_pct,
        "ft_pct": rates.ft_pct,
    }

    warnings = []
    for key, obs_value in observed.items():
        exp_value = expected.get(key, 0.0)
        if abs(exp_value - obs_value) > tolerance:
            warnings.append(
                f"{key} differs by {exp_value - obs_value:+.3f} "
                f"(expected {exp_value:.3f}, observed {obs_value:.3f})"
            )
    return CalibrationReport(rates=rates, observed=observed, expected=expected, warnings=warnings)


def calibrate_player_parameters(
    client: NBAClient,
    player_id: int,
    season: str = "2024-25",
    team_possessions_per_game: float = 100.0,
    play_by_play_payloads: Iterable[Any] | None = None,
    tolerance: float = 0.05,
) -> CalibrationReport:
    rates, totals = estimate_player_possession_rates(
        client=client,
        player_id=player_id,
        season=season,
        team_possessions_per_game=team_possessions_per_game,
        play_by_play_payloads=play_by_play_payloads,
    )
    return validate_possession_rates(rates, totals, tolerance=tolerance)
