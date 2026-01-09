"""RecordWatch package - simple scaffold for points-record probability modeling."""

__version__ = "0.1.0"

from .nba_client import NBAClient
from .simulator import simulate_points_probability

__all__ = ["NBAClient", "simulate_points_probability"]
