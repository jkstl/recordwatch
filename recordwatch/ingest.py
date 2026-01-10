"""Play-by-play ingestion helpers.

This module provides a small utility to convert saved play-by-play events (list
of dicts with keys like 'period','clock','personId','description','pointsTotal')
into lightweight game-state snapshots useful for the simulator.
"""
from typing import List, Dict, Any, Tuple
import re


def parse_play_by_play_events(events: List[Dict[str, Any]], player_id: int, snapshot_times: List[int]) -> List[Dict[str, Any]]:
    """Return snapshots at requested `snapshot_times` (seconds remaining).

    `events` expected as list of dicts sorted chronologically. Each event should
    contain at least `clock` (mm:ss), `period`, `personId`, and `description`.
    This is a lightweight parser and will work with saved outputs from the
    local `playbyplayv3` parser if those are converted to simple dicts.
    """
    def clock_to_seconds(clock: str, period: int) -> int:
        # clock format 'MM:SS' for the period; convert to game seconds remaining
        try:
            m, s = clock.split(":")
            return int(m) * 60 + int(s)
        except Exception:
            return 0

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
    for ev in events:
        clock = ev.get("clock", "0:00")
        period = ev.get("period", 0)
        sec = clock_to_seconds(clock, period) + (4 - period) * 12 * 60
        annotated.append((sec, ev))

    # sort descending by seconds remaining
    annotated.sort(key=lambda x: x[0], reverse=True)

    # helper to normalize player names for mapping
    def _norm(name: str) -> str:
        return re.sub(r"[^a-z]", "", (name or "").lower())

    # common regex patterns to capture entering/leaving names in descriptions
    patterns = [
        r"(.+?) enters the game for (.+)",
        r"(.+?) checked in for (.+)",
        r"(.+?) replaces (.+)",
        r"(.+?) in for (.+)",
        r"(?:sub:)?\s*(.+?) for (.+)",
        r"(.+?) enters the game",  # fallback: only entering name
    ]

    for sec, ev in annotated:
        # collect name->id mapping from events when possible
        pid = ev.get("personId") or ev.get("person1Id")
        pname = ev.get("playerName") or ev.get("player_name") or ev.get("player") or ev.get("person1Name")
        if pid and pname:
            name_to_id[_norm(pname)] = pid

        # Prefer explicit substitution fields if present (common in some feeds)
        p1 = ev.get("person1Id")
        p2 = ev.get("person2Id")
        desc = (ev.get("description") or "")
        ldesc = desc.lower()
        if p1 and p2 and ("sub" in ldesc or "enter" in ldesc or "replace" in ldesc):
            # assume person1Id is entering, person2Id is leaving
            on_court.add(p1)
            if p2 in on_court:
                on_court.remove(p2)
        else:
            # try regex patterns on description to extract names
            m = None
            for pat in patterns:
                m = re.search(pat, desc, flags=re.IGNORECASE)
                if m:
                    break

            if m:
                entering_name = m.group(1).strip() if m.lastindex >= 1 else None
                leaving_name = m.group(2).strip() if m.lastindex >= 2 else None
                entering_id = None
                leaving_id = None
                # try to resolve by normalized name
                if entering_name and _norm(entering_name) in name_to_id:
                    entering_id = name_to_id[_norm(entering_name)]
                if leaving_name and _norm(leaving_name) in name_to_id:
                    leaving_id = name_to_id[_norm(leaving_name)]
                # if event has a personId and pattern ambiguous, prefer that as entering actor
                if ev.get("personId"):
                    entering_id = ev.get("personId")
                if entering_id:
                    on_court.add(entering_id)
                if leaving_id and leaving_id in on_court:
                    on_court.remove(leaving_id)
        # update points
        pts_total = ev.get("pointsTotal")
        # prefer explicit personId if present
        pid = ev.get("personId")
        if pid == player_id and isinstance(pts_total, int):
            player_points = pts_total
        else:
            # some datasets include playerName and pointsTotal together; check mapping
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
