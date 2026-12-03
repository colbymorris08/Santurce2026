#!/usr/bin/env python3
"""Pull Zach Penrod (Criollos de Caguas) LBPRC 2026 Trackman pitcherAggregated: Both / vs LHH / vs RHH.
Saves data/trackman/penrod/penrod_zach_hands.json (token read from .env.trackman, never printed)."""
from __future__ import annotations
import importlib.util, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pull", ROOT / "runs" / "nov23_trackman_reports_pull.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
tok = next(l.split("=", 1)[1].strip().strip("\"'") for l in (ROOT / ".env.trackman").read_text().splitlines()
           if l.startswith("TRACKMAN_REPORTS_TOKEN"))
teams = m.api_post(tok, "/api/v1/Lookup/pitcher/teams", {"dateRanges": m.DATE_RANGES, "levelId": m.LEVEL["id"], "gameType": "All"})
assert teams["status"] == 200, teams["status"]
out = {"name": "Penrod, Zach", "hands": {}}
for team in teams["body"]:
    pr = m.api_post(tok, "/api/v1/Lookup/pitchers", {"dateRanges": m.DATE_RANGES, "levelId": m.LEVEL["id"], "teamId": team["id"]})
    for p in pr["body"] if pr["status"] == 200 else []:
        if "penrod" not in p["name"].lower():
            continue
        out.update({"team": team["name"], "trackman_id": p["id"], "player": p})
        for hand in ("Both", "Left", "Right"):
            c = dict(m.PITCHER_CONTENT); c["playerHandedness"] = hand
            g = m.api_post(tok, "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate", {
                "gameType": m.GAME_TYPE, "dateRanges": m.DATE_RANGES, "seasonNames": m.SEASON_NAMES, "level": m.LEVEL,
                "team": team, "players": [p], "reportContentConfig": c, "configData": m.PITCHER_CONFIG})
            mg = m.merge_charts(g["body"]) if g["status"] == 200 else {}
            out["hands"][hand] = {
                "http_status": g["status"],
                "statsByPitchType": (mg.get("pitcherSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or [],
                "velo_ranges": (mg.get("pitcherSessionPitchTypeRangesChartData") or {}).get("pitchTypeRanges") or [],
            }
d = ROOT / "data" / "trackman" / "penrod"; d.mkdir(parents=True, exist_ok=True)
(d / "penrod_zach_hands.json").write_text(json.dumps(out, indent=1) + "\n")
for h, v in out["hands"].items():
    print(h, v["http_status"], [(r["pitchType"], r["pitches"]) for r in v["statsByPitchType"]])
