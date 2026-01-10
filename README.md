# RecordWatch

Scaffold for the RecordWatch project — tools to estimate the probability a player breaks an individual points record using NBA play-by-play and game-log data.

Quickstart

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Example usage (Python):

```py
from recordwatch import simulate_points_probability

prob = simulate_points_probability(current_points=60, remaining_possessions=40, target_total=70)
print(f"Probability: {prob:.2%}")
```

Pushing to remote

This scaffold attempts to initialize a git repo and push to a remote, but
you may need to authenticate when pushing. If push fails locally, run:

```powershell
cd RecordWatch
git remote add origin https://github.com/jkstl/recordwatch
git branch -M main
git push -u origin main
```

Run the UI + API locally

1. Create a virtual environment and install deps:

```powershell
cd RecordWatch
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

2. Start the API server:

```powershell
python -m uvicorn api.app:app --host 0.0.0.0 --port 8000
```

3. Open http://localhost:8000/ui in your browser (or http://localhost:8000/docs for Swagger UI).

Substitution parsing details

- The ingest helper `recordwatch.ingest.parse_play_by_play_events` contains heuristics
	to detect substitutions from play-by-play `description` text and from explicit
	`person1Id`/`person2Id` fields when present.
- Patterns supported include phrases like:
	- "X enters the game for Y"
	- "X checked in for Y"
	- "X replaces Y"
	- "Sub: X for Y"
	- "X in for Y"
	- feeds providing `person1Id` / `person2Id` where `person1Id` is entering and `person2Id` is leaving
- The parser uses a name normalization heuristic to map player names to IDs it has seen earlier in the event stream. It's intentionally lightweight; if you have saved play-by-play JSONs we can refine patterns to match your data source precisely.

Benchmarking

1. Generate backtest results (example):

```bash
python -m recordwatch.backtest --input benchmarks/template_game_set.json --output backtest_results.json
```

2. Append the results to the benchmark history file:

```bash
python -m recordwatch.benchmark --results backtest_results.json --history benchmarks/history.jsonl --label "baseline"
```

3. Compare a new run to a baseline:

```bash
python -m recordwatch.benchmark --results new_backtest.json --baseline backtest_results.json --no-append
```

Development notes

- Tests cover substitution parsing, the simulator, RAG retrieval, and a small backtest harness.
- To run tests:

```powershell
cd RecordWatch
python -m unittest discover -s tests -p "test_*.py" -v
```

Render deployment

- Build command: `pip install -r requirements.txt`
- Start command: `python -m uvicorn api.app:app --host 0.0.0.0 --port $PORT`
- After deploy, use the Render service URL (e.g., `https://your-service.onrender.com/`) instead of `localhost`.
  - UI: `https://your-service.onrender.com/ui`
  - API docs: `https://your-service.onrender.com/docs`
