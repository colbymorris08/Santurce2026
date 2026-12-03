#!/usr/bin/env python3
"""Fill Arturo Disla (MLBAM 815697, MAY) hitter-advance fields the pregame UI actually renders.

Inputs (already pulled; nothing invented):
  runs/dec3/disla_aggregate.json  (Stats API PA/spray/lines)
  runs/dec3/savant_spring2025.csv (Statcast, spring 2025 -- only pitch-level window that exists)
  runs/dec3/disla_statsplits.json (MiLB 2026 splits -> summer SB/CS/G)
Writes into data/advance_opposing_hitters.json and data/advance_heatmaps.json.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "runs" / "dec3"
PID = 815697
LABEL = {"FF": "Fastball", "SI": "Sinker", "SL": "Slider", "FC": "Cutter", "CU": "Curveball", "CH": "Changeup"}
SWING = {"swinging_strike", "swinging_strike_blocked", "foul_tip", "foul", "hit_into_play", "foul_bunt", "missed_bunt"}
WHIFF = {"swinging_strike", "swinging_strike_blocked", "foul_tip", "missed_bunt"}
TB = {"single": 1, "double": 2, "triple": 3, "home_run": 4}
SRC = "Baseball Savant Statcast spring training 2025 (13 typed pitches, all vs RHP; only pitch-level window)"


def f(x):
    return float(x) if x not in (None, "") else None


def savant():
    rows = list(csv.DictReader(open(RAW / "savant_spring2025.csv", encoding="utf-8-sig")))
    out = []
    for r in rows:
        d = r["description"]
        if d.startswith("automatic") or not r["pitch_type"]:
            continue  # untyped / auto calls have no pitch type or location
        out.append(r)
    return out


def bucket(rows, pitch_type):
    t = dict(pitch_type=pitch_type, pitches=0, pa=0, ab=0, h=0, tb=0, bb=0, hbp=0, sf=0, ibb=0, swings=0, whiffs=0,
             gb=0, bip=0, first_pitches=0, first_pitch_swings=0, singles=0, doubles=0, triples=0, hr=0)
    for r in rows:
        t["pitches"] += 1
        d = r["description"]
        sw = d in SWING
        t["swings"] += sw
        t["whiffs"] += d in WHIFF
        if r["balls"] == "0" and r["strikes"] == "0":
            t["first_pitches"] += 1
            t["first_pitch_swings"] += sw
        if d == "hit_into_play":
            t["bip"] += 1
            t["gb"] += r["bb_type"] == "ground_ball"
        ev = r["events"]
        if not ev:
            continue
        t["pa"] += 1
        if ev == "walk":
            t["bb"] += 1
            continue
        if ev == "hit_by_pitch":
            t["hbp"] += 1
            continue
        if ev.startswith("sac_fly"):
            t["sf"] += 1
            continue
        t["ab"] += 1
        if ev in TB:
            t["h"] += 1
            t["tb"] += TB[ev]
            t["singles"] += ev == "single"
            t["doubles"] += ev == "double"
            t["triples"] += ev == "triple"
            t["hr"] += ev == "home_run"
    t["first_pitch_swing_pct"] = round(100 * t["first_pitch_swings"] / t["first_pitches"], 1) if t["first_pitches"] else None
    t["whiff_pct"] = round(100 * t["whiffs"] / t["swings"], 1) if t["swings"] else None
    t["swing_pct"] = round(100 * t["swings"] / t["pitches"], 1) if t["pitches"] else None
    t["gb_pct"] = round(100 * t["gb"] / t["bip"], 1) if t["bip"] else None
    pob = t["ab"] + t["bb"] + t["hbp"] + t["sf"]
    t["ops"] = round((t["h"] + t["bb"] + t["hbp"]) / pob + t["tb"] / t["ab"], 3) if t["ab"] and pob else None
    t["woba"] = None
    t["source"] = SRC
    return t


def by_type(rows):
    order = {}
    for r in rows:
        order.setdefault(LABEL.get(r["pitch_type"], r["pitch_name"]), []).append(r)
    return sorted((bucket(v, k) for k, v in order.items()), key=lambda x: -x["pitches"])


def heat(rows):
    """5x5 catcher-view bins exactly per advance_heatmaps.json method (TB/AB on terminal pitch; whiff/swings all pitches)."""
    xe = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
    ze = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]

    def binof(v, edges):
        for i in range(5):
            if v < edges[i + 1]:
                return i
        return 4

    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        px, pz, top, bot = f(r["plate_x"]), f(r["plate_z"]), f(r["sz_top"]), f(r["sz_bot"])
        if px is None or pz is None:
            continue
        top = top if top else 3.5
        bot = bot if bot else 1.5
        zn = (pz - bot) / (top - bot)
        col = binof(max(px, xe[0]), xe)
        row = 4 - binof(max(zn, ze[0]), ze)
        i = row * 5 + col
        located += 1
        d = r["description"]
        g["swings"][i] += d in SWING
        g["whiffs"][i] += d in WHIFF
        ev = r["events"]
        if ev and ev not in ("walk", "hit_by_pitch") and not ev.startswith("sac_fly"):
            g["ab"][i] += 1
            g["tb"][i] += TB.get(ev, 0)
    g["located"] = located
    return g


def main():
    rows = savant()
    assert len(rows) == 13, len(rows)
    assert all(r["p_throws"] == "R" for r in rows)
    risp = [r for r in rows if r["on_2b"] or r["on_3b"]]
    twok = [r for r in rows if r["strikes"] == "2"]
    pre2k = [r for r in rows if r["strikes"] != "2"]

    agg = json.loads((RAW / "disla_aggregate.json").read_text())
    splits = json.loads((RAW / "disla_statsplits.json").read_text())
    milb = agg["milb_2026_splits"]["On Grass"]  # On Grass = all 124 regular-season MiLB games in 2026

    path = ROOT / "data" / "advance_opposing_hitters.json"
    doc = json.loads(path.read_text())
    h = next(x for x in doc["hitters"] if x.get("mlb_id") == PID)

    vs_r = by_type(rows)
    h["by_pitch_type"] = vs_r
    h["vs_r_by_pitch_type"] = vs_r
    h["vs_l_by_pitch_type"] = []
    h["risp_by_pitch_type"] = by_type(risp)
    h["risp_vs_r_by_pitch_type"] = by_type(risp)
    h["risp_vs_l_by_pitch_type"] = []
    h["non_risp_vs_r_by_pitch_type"] = by_type([r for r in rows if r not in risp])
    h["non_risp_vs_l_by_pitch_type"] = []
    h["twok_vs_r_by_pitch_type"] = by_type(twok)
    h["twok_vs_l_by_pitch_type"] = []
    h["pre2k_vs_r_by_pitch_type"] = by_type(pre2k)
    h["pre2k_vs_l_by_pitch_type"] = []

    # refresh PA-state-dependent fields after the base-state fix in dec3_disla_build.py
    pts = agg["spray"]
    h["spray_points"] = pts
    h["situational"] = {k: v for k, v in agg["situational"].items() if not k.startswith(("LIDOM", "LBPRC", "MLB"))}
    h["aggregate_lines"] = agg["lines"]

    # spray splits (same split names the other hitters use)
    def sp(name, sel):
        p = [x for x in pts if sel(x)]
        return {"split": name, "n": len(p), "points": p}
    h["spray_splits"] = [
        sp("all", lambda x: True),
        sp("nobody_on", lambda x: x["empty_bases"]),
        sp("risp", lambda x: x["risp"]),
        sp("non_risp", lambda x: not x["risp"]),
        sp("two_strikes", lambda x: x["two_strikes"]),
        sp("non_two_strikes", lambda x: not x["two_strikes"]),
    ]

    # baserunning block: 2026 summer (MiLB A+/AA) from Stats API season split
    h["summer_games"] = milb["gamesPlayed"]
    h["summer_sb"] = milb["stolenBases"]
    h["summer_cs"] = milb["caughtStealing"]
    h["summer_sb_source"] = "MLB Stats API 2026 MiLB season split (A+ Hub City + AA Frisco, 124 G)"
    h["no_data_note"] = (
        "No Synergy/Trackman for Disla. Pitch-type tables = Savant spring 2025 only (13 typed pitches, all vs RHP; "
        "no LHP / RISP pitch-type sample exists). Heat maps = same 13 located pitches. "
        "Spray = 14 BIP w/ coordinates (LIDOM 25-26, LBPRC 26-27, MLB ST 25). Slash lines/splits from Stats API."
    )
    path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False) + "\n")

    scp = ROOT / "data" / "pregame_spray_charts.json"
    sc = json.loads(scp.read_text())
    ent = next(e for e in sc["synergy"] if e.get("name") == "Arturo Disla")
    ent["points"] = pts
    ent["splits"] = h["spray_splits"]
    scp.write_text(json.dumps(sc, indent=2, ensure_ascii=False) + "\n")

    hp = ROOT / "data" / "advance_heatmaps.json"
    hm = json.loads(hp.read_text())
    zero = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")} | {"located": 0}
    g = heat(rows)
    hm["hitters"][f"mlb:{PID}"] = {
        "located": g["located"], "vs_r": g, "vs_l": zero, "name": "Arturo Disla", "team": "MAY",
        "window": "MLB ST 2025 (Savant)", "raw": 20, "kept": 13, "sources": {"MLB ST 2025": 13},
        "window_used": "Savant spring 2025 only",
    }
    hp.write_text(json.dumps(hm, indent=2, ensure_ascii=False) + "\n")
    print("vs_r rows:", [(r["pitch_type"], r["pitches"], r["ops"], r["whiff_pct"]) for r in vs_r])
    print("twok:", [(r["pitch_type"], r["pitches"]) for r in h["twok_vs_r_by_pitch_type"]], "risp:", len(risp))
    print("heat located", g["located"], "ab bins", sum(g["ab"]), "swings", sum(g["swings"]))
    print("splits", [(s["split"], s["n"]) for s in h["spray_splits"]])


if __name__ == "__main__":
    main()
