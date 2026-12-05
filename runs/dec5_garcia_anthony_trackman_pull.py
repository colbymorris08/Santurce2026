#!/usr/bin/env python3
"""Pull Anthony Garcia Trackman: batterAggregated L/R pitcher hand + single-session PBP."""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs"))
import nov23_trackman_reports_pull as T  # noqa: E402

PLAYER = {"id": "1643f310-92d1-4075-b6e7-7dce1f223ee2", "name": "Garcia, Anthony"}
TEAM_NAME = "Cangrejeros de Santurce"
DR = [{"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}]
HANDS_DIR = ROOT / "data" / "trackman" / "batters_hand"
SS_DIR = ROOT / "data" / "trackman" / "raw" / "batter_single_session"
CFG = json.loads((ROOT / "data" / "trackman" / "raw" / "batter_org_layout.json").read_text())["configData"]

NAMES = "GameStats ContactPoint BattingStat_1 BattingStat_2 BattingStat_3 BattingStat_4 BattingStat_5 BattingStat_6 PitchLocation PitchByPitchStats".split()
SCFG: dict = {}
for i, n in enumerate(NAMES):
    bn, _, suf = n.partition("_")
    sx = f"_{suf}" if suf else ""
    SCFG[f"batterSingleSession{bn}ChartConfig{sx}"] = {
        "chartId": f"BatterSingleSession{bn}Chart{sx}",
        "chartDrawingInfo": {"width": 3, "height": 3, "position": {"x": 0, "y": i * 3}},
        "isHidden": False,
    }


def token() -> str:
    for line in (ROOT / ".env.trackman").read_text().splitlines():
        if line.startswith("TRACKMAN_REPORTS_TOKEN="):
            return line.split("=", 1)[1].strip()
    tok = os.environ.get("TRACKMAN_REPORTS_TOKEN", "").strip()
    if not tok:
        raise SystemExit("TRACKMAN_REPORTS_TOKEN missing")
    return tok


def pitch_rows(merged: dict) -> list[dict]:
    return (
        (merged.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    )


def pull_agg(tok: str, team: dict, hand: str) -> dict:
    content = {
        "pitchTagging": "Auto",
        "playerHandedness": hand,
        "pitchGrouping": "Types",
        "pitchTypes": T.PITCHER_CONTENT["pitchTypes"],
        "pitchTypeGroups": T.PITCHER_CONTENT["pitchTypeGroups"],
    }
    payload = {
        "gameType": T.GAME_TYPE,
        "dateRanges": DR,
        "seasonNames": ["2026"],
        "level": T.LEVEL,
        "team": team,
        "players": [PLAYER],
        "reportContentConfig": content,
        "configData": CFG,
    }
    g = T.api_post(tok, "/api/v1/Report/sessionReviewReport/batterAggregated/generate", payload)
    merged = T.merge_charts(g["body"] if g["status"] == 200 else None)
    return {"http_status": g["status"], "reportContentConfig": content, "merged": merged, "raw": g}


def main() -> None:
    tok = token()
    HANDS_DIR.mkdir(parents=True, exist_ok=True)
    SS_DIR.mkdir(parents=True, exist_ok=True)

    bt = T.api_post(tok, "/api/v1/Lookup/batter/teams", {"dateRanges": DR, "levelId": T.LEVEL["id"], "gameType": "All"})
    if bt["status"] != 200:
        raise SystemExit(f"batter teams: {bt['status']}")
    team = next(t for t in bt["body"] if t["name"] == TEAM_NAME)

    report = {
        "player": PLAYER,
        "team": team,
        "date_ranges": DR,
        "source": "trackman batterAggregated playerHandedness Both/Left/Right + batterSingleSession PBP",
        "hands": {},
        "chart_keys_by_hand": {},
        "single_sessions": [],
    }

    for label, hand in (("Both", "Both"), ("vs_LHP", "Left"), ("vs_RHP", "Right")):
        r = pull_agg(tok, team, hand)
        merged = r["merged"]
        rows = pitch_rows(merged)
        n = sum(x["pitches"] for x in rows)
        report["hands"][label] = {
            "http_status": r["http_status"],
            "pitches": n,
            "statsByPitchType": rows,
            "merged": merged,
        }
        report["chart_keys_by_hand"][label] = sorted(merged.keys())
        stem = f"cangrejeros_de_santurce_garcia_anthony_{label.lower()}"
        (HANDS_DIR / f"{stem}.json").write_text(
            json.dumps(
                {
                    "summary": {
                        "name": PLAYER["name"],
                        "hand_filter": hand,
                        "label": label,
                        "pitches": n,
                        "http_status": r["http_status"],
                        "chart_keys": sorted(merged.keys()),
                    },
                    "merged": merged,
                },
                indent=2,
            )
            + "\n"
        )
        print(f"agg {label} status={r['http_status']} pitches={n} keys={len(merged)}", flush=True)
        time.sleep(0.2)

    # Single-session PBP (2026-27 window)
    ss = T.api_post(
        tok,
        "/api/v1/Lookup/batter/sessions",
        {
            "dateRanges": DR,
            "levelId": T.LEVEL["id"],
            "teamId": team["id"],
            "playerIds": [PLAYER["id"]],
            "gameType": "All",
        },
    )
    sessions = ss["body"] if ss["status"] == 200 and isinstance(ss["body"], list) else []
    print(f"sessions {len(sessions)} status={ss['status']}", flush=True)

    all_pitches: list[dict] = []
    for sess in sessions:
        payload = {
            "gameType": T.GAME_TYPE,
            "dateRanges": DR,
            "seasonNames": ["2026"],
            "level": T.LEVEL,
            "team": team,
            "players": [PLAYER],
            "sessions": [{"id": sess["id"], "name": sess["game"], "gameDate": sess["gameDate"]}],
            "reportContentConfig": {
                "pitchTagging": "Auto",
                "playerHandedness": "Both",
                "pitchGrouping": "Types",
                "pitchTypes": T.PITCHER_CONTENT["pitchTypes"],
                "pitchTypeGroups": T.PITCHER_CONTENT["pitchTypeGroups"],
            },
            "configData": SCFG,
        }
        g = T.api_post(tok, "/api/v1/Report/sessionReviewReport/batterSingleSession/generate", payload)
        merged = T.merge_charts(g["body"] if g["status"] == 200 else None)
        rows = (merged.get("batterSingleSessionPitchByPitchStatsChartData") or {}).get("pitchByPitchStats") or []
        fn = f"garcia_anthony_{sess['gameDate'][:10]}_{sess['id'][:8]}.json"
        (SS_DIR / fn).write_text(
            json.dumps({"player": PLAYER, "team": team, "session": sess, "http_status": g["status"], "merged": merged}, indent=2)
            + "\n"
        )
        for row in rows:
            row = dict(row)
            row["session_id"] = sess["id"]
            row["game_date"] = sess["gameDate"]
            row["game"] = sess["game"]
            all_pitches.append(row)
        report["single_sessions"].append(
            {"date": sess["gameDate"], "game": sess["game"], "status": g["status"], "pitches": len(rows)}
        )
        print(f"  {sess['gameDate'][:10]} {sess['game'][:40]} pitches={len(rows)} status={g['status']}", flush=True)
        time.sleep(0.12)

    (HANDS_DIR / "garcia_anthony_pbp_all.json").write_text(json.dumps(all_pitches, indent=2) + "\n")
    (ROOT / "runs" / "dec5_garcia_anthony_trackman_pull_report.json").write_text(json.dumps(report, indent=2, default=str) + "\n")
    print(f"total pbp pitches {len(all_pitches)}", flush=True)


if __name__ == "__main__":
    main()