#!/usr/bin/env python3
"""Wire Anthony Garcia (SAN) LBPRC 2026-27 Trackman into hitter advance + spray + heatmaps."""
from __future__ import annotations

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fill_positioning_from_spray as fp  # noqa: E402

DATA = ROOT / "data"
TM = DATA / "trackman" / "batters" / "cangrejeros_de_santurce_garcia_anthony.json"
PBP = DATA / "trackman" / "batters_hand" / "garcia_anthony_pbp_all.json"
SS_DIR = DATA / "trackman" / "raw" / "batter_single_session"

PLAYER = {
    "name": "Anthony Garcia",
    "team": "SAN",
    "mlb_id": 571685,
    "synergy_id": "5a4cb9b7c6deb2ec2b17a24e",
    "tm_old_name": "Garcia, Anthony",
    "bats": "R",
    "tm_file": "cangrejeros_de_santurce_garcia_anthony.json",
    "window": "Trackman LBPRC 2026-27 (2026-10-01 → 2027-03-31)",
}

HIT_CODE = {
    "single": "1B",
    "double": "2B",
    "triple": "3B",
    "homerun": "HR",
    "out": "OUT",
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

SWING = {
    "StrikeSwinging",
    "FoulBallNotFieldable",
    "FoulBallFieldable",
    "InPlay",
}
WHIFF = {"StrikeSwinging"}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_TOP_FT = 3.5
SZ_BOT_FT = 1.5


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def pct(n: int, d: int) -> float | None:
    return round(100.0 * n / d, 1) if d else None


def load_tm() -> dict:
    return json.loads(TM.read_text())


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


def by_pitch_tm(tm: dict) -> tuple[dict, list[dict]]:
    rows = tm["merged"]["batterSessionStatsByPitchTypeChartData"]["statsByPitchType"]
    merged: dict[str, dict] = {}
    for r in rows:
        lab = PITCH_LABEL.get(r["pitchType"], r["pitchType"])
        row = {
            "pitch_type": lab,
            "pitches": r["pitches"],
            "pa": r["plateAppearances"],
            "ab": r["atBats"],
            "h": r["hits"],
            "hr": r["homeRuns"],
            "so": r["strikeouts"],
            "ops": None,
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
        if lab not in merged:
            merged[lab] = row
        else:
            m = merged[lab]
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


def pitcher_throws_map() -> dict[str, str]:
    throws: dict[str, str] = {}
    card = json.loads((DATA / "pregame_card_stats.json").read_text())
    for p in card["players"]:
        if p.get("role") == "P" and p.get("throws"):
            throws[p["name"].lower()] = p["throws"]
            throws[p["last"].lower()] = p["throws"]
    adv = json.loads((DATA / "advance_opposing_pitchers.json").read_text())
    for p in adv["pitchers"]:
        th = p.get("throws") or p.get("pitcher_handedness")
        if th:
            throws[p["name"].lower()] = th[0] if len(str(th)) > 1 else th
    return throws


def match_pitcher_hand(name: str, throws: dict[str, str]) -> str | None:
    pn = name.lower().replace(",", "").strip()
    for k, v in throws.items():
        if k in pn or pn in k:
            return v
    last = pn.split()[-1]
    for k, v in throws.items():
        if last in k.split():
            return v
    return None


def location_index() -> dict[tuple[str, int], tuple[float, float]]:
    idx: dict[tuple[str, int], tuple[float, float]] = {}
    for f in SS_DIR.glob("garcia_anthony_*.json"):
        d = json.loads(f.read_text())
        sid = d["session"]["id"]
        loc = (d.get("merged") or {}).get("batterSingleSessionPitchLocationChartData") or {}
        for ds in loc.get("datasets") or []:
            for pt in ds.get("points") or []:
                pog = pt.get("pitchOfGame")
                if pog is None:
                    continue
                idx[(sid, int(pog))] = (float(pt["x"]), float(pt["y"]))
    return idx


def in_zone(loc: str | None) -> bool | None:
    if not loc:
        return None
    return "Middle | Middle | Middle" in loc


def enrich_pbp() -> list[dict]:
    raw = json.loads(PBP.read_text()) if PBP.exists() else []
    throws = pitcher_throws_map()
    loc_idx = location_index()
    out = []
    for row in raw:
        r = dict(row)
        r["p_throws"] = match_pitcher_hand(r.get("pitcher", ""), throws)
        b, s = map(int, r["count"].split("-"))
        r["balls"], r["strikes"] = b, s
        r["is_00"] = r["count"] == "0-0"
        r["is_2k"] = s >= 2
        r["swung"] = r.get("pitchCall") in SWING
        r["whiff"] = r.get("pitchCall") in WHIFF
        oz = in_zone(r.get("pitchLocation"))
        r["out_zone"] = oz is False if oz is not None else None
        r["chase"] = bool(r["swung"] and r["out_zone"])
        key = (r.get("session_id"), int(r.get("pitchOfGame") or 0))
        if key in loc_idx:
            xin, yin = loc_idx[key]
            r["plate_x"] = xin / 12.0
            r["plate_z"] = yin / 12.0
        else:
            r["plate_x"] = r["plate_z"] = None
        out.append(r)
    return out


def aggregate_pitch_rows(pitches: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for r in pitches:
        lab = PITCH_LABEL.get(r.get("pitchType"), r.get("pitchType"))
        if not lab:
            continue
        g = by.setdefault(
            lab,
            {
                "pitch_type": lab,
                "pitches": 0,
                "swings": 0,
                "whiffs": 0,
                "first_pitches": 0,
                "first_pitch_swings": 0,
                "gb": 0,
                "bip": 0,
                "source": "trackman_lbprc_2026_pbp",
            },
        )
        g["pitches"] += 1
        if r["swung"]:
            g["swings"] += 1
        if r["whiff"]:
            g["whiffs"] += 1
        if r["is_00"]:
            g["first_pitches"] += 1
            if r["swung"]:
                g["first_pitch_swings"] += 1
        if r.get("pitchCall") == "InPlay":
            g["bip"] += 1
            hr = (r.get("hitResult") or "").lower()
            if "ground" in hr or r.get("pitchLocation", "").lower().startswith("bottom"):
                g["gb"] += 1
    rows = []
    for g in by.values():
        sw = g["swings"]
        rows.append(
            {
                **g,
                "pa": None,
                "ab": None,
                "h": None,
                "ops": None,
                "woba": None,
                "swing_pct": pct(sw, g["pitches"]),
                "whiff_pct": pct(g["whiffs"], sw),
                "first_pitch_swing_pct": pct(g["first_pitch_swings"], g["first_pitches"]),
                "gb_pct": pct(g["gb"], g["bip"]) if g["bip"] else None,
            }
        )
    return sorted(rows, key=lambda x: -x["pitches"])


def overall_from_pbp(pitches: list[dict], games: int) -> dict:
    n = len(pitches)
    swings = sum(1 for r in pitches if r["swung"])
    whiffs = sum(1 for r in pitches if r["whiff"])
    fp = [r for r in pitches if r["is_00"]]
    fps = sum(1 for r in fp if r["swung"])
    return {
        "pitches": n,
        "pa": None,
        "ab": None,
        "games": games,
        "swing_pct": pct(swings, n),
        "whiff_pct": pct(whiffs, swings),
        "first_pitch_swing_pct": pct(fps, len(fp)),
        "ops": None,
        "gb_pct": None,
        "source": "trackman_lbprc_2026",
    }


def heat_grid(pitches: list[dict]) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in pitches:
        px, pz = r.get("plate_x"), r.get("plate_z")
        if px is None or pz is None:
            continue
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        i = row * 5 + col
        located += 1
        g["swings"][i] += 1 if r["swung"] else 0
        g["whiffs"][i] += 1 if r["whiff"] else 0
        if r.get("pitchCall") == "InPlay":
            g["ab"][i] += 1
            hr = (r.get("hitResult") or "").lower()
            tb = 4 if "home" in hr else 2 if "double" in hr else 1 if "single" in hr else 0
            g["tb"][i] += tb
    g["located"] = located
    return g


def hand_free_positioning(pts: list[dict], bats: str):
    of_map, inf_map = {}, {}
    for hand in ("L", "R"):
        bats_hand = bats if bats in ("L", "R") else ("L" if hand == "R" else "R")
        for count in fp.OF_COUNTS:
            of_pts = fp.filter_pts(pts, y_min=140)
            codes = fp.of_codes(of_pts, bats_hand)
            for pos in fp.OF_POS:
                of_map[(pos, count, hand)] = codes[pos]
        all_inf = fp.filter_pts(pts, y_min=40, y_max=210)
        for pos in fp.INF_POS:
            for sit in fp.INF_SITS:
                code = fp.inf_code_for(all_inf, pos, sit, bats_hand, []) or "N"
                inf_map[(pos, sit, hand)] = code
    return of_map, inf_map


def main() -> None:
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    tm = load_tm()
    pts = spray_points(tm)
    overall_tm, rows_tm = by_pitch_tm(tm)
    pbp = enrich_pbp()
    games = len({r.get("game_date") for r in pbp}) if pbp else 0
    overall = overall_from_pbp(pbp, games) if pbp else overall_tm
    for k in ("pa", "ab", "h", "hr", "so"):
        if overall_tm.get(k) is not None:
            overall[k] = overall_tm[k]

    vs_r = aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == "R"])
    vs_l = aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == "L"])
    twok_r = aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == "R" and r["is_2k"]])
    twok_l = aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == "L" and r["is_2k"]])
    pre2k_r = aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == "R" and not r["is_2k"]])
    pre2k_l = aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == "L" and not r["is_2k"]])

    n = len(pts)
    splits = [{"split": "all", "n": n, "points": pts}]

    spray = json.loads((DATA / "pregame_spray_charts.json").read_text())
    syn = [e for e in spray["synergy"] if e.get("name") not in (PLAYER["name"], PLAYER["tm_old_name"])]
    syn.append(
        {
            "player_id": None,
            "mlb_id": PLAYER["mlb_id"],
            "name": PLAYER["name"],
            "team": PLAYER["team"],
            "points": pts,
            "splits": splits,
            "source": "trackman_lbprc",
            "trackman_2026_n": n,
            "trackman_window": PLAYER["window"],
        }
    )
    spray["synergy"] = syn

    adv = json.loads((DATA / "advance_opposing_hitters.json").read_text())
    h = next(x for x in adv["hitters"] if x.get("name") == PLAYER["name"])
    h["overall"] = overall
    h["by_pitch_type"] = rows_tm
    h["vs_r_by_pitch_type"] = vs_r
    h["vs_l_by_pitch_type"] = vs_l
    h["risp_by_pitch_type"] = []
    h["risp_vs_r_by_pitch_type"] = []
    h["risp_vs_l_by_pitch_type"] = []
    h["non_risp_vs_r_by_pitch_type"] = []
    h["non_risp_vs_l_by_pitch_type"] = []
    h["pre2k_vs_r_by_pitch_type"] = pre2k_r
    h["pre2k_vs_l_by_pitch_type"] = pre2k_l
    h["twok_vs_r_by_pitch_type"] = twok_r
    h["twok_vs_l_by_pitch_type"] = twok_l
    h["trackman_count_splits"] = {
        "source": "trackman_single_session_pbp",
        "note": "0-0 / ahead / 2K buckets in trackman_lbprc_count meta; RISP not in Trackman PBP",
        "buckets": _count_buckets(pbp),
    }
    h["spray_points"] = pts
    h["spray_splits"] = splits
    h["source"] = "trackman_lbprc_2026"
    h["window_used"] = f"{PLAYER['window']} · {overall.get('pitches', overall_tm['pitches'])} pitches / {n} BIP (PBP n={len(pbp)})"
    h["bats"] = PLAYER["bats"]
    h.pop("needs_data", None)

    hm = json.loads((DATA / "advance_heatmaps.json").read_text())
    zero = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")} | {"located": 0}
    gr = heat_grid([r for r in pbp if r.get("p_throws") == "R"])
    gl = heat_grid([r for r in pbp if r.get("p_throws") == "L"])
    hm["hitters"][PLAYER["synergy_id"]] = {
        "located": gr["located"] + gl["located"],
        "vs_r": gr,
        "vs_l": gl if gl["located"] else zero,
        "name": PLAYER["name"],
        "team": PLAYER["team"],
        "window": PLAYER["window"],
        "window_used": "Trackman LBPRC 2026-27 single-session PBP + pitch locations",
        "raw": len(pbp),
        "kept": gr["located"] + gl["located"],
        "complete": False,
        "sources": {"trackman_pbp": len(pbp)},
    }

    pos = json.loads((DATA / "positioning_v2.json").read_text())
    of_map, inf_map = hand_free_positioning(pts, PLAYER["bats"])
    nk = fp.norm_name(PLAYER["name"])
    for (p_, c, hd), code in of_map.items():
        pos["of"][fp.of_key(PLAYER["team"], PLAYER["name"], p_, c, hd)] = code
    for (p_, s, hd), code in inf_map.items():
        pos["inf"][fp.inf_key(PLAYER["team"], PLAYER["name"], p_, s, hd)] = code
    pos["hands"][f"{PLAYER['team']}|{nk}"] = PLAYER["bats"]

    spray["updated"] = now
    adv["updated"] = now
    pos["updated"] = now
    (DATA / "pregame_spray_charts.json").write_text(json.dumps(spray, indent=2, ensure_ascii=False) + "\n")
    (DATA / "advance_opposing_hitters.json").write_text(json.dumps(adv, indent=2, ensure_ascii=False) + "\n")
    (DATA / "advance_heatmaps.json").write_text(json.dumps(hm, indent=2, ensure_ascii=False) + "\n")
    (DATA / "positioning_v2.json").write_text(json.dumps(pos, indent=2, ensure_ascii=False) + "\n")

    report = {
        "updated": now,
        "pitches_tm": overall_tm["pitches"],
        "pbp": len(pbp),
        "bip": n,
        "vs_r_rows": len(vs_r),
        "vs_l_rows": len(vs_l),
        "heat_located_r": gr["located"],
        "heat_located_l": gl["located"],
    }
    (ROOT / "runs" / "dec5_wire_garcia_anthony_trackman_advance_report.json").write_text(
        json.dumps(report, indent=2) + "\n"
    )
    print(json.dumps(report, indent=2))


def _count_buckets(pitches: list[dict]) -> dict:
    def bucket_name(r):
        b, s = r["balls"], r["strikes"]
        if r["count"] == "0-0":
            return "0-0"
        if s >= 2:
            return "2K"
        if b > s:
            return "Hitter ahead"
        if s > b:
            return "Pitcher ahead"
        return "Even"

    out = {}
    for name in ("0-0", "Hitter ahead", "Pitcher ahead", "2K", "Even"):
        sub = [r for r in pitches if bucket_name(r) == name]
        sw = sum(1 for r in sub if r["swung"])
        wh = sum(1 for r in sub if r["whiff"])
        ch_op = sum(1 for r in sub if r.get("out_zone") is True)
        ch = sum(1 for r in sub if r.get("chase"))
        out[name] = {
            "pitches": len(sub),
            "swing_pct": pct(sw, len(sub)),
            "whiff_pct": pct(wh, sw),
            "chase_pct": pct(ch, ch_op) if ch_op else None,
        }
    return out


if __name__ == "__main__":
    main()