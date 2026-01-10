# Benchmark history template

Use this folder to track model evaluation results over time.

## Typical workflow

1. Generate backtest results (example):

```bash
python -m recordwatch.backtest --input data/historical_games.json --output backtest_results.json
```

2. Append the results to the benchmark history file:

```bash
python -m recordwatch.benchmark --results backtest_results.json --history benchmarks/history.jsonl --label "baseline"
```

3. Compare a new run to a baseline:

```bash
python -m recordwatch.benchmark --results new_backtest.json --baseline backtest_results.json --no-append
```

## Output format

Each line in `benchmarks/history.jsonl` is a JSON object with:

- `label`: identifier for the run.
- `created_at`: timestamp.
- `metrics`: summary metrics from the backtest (e.g., Brier score, log loss).
- `settings`: simulator settings used for the run.
