#!/usr/bin/env python3
"""Wire fresh Trackman batterAggregated pulls (dec1_trackman_yanquiel_pull.py) for
Yanquiel Fernandez (CAG) and Edwin Arroyo (SAN, refreshed w/ Dec 2025 sessions).

Same pocket rules as dec1_trackman_wire_arroyo_cruz.py. Positioning keys are only
overwritten when the in-range BIP sample meets fill_positioning_from_spray MIN_OF/MIN_INF;
otherwise existing cells are kept (Yanquiel: 3 BIP, all in the home/infield-dirt area).
"""
from __future__ import annotations

import copy
import glob
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))
import fill_positioning_from_spray as fp  # noqa: E402
import dec1_trackman_wire_arroyo_cruz as W  # noqa: E402

DATA = ROOT / "data"
TM = DATA / "trackman" / "batters"

PLAYERS = [
    {
        "name": "Yanquiel Fernandez", "team": "CAG", "mlb_id": 692585, "player_id": 692585, "bats": "L",
        "tm_old_name": "Fernandez, Yanquiel",
        "files": ["criollos_de_caguas_fernandez_yanquiel_c50adcc5__all_2025_27.json"],
        "window": "Trackman LBPRC 2026-27 session data (Nov 30, 2026; 1 session)",
        "pbp_glob": "fernandez_yanquiel_*",
    },
    {
        "name": "Edwin Arroyo", "team": "SAN", "mlb_id": 695490, "player_id": -365874407, "bats": "S",
        "tm_old_name": "Arroyo, Edwin",
        "files": ["cangrejeros_de_santurce_arroyo_edwin_24182177__all_2025_27.json",
                  "cangrejeros_de_santurce_arroyo_edwin_68c4661c__all_2025_27.json"],
        "window": "Trackman Puerto Rico Winter League session data (Dec 7, 2025 – Jan 9, 2026; 6 sessions)",
        "pbp_glob": "arroyo_edwin_*",
    },
]

RATE = ("battingAverage", "slugging", "exitSpeed", "launchAngle", "whiffPercent", "swingPercent",
        "chasePercent", "groundBallPercent", "flyBallPercent")


def combine(files: list[str]) -> dict:
    tms = [json.loads((TM / f).read_text()) for f in files]
    out = copy.deepcopy(tms[0])
    for t in tms[1:]:
        out["merged"]["batterSessionSprayChartData"]["sprays"] += t["merged"]["batterSessionSprayChartData"]["sprays"]
        rows = out["merged"]["batterSessionStatsByPitchTypeChartData"]["statsByPitchType"]
        for r in t["merged"]["batterSessionStatsByPitchTypeChartData"]["statsByPitchType"]:
            m = next((x for x in rows if x["pitchType"] == r["pitchType"]), None)
            if m is None:
                rows.append(copy.deepcopy(r)); continue
            for k in RATE:  # pitch-weighted blend (tiny second team sample)
                a, b, w1, w2 = m.get(k), r.get(k), m["pitches"], r["pitches"]
                if a is None: m[k] = b
                elif b is not None and (w1 + w2): m[k] = round((a * w1 + b * w2) / (w1 + w2), 2)
            for k in ("pitches", "plateAppearances", "atBats", "hits", "homeRuns", "strikeouts"):
                m[k] += r[k]
    return out


def main() -> None:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    spray = json.loads((DATA / "pregame_spray_charts.json").read_text())
    adv = json.loads((DATA / "advance_opposing_hitters.json").read_text())
    pos = json.loads((DATA / "positioning_v2.json").read_text())
    report = {"updated": now, "players": []}

    for P in PLAYERS:
        tm = combine(P["files"])
        pts = W.spray_points(tm)
        overall, rows = W.by_pitch(tm)
        n = len(pts)
        splits = [{"split": "all", "n": n, "points": pts}]
        ss_files = sorted(glob.glob(str(DATA / "trackman/raw/batter_single_session" / (P["pbp_glob"] + ".json"))))
        sessions = []
        for f in ss_files:
            d = json.loads(Path(f).read_text())
            gs = d["merged"].get("batterSingleSessionGameStatsChartData") or {}
            sessions.append({"date": d["session"]["gameDate"][:10], "game": d["session"]["game"],
                             "pitches": gs.get("pitches"), "pa": gs.get("pa"),
                             "exit_speed": gs.get("exitSpeed")})

        entry = {
            "player_id": P["player_id"], "mlb_id": P["mlb_id"], "name": P["name"], "team": P["team"],
            "points": pts, "splits": splits, "source": "trackman_lbprc",
            "trackman_2026_n": n, "trackman_window": P["window"],
        }
        spray["synergy"] = [e for e in spray["synergy"] if e.get("name") not in (P["name"], P["tm_old_name"])] + [entry]
        for e in spray.get("players") or []:
            if e.get("id") == P["player_id"] or e.get("mlb_id") == P["mlb_id"] or e.get("name") == P["name"]:
                e["points"] = pts; e["splits"] = splits; e["source"] = "trackman_lbprc"

        h = next((x for x in adv["hitters"] if x.get("name") == P["name"]), None)
        if h is None:
            h = {"name": P["name"], "team": P["team"]}; adv["hitters"].append(h)
        h["mlb_id"] = P["mlb_id"]
        h["bats"] = h.get("bats") or P["bats"]
        h["headshot_url"] = ("https://img.mlbstatic.com/mlb-photos/image/upload/"
                             f"c_fill,g_face,h_320,w_200/v1/people/{P['mlb_id']}/headshot/67/current")
        h["overall"] = overall
        h["by_pitch_type"] = rows
        for k in ("vs_l_by_pitch_type", "vs_r_by_pitch_type", "risp_by_pitch_type", "risp_vs_l_by_pitch_type",
                  "risp_vs_r_by_pitch_type", "non_risp_vs_l_by_pitch_type", "non_risp_vs_r_by_pitch_type",
                  "pre2k_vs_l_by_pitch_type", "pre2k_vs_r_by_pitch_type", "twok_vs_l_by_pitch_type",
                  "twok_vs_r_by_pitch_type"):
            h[k] = []
        h["spray_points"] = pts
        h["spray_splits"] = splits
        h["trackman_sessions"] = sessions
        h["source"] = "trackman_lbprc_2026"
        h["window_used"] = P["window"] + f" · {overall['pitches']} pitches / {overall['pa']} PA / {n} BIP"
        h.pop("needs_data", None)

        # ---- positioning (same pocket rules) ----
        nk = fp.norm_name(P["name"])
        of_pts_n = len(fp.filter_pts(pts, y_min=140))
        inf_pts_n = len(fp.filter_pts(pts, y_min=40, y_max=210))
        changed = 0
        applied = of_pts_n >= fp.MIN_OF or inf_pts_n >= fp.MIN_INF
        of_map = inf_map = {}
        if applied:
            of_map, inf_map = W.hand_free_positioning(pts, P["bats"])
            for (p_, c, hd), code in of_map.items():
                k = fp.of_key(P["team"], P["name"], p_, c, hd)
                changed += pos["of"].get(k) != code; pos["of"][k] = code
            for (p_, s, hd), code in inf_map.items():
                k = fp.inf_key(P["team"], P["name"], p_, s, hd)
                changed += pos["inf"].get(k) != code; pos["inf"][k] = code
        pos["hands"][f"{P['team']}|{nk}"] = P["bats"]
        outcomes: dict = {}
        for sp in tm["merged"]["batterSessionSprayChartData"]["sprays"]:
            outcomes[sp["label"]] = outcomes.get(sp["label"], 0) + len(sp["points"])
        report["players"].append({
            "name": P["name"], "bip": n, "pitches": overall["pitches"], "pa": overall["pa"], "window": P["window"],
            "of_range_bip": of_pts_n, "inf_range_bip": inf_pts_n, "positioning_applied": applied,
            "positioning_cells_changed": changed, "sessions": sessions,
            "outcomes": outcomes,
        })

    spray["updated"] = now; adv["updated"] = now; pos["updated"] = now
    (DATA / "pregame_spray_charts.json").write_text(json.dumps(spray, indent=2, ensure_ascii=False) + "\n")
    (DATA / "advance_opposing_hitters.json").write_text(json.dumps(adv, indent=2, ensure_ascii=False) + "\n")
    (DATA / "positioning_v2.json").write_text(json.dumps(pos, indent=2, ensure_ascii=False) + "\n")
    (ROOT / "runs" / "dec1_trackman_wire_yanquiel_edwin_report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
