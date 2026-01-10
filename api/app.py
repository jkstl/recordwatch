"""FastAPI application for RecordWatch."""
from __future__ import annotations

import os
from typing import Optional

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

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


@app.get("/api/leader")
def leader() -> dict[str, object]:
    current_points = 61
    remaining_possessions = 38
    target_total = 70
    probability_value = simulate_points_probability(
        current_points=current_points,
        remaining_possessions=remaining_possessions,
        target_total=target_total,
    )
    return {
        "game_score": "LAL 108 - BOS 104",
        "quarter": 4,
        "clock": "02:41",
        "current_points": current_points,
        "player_name": "Demo Player",
        "target_total": target_total,
        "probability": probability_value,
    }


def render_start_command() -> str:
    port = os.getenv("PORT", "8000")
    return f"python -m uvicorn api.app:app --host 0.0.0.0 --port {port}"


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("api.app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
