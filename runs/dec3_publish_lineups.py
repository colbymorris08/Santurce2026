#!/usr/bin/env python3
"""Publish Dec 3 2026 SAN @ MAY game-day state + wire Arturo Disla (MAY #42, mlb 815697).

SAN lineup/SP: Cangrejeros 2026-12-03 Daily Schedule PDF. MAY lineup/extras/pen/jerseys: MAY lineup card photo.
Disla data: runs/dec3/disla_aggregate.json (MLB Stats API + Savant) — nothing invented.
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
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
DISLA = 815697


def load(n):
    return json.loads((DATA / n).read_text())


def dump(n, d):
    (DATA / n).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")


# --------------------------------------------------------------------------- lineups
SAN_LINEUP = [(-365874407, "4"), (640459, "DH"), (592656, "9"), (681023, "7"), (677690, "3"),
              (605346, "5"), (623205, "6"), (543877, "2"), (641561, "8")]
SAN_SP = 673933  # D. Lebron (schedule STARTING LINEUP SP). Rotation panel lists Rafael Sanchez (803596) for 12/03.
MAY_LINEUP = [(657538, "9"), (683090, "8"), (656896, "5"), (656371, "6"), (DISLA, "DH"),
              (641896, "3"), (676566, "2"), (-1082299000, "7"), (671080, "4")]
MAY_SP = 623485  # A. Goudeau
MAY_BENCH = [703742, 669909, 680107, -840209350, 621458, 592680, 666128, -402331610]  # Felix Marrero Merced George Rios Y.Rivera Feliciano Muniz
MAY_PEN = [624401, 682118, 605347, 687879, 684320, 687956, 692350, 681938, 837223, 670908, 683803, 672795]
JERSEYS = {  # from MAY card photo (extras + pitchers) + MLB Stats API for Disla
    657538: "4", 669909: "29", -402331610: "40", 666128: "14", 682118: "61", 837223: "54", 670908: "52",
    672795: "75", 692350: "72", DISLA: "42",
}
SAN_NAMES = ["Edwin Arroyo", "Brian Navaretto", "Henry Ramos", "Brian Rey", "Diosbel Arias", "Jack Lopez",
             "Andrew Velazquez", "Christian Vazquez", "Johneswy Fargas"]
MAY_NAMES = ["Ruben Castro", "Matthew Lugo", "Emmanuel Rivera", "Isan Diaz", "Arturo Disla", "Roy Morales",
             "Shawn Ross", "Edison Mora", "Jeremy Arocho"]


def publish_state() -> None:
    d = load("game_day_state.json")
    off = load("official_active_pitchers.json")
    san_active = [p["id"] for p in off["teams"]["SAN"]]
    s = d["strategy"]
    s["opponent"] = "MAY"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": [i for i in san_active if i != SAN_SP],
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [],
    }
    s["teams"]["MAY"] = {
        "sp": MAY_SP,
        "pen": MAY_PEN,
        "lineup": [{"id": i, "pos": p} for i, p in MAY_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in MAY_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-03 SAN @ MAY"
    d["date_key"] = "2026-12-03"
    d["published_from"] = ("Cangrejeros de Santurce 2026-12-03 Daily Schedule (away @ Mayagüez, FP 7:21) + Indios de Mayagüez "
                           "lineup card (Thu Dec 3 2026). Disla = Arturo Disla (MLBAM 815697, #42).")
    d["note"] = ("Official Dec. 3 SAN lineup from daily schedule; SP D. Lebron per STARTING LINEUP (schedule rotation panel lists "
                 "Rafael Sanchez for 12/03 — Sanchez kept in SAN pen). MAY lineup, SP Ashton Goudeau, extras and pen from the "
                 "Mayagüez card. Trade natives Arocho (2B, #2) and R. Morales (1B, #25) start for MAY vs their old club.")
    jo = d["jersey_overrides"]
    for i, j in JERSEYS.items():
        jo[str(i)] = j
    d["positioning"]["lineups"]["SAN"] = SAN_NAMES
    d["positioning"]["lineups"]["MAY"] = MAY_NAMES
    d["roster_sync"] = {**d.get("roster_sync", {}), "date": "2026-12-03",
                        "source": "Dec 3 SAN schedule PDF + MAY lineup card; Disla id resolved via MLB Stats API"}
    dump("game_day_state.json", d)

    # official_active_pitchers: card jerseys + MAY note
    for p in off["teams"]["MAY"]:
        if p["id"] in JERSEYS:
            p["jersey"] = JERSEYS[p["id"]]
    off["updated"] = NOW
    off["note"] = (off.get("note") or "") + " | Dec 3: MAY card jerseys applied (Ausua 61, Vega 54, Kelly 52, S. Reyes 75, Manzano 72)"
    dump("official_active_pitchers.json", off)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = ("Dec 3 SAN @ MAY lineups published. MAY card: R. Castro #4, Disla #42 (DH, resolved Arturo Disla / MLBAM 815697 — "
                     "Nov-30 roster 'Andres Disla'), trade natives Arocho/R. Morales start; Marrero #29, Muñiz #40, Feliciano #14; "
                     "pen jerseys Ausua 61, Vega 54, Kelly 52, S. Reyes 75, Manzano 72. SAN SP D. Lebron.")
    ra["added"] = [{"team": "MAY", "name": "Arturo Disla", "id": DISLA, "note": "replaces roster stubs 'Andres Disla'/'Arturo Disla' (synthetic ids)"}]
    ra["removed"] = []
    ra["action_needed"] = ["SAN schedule rotation panel lists Rafael Sanchez for 12/03 but STARTING LINEUP lists D. Lebron — confirm SP."]
    dump("roster_change_alert.json", ra)


# --------------------------------------------------------------------------- jerseys in caches
def patch_jerseys() -> None:
    cs = load("pregame_card_stats.json")
    for p in cs["players"]:
        if p["id"] in JERSEYS:
            p["jersey"] = JERSEYS[p["id"]]
        if p["id"] == -858813861:  # Andres Disla stub -> Arturo Disla resolved
            p["id"], p["name"], p["last"], p["jersey"], p["roster_pos"] = DISLA, "Arturo Disla", "DISLA", "42", "1B"
            p["bats"], p["throws"] = "R", "R"
    dump("pregame_card_stats.json", cs)

    op = load("pitcher_one_page.json")
    for team in op["teams"].values():
        for p in team["pitchers"]:
            pid = p.get("mlb_id") or p.get("id")
            if pid in JERSEYS:
                p["jersey"] = JERSEYS[pid]
    op["updated"] = NOW
    dump("pitcher_one_page.json", op)


# --------------------------------------------------------------------------- Disla wiring
def disla_wiring() -> dict:
    agg = json.loads((ROOT / "runs/dec3/disla_aggregate.json").read_text())
    L, S, DS = agg["lines"], agg["situational"], agg["discipline"]
    tot, win = L["AGGREGATE (all 4)"], L["WINTER (LIDOM+LBPRC)"]
    pts = agg["spray"]
    n_bip = len(pts)
    all_ = DS["All"]
    gb = sum(1 for x in agg["pas"] if x["trajectory"] == "ground_ball")
    bip_n = sum(1 for x in agg["pas"] if x["trajectory"])
    singles = tot["h"] - tot["2b"] - tot["3b"] - tot["hr"]
    overall = {
        "pitches": all_["pitches"], "pa": tot["pa"], "ab": tot["ab"], "h": tot["h"], "ops": round(tot["ops"], 3),
        "first_pitch_swing_pct": round(100 * all_["first_pitch_swings"] / all_["first_pitches"], 1) if all_["first_pitches"] else None,
        "whiff_pct": all_["whiff_pct"], "swing_pct": all_["swing_pct"], "gb": gb, "bip": bip_n,
        "gb_pct": round(100 * gb / bip_n, 1) if bip_n else None, "tb": tot["tb"], "bb": tot["bb"], "hbp": tot["hbp"], "sf": tot["sf"],
        "swings": all_["swings"], "whiffs": all_["whiffs"], "first_pitches": all_["first_pitches"],
        "first_pitch_swings": all_["first_pitch_swings"], "games": tot["g"], "singles": singles, "doubles": tot["2b"],
        "triples": tot["3b"], "hr": tot["hr"], "so": tot["so"], "rbi": tot["rbi"],
        "source": "aggregate LIDOM 2025-26 + 2026-27 + LBPRC 2026-27 + MLB ST 2025 (MLB Stats API / Savant)",
    }
    by_pitch = []
    for k, v in agg["savant_spring_by_pitch"].items():
        if k.startswith("Untracked") or not v["pitches"]:
            continue
        by_pitch.append({"pitch_type": k, "pitches": v["pitches"], "swings": v["swings"], "whiffs": v["whiffs"], "bip": v["bip"],
                         "swing_pct": round(100 * v["swings"] / v["pitches"], 1),
                         "whiff_pct": round(100 * v["whiffs"] / v["swings"], 1) if v["swings"] else None,
                         "source": "Baseball Savant spring training 2025 (20 pitches; only Statcast window)"})
    by_pitch.sort(key=lambda r: -r["pitches"])

    def hand_rows(hand):
        rows = [p for p in agg["pas"] if p["pitch_hand"] == hand]
        return {"pa": len(rows)}

    # summer line = most recent full MiLB season (2026 AA Frisco) from year-by-year
    aa = next((c for c in agg["context_year_by_year"] if c["season"] == "2026" and c["level"] == "AA"), None)
    ms = json.loads((ROOT / "runs/dec3/disla_yearbyyear.json").read_text())
    aa_stat = None
    for s in ms["milb"]["stats"]:
        for sp in s["splits"]:
            if sp["season"] == "2026" and (sp.get("sport") or {}).get("abbreviation") == "AA":
                aa_stat = sp["stat"]
    summer = None
    if aa_stat:
        summer = {"team": "FRI", "team_name": "Frisco RoughRiders", "season": "Summer 2026", "league": "TL", "league_name": "Texas League",
                  "circuit": "MLB Stats API", "level": "AA", "pa": aa_stat["plateAppearances"], "ab": aa_stat["atBats"], "r": aa_stat["runs"],
                  "h": aa_stat["hits"], "doubles": aa_stat["doubles"], "triples": aa_stat["triples"], "hr": aa_stat["homeRuns"],
                  "rbi": aa_stat["rbi"], "sb": aa_stat["stolenBases"], "cs": aa_stat["caughtStealing"], "bb": aa_stat["baseOnBalls"],
                  "so": aa_stat["strikeOuts"], "ba": aa_stat["avg"], "obp": aa_stat["obp"], "slg": aa_stat["slg"], "ops": aa_stat["ops"],
                  "source": "MLB Stats API yearByYear (2026 AA)"}

    def ln(l, team, team_name, season, src):
        return {"team": team, "team_name": team_name, "season": season, "league": "LBPRC" if team == "MAY" else "WIN",
                "level": "WIN", "pa": l["pa"], "ab": l["ab"], "r": l["r"], "h": l["h"], "doubles": l["2b"], "triples": l["3b"],
                "hr": l["hr"], "rbi": l["rbi"], "sb": l["sb"], "cs": l["cs"], "bb": l["bb"], "so": l["so"],
                "ba": f"{l['avg']:.3f}"[1:] if l["avg"] < 1 else f"{l['avg']:.3f}", "obp": f"{l['obp']:.3f}"[1:] if l["obp"] < 1 else f"{l['obp']:.3f}",
                "slg": f"{l['slg']:.3f}" if l["slg"] >= 1 else f"{l['slg']:.3f}"[1:], "ops": f"{l['ops']:.3f}" if l["ops"] >= 1 else f"{l['ops']:.3f}"[1:],
                "source": src}

    lbprc = ln(L["LBPRC 2026-27"], "MAY", "Indios de Mayagüez", "2026-27 LBPRC", "MLB Stats API game logs (2 G with MAY)")
    winter = ln(win, "WIN", "LIDOM + LBPRC", "2025-26 + 2026-27 winter", "MLB Stats API game logs (LIDOM Águilas 6 G + LBPRC MAY 2 G)")
    row = {
        "name": "Arturo Disla", "mlb_id": DISLA, "team": "MAY", "bats": "R", "throws": "R", "position": "1B", "jersey": "42",
        "synergy_id": None, "overall": overall, "by_pitch_type": by_pitch,
        "vs_l_by_pitch_type": [], "vs_r_by_pitch_type": [], "risp_by_pitch_type": [],
        "headshot_url": f"https://img.mlbstatic.com/mlb-photos/image/upload/c_fill,g_face,h_320,w_200/v1/people/{DISLA}/headshot/67/current",
        "spray_points": pts, "spray_splits": [{"split": "all", "n": n_bip, "points": pts}],
        "summer_line": summer, "lbprc_line": lbprc, "winter_line": winter,
        "source": "mlb_statsapi_savant_aggregate",
        "window_used": f"LIDOM 2025-26 + 2026-27, MLB ST 2025, LBPRC 2026-27 · {tot['g']} G / {tot['pa']} PA / {n_bip} BIP w/ coords (no Synergy)",
        "aggregate_report": "exports/Arturo_Disla_Aggregate_Report.xlsx",
        "aggregate_lines": {k: {kk: v for kk, v in l.items()} for k, l in L.items()},
        "situational": {k: {kk: vv for kk, vv in v.items()} for k, v in S.items() if not k.startswith(("LIDOM", "LBPRC", "MLB"))},
        "discipline": DS,
        "milb_2026_splits": agg["milb_2026_splits"],
        "no_data_note": "No Synergy/Trackman for Disla yet; pitch-type splits limited (Savant exists only for 20 spring-2025 pitches).",
    }
    adv = load("advance_opposing_hitters.json")
    hs = [h for h in adv["hitters"] if not (h.get("team") == "MAY" and h.get("name") in ("Arturo Disla", "Andres Disla"))]
    hs.append(row)
    adv["hitters"] = hs
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv)

    sp = load("pregame_spray_charts.json")
    sp["synergy"] = [e for e in sp["synergy"] if e.get("name") != "Arturo Disla"] + [{
        "player_id": DISLA, "mlb_id": DISLA, "name": "Arturo Disla", "team": "MAY", "points": pts,
        "splits": [{"split": "all", "n": n_bip, "points": pts}], "source": "mlb_statsapi_feed", "bats": "R"}]
    sp["updated"] = NOW
    dump("pregame_spray_charts.json", sp)

    # card stats (hitter block)
    cs = load("pregame_card_stats.json")
    card = next(p for p in cs["players"] if p["id"] == DISLA)
    def side(hand):
        l = S[f"vs {hand}HP"]
        d = DS[f"vs {hand}HP"]
        return {"pa": l["pa"], "ab": l["ab"], "h": l["h"], "wh": d["whiff_pct"], "avg": round(l["avg"], 3) if l["avg"] is not None else None,
                "ops": round(l["ops"], 3) if l["ops"] is not None else None, "bunts": 0}
    card["hitter"].update({
        "pa": tot["pa"], "k": round(100 * tot["k_pct"], 1), "gb": round(100 * gb / bip_n, 1) if bip_n else None,
        "avg": round(tot["avg"], 3), "ops": round(tot["ops"], 3), "wh": all_["whiff_pct"],
        "wh_l": DS["vs LHP"]["whiff_pct"], "wh_r": DS["vs RHP"]["whiff_pct"], "wh_l_pa": S["vs LHP"]["pa"], "wh_r_pa": S["vs RHP"]["pa"],
        "sb": tot["sb"], "cs": tot["cs"], "sac": 0, "vs_l": side("L"), "vs_r": side("R"),
        "in_synergy": False, "src": "Aggregate LIDOM+LBPRC+ST25 (MLB Stats API/Savant)",
    })
    dump("pregame_card_stats.json", cs)

    # baserunning card row
    br = load("pregame_baserunning_bunting.json")
    for r in br:
        if r.get("name") in ("Arturo Disla", "Andres Disla"):
            r.update({"player_id": DISLA, "name": "Arturo Disla", "sb": tot["sb"], "cs": tot["cs"], "sac": 0})
    dump("pregame_baserunning_bunting.json", br)
    return {"pts": n_bip}


# --------------------------------------------------------------------------- positioning
def pos_cells(name: str, team: str, pts: list[dict], bats: str | None, force_default: bool = False) -> tuple[dict, dict]:
    of_map, inf_map = {}, {}
    if force_default or not pts:
        for hand in ("L", "R"):
            for count in fp.OF_COUNTS:
                for pos in fp.OF_POS:
                    of_map[fp.of_key(team, name, pos, count, hand)] = "STRAIGHT"
            for pos in fp.INF_POS:
                for sit in fp.INF_SITS:
                    code = "H" if (sit == "DP" and pos == "3B") else "BAG" if (sit == "DP" and pos == "1B") else "N"
                    inf_map[fp.inf_key(team, name, pos, sit, hand)] = code
        return of_map, inf_map
    bats_eff = bats if bats in ("R", "L", "S") else "R"
    for hand in ("L", "R"):
        bh = ("L" if hand == "R" else "R") if bats_eff == "S" else bats_eff
        for count in fp.OF_COUNTS:
            two_k = count == "2K"
            op = fp.filter_pts(pts, hand=hand, two_k=two_k, y_min=140)
            if len(op) < fp.MIN_OF:
                op = fp.filter_pts(pts, hand=hand, y_min=140)
            codes = fp.of_codes(op, bh)
            for pos in fp.OF_POS:
                of_map[fp.of_key(team, name, pos, count, hand)] = codes[pos]
        empty = fp.filter_pts(pts, hand=hand, risp=False, y_min=40, y_max=210)
        risp = fp.filter_pts(pts, hand=hand, risp=True, y_min=40, y_max=210)
        dp = fp.filter_pts(pts, hand=hand, y_min=40, y_max=210, dp_only=True)
        allp = fp.filter_pts(pts, hand=hand, y_min=40, y_max=210)
        eu = empty if len(empty) >= fp.MIN_INF else allp
        ru = risp if len(risp) >= fp.MIN_INF else (dp if len(dp) >= fp.MIN_INF else allp)
        for pos in fp.INF_POS:
            for sit in fp.INF_SITS:
                use = eu if sit == "EMPTY" else ru
                inf_map[fp.inf_key(team, name, pos, sit, hand)] = fp.inf_code_for(use, pos, sit, bh, dp) or "N"
    return of_map, inf_map


def positioning() -> dict:
    pos = load("positioning_v2.json")
    adv = {(h["team"], h["name"]): h for h in load("advance_opposing_hitters.json")["hitters"]}
    added = {}

    def put(name, team, of_map, inf_map, bats):
        pos["of"].update(of_map)
        pos["inf"].update(inf_map)
        if bats:
            pos["hands"][f"{team}|{fp.norm_name(name)}"] = bats
        added[f"{team} {name}"] = (len(of_map), len(inf_map))

    # MAY trade natives: reuse the cells already generated from the same spray under SAN
    for nm in ("Jeremy Arocho", "Roy Morales"):
        k = fp.norm_name(nm)
        src_of = {kk: v for kk, v in pos["of"].items() if kk.startswith(f"SAN|{k}|")}
        src_inf = {kk: v for kk, v in pos["inf"].items() if kk.startswith(f"SAN|{k}|")}
        pos["of"].update({kk.replace("SAN|", "MAY|", 1): v for kk, v in src_of.items()})
        pos["inf"].update({kk.replace("SAN|", "MAY|", 1): v for kk, v in src_inf.items()})
        h = pos["hands"].get(f"SAN|{k}")
        if h:
            pos["hands"][f"MAY|{k}"] = h
        added[f"MAY {nm} (cloned from SAN cells)"] = (len(src_of), len(src_inf))
    # E. Rivera / E. Mora from spray points
    for nm, bats in (("Emmanuel Rivera", "R"), ("Edison Mora", None)):
        h = adv[("MAY", nm)]
        of_map, inf_map = pos_cells(nm, "MAY", h.get("spray_points") or [], bats)
        put(nm, "MAY", of_map, inf_map, bats)
    # Disla: only ~14 BIP across 4 windows -> default cells (no shading from a thin sample)
    of_map, inf_map = pos_cells("Arturo Disla", "MAY", [], "R", force_default=True)
    put("Arturo Disla", "MAY", of_map, inf_map, "R")
    # Navarreto alias (roster/advance spelling) -> navaretto cells
    k_old, k_new = "brian navaretto", "brian navarreto"
    for sec in ("of", "inf"):
        pos[sec].update({kk.replace(k_old, k_new, 1): v for kk, v in list(pos[sec].items()) if kk.startswith(f"SAN|{k_old}|")})
    if f"SAN|{k_old}" in pos["hands"]:
        pos["hands"][f"SAN|{k_new}"] = pos["hands"][f"SAN|{k_old}"]
    pad = lambda names: names + [""] * (15 - len(names))
    pos["lineups"]["SAN"] = pad(SAN_NAMES)
    pos["lineups"]["MAY"] = pad(MAY_NAMES)
    pos["updated"] = NOW
    pos["meta"]["dec3_publish"] = {"updated": NOW, "note": "Dec 3 MAY hitters added (E. Rivera, E. Mora from spray; Arocho/Morales cloned from SAN; Disla default cells — thin sample)",
                                   "added": added}
    dump("positioning_v2.json", pos)
    return added


def main() -> None:
    publish_state()
    patch_jerseys()
    print("disla", disla_wiring())
    print("pos", positioning())


if __name__ == "__main__":
    main()
