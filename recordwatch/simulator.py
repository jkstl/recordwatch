"""Simple possession-level Monte Carlo simulator for player points probability.

This is a baseline model intended as a starting point. It simulates remaining
possessions and the chance the target player scores on a possession.
"""
import random
from typing import Literal


def _sample_points(attempt_three_prob: float = 0.35) -> int:
    """Sample points for a successful scoring attempt (2 or 3).

    This utility assumes no free-throw sequences; free-throw handling can be
    added later.
    """
    return 3 if random.random() < attempt_three_prob else 2


def simulate_points_probability(
    current_points: int,
    remaining_possessions: int,
    target_total: int,
    player_usage: float = 0.20,
    p_make_on_attempt: float = 0.45,
    attempt_three_prob: float = 0.35,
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
        sims: Monte Carlo sample size.

    Returns:
        Estimated probability (0.0 - 1.0).
    """
    success = 0
    needed = max(0, target_total - current_points)
    if needed == 0:
        return 1.0

    for _ in range(sims):
        pts = 0
        for _ in range(remaining_possessions):
            # Does the player take a shot this possession?
            if random.random() < player_usage:
                # Attempt occurs; does it go in?
                if random.random() < p_make_on_attempt:
                    pts += _sample_points(attempt_three_prob)
            # Early exit if achieved
            if pts >= needed:
                success += 1
                break

    return success / sims
