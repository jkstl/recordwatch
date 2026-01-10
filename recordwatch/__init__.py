"""RecordWatch package - simple scaffold for points-record probability modeling."""

__version__ = "0.1.0"

from .nba_client import NBAClient
from .realtime import GameState, stream_probability_updates
from .simulator import simulate_points_probability

__all__ = [
    "NBAClient",
    "GameState",
    "simulate_points_probability",
    "stream_probability_updates",
]
