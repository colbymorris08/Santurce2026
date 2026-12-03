#!/usr/bin/env python3
"""Fetch Arturo Disla (MLBAM 815697, MAY #42) game logs / year-by-year / splits / game feeds.

Sources: MLB Stats API (statsapi.mlb.com) + Baseball Savant statcast csv (spring training 2025).
Writes raw JSON under runs/dec3/ (cached; no stats are invented).
"""
from __future__ import annotations

import csv
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "runs" / "dec3"
OUT.mkdir(parents=True, exist_ok=True)
PID = 815697
API = f"https://statsapi.mlb.com/api/v1/people/{PID}"


def get(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.load(urllib.request.urlopen(req, timeout=60))


def main() -> None:
    person = get(API + "?hydrate=currentTeam")["people"][0]
    (OUT / "disla_person.json").write_text(json.dumps(person, indent=1))

    yby = {}
    for key, q in {
        "milb": "leagueListId=milb_all",
        "winter": "sportId=17",
        "spring": "gameType=S",
        "mlb": "sportId=1",
    }.items():
        yby[key] = get(f"{API}/stats?group=hitting&stats=yearByYear&{q}")
    (OUT / "disla_yearbyyear.json").write_text(json.dumps(yby, indent=1))

    logs = []
    for label, q in [
        ("WIN 2024-25 ABL", "sportId=17&season=2024"),
        ("WIN 2025-26", "sportId=17&season=2025"),
        ("WIN 2026-27", "sportId=17&season=2026"),
        ("ST 2025", "gameType=S&season=2025"),
        ("ST 2026", "gameType=S&season=2026"),
    ]:
        y = get(f"{API}/stats?group=hitting&stats=gameLog&{q}")
        for s in y.get("stats", []):
            for sp in s.get("splits", []):
                logs.append(
                    {
                        "bucket": label,
                        "date": sp["date"],
                        "gamePk": sp["game"]["gamePk"],
                        "league": (sp.get("league") or {}).get("name"),
                        "team": sp["team"]["name"],
                        "opp": (sp.get("opponent") or {}).get("name"),
                        "isHome": sp.get("isHome"),
                        "gameType": sp.get("gameType"),
                        "stat": sp["stat"],
                    }
                )
    (OUT / "disla_gamelogs.json").write_text(json.dumps(logs, indent=1))

    for g in logs:
        if g["bucket"].startswith("WIN 2024"):
            continue
        f = OUT / f"feed_{g['gamePk']}.json"
        if not f.exists():
            f.write_text(json.dumps(get(f"https://statsapi.mlb.com/api/v1.1/game/{g['gamePk']}/feed/live")))

    url = (
        "https://baseballsavant.mlb.com/statcast_search/csv?all=true&hfGT=S%7C&hfSea=2025%7C"
        f"&player_type=batter&batters_lookup%5B%5D={PID}&type=details"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    (OUT / "savant_spring2025.csv").write_bytes(urllib.request.urlopen(req, timeout=60).read())
    print("ok", len(logs), "games")


if __name__ == "__main__":
    main()
