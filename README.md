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
