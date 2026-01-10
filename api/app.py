"""FastAPI application for RecordWatch."""
from __future__ import annotations

import os
from datetime import date, timedelta
from typing import Any, Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from nba_api.stats.endpoints.boxscoretraditionalv2 import BoxScoreTraditionalV2
from nba_api.stats.endpoints.scoreboardv2 import ScoreboardV2
from recordwatch.simulator import simulate_points_probability


app = FastAPI(title="RecordWatch API", version="0.1.0")
app.mount("/ui", StaticFiles(directory="ui", html=True), name="ui")


class ProbabilityRequest(BaseModel):
    current_points: int = Field(..., ge=0)
    remaining_possessions: int = Field(..., ge=0)
    target_total: int = Field(..., ge=0)
    player_usage: float = Field(0.20, ge=0.0, le=1.0)
    p_make_on_attempt: float = Field(0.45, ge=0.0, le=1.0)
    attempt_three_prob: float = Field(0.35, ge=0.0, le=1.0)
    sims: int = Field(20000, ge=1)


class ProbabilityResponse(BaseModel):
    probability: float


@app.get("/health")
def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/")
def root() -> dict[str, str]:
    return {"message": "RecordWatch API is running. See /docs for Swagger UI."}


@app.post("/probability", response_model=ProbabilityResponse)
def probability(request: ProbabilityRequest) -> ProbabilityResponse:
    probability_value = simulate_points_probability(
        current_points=request.current_points,
        remaining_possessions=request.remaining_possessions,
        target_total=request.target_total,
        player_usage=request.player_usage,
        p_make_on_attempt=request.p_make_on_attempt,
        attempt_three_prob=request.attempt_three_prob,
        sims=request.sims,
    )
    return ProbabilityResponse(probability=probability_value)


def _extract_dataset(payload: dict[str, Any], name: str) -> list[dict[str, Any]]:
    result_sets = payload.get("resultSets") or payload.get("resultSet") or []
    if isinstance(result_sets, dict):
        result_sets = [result_sets]
    for result in result_sets:
        if result.get("name") == name:
            headers = result.get("headers") or []
            rows = result.get("rowSet") or []
            return [dict(zip(headers, row)) for row in rows]
    return []


def _scoreboard_payload(game_date: date) -> dict[str, Any]:
    response = ScoreboardV2(game_date=game_date.strftime("%m/%d/%Y"))
    return response.get_dict() if hasattr(response, "get_dict") else {}


def _games_for_date(game_date: date) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    payload = _scoreboard_payload(game_date)
    headers = _extract_dataset(payload, "GameHeader")
    line_scores = _extract_dataset(payload, "LineScore")
    return headers, line_scores


def _format_game_score(
    game_id: str,
    headers: list[dict[str, Any]],
    line_scores: list[dict[str, Any]],
) -> str:
    header = next((item for item in headers if item.get("GAME_ID") == game_id), {})
    home_id = header.get("HOME_TEAM_ID")
    away_id = header.get("VISITOR_TEAM_ID")
    home_row = next((row for row in line_scores if row.get("GAME_ID") == game_id and row.get("TEAM_ID") == home_id), {})
    away_row = next((row for row in line_scores if row.get("GAME_ID") == game_id and row.get("TEAM_ID") == away_id), {})
    home_team = home_row.get("TEAM_ABBREVIATION", "HOME")
    away_team = away_row.get("TEAM_ABBREVIATION", "AWAY")
    home_pts = home_row.get("PTS", 0)
    away_pts = away_row.get("PTS", 0)
    return f"{away_team} {away_pts} - {home_team} {home_pts}"


def _yesterday_top_scorer() -> dict[str, Any]:
    game_date = date.today() - timedelta(days=1)
    headers, line_scores = _games_for_date(game_date)
    top_player = {"player_name": "N/A", "points": 0, "game_id": None}

    for header in headers:
        game_id = header.get("GAME_ID")
        if not game_id:
            continue
        boxscore = BoxScoreTraditionalV2(game_id=game_id)
        payload = boxscore.get_dict() if hasattr(boxscore, "get_dict") else {}
        players = _extract_dataset(payload, "PlayerStats")
        for player in players:
            points = player.get("PTS")
            if isinstance(points, (int, float)) and points > top_player["points"]:
                top_player = {
                    "player_name": player.get("PLAYER_NAME", "Unknown"),
                    "points": int(points),
                    "game_id": game_id,
                }

    game_score = "No games yesterday"
    if top_player["game_id"]:
        game_score = _format_game_score(top_player["game_id"], headers, line_scores)

    return {
        "game_score": game_score,
        "player_name": top_player["player_name"],
        "current_points": top_player["points"],
    }


@app.get("/api/leader")
def leader() -> dict[str, object]:
    today_headers, _ = _games_for_date(date.today())
    has_games_today = len(today_headers) > 0
    top_scorer = _yesterday_top_scorer()
    target_total = 70
    probability_value = 0.0
    if has_games_today:
        probability_value = simulate_points_probability(
            current_points=top_scorer["current_points"],
            remaining_possessions=0,
            target_total=target_total,
        )
    return {
        "game_score": top_scorer["game_score"],
        "quarter": 4,
        "clock": "Final",
        "current_points": top_scorer["current_points"],
        "player_name": top_scorer["player_name"],
        "target_total": target_total,
        "probability": probability_value,
    }


def render_start_command() -> str:
    port = os.getenv("PORT", "8000")
    return f"python -m uvicorn api.app:app --host 0.0.0.0 --port {port}"


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
