#!/usr/bin/env python3
"""Dec 2: pull LBPRC 2026 Trackman pitcherAggregated split by BATTER hand (Left / Right) for >10 IP arms.

The pitcherAggregated report takes reportContentConfig.playerHandedness in {Both, Left, Right}
(batter side). Both = Left + Right (verified). Output: data/trackman/pitchers_hand/<stem>.json
  {name, team, trackman_id, source, date_ranges, vs_LHH: {pitchType: pitches}, vs_RHH: {...}, both_check}

Auth: TRACKMAN_REPORTS_TOKEN in .env.trackman (refresh with runs/dec1_trackman_login_token.py).
Usage: python3 runs/dec2_trackman_pitcher_hand_pull.py
"""
from __future__ import annotations

import glob
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import build_ligapr_daily as ligapr  # noqa: E402
import nov23_trackman_reports_pull as T  # noqa: E402
import dec2_trackman_pitcher_usage as U  # noqa: E402

OUT = ROOT / "data" / "trackman" / "pitchers_hand"


def token() -> str:
    for line in (ROOT / ".env.trackman").read_text().splitlines():
        if line.startswith("TRACKMAN_REPORTS_TOKEN="):
            return line.split("=", 1)[1].strip()
    return os.environ["TRACKMAN_REPORTS_TOKEN"]


def counts(body) -> dict[str, int]:
    merged = T.merge_charts(body)
    rows = (merged.get("pitcherSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    return {r["pitchType"]: int(r.get("pitches") or 0) for r in rows if r.get("pitchType")}


def main() -> None:
    tok = token()
    OUT.mkdir(parents=True, exist_ok=True)
    pitching = json.loads((ROOT / "data" / "lbprc_2026_27_pitching.json").read_text())
    qual = {}
    for team, rows in (pitching.get("teams") or {}).items():
        for r in rows or []:
            v = U.ip_float(r.get("ip"))
            if v is not None and v > U.IP_MIN:
                qual[ligapr.norm_name(r["name"])] = (team, r["name"], r["ip"])
    todo = []
    for f in sorted(glob.glob(str(ROOT / "data/trackman/raw/pitcher_*.json"))):
        d = json.loads(Path(f).read_text())
        if "player" not in d:
            continue
        if U.tm_key(d["player"]["name"]) in qual:
            todo.append((f, d))
    print(f"qualified={len(qual)} raw files={len(todo)}", flush=True)
    for f, d in todo:
        p, team = d["player"], d["team"]
        res = {}
        status = {}
        for label, hand in (("vs_LHH", "Left"), ("vs_RHH", "Right")):
            content = dict(T.PITCHER_CONTENT)
            content["playerHandedness"] = hand
            g = T.api_post(
                tok,
                "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate",
                {
                    "gameType": T.GAME_TYPE,
                    "dateRanges": T.DATE_RANGES,
                    "seasonNames": T.SEASON_NAMES,
                    "level": T.LEVEL,
                    "team": team,
                    "players": [p],
                    "reportContentConfig": content,
                    "configData": T.PITCHER_CONFIG,
                },
            )
            status[label] = g["status"]
            res[label] = counts(g["body"]) if g["status"] == 200 else {}
            time.sleep(0.15)
        stem = f"{T.slug(team['name'])}_{T.slug(p['name'])}"
        doc = {
            "name": p["name"],
            "trackman_id": p["id"],
            "team": team["name"],
            "season": "LBPRC 2026",
            "source": "trackman_reports_pitcherAggregated playerHandedness=Left/Right (batter side)",
            "date_ranges": T.DATE_RANGES,
            "http_status": status,
            "vs_LHH": res["vs_LHH"],
            "vs_RHH": res["vs_RHH"],
            # Loader schema used by dec2_trackman_pitcher_usage.py
            "hands": {
                h: {
                    "http_status": status[k],
                    "statsByPitchType": [{"pitchType": t, "pitches": n} for t, n in res[k].items()],
                }
                for h, k in (("Left", "vs_LHH"), ("Right", "vs_RHH"))
            },
        }
        (OUT / f"{stem}.json").write_text(json.dumps(doc, indent=2) + "\n")
        print(
            f"{p['name']:<24} {team['name']:<26} L={sum(res['vs_LHH'].values()):<4} R={sum(res['vs_RHH'].values()):<4} {status}",
            flush=True,
        )


if __name__ == "__main__":
    main()
