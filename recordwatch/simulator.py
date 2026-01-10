"""Simple possession-level Monte Carlo simulator for player points probability."""
from __future__ import annotations

from dataclasses import dataclass, field
import random
from typing import Optional

from .models import PlayerPossessionRates


@dataclass(frozen=True)
class GameContext:
    score_margin: int = 0
    seconds_remaining: int = 0
    on_court_player_ids: tuple[int, ...] = ()


@dataclass(frozen=True)
class ContextModifier:
    usage_multiplier: float = 1.0
    fg3_rate_multiplier: float = 1.0
    ft_trip_rate_multiplier: float = 1.0

    def combined(self, other: "ContextModifier") -> "ContextModifier":
        return ContextModifier(
            usage_multiplier=self.usage_multiplier * other.usage_multiplier,
            fg3_rate_multiplier=self.fg3_rate_multiplier * other.fg3_rate_multiplier,
            ft_trip_rate_multiplier=self.ft_trip_rate_multiplier * other.ft_trip_rate_multiplier,
        )


@dataclass(frozen=True)
class ContextTuning:
    lineup_usage_boosts: dict[frozenset[int], float] = field(default_factory=dict)
    score_margin_modifiers: list[tuple[int, int, ContextModifier]] = field(default_factory=list)
    time_remaining_modifiers: list[tuple[int, int, ContextModifier]] = field(default_factory=list)


def _resolve_context_modifier(context: GameContext, tuning: Optional[ContextTuning]) -> ContextModifier:
    if tuning is None:
        return ContextModifier()

    modifier = ContextModifier()
    if context.on_court_player_ids and tuning.lineup_usage_boosts:
        on_court_set = set(context.on_court_player_ids)
        for lineup, boost in tuning.lineup_usage_boosts.items():
            if lineup.issubset(on_court_set):
                modifier = modifier.combined(ContextModifier(usage_multiplier=boost))

    for lower, upper, score_modifier in tuning.score_margin_modifiers:
        if lower <= context.score_margin <= upper:
            modifier = modifier.combined(score_modifier)

    for lower, upper, time_modifier in tuning.time_remaining_modifiers:
        if lower <= context.seconds_remaining <= upper:
            modifier = modifier.combined(time_modifier)

    return modifier


def _apply_context_rates(rates: PlayerPossessionRates, modifier: ContextModifier) -> PlayerPossessionRates:
    adjusted = PlayerPossessionRates(
        usage=rates.usage * modifier.usage_multiplier,
        turnover_rate=rates.turnover_rate,
        fg2_rate=rates.fg2_rate,
        fg3_rate=rates.fg3_rate * modifier.fg3_rate_multiplier,
        ft_trip_rate=rates.ft_trip_rate * modifier.ft_trip_rate_multiplier,
        fg2_pct=rates.fg2_pct,
        fg3_pct=rates.fg3_pct,
        ft_pct=rates.ft_pct,
        ft_fta_per_trip=rates.ft_fta_per_trip,
    )
    return adjusted.normalized()


def _legacy_rates(
    player_usage: float,
    p_make_on_attempt: float,
    attempt_three_prob: float,
) -> PlayerPossessionRates:
    return PlayerPossessionRates(
        usage=player_usage,
        turnover_rate=0.0,
        fg2_rate=1.0 - attempt_three_prob,
        fg3_rate=attempt_three_prob,
        ft_trip_rate=0.0,
        fg2_pct=p_make_on_attempt,
        fg3_pct=p_make_on_attempt,
        ft_pct=0.75,
    )


def _sample_possession_points(rates: PlayerPossessionRates) -> int:
    if random.random() >= rates.usage:
        return 0

    roll = random.random()
    if roll < rates.turnover_rate:
        return 0
    roll -= rates.turnover_rate

    if roll < rates.fg2_rate:
        return 2 if random.random() < rates.fg2_pct else 0
    roll -= rates.fg2_rate

    if roll < rates.fg3_rate:
        return 3 if random.random() < rates.fg3_pct else 0
    roll -= rates.fg3_rate

    if roll < rates.ft_trip_rate:
        attempts = int(rates.ft_fta_per_trip)
        remainder = rates.ft_fta_per_trip - attempts
        if random.random() < remainder:
            attempts += 1
        attempts = max(1, attempts)
        points = 0
        for _ in range(attempts):
            if random.random() < rates.ft_pct:
                points += 1
        return points

    return 0


def simulate_points_probability(
    current_points: int,
    remaining_possessions: int,
    target_total: int,
    player_usage: float = 0.20,
    p_make_on_attempt: float = 0.45,
    attempt_three_prob: float = 0.35,
    player_rates: PlayerPossessionRates | None = None,
    context: GameContext | None = None,
    context_tuning: ContextTuning | None = None,
    sims: int = 20000,
) -> float:
    """Estimate probability the player reaches `target_total` using Monte Carlo.

    Args:
        current_points: current points scored by the player.
        remaining_possessions: estimated number of possessions remaining in game.
        target_total: goal points (record threshold).
        player_usage: probability the player is the shooter on a given offensive possession.
        p_make_on_attempt: probability the player's shot attempt results in points.
        attempt_three_prob: conditional probability that a made attempt is a 3.
        player_rates: possession model rates (preferred).
        context: current game context for lineup/score/time adjustments.
        context_tuning: adjustments to apply to base rates from context.
        sims: Monte Carlo sample size.

    Returns:
        Estimated probability (0.0 - 1.0).
    """
    success = 0
    needed = max(0, target_total - current_points)
    if needed == 0:
        return 1.0

    base_rates = player_rates or _legacy_rates(
        player_usage=player_usage,
        p_make_on_attempt=p_make_on_attempt,
        attempt_three_prob=attempt_three_prob,
    )
    if context is not None:
        modifier = _resolve_context_modifier(context, context_tuning)
        base_rates = _apply_context_rates(base_rates, modifier)

    for _ in range(sims):
        pts = 0
        for _ in range(remaining_possessions):
            pts += _sample_possession_points(base_rates)
            # Early exit if achieved
            if pts >= needed:
                success += 1
                break

    return success / sims
