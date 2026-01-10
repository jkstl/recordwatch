"""Play-by-play ingestion helpers.

This module provides a small utility to convert saved play-by-play events (list
of dicts with keys like 'period','clock','personId','description','pointsTotal')
into lightweight game-state snapshots useful for the simulator.
"""
from typing import Iterable, List, Dict, Any, Tuple
import re


_SUBSTITUTION_PATTERNS = [
    r"(.+?) enters the game for (.+)",
    r"(.+?) checked in for (.+)",
    r"(.+?) replaces (.+)",
    r"(.+?) in for (.+)",
    r"(?:sub:)?\s*(.+?) for (.+)",
    r"(.+?) enters the game",
]


def _clock_to_seconds(clock: str) -> int:
    try:
        m, s = clock.split(":")
        return int(m) * 60 + int(s)
    except Exception:
        return 0


def _game_seconds_remaining(clock: str, period: int) -> int:
    if period <= 0:
        return _clock_to_seconds(clock)
    if period <= 4:
        return _clock_to_seconds(clock) + (4 - period) * 12 * 60
    return _clock_to_seconds(clock)


def _parse_score(score: Any) -> Tuple[int | None, int | None]:
    if isinstance(score, str) and "-" in score:
        parts = score.split("-")
        if len(parts) == 2:
            try:
                return int(parts[0].strip()), int(parts[1].strip())
            except ValueError:
                return None, None
    return None, None


def _coerce_score(value: Any) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if stripped.isdigit():
            return int(stripped)
    return None


def extract_play_by_play_events(pbp_payload: Any) -> List[Dict[str, Any]]:
    if isinstance(pbp_payload, list):
        return pbp_payload
    if isinstance(pbp_payload, dict):
        if "game" in pbp_payload and isinstance(pbp_payload["game"], dict):
            actions = pbp_payload["game"].get("actions")
            if isinstance(actions, list):
                return actions
        for key in ("plays", "data", "events", "actions"):
            value = pbp_payload.get(key)
            if isinstance(value, list):
                return value
    return []


def normalize_play_by_play_event(event: Dict[str, Any]) -> Dict[str, Any]:
    description = event.get("description") or event.get("actionDescription") or ""
    period = event.get("period", 0) or 0
    clock = event.get("clock", "0:00")
    score_home = _coerce_score(event.get("scoreHome"))
    score_away = _coerce_score(event.get("scoreAway"))
    if score_home is None or score_away is None:
        parsed_home, parsed_away = _parse_score(event.get("score"))
        if score_home is None:
            score_home = parsed_home
        if score_away is None:
            score_away = parsed_away

    desc_lower = description.lower()
    normalized = {
        "event_id": event.get("eventId") or event.get("actionNumber") or event.get("actionId"),
        "period": period,
        "clock": clock,
        "seconds_remaining": _game_seconds_remaining(clock, period),
        "description": description,
        "person1_id": event.get("person1Id"),
        "person2_id": event.get("person2Id"),
        "player_id": event.get("personId") or event.get("person1Id"),
        "player_name": event.get("playerName") or event.get("player_name") or event.get("player") or event.get("person1Name"),
        "points_total": event.get("pointsTotal"),
        "score_home": score_home,
        "score_away": score_away,
        "event_type": event.get("eventType") or event.get("actionType") or "",
        "is_made_shot": "makes" in desc_lower or "made" in desc_lower,
        "is_missed_shot": "misses" in desc_lower or "missed" in desc_lower,
        "is_turnover": "turnover" in desc_lower,
        "is_free_throw": "free throw" in desc_lower,
        "is_foul": "foul" in desc_lower,
        "raw": event,
    }
    return normalized


def normalize_play_by_play_events(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [normalize_play_by_play_event(ev) for ev in events]


def extract_substitution(event: Dict[str, Any], name_to_id: Dict[str, int]) -> Tuple[int | None, int | None]:
    def _norm(name: str) -> str:
        return re.sub(r"[^a-z]", "", (name or "").lower())

    p1 = event.get("person1_id") or event.get("person1Id")
    p2 = event.get("person2_id") or event.get("person2Id")
    description = event.get("description") or ""
    if p1 and p2 and ("sub" in description.lower() or "enter" in description.lower() or "replace" in description.lower()):
        return p1, p2

    match = None
    for pattern in _SUBSTITUTION_PATTERNS:
        match = re.search(pattern, description, flags=re.IGNORECASE)
        if match:
            break

    if not match:
        return None, None

    entering_name = match.group(1).strip() if match.lastindex and match.lastindex >= 1 else None
    leaving_name = match.group(2).strip() if match.lastindex and match.lastindex >= 2 else None
    entering_id = None
    leaving_id = None
    if entering_name and _norm(entering_name) in name_to_id:
        entering_id = name_to_id[_norm(entering_name)]
    if leaving_name and _norm(leaving_name) in name_to_id:
        leaving_id = name_to_id[_norm(leaving_name)]
    if event.get("player_id"):
        entering_id = event.get("player_id")
    return entering_id, leaving_id


def parse_play_by_play_events(events: List[Dict[str, Any]], player_id: int, snapshot_times: List[int]) -> List[Dict[str, Any]]:
    """Return snapshots at requested `snapshot_times` (seconds remaining).

    `events` expected as list of dicts sorted chronologically. Each event should
    contain at least `clock` (mm:ss), `period`, `personId`, and `description`.
    This is a lightweight parser and will work with saved outputs from the
    local `playbyplayv3` parser if those are converted to simple dicts.
    """

    snapshots = []
    # accumulate player points and on-court set
    player_points = 0
    on_court = set()
    # store name -> id mappings seen in events for substitution parsing
    name_to_id: Dict[str, int] = {}
    # naive approach: treat any event with 'SUB' or 'substitution' as trackable
    # iterate events newest -> oldest and create snapshots when passing snapshot_times
    # convert snapshot_times (seconds remaining) into descending order
    times = sorted(snapshot_times, reverse=True)
    next_idx = 0

    # build a time-annotated list
    annotated = []
    normalized_events = normalize_play_by_play_events(events)
    for ev in normalized_events:
        annotated.append((ev["seconds_remaining"], ev))

    # sort descending by seconds remaining
    annotated.sort(key=lambda x: x[0], reverse=True)

    # helper to normalize player names for mapping
    def _norm(name: str) -> str:
        return re.sub(r"[^a-z]", "", (name or "").lower())

    for sec, ev in annotated:
        # collect name->id mapping from events when possible
        pid = ev.get("player_id")
        pname = ev.get("player_name")
        if pid and pname:
            name_to_id[_norm(pname)] = pid

        entering_id, leaving_id = extract_substitution(ev, name_to_id)
        if entering_id:
            on_court.add(entering_id)
        if leaving_id and leaving_id in on_court:
            on_court.remove(leaving_id)

        pts_total = ev.get("points_total")
        pid = ev.get("player_id")
        if pid == player_id and isinstance(pts_total, int):
            player_points = pts_total
        else:
            if isinstance(pts_total, int) and pname and _norm(pname) in name_to_id and name_to_id[_norm(pname)] == player_id:
                player_points = pts_total

        # emit snapshots if we've reached a requested time
        while next_idx < len(times) and sec <= times[next_idx]:
            snapshots.append({
                "time_remaining_sec": times[next_idx],
                "current_points": player_points,
                "on_court_player_ids": list(on_court),
                "score_difference": 0,
            })
            next_idx += 1

    # fill remaining with last-known state
    while next_idx < len(times):
        snapshots.append({
            "time_remaining_sec": times[next_idx],
            "current_points": player_points,
            "on_court_player_ids": list(on_court),
            "score_difference": 0,
        })
        next_idx += 1

    return snapshots
