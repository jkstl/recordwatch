"""Minimal NBA client wrapper using local `nba_api` copy in the workspace.

Provides simple helpers to fetch play-by-play and player game logs.
"""
from typing import Any, Dict

try:
    from nba_api.stats.endpoints.playbyplayv3 import PlayByPlayV3
    from nba_api.stats.endpoints.playergamelog import PlayerGameLog
except Exception:
    PlayByPlayV3 = None
    PlayerGameLog = None


class NBAClient:
    def __init__(self, proxy: Any = None, headers: Dict[str, str] | None = None):
        self.proxy = proxy
        self.headers = headers

    def get_play_by_play(self, game_id: str, start_period: int = 1, end_period: int = 4):
        """Return normalized play-by-play dataset for a game.

        Returns a dict-like object produced by the local nba_api parser.
        """
        if PlayByPlayV3 is None:
            raise RuntimeError("PlayByPlayV3 endpoint is not available in the local nba_api")
        pbp = PlayByPlayV3(game_id=game_id, start_period=start_period, end_period=end_period, proxy=self.proxy, headers=self.headers)
        return pbp.play_by_play.get_dict() if hasattr(pbp.play_by_play, 'get_dict') else pbp.play_by_play.data

    def get_player_game_log(self, player_id: int, season: str = "2024-25"):
        """Return player's game logs for a given season.

        Note: `PlayerGameLog` usage may vary depending on the local nba_api version.
        """
        if PlayerGameLog is None:
            raise RuntimeError("PlayerGameLog endpoint is not available in the local nba_api")
        pgl = PlayerGameLog(player_id=player_id, season=season, proxy=self.proxy, headers=self.headers)
        # PlayerGameLog returns datasets under .get_data_sets via its response object
        try:
            return pgl.get_dict()
        except Exception:
            # Fallback to inspecting attributes
            return getattr(pgl, 'data_sets', None)
