#!/usr/bin/env python3
"""Publish Dec 18 2026 SAN @ MAY official lineups, advance order, and spray positioning.

SAN: Cangrejeros 2026-12-18 Schedule PDF (Schedule vs Mayaguez 12-18-26).
     1-9 + SP Dereck Rodriguez. PDF has no BP groups: bench = prior bench/lineup
     pool minus today's starters. Pen = prior pool with Rodriguez starting
     (Eduardo Rivera returns to pen).
MAY: Indios de Mayaguez lineup card 12/18/2026 (SP Ashton Goudeau R #47).
     Bench rows 10-17 and pitchers 2-13 from the card.

Goudeau + Taguchi had arsenal rows but no Pitcher Advance rows; mirror them from
pregame_pitcher_arsenals and attach the ligapr 2026-27 line. Goudeau strategy
rates come from MLB StatsAPI LBPRC 2026 season + vl/vr splits (cached in
runs/dec18/goudeau_statsapi_lbprc_2026.json).

Does not invent pitch types or spray. Preserves golden positioning cells.
"""
from __future__ import annotations

import json
import re
import sys
import time
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fill_positioning_from_spray as fp  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
REPORT = ROOT / "runs" / "dec18_publish_mayaguez_lineup_report.json"
GOUDEAU_API = ROOT / "runs" / "dec18" / "goudeau_statsapi_lbprc_2026.json"

# SAN 1-9 from Schedule vs Mayaguez 12-18-26.pdf
SAN_LINEUP = [
    (691907, "6"),       # Cheng SS
    (641943, "DH"),      # Palacios DH
    (640459, "2"),       # Navarreto C
    (592656, "9"),       # Henry Ramos RF
    (-365874407, "4"),   # Edwin Arroyo 2B
    (691002, "3"),       # Yohandy Morales 1B
    (623205, "8"),       # Velazquez CF
    (605346, "5"),       # Jack Lopez 3B
    (641561, "7"),       # Fargas LF
]
SAN_SP = 605446  # Dereck Rodriguez R #57
SAN_PEN = [
    543071, 572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 815048, 700842, 681896,
]
# Dec 17 bench + Dec 17 starters, minus today's starters
SAN_BENCH = [518542, 571685, 829166, 543877, 671218, -533438595, -108026908]

# MAY 1-9 from 12/18 Indios card
MAY_LINEUP = [
    (683090, "8"),       # Matthew Lugo CF #6
    (656371, "6"),       # Isan Diaz SS #28 (L)
    (656896, "5"),       # Emmanuel Rivera 3B #26
    (668776, "4"),       # Devin Ortiz 2B #56
    (621458, "DH"),      # Edwin Rios DH #43 (L)
    (641896, "3"),       # Roy Morales 1B #25
    (657538, "9"),       # Ruben Castro RF #5 (L)
    (676566, "2"),       # Shawn Ross C #73
    (-1082299000, "7"),  # Edison Mora LF #16
]
MAY_SP = 623485  # Ashton Goudeau R #47
MAY_BENCH = [
    680107,       # Roberto Merced #10
    -402331610,   # Charlie Muñiz #41
    -229984899,   # Yahil Melendez #76 (L)
    703742,       # Edrick Felix #71
    671080,       # Jeremy Arocho #2 (S)
    592680,       # Yadiel Rivera #32
    669909,       # Alan Marrero #29
    -840209350,   # Jamal George #57
]
MAY_PEN = [
    682118,  # Miguel Ausua L #61
    624401,  # Luis Ramos L #39
    472551,  # Fernando Abad L
    683803,  # Kazuto Taguchi L #70
    814477,  # Luke Stofel #64
    681938,  # Angel Reyes #34
    672795,  # Samuel Reyes #75
    670908,  # Rafael Kelly #52
    622492,  # Keury Mella
    687879,  # Luis Quiñones #51
    837223,  # Lucas Vega #48
    663901,  # Michael Flynn #45
]
MAY_PITCHER_ORDER = [
    "Ashton Goudeau", "Miguel Ausua", "Luis Ramos", "Fernando Abad", "Kazuto Taguchi",
    "Luke Stofel", "Angel Reyes", "Samuel Reyes", "Rafael Kelly", "Keury Mella",
    "Luis Quiñones", "Lucas Vega", "Michael Flynn",
]
MAY_PITCHER_JERSEY = {
    "Ashton Goudeau": "47", "Miguel Ausua": "61", "Luis Ramos": "39",
    "Kazuto Taguchi": "70", "Luke Stofel": "64", "Angel Reyes": "34",
    "Samuel Reyes": "75", "Rafael Kelly": "52", "Luis Quiñones": "51",
    "Lucas Vega": "48", "Michael Flynn": "45",
}

SAN_NAMES = [
    "Tsung Che Cheng", "Joshua Palacios", "Brian Navarreto", "Henry Ramos",
    "Edwin Arroyo", "Yohandy Morales", "Andrew Velazquez", "Jack Lopez",
    "Johneswy Fargas",
]
SAN_CARD_NAMES = list(SAN_NAMES)
SAN_BENCH_NAMES = [
    "Juan Centeno", "Anthony Garcia", "Yamvier Carrero", "Christian Vazquez",
    "Heliot Ramos", "Derick Andiarena", "Juan Cruz",
]
MAY_NAMES = [
    "Matthew Lugo", "Isan Diaz", "Emmanuel Rivera", "Devin Ortiz", "Edwin Rios",
    "Roy Morales", "Ruben Castro", "Shawn Ross", "Edison Mora",
]
MAY_BENCH_NAMES = [
    "Roberto Merced", "Charlie Muñiz", "Yahil Melendez", "Edrick Felix",
    "Jeremy Arocho", "Yadiel Rivera", "Alan Marrero", "Jamal George",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
MAY_ALL = MAY_NAMES + MAY_BENCH_NAMES

# L/S column on the Indios card; blank = R. Only fills missing hands.
MAY_CARD_BATS = {
    "Isan Diaz": "L", "Edwin Rios": "L", "Ruben Castro": "L", "Yahil Melendez": "L",
    "Jeremy Arocho": "S",
    "Matthew Lugo": "R", "Emmanuel Rivera": "R", "Devin Ortiz": "R", "Roy Morales": "R",
    "Shawn Ross": "R", "Edison Mora": "R", "Roberto Merced": "R", "Charlie Muñiz": "R",
    "Edrick Felix": "R", "Yadiel Rivera": "R", "Alan Marrero": "R", "Jamal George": "R",
}

JERSEY_OVERRIDES = {
    # SAN starters / SP
    605446: "57", 691907: "58", 641943: "31", 640459: "66", 592656: "19",
    -365874407: "18", 691002: "81", 623205: "6", 605346: "5", 641561: "16",
    # SAN bench / pen
    518542: "33", 571685: "44", 829166: "28", 543877: "0", 671218: "24",
    -533438595: "54", -108026908: "80", 543071: "55", 572363: "34", 688965: "60",
    553968: "51", 531565: "47", 803596: "43", 800514: "71", -286366361: "35",
    572383: "78", 681154: "59", 684841: "75", 815048: "62", 700842: "99",
    # MAY starters / SP (card numbers)
    623485: "47", 683090: "6", 656371: "28", 656896: "26", 668776: "56",
    621458: "43", 641896: "25", 657538: "5", 676566: "73", -1082299000: "16",
    # MAY bench
    680107: "10", -402331610: "41", -229984899: "76", 703742: "71", 671080: "2",
    592680: "32", 669909: "29", -840209350: "57",
    # MAY pen (card numbers; Abad / Mella have none on card)
    682118: "61", 624401: "39", 683803: "70", 814477: "64", 681938: "34",
    672795: "75", 670908: "52", 687879: "51", 837223: "48", 663901: "45",
}

ADV_COPY_KEYS = (
    "arsenal", "platoon", "count_mix", "count_hand_mix", "trackman_usage",
    "usage_by_count", "movement_source", "statcast_source", "trackman_lbprc_source",
    "synergy_hand_n", "synergy_hand_source", "synergy_count_source", "synergy_id",
    "ps_season", "ps_source", "arm_slot_image", "summer_line", "note", "pitches",
)


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def ligapr_row(team: str, name: str) -> dict | None:
    for r in load("lbprc_2026_27_pitching.json")["teams"].get(team) or []:
        if fp.norm_name(r.get("name") or "") == fp.norm_name(name):
            return r
    return None


def lbprc_line(row: dict) -> dict:
    return {
        "team": "MAY",
        "team_name": "Indios de Mayagüez",
        "season": "2026-27 LBPRC",
        "league": "LBPRC",
        "league_name": "Liga de Béisbol Profesional Roberto Clemente",
        "level": "LBPRC",
        "ip": row.get("ip"),
        "g": row.get("g"),
        "gs": row.get("gs"),
        "k": row.get("k"),
        "bb": row.get("bb"),
        "k9": row.get("k9"),
        "bb9": row.get("bb9"),
        "era": row.get("era"),
        "fip": None,
        "whip": row.get("whip"),
        "h": row.get("h"),
        "hr": row.get("hr"),
        "sb_allowed": None,
        "cs_allowed": None,
        "source": "ligapr.com estadisticas/equipos lanzadores",
    }


def wire_may_advance_pitchers(report: dict) -> None:
    """Goudeau / Taguchi: arsenal rows exist, Pitcher Advance rows missing."""
    ars = {(p.get("team"), p.get("name")): p for p in load("pregame_pitcher_arsenals.json")["pitchers"]}
    adv = load("advance_opposing_pitchers.json")
    have = {(p.get("team"), p.get("name")) for p in adv["pitchers"]}
    out = {}
    for name, pid, throws in (("Ashton Goudeau", 623485, "R"), ("Kazuto Taguchi", 683803, "L")):
        src = ars.get(("MAY", name))
        lr = ligapr_row("MAY", name)
        if ("MAY", name) in have:
            row = next(p for p in adv["pitchers"] if p.get("team") == "MAY" and p.get("name") == name)
            status = "existing"
        elif src is None:
            out[name] = {"status": "no_arsenal_row"}
            continue
        else:
            row = {"name": name, "team": "MAY", "view": "pitcher"}
            adv["pitchers"].append(row)
            status = "added"
        if src:
            for k in ADV_COPY_KEYS:
                if src.get(k) is not None and row.get(k) is None:
                    row[k] = deepcopy(src[k])
        row["mlb_id"] = pid
        row["player_id"] = pid
        row["throws"] = throws
        if lr:
            line = lbprc_line(lr)
            row["lbprc_line"] = line
            row["winter_line"] = line
            row["source"] = f"2026-27 LBPRC {lr.get('ip')} IP (ligapr) + arsenal/usage from pregame_pitcher_arsenals"
            row["window_used"] = (
                f"LBPRC 2026-27 {lr.get('ip')} IP (ERA {lr.get('era')}, {lr.get('k')} K / {lr.get('bb')} BB). "
                "Pitch mix/movement/usage mirrored from the pregame arsenal row (Trackman LBPRC hand usage + "
                "prior Statcast/Synergy movement)."
            )
        out[name] = {"status": status, "pitches": row.get("pitches"), "ip": (lr or {}).get("ip")}
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)
    report["may_advance_pitchers"] = out


def refresh_goudeau_card(report: dict) -> None:
    api = json.loads(GOUDEAU_API.read_text())
    season = api["season"]["data"]["stats"][0]["splits"][0]["stat"]
    splits = {
        sp["split"]["code"]: sp["stat"]
        for s in api["splits"]["data"]["stats"]
        for sp in s.get("splits") or []
    }

    def rates(st: dict) -> dict:
        bf = int(st.get("battersFaced") or 0)
        go, ao = int(st.get("groundOuts") or 0), int(st.get("airOuts") or 0)
        return {
            "bf": bf,
            "sample": bf,
            "k": round(100.0 * int(st.get("strikeOuts") or 0) / bf, 1) if bf else None,
            "bb": round(100.0 * int(st.get("baseOnBalls") or 0) / bf, 1) if bf else None,
            "avg": float(st["avg"]) if st.get("avg") else None,
            "ops": float(st["ops"]) if st.get("ops") else None,
            "gb": round(100.0 * go / (go + ao), 1) if (go + ao) else None,
            "rate_src": "StatsAPI LBPRC 2026-27",
            "src": "StatsAPI LBPRC 2026-27",
        }

    overall = rates(season)
    pcs = load("pregame_card_stats.json")
    p = next(x for x in pcs["players"] if x.get("id") == MAY_SP)
    pit = p.setdefault("pitcher", {}) or {}
    prior_src = pit.get("src")
    pit.update({
        "bf": overall["bf"],
        "k": overall["k"],
        "bb": overall["bb"],
        "avg": overall["avg"],
        "ops": overall["ops"],
        "gb": overall["gb"],
        "gs": int(season.get("gamesStarted") or 0) or pit.get("gs"),
        "hand_split": bool(splits.get("vl") and splits.get("vr")),
        "src": f"LBPRC 2026-27 StatsAPI ({season.get('inningsPitched')} IP, GB% from GO/AO); whiff from prior arsenal",
        "vs_l": rates(splits["vl"]) if splits.get("vl") else None,
        "vs_r": rates(splits["vr"]) if splits.get("vr") else None,
    })
    lr = ligapr_row("MAY", "Ashton Goudeau")
    if lr:
        pit["lbprc_line"] = {**lbprc_line(lr), "source": "ligapr.com"}
    p["pitcher"] = pit
    p["jersey"] = "47"
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs)
    report["goudeau_card"] = {
        "prior_src": prior_src,
        "overall": overall,
        "vs_l": pit.get("vs_l"),
        "vs_r": pit.get("vs_r"),
    }


def fill_may_bats(report: dict) -> None:
    adv = load("advance_opposing_hitters.json")
    filled = []
    for h in adv.get("hitters") or []:
        if h.get("team") != "MAY":
            continue
        b = MAY_CARD_BATS.get(h.get("name"))
        if b and not h.get("bats"):
            h["bats"] = b
            filled.append(h["name"])
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)
    report["may_bats_filled_from_card"] = filled


def reorder_hitters() -> None:
    adv = load("advance_opposing_hitters.json")

    def reorder(team, names):
        rank = {nm: i for i, nm in enumerate(names)}
        group = [h for h in adv["hitters"] if h.get("team") == team]
        other = [h for h in adv["hitters"] if h.get("team") != team]
        group.sort(key=lambda h: (rank.get(h.get("name"), 999), h.get("name") or ""))
        adv["hitters"] = other + group

    reorder("MAY", MAY_ALL)
    reorder("SAN", SAN_ALL)
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)


def reorder_pitchers() -> None:
    """Today's SPs first; MAY follows the card's pitcher order."""
    firsts = {"SAN": ["Dereck Rodriguez"], "MAY": MAY_PITCHER_ORDER}

    def key_for(team):
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        return lambda p: (rank.get(p.get("name"), 999), p.get("name") or "")

    adv = load("advance_opposing_pitchers.json")
    rest = [p for p in adv["pitchers"] if p.get("team") not in ("SAN", "MAY")]
    san = sorted([p for p in adv["pitchers"] if p.get("team") == "SAN"], key=key_for("SAN"))
    may = sorted([p for p in adv["pitchers"] if p.get("team") == "MAY"], key=key_for("MAY"))
    adv["pitchers"] = rest + san + may
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)

    one = load("pitcher_one_page.json")
    for team in ("SAN", "MAY"):
        bag = (one.get("teams") or {}).get(team) or {}
        ps = list(bag.get("pitchers") or [])
        if not ps:
            continue
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        ps.sort(key=lambda p: rank.get(p.get("name"), 999))
        if team == "MAY":
            for p in ps:
                if p.get("name") in MAY_PITCHER_JERSEY:
                    p["jersey"] = MAY_PITCHER_JERSEY[p["name"]]
        bag["pitchers"] = ps
        one["teams"][team] = bag
    one["generated"] = NOW
    dump("pitcher_one_page.json", one)

    arsen = load("pregame_pitcher_arsenals.json")
    ps = arsen.get("pitchers") or []
    rest = [p for p in ps if p.get("team") not in ("SAN", "MAY")]
    san = sorted([p for p in ps if p.get("team") == "SAN"], key=key_for("SAN"))
    may = sorted([p for p in ps if p.get("team") == "MAY"], key=key_for("MAY"))
    arsen["pitchers"] = rest + san + may
    arsen["updated"] = NOW
    dump("pregame_pitcher_arsenals.json", arsen, compact=True)


def ensure_sp_ids() -> None:
    for fname, compact in (
        ("advance_opposing_pitchers.json", False),
        ("pregame_pitcher_arsenals.json", True),
    ):
        doc = load(fname)
        for p in doc.get("pitchers") or []:
            if p.get("team") == "MAY" and p.get("name") == "Ashton Goudeau":
                p["mlb_id"] = MAY_SP
                p["player_id"] = MAY_SP
                p["throws"] = "R"
            if p.get("team") == "SAN" and p.get("name") == "Dereck Rodriguez":
                p["mlb_id"] = SAN_SP
                p["player_id"] = SAN_SP
                p["throws"] = "R"
        doc["updated"] = NOW
        dump(fname, doc, compact=compact)

    one = load("pitcher_one_page.json")
    for team, nm, pid, num in (("MAY", "Ashton Goudeau", MAY_SP, "47"), ("SAN", "Dereck Rodriguez", SAN_SP, "57")):
        for p in ((one.get("teams") or {}).get(team) or {}).get("pitchers") or []:
            if p.get("name") == nm:
                p["mlb_id"] = pid
                p["player_id"] = pid
                p["id"] = pid
                p["throws"] = "R"
                p["jersey"] = num
    dump("pitcher_one_page.json", one)


def pos_cells(name: str, team: str, pts: list[dict], bats: str | None):
    of_map, inf_map = {}, {}
    if not pts:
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


def update_positioning(report: dict) -> dict:
    pos = load("positioning_v2.json")
    adv_list = load("advance_opposing_hitters.json")["hitters"]
    adv: dict = {}
    for h in adv_list:
        k = (h["team"], h["name"])
        # duplicate rows (e.g. Emmanuel Rivera): prefer the one with more spray
        if k not in adv or len(h.get("spray_points") or []) > len(adv[k].get("spray_points") or []):
            adv[k] = h
    spray_doc = load("pregame_spray_charts.json")

    def spray_pts(name: str) -> list[dict]:
        aliases = {name}
        if name in ("Brian Navarreto", "Brian Navaretto"):
            aliases.update({"Brian Navarreto", "Brian Navaretto"})
        if name in ("Yamvier Carrero", "Yamvier Carrier"):
            aliases.update({"Yamvier Carrero", "Yamvier Carrier"})
        for e in spray_doc.get("synergy") or []:
            if e.get("name") in aliases and e.get("points"):
                return e.get("points") or []
        for alias in aliases:
            pts = (spray_doc.get(alias) or {}).get("points") or []
            if pts:
                return pts
        return []

    golden = set()
    if (pos.get("meta") or {}).get("golden_locked"):
        for nm in (pos.get("meta") or {}).get("golden_names") or []:
            golden.add(fp.norm_name(nm))

    summary = []
    jobs = [("SAN", nm) for nm in SAN_ALL] + [("MAY", nm) for nm in MAY_ALL]
    copied_of, copied_inf, hands = {}, {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos.get("hands", {}).get(key) or (MAY_CARD_BATS.get(nm) if team == "MAY" else None)
        of_map, inf_map = pos_cells(nm, team, pts, bats)
        preserve = fp.norm_name(nm) in golden
        if preserve:
            for k, v in of_map.items():
                pos["of"].setdefault(k, v)
            for k, v in inf_map.items():
                pos["inf"].setdefault(k, v)
            for k, v in pos["of"].items():
                if k.startswith(f"{team}|{fp.norm_name(nm)}|"):
                    copied_of[k] = v
            for k, v in pos["inf"].items():
                if k.startswith(f"{team}|{fp.norm_name(nm)}|"):
                    copied_inf[k] = v
        else:
            pos["of"].update(of_map)
            pos["inf"].update(inf_map)
            copied_of.update(of_map)
            copied_inf.update(inf_map)
        if bats:
            pos.setdefault("hands", {})[key] = bats
            hands[key] = bats
        summary.append({
            "name": nm, "team": team, "bats": bats, "spray": len(pts),
            "preserved_golden": preserve,
            "non_straight_of": sum(1 for v in of_map.values() if v != "STRAIGHT"),
        })

    pad = lambda names: names + [""] * max(0, 15 - len(names))
    pos.setdefault("lineups", {})["SAN"] = pad(SAN_CARD_NAMES + SAN_BENCH_NAMES[:6])
    pos["lineups"]["MAY"] = pad(MAY_NAMES + MAY_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec18_publish"] = {
        "updated": NOW,
        "note": "Dec 18 SAN@MAY official lineups; spray-derived INF/OF.",
        "san_order": SAN_CARD_NAMES + SAN_BENCH_NAMES[:6],
        "may_order": MAY_NAMES + MAY_BENCH_NAMES[:6],
    }
    dump("positioning_v2.json", pos)
    report["positioning"] = summary
    return {"of": copied_of, "inf": copied_inf, "hands": hands}


def publish_state(pos_copy: dict) -> None:
    d = load("game_day_state.json")
    s = d["strategy"]
    s["exhibition"] = False
    s.pop("home_team", None)
    s.pop("away_team", None)
    s["opponent"] = "MAY"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["MAY"] = {
        "sp": MAY_SP,
        "pen": list(MAY_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in MAY_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in MAY_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-18 SAN @ MAY"
    d["date_key"] = "2026-12-18"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-18 official Schedule PDF (SP Dereck Rodriguez) + "
        "Indios de Mayagüez 2026-12-18 lineup card (SP Ashton Goudeau R #47). SAN away at Mayagüez."
    )
    d["note"] = (
        "Dec 18 SAN @ MAY: SAN Cheng–Fargas (Navarreto C, Palacios DH, Lopez 3B), SP Dereck Rodriguez from 12/18 PDF; "
        "MAY Lugo–Mora (Ross C, Rios DH, Devin Ortiz 2B), SP Ashton Goudeau from Indios card. "
        "SAN bench = prior pool minus starters (no BP groups on PDF); pen = prior pool with Rivera back / Rodriguez out. "
        "MAY bench (10-17) and pen (2-13) from card; card jersey numbers applied. "
        "Strategy order syncs Hitter Advance, Pitcher Advance, INF/OF, and spray."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in JERSEY_OVERRIDES.items():
        jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_CARD_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["MAY"] = MAY_NAMES + MAY_BENCH_NAMES[:6]
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-18",
        "source": "Dec 18 SAN PDF + Indios de Mayagüez lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 18 SAN @ MAY published — SAN Cheng–Fargas (Navarreto C / Palacios DH), SP Dereck Rodriguez (#57) from 12/18 PDF. "
        "MAY Lugo–Mora (Ross C / Rios DH), SP Ashton Goudeau (#47)."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in JERSEY_OVERRIDES and p.get("team") in ("SAN", "MAY"):
            p["jersey"] = JERSEY_OVERRIDES[pid]
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs)

    oap = load("official_active_pitchers.json")
    for p in ((oap.get("teams") or {}).get("MAY") or []):
        if p.get("name") in MAY_PITCHER_JERSEY:
            p["jersey"] = MAY_PITCHER_JERSEY[p["name"]]
        if p.get("name") == "Ashton Goudeau":
            p["id"] = MAY_SP
            p["throws"] = "R"
    for p in ((oap.get("teams") or {}).get("SAN") or []):
        if p.get("name") == "Dereck Rodriguez":
            p["id"] = SAN_SP
            p["jersey"] = "57"
            p["throws"] = "R"
    oap["updated"] = NOW
    dump("official_active_pitchers.json", oap)


def bump_asset_v() -> str:
    text = PREGAME.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    text = text.replace(f"?v={old}", f"?v={new}")
    PREGAME.write_text(text)
    return f"{old} -> {new}"


def main() -> None:
    report = {
        "updated": NOW,
        "date": "2026-12-18",
        "label": "SAN @ MAY",
        "san_sp": "Dereck Rodriguez",
        "may_sp": "Ashton Goudeau",
        "sources": {
            "san_pdf": "data/Schedule vs Mayaguez 12-18-26.pdf",
            "may_card": "runs/dec18/MAY_lineup_card_2026-12-18.jpg",
            "goudeau_statsapi": "runs/dec18/goudeau_statsapi_lbprc_2026.json",
        },
    }
    wire_may_advance_pitchers(report)
    ensure_sp_ids()
    refresh_goudeau_card(report)
    fill_may_bats(report)
    reorder_hitters()
    reorder_pitchers()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_CARD_NAMES
    report["san_bench"] = SAN_BENCH_NAMES
    report["may_lineup"] = MAY_NAMES
    report["may_bench"] = MAY_BENCH_NAMES
    report["san_pen_ids"] = SAN_PEN
    report["may_pen_ids"] = MAY_PEN
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        k: report[k]
        for k in (
            "ASSET_V", "san_sp", "may_sp", "san_lineup", "san_bench",
            "may_lineup", "may_bench", "may_advance_pitchers", "may_bats_filled_from_card",
        )
    }, indent=2, ensure_ascii=False))
    print(json.dumps(report["goudeau_card"], indent=2))


if __name__ == "__main__":
    main()
