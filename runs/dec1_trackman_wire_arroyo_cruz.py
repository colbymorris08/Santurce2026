#!/usr/bin/env python3
"""Wire real Trackman batter charts (cached on disk) for Dec 1 SAN gaps.

Players: Edwin Arroyo (SAN, mlb 695490), Juan Cruz (SAN).
Source: data/trackman/batters/<team>_<name>.json (batterAggregated generate).
No Synergy data is invented. Yanquiel Fernandez has no Trackman batter file yet
(needs a fresh TRACKMAN_REPORTS_TOKEN pull) and is intentionally left untouched.

Updates: pregame_spray_charts.json, advance_opposing_hitters.json, positioning_v2.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fill_positioning_from_spray as fp  # noqa: E402

DATA = ROOT / "data"
TM = DATA / "trackman" / "batters"

HIT_CODE = {
    "single": "1B",
    "double": "2B",
    "triple": "3B",
    "homerun": "HR",
    "out": "OUT",
    "error": "E",
    "sacrifice": "SF",
}
PITCH_LABEL = {
    "FourSeam": "Fastball",
    "Fastball": "Fastball",
    "Sinker": "Sinker",
    "Cutter": "Cutter",
    "Slider": "Slider",
    "Sweeper": "Sweeper",
    "Curveball": "Curveball",
    "Changeup": "Changeup",
    "Splitter": "Splitter",
}

PLAYERS = [
    {
        "name": "Edwin Arroyo",
        "tm_file": "cangrejeros_de_santurce_arroyo_edwin.json",
        "team": "SAN",
        "mlb_id": 695490,
        "player_id": -365874407,
        "tm_old_name": "Arroyo, Edwin",
        "bats": "S",  # as already carried in positioning_v2.hands
        "window": "Trackman Puerto Rico Winter League session data (Jan 3–9, 2026)",
    },
    {
        "name": "Juan Cruz",
        "tm_file": "cangrejeros_de_santurce_cruz_juan.json",
        "team": "SAN",
        "mlb_id": None,
        "player_id": -108026908,
        "tm_old_name": "Cruz, Juan",
        "bats": None,
        "window": "Trackman LBPRC 2026-27 session data (Nov 17–29, 2026)",
    },
]


def load_tm(fn: str) -> dict:
    return json.loads((TM / fn).read_text())


def spray_points(tm: dict) -> list[dict]:
    sprays = tm["merged"]["batterSessionSprayChartData"]["sprays"]
    out = []
    for s in sprays:
        label = str(s.get("label") or "")
        code = HIT_CODE.get(label.lower(), "BIP")
        for pt in s.get("points") or []:
            out.append(
                {
                    "x_ft": round(float(pt["x"]), 2),
                    "y_ft": round(float(pt["y"]), 2),
                    "hit": code,
                    "event": label,
                    "coord": "synergy_feet",
                    "source": "trackman",
                }
            )
    return out


def by_pitch(tm: dict) -> tuple[dict, list[dict]]:
    rows = tm["merged"]["batterSessionStatsByPitchTypeChartData"]["statsByPitchType"]
    merged: dict[str, dict] = {}
    for r in rows:
        lab = PITCH_LABEL.get(r["pitchType"], r["pitchType"])
        m = merged.get(lab)
        row = {
            "pitch_type": lab,
            "pitches": r["pitches"],
            "pa": r["plateAppearances"],
            "ab": r["atBats"],
            "h": r["hits"],
            "hr": r["homeRuns"],
            "so": r["strikeouts"],
            "ops": None,  # Trackman has no OBP — do not fabricate
            "avg": r.get("battingAverage"),
            "slg": r.get("slugging"),
            "exit_speed": r.get("exitSpeed"),
            "launch_angle": r.get("launchAngle"),
            "whiff_pct": r.get("whiffPercent"),
            "swing_pct": r.get("swingPercent"),
            "chase_pct": r.get("chasePercent"),
            "gb_pct": r.get("groundBallPercent"),
            "fb_pct": r.get("flyBallPercent"),
            "source": "trackman_lbprc_2026",
        }
        if m is None:
            merged[lab] = row
        else:  # only if two Trackman labels map to one (not expected)
            for k in ("pitches", "pa", "ab", "h", "hr", "so"):
                m[k] += row[k]
    rows_out = sorted(merged.values(), key=lambda x: -x["pitches"])
    overall = {
        "pitches": sum(r["pitches"] for r in rows_out),
        "pa": sum(r["pa"] for r in rows_out),
        "ab": sum(r["ab"] for r in rows_out),
        "h": sum(r["h"] for r in rows_out),
        "hr": sum(r["hr"] for r in rows_out),
        "so": sum(r["so"] for r in rows_out),
        "ops": None,
        "whiff_pct": None,
        "gb_pct": None,
        "source": "trackman_lbprc_2026",
    }
    return overall, rows_out


def hand_free_positioning(pts: list[dict], bats: str | None):
    """Pooled (hand-less) Trackman BIP → OF/INF codes, same geometry as fill_positioning_from_spray.

    Trackman spray points carry no pitcher hand / RISP / 2K flags, so the same
    pooled sample feeds both L and R keys. Unknown batting side → CF stays STRAIGHT.
    """
    of_map, inf_map = {}, {}
    for hand in ("L", "R"):
        if bats == "S":
            bats_hand = "L" if hand == "R" else "R"
        elif bats in ("L", "R"):
            bats_hand = bats
        else:
            bats_hand = None
        for count in fp.OF_COUNTS:
            of_pts = fp.filter_pts(pts, y_min=140)
            codes = fp.of_codes(of_pts, bats_hand or "R")
            if bats_hand is None:
                codes["CF"] = "STRAIGHT"
            for pos in fp.OF_POS:
                of_map[(pos, count, hand)] = codes[pos]
        all_inf = fp.filter_pts(pts, y_min=40, y_max=210)
        for pos in fp.INF_POS:
            for sit in fp.INF_SITS:
                code = fp.inf_code_for(all_inf, pos, sit, bats_hand or "R", []) or "N"
                inf_map[(pos, sit, hand)] = code
    return of_map, inf_map


def main() -> None:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    spray = json.loads((DATA / "pregame_spray_charts.json").read_text())
    adv = json.loads((DATA / "advance_opposing_hitters.json").read_text())
    pos = json.loads((DATA / "positioning_v2.json").read_text())
    report = {"updated": now, "players": [], "not_wired": []}

    for P in PLAYERS:
        tm = load_tm(P["tm_file"])
        pts = spray_points(tm)
        overall, rows = by_pitch(tm)
        n = len(pts)
        splits = [{"split": "all", "n": n, "points": pts}]

        # ---- spray ----
        entry = {
            "player_id": P["player_id"],
            "mlb_id": P["mlb_id"],
            "name": P["name"],
            "team": P["team"],
            "points": pts,
            "splits": splits,
            "source": "trackman_lbprc",
            "trackman_2026_n": n,
            "trackman_window": P["window"],
        }
        syn = [e for e in spray["synergy"] if e.get("name") not in (P["name"], P["tm_old_name"])]
        syn.append(entry)
        spray["synergy"] = syn
        pl = spray.get("players") or []
        for e in pl:
            if e.get("id") == P["player_id"] or e.get("name") == P["name"]:
                e["points"] = pts
                e["splits"] = splits
                e["source"] = "trackman_lbprc"
        spray["players"] = pl

        # ---- advance ----
        h = next((x for x in adv["hitters"] if x.get("name") == P["name"]), None)
        if h is None:
            h = {"name": P["name"], "team": P["team"]}
            adv["hitters"].append(h)
        if P["mlb_id"]:
            h["mlb_id"] = P["mlb_id"]
            h["headshot_url"] = (
                "https://img.mlbstatic.com/mlb-photos/image/upload/"
                f"c_fill,g_face,h_320,w_200/v1/people/{P['mlb_id']}/headshot/67/current"
            )
        h["overall"] = overall
        h["by_pitch_type"] = rows
        for k in (
            "vs_l_by_pitch_type", "vs_r_by_pitch_type", "risp_by_pitch_type",
            "risp_vs_l_by_pitch_type", "risp_vs_r_by_pitch_type",
            "non_risp_vs_l_by_pitch_type", "non_risp_vs_r_by_pitch_type",
            "pre2k_vs_l_by_pitch_type", "pre2k_vs_r_by_pitch_type",
            "twok_vs_l_by_pitch_type", "twok_vs_r_by_pitch_type",
        ):
            h[k] = []  # Trackman aggregate has no hand/RISP/count splits
        h["spray_points"] = pts
        h["spray_splits"] = splits
        h["source"] = "trackman_lbprc_2026"
        h["window_used"] = P["window"] + f" · {overall['pitches']} pitches / {overall['pa']} PA / {n} BIP"
        h.pop("needs_data", None)

        # ---- positioning ----
        of_map, inf_map = hand_free_positioning(pts, P["bats"])
        nk = fp.norm_name(P["name"])
        changed = 0
        for (p_, c, hd), code in of_map.items():
            k = fp.of_key(P["team"], P["name"], p_, c, hd)
            changed += pos["of"].get(k) != code
            pos["of"][k] = code
        for (p_, s, hd), code in inf_map.items():
            k = fp.inf_key(P["team"], P["name"], p_, s, hd)
            changed += pos["inf"].get(k) != code
            pos["inf"][k] = code
        if P["bats"]:
            pos["hands"][f"{P['team']}|{nk}"] = P["bats"]

        report["players"].append(
            {
                "name": P["name"],
                "bip": n,
                "pitches": overall["pitches"],
                "pa": overall["pa"],
                "window": P["window"],
                "positioning_cells_changed": changed,
                "of": {f"{a}|{b}|{c}": v for (a, b, c), v in of_map.items()},
                "inf": {f"{a}|{b}|{c}": v for (a, b, c), v in inf_map.items() if v not in ("N",)},
            }
        )

    spray["updated"] = now
    adv["updated"] = now
    pos["updated"] = now
    (DATA / "pregame_spray_charts.json").write_text(json.dumps(spray, indent=2, ensure_ascii=False) + "\n")
    (DATA / "advance_opposing_hitters.json").write_text(json.dumps(adv, indent=2, ensure_ascii=False) + "\n")
    (DATA / "positioning_v2.json").write_text(json.dumps(pos, indent=2, ensure_ascii=False) + "\n")
    report["not_wired"] = [
        {
            "name": "Yanquiel Fernandez",
            "reason": "No Trackman batter file on disk (CAG batter id 27a3c002-d08b-49c3-83c3-de6f7df30599); "
            "TRACKMAN_REPORTS_TOKEN expired (HTTP 401) so fresh pull blocked. LBPRC 2026-27: 4 PA only.",
        }
    ]
    (ROOT / "runs" / "dec1_trackman_wire_arroyo_cruz_report.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
