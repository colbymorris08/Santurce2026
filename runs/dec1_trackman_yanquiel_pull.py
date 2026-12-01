#!/usr/bin/env python3
"""Pull FULL Trackman batter data for Yanquiel Fernandez (CAG) + refresh Edwin Arroyo (SAN).

Uses TRACKMAN_REPORTS_TOKEN from .env.trackman. Windows: 2026-27 winter plus Jan 2026 (prior winter).
"""
from __future__ import annotations
import json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs"))
import nov23_trackman_reports_pull as T  # noqa: E402

for line in (ROOT / ".env.trackman").read_text().splitlines():
    if line.startswith("TRACKMAN_REPORTS_TOKEN="):
        os.environ["TRACKMAN_REPORTS_TOKEN"] = line.split("=", 1)[1].strip()
TOKEN = os.environ["TRACKMAN_REPORTS_TOKEN"]
LEVEL = T.LEVEL
CFG = json.load(open(ROOT / "data/trackman/raw/batter_org_layout.json"))["configData"]
WINDOWS = {
    "2026_27": [{"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}],
    "2026_jan": [{"utcDateFrom": "2026-01-01T00:00:00", "utcDateTo": "2026-09-30T00:00:00"}],
    "all_2025_27": [{"utcDateFrom": "2025-01-01T00:00:00", "utcDateTo": "2027-06-30T00:00:00"}],
    "2025_26": [{"utcDateFrom": "2025-10-01T00:00:00", "utcDateTo": "2025-12-31T00:00:00"}],
}
TARGETS = [("Fernandez, Yanquiel", "fernandez", "yanquiel", "Criollos de Caguas"),
           ("Arroyo, Edwin", "arroyo", "edwin", "Cangrejeros de Santurce")]
out = {"updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "results": []}
for wname, dr in WINDOWS.items():
    bt = T.api_post(TOKEN, "/api/v1/Lookup/batter/teams", {"dateRanges": dr, "levelId": LEVEL["id"], "gameType": "All"})
    print(wname, "teams", bt["status"], flush=True)
    if bt["status"] != 200:
        out["results"].append({"window": wname, "teams_status": bt["status"]}); continue
    for full, ln, fn, tname in TARGETS:
        for team in bt["body"]:
            if team["name"] != tname: continue
            br = T.api_post(TOKEN, "/api/v1/Lookup/batters", {"dateRanges": dr, "levelId": LEVEL["id"], "teamId": team["id"]})
            bl = br["body"] if br["status"] == 200 else []
            m = [b for b in bl if ln in b["name"].lower() and fn in b["name"].lower()]
            print(" ", wname, tname, "batters", len(bl), "match", [b["name"] for b in m], flush=True)
            for b in m:
                payload = {"gameType": T.GAME_TYPE, "dateRanges": dr, "seasonNames": ["2026"], "level": LEVEL,
                           "team": team, "players": [b],
                           "reportContentConfig": {"pitchTagging": "Auto", "playerHandedness": "Both", "pitchGrouping": "Types",
                                                   "pitchTypes": T.PITCHER_CONTENT["pitchTypes"],
                                                   "pitchTypeGroups": T.PITCHER_CONTENT["pitchTypeGroups"]},
                           "configData": CFG}
                g = T.api_post(TOKEN, "/api/v1/Report/sessionReviewReport/batterAggregated/generate", payload)
                merged = T.merge_charts(g["body"] if g["status"] == 200 else None)
                stem = f"{T.slug(team['name'])}_{T.slug(b['name'])}_{team['id'][:8]}"
                raw = {"player": b, "team": team, "generate": g, "dateRanges": dr}
                (T.RAW_DIR / f"batter_{stem}_{wname}.json").write_text(json.dumps(raw, indent=2) + "\n")
                sprays = (merged.get("batterSessionSprayChartData") or {}).get("sprays") or []
                bip = sum(len(s.get("points") or []) for s in sprays)
                rows = (merged.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
                res = {"window": wname, "name": b["name"], "id": b["id"], "team": team["name"], "status": g["status"],
                       "bip": bip, "pitches": sum(r["pitches"] for r in rows), "pa": sum(r["plateAppearances"] for r in rows),
                       "chart_keys": sorted(merged)}
                print("   ", {k: v for k, v in res.items() if k != "chart_keys"}, flush=True)
                out["results"].append(res)
                if g["status"] == 200 and merged:
                    (T.BATTERS_DIR / f"{stem}__{wname}.json").write_text(json.dumps({"summary": res, "merged": merged}, indent=2) + "\n")

# ---- batter single session PBP (pitch-by-pitch) ----
NAMES = "GameStats ContactPoint BattingStat_1 BattingStat_2 BattingStat_3 BattingStat_4 BattingStat_5 BattingStat_6 PitchLocation PitchByPitchStats".split()
SCFG = {}
for i, n in enumerate(NAMES):
    bn, _, suf = n.partition("_")
    sx = f"_{suf}" if suf else ""
    SCFG[f"batterSingleSession{bn}ChartConfig{sx}"] = {"chartId": f"BatterSingleSession{bn}Chart{sx}",
        "chartDrawingInfo": {"width": 3, "height": 3, "position": {"x": 0, "y": i * 3}}, "isHidden": False}
SS_DIR = T.RAW_DIR / "batter_single_session"; SS_DIR.mkdir(exist_ok=True)
pbp = {}
dr = WINDOWS["all_2025_27"]
bt = T.api_post(TOKEN, "/api/v1/Lookup/batter/teams", {"dateRanges": dr, "levelId": LEVEL["id"], "gameType": "All"})["body"]
for full, ln, fn, tname in TARGETS:
    for team in bt:
        if team["name"] != tname: continue
        bl = T.api_post(TOKEN, "/api/v1/Lookup/batters", {"dateRanges": dr, "levelId": LEVEL["id"], "teamId": team["id"]})["body"]
        for b in [x for x in bl if ln in x["name"].lower() and fn in x["name"].lower()]:
            ss = T.api_post(TOKEN, "/api/v1/Lookup/batter/sessions", {"dateRanges": dr, "levelId": LEVEL["id"], "teamId": team["id"], "playerIds": [b["id"]], "gameType": "All"})["body"] or []
            tshort = tname.split(" de ")[-1]
            print("single-session", b["name"], team["id"][:8], "sessions", len(ss), flush=True)
            for sess in ss:
                payload = {"gameType": T.GAME_TYPE, "dateRanges": dr, "seasonNames": ["2026"], "level": LEVEL, "team": team, "players": [b],
                           "sessions": [{"id": sess["id"], "name": sess["game"], "gameDate": sess["gameDate"]}],
                           "reportContentConfig": {"pitchTagging": "Auto", "playerHandedness": "Both", "pitchGrouping": "Types", "pitchTypes": T.PITCHER_CONTENT["pitchTypes"], "pitchTypeGroups": T.PITCHER_CONTENT["pitchTypeGroups"]},
                           "configData": SCFG}
                g = T.api_post(TOKEN, "/api/v1/Report/sessionReviewReport/batterSingleSession/generate", payload)
                if g["status"] != 200: print("  fail", sess["gameDate"], g["status"]); continue
                m = T.merge_charts(g["body"])
                rows = (m.get("batterSingleSessionPitchByPitchStatsChartData") or {}).get("pitchByPitchStats") or []
                if rows:
                    print("  ", sess["gameDate"][:10], sess["game"], len(rows), flush=True)
                    (SS_DIR / f"{T.slug(b['name'])}_{team['id'][:8]}_{sess['gameDate'][:10]}_{sess['id'][:8]}.json").write_text(json.dumps({"player": b, "team": team, "session": sess, "merged": m}, indent=2) + "\n")
                    pbp.setdefault(b["name"], []).append({"session": sess, "n_pitches": len(rows)})
                time.sleep(0.1)
out["single_session"] = pbp
(ROOT / "runs" / "dec1_trackman_yanquiel_pull_report.json").write_text(json.dumps(out, indent=2) + "\n")
