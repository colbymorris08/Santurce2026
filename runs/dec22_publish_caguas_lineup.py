#!/usr/bin/env python3
"""Publish Dec 22 2026 SAN @ CAG official lineups, advance order, and spray positioning.

SAN: Cangrejeros 2026-12-22 Schedule PDF (Schedule vs Caguas 12-22-26), first pitch
     7:21 PM AT CAGUAS (SAN away). 1-9 + SP David Lebron (R #10). PDF has no BP groups
     or bench list: bench = Dec 20 bench/lineup pool minus today's starters. Pen = 12.21.26
     official active pitchers minus Lebron (adds back Luis Leroy Cruz after his 12/20 start,
     Bryant Salgado who threw 12/20, and Junior Guerra signed 12/21).
CAG: Official Criollos "Official Batting Order" card (December 22, 2026). SP Adalberto
     Flores R #34. Pen = card P extras (11-24); bench = card UTL extras (25-30).
     Card color: red = L, blue = S, black = R.

Spray for Miranda / Castillo / E. Hernandez / I. Salgado from runs/dec22_cag_spray_data.json
(MLB StatsAPI hitData). Does not invent pitch types or spray. Preserves golden positioning cells.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fill_positioning_from_spray as fp  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
REPORT = ROOT / "runs" / "dec22_publish_caguas_lineup_report.json"
SPRAY_PULL = ROOT / "runs" / "dec22_cag_spray_data.json"

# SAN 1-9 from Schedule vs Caguas 12-22-26.pdf
SAN_LINEUP = [
    (691907, "6"),       # Cheng SS
    (671218, "DH"),      # Heliot Ramos DH
    (641943, "7"),       # Palacios LF
    (640459, "2"),       # Navarreto C
    (-365874407, "4"),   # Edwin Arroyo 2B
    (592656, "9"),       # Henry Ramos RF
    (691002, "3"),       # Yohandy Morales 1B
    (605346, "5"),       # Jack Lopez 3B
    (641561, "8"),       # Fargas CF
]
SAN_SP = 673933  # David Lebron R #10
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 700842, 681896, 605446, 444354,
    543071,  # Luis Leroy Cruz (started 12/20)
    687560,  # Bryant Salgado #68 (threw 12/20)
    448855,  # Junior Guerra (signed 12/21)
]
# Dec 20 bench + Dec 20 starters, minus today's starters
SAN_BENCH = [518542, 571685, 829166, 543877, 623205, -533438595, -108026908]

# CAG 1-9 from official 12/22 card image
CAG_LINEUP = [
    (595937, "7"),       # Shawon Dunston Jr. LF #47 (L)
    (660636, "4"),       # Diego Castillo 2B #60
    (811368, "DH"),      # Jose Miranda DH #64
    (605353, "5"),       # Vimael Machin 3B #25 (L)
    (663708, "9"),       # Gabriel Cancel RF #28
    (681974, "3"),       # Onix Vega 1B #43
    (676679, "6"),       # Luis Vazquez SS #8
    (641685, "8"),       # Jan Hernandez CF #26
    (694541, "2"),       # Alan Espinal C #56
]
CAG_SP = 488880  # Adalberto Flores R #34
CAG_BENCH = [
    664966,       # Jonathan Morales #29
    663494,       # Bryan Torres #2 (L)
    -185258086,   # Emanuel Hernandez #32 (S)
    811314,       # Bryan Gonzalez #67
    605456,       # Ismael Salgado #31
    543611,       # Danny Ortiz #14 (L)
]
CAG_PEN = [
    670369,       # Christian Torres #50 (L)
    676221,       # Jorge Benitez #36 (L)
    -217783280,   # Edwin Sanchez #68 (L)
    812371,       # Brendan O'Donnell #52 (L)
    669416,       # Blayne Enlow #46
    686924,       # Tyler Myrick #40
    -831444931,   # Sebastian Rodriguez #65
    683068,       # Zach Penrod #54 (L)
    664744,       # Jose Espada #48
    -840626507,   # Aaron Mishoulam #62
    669111,       # John McMillon #49
    656479,       # Marvin Gorgas #69
    663499,       # Juan Hechevarria #66
    656820,       # Nicholas Padilla #38
]
CAG_PITCHER_ORDER = [
    "Adalberto Flores", "Christian Torres", "Jorge Benitez", "Edwin Sanchez", "Brendan O'Donnell",
    "Blayne Enlow", "Tyler Myrick", "Sebastian Rodriguez", "Zach Penrod", "Jose Espada",
    "Aaron Mishoulam", "John McMillon", "Marvin Gorgas", "Juan Javier Echavarria", "Nicholas Padilla",
]
CAG_PITCHER_JERSEY = {
    "Adalberto Flores": "34", "Christian Torres": "50", "Jorge Benitez": "36", "Edwin Sanchez": "68",
    "Brendan O'Donnell": "52", "Blayne Enlow": "46", "Tyler Myrick": "40", "Sebastian Rodriguez": "65",
    "Zach Penrod": "54", "Jose Espada": "48", "Aaron Mishoulam": "62", "John McMillon": "49",
    "Marvin Gorgas": "69", "Juan Javier Echavarria": "66", "Nicholas Padilla": "38",
}
CAG_PITCHER_THROWS = {
    "Christian Torres": "L", "Jorge Benitez": "L", "Edwin Sanchez": "L", "Brendan O'Donnell": "L",
    "Zach Penrod": "L", "Adalberto Flores": "R", "Blayne Enlow": "R", "Tyler Myrick": "R",
    "Sebastian Rodriguez": "R", "Jose Espada": "R", "Aaron Mishoulam": "R", "John McMillon": "R",
    "Marvin Gorgas": "R", "Juan Javier Echavarria": "R", "Nicholas Padilla": "R",
}
SAN_PITCHER_ORDER = [
    "David Lebron", "Bryan Escanio", "Francisco Mateo", "Endrys Briceno", "Miguel Mejia",
    "Rafael Sanchez", "Carlos Espinosa", "Michael Martinez", "Brian Moran", "Keylan Killgore",
    "Ryan Munoz", "Eduardo Rivera", "Anthony Hoopii-Tuionetoa", "Dereck Rodriguez",
    "Daryl Thompson", "Luis Leroy Cruz", "Bryant Salgado", "Junior Guerra",
]

SAN_NAMES = [
    "Tsung Che Cheng", "Heliot Ramos", "Joshua Palacios", "Brian Navarreto",
    "Edwin Arroyo", "Henry Ramos", "Yohandy Morales", "Jack Lopez",
    "Johneswy Fargas",
]
SAN_CARD_NAMES = list(SAN_NAMES)
SAN_BENCH_NAMES = [
    "Juan Centeno", "Anthony Garcia", "Yamvier Carrero", "Christian Vazquez",
    "Andrew Velazquez", "Derick Andiarena", "Juan Cruz",
]
CAG_NAMES = [
    "Shawon Dunston Jr.", "Diego Castillo", "Jose Miranda", "Vimael Machin",
    "Gabriel Cancel", "Onix Vega", "Luis Vazquez", "Jan Hernandez", "Alan Espinal",
]
CAG_BENCH_NAMES = [
    "Jonathan Morales", "Bryan Torres", "Emanuel Hernandez", "Bryan Gonzalez Garcia",
    "Ismael Salgado", "Danny Ortiz",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
CAG_ALL = CAG_NAMES + CAG_BENCH_NAMES

CAG_CARD_BATS = {
    "Shawon Dunston Jr.": "L", "Vimael Machin": "L", "Bryan Torres": "L", "Danny Ortiz": "L",
    "Emanuel Hernandez": "S",
    "Diego Castillo": "R", "Jose Miranda": "R", "Gabriel Cancel": "R", "Onix Vega": "R",
    "Luis Vazquez": "R", "Jan Hernandez": "R", "Alan Espinal": "R", "Jonathan Morales": "R",
    "Bryan Gonzalez Garcia": "R", "Ismael Salgado": "R",
}
# Site rows whose MLBAM id was missing or pointed at a different player.
CAG_MLBAM_FIX = {"Jose Miranda": 669304, "Emanuel Hernandez": 842386}

JERSEY_OVERRIDES = {
    # SAN starters / SP
    691907: "58", 671218: "24", 641943: "31", 640459: "66", -365874407: "18",
    592656: "19", 691002: "81", 605346: "5", 641561: "16", 673933: "10",
    # SAN bench / pen
    518542: "33", 571685: "44", 829166: "28", 543877: "0", 623205: "6",
    -533438595: "54", -108026908: "80", 543071: "55", 572363: "34", 688965: "60",
    553968: "51", 531565: "47", 803596: "43", 800514: "71", -286366361: "35",
    572383: "78", 681154: "59", 684841: "75", 700842: "99", 681896: "40",
    605446: "57", 444354: "37", 687560: "68",
    # CAG starters / SP (card numbers)
    488880: "34", 595937: "47", 660636: "60", 811368: "64", 605353: "25",
    663708: "28", 681974: "43", 676679: "8", 641685: "26", 694541: "56",
    # CAG bench
    664966: "29", 663494: "2", -185258086: "32", 811314: "67", -508841944: "67",
    605456: "31", 543611: "14",
    # CAG pen
    670369: "50", 676221: "36", -217783280: "68", 812371: "52", 669416: "46",
    686924: "40", -831444931: "65", 683068: "54", 664744: "48", -840626507: "62",
    669111: "49", 656479: "69", 663499: "66", 656820: "38",
}


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def apply_cag_spray(report: dict) -> None:
    """Attach StatsAPI spray to CAG hitters that had none; fix wrong/missing MLBAM ids."""
    pull = json.loads(SPRAY_PULL.read_text())
    adv = load("advance_opposing_hitters.json")
    spray_doc = load("pregame_spray_charts.json")
    syn = spray_doc.setdefault("synergy", [])
    log = {}
    for name, d in pull.items():
        pts = d["spray_points"]
        src = "MLB StatsAPI hitData (Gameday coords → feet): " + ", ".join(d["windows"])
        for h in adv.get("hitters") or []:
            if h.get("team") != "CAG" or h.get("name") != name:
                continue
            if name in CAG_MLBAM_FIX:
                h["mlb_id"] = CAG_MLBAM_FIX[name]
            if len(pts) > len(h.get("spray_points") or []):
                h["spray_points"] = pts
                h["spray_splits"] = d["spray_splits"]
                h["spray_source"] = src
        entry = {
            "name": name, "synergy_id": None, "team": "CAG", "mlb_id": d["mlb_id"],
            "source": src, "splits": d["spray_splits"], "points": pts,
        }
        i = next((i for i, e in enumerate(syn) if e.get("name") == name and e.get("team") in (None, "CAG")), None)
        if i is None:
            syn.append(entry)
        elif len(pts) > len(syn[i].get("points") or []):
            syn[i] = {**syn[i], **entry}
        log[name] = {"points": len(pts), "windows": d["windows"]}
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)
    dump("pregame_spray_charts.json", spray_doc)
    report["cag_spray"] = log


def fill_cag_bats(report: dict) -> None:
    adv = load("advance_opposing_hitters.json")
    filled = []
    for h in adv.get("hitters") or []:
        if h.get("team") != "CAG":
            continue
        b = CAG_CARD_BATS.get(h.get("name"))
        if b and not h.get("bats"):
            h["bats"] = b
            filled.append(h["name"])
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)
    report["cag_bats_filled_from_card"] = filled


def reorder_hitters() -> None:
    adv = load("advance_opposing_hitters.json")

    def reorder(team, names):
        rank = {nm: i for i, nm in enumerate(names)}
        group = [h for h in adv["hitters"] if h.get("team") == team]
        other = [h for h in adv["hitters"] if h.get("team") != team]
        group.sort(key=lambda h: (rank.get(h.get("name"), 999), h.get("name") or ""))
        adv["hitters"] = other + group

    reorder("CAG", CAG_ALL)
    reorder("SAN", SAN_ALL)
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)


def reorder_pitchers() -> None:
    """Today's SPs first; CAG follows the card's pitcher order."""
    firsts = {"SAN": SAN_PITCHER_ORDER, "CAG": CAG_PITCHER_ORDER}

    def key_for(team):
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        return lambda p: (rank.get(p.get("name"), 999), p.get("name") or "")

    adv = load("advance_opposing_pitchers.json")
    rest = [p for p in adv["pitchers"] if p.get("team") not in ("SAN", "CAG")]
    san = sorted([p for p in adv["pitchers"] if p.get("team") == "SAN"], key=key_for("SAN"))
    cag = sorted([p for p in adv["pitchers"] if p.get("team") == "CAG"], key=key_for("CAG"))
    for p in cag:
        if p.get("name") in CAG_PITCHER_THROWS and not p.get("throws"):
            p["throws"] = CAG_PITCHER_THROWS[p["name"]]
    adv["pitchers"] = rest + san + cag
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)

    one = load("pitcher_one_page.json")
    for team in ("SAN", "CAG"):
        bag = (one.get("teams") or {}).get(team) or {}
        ps = list(bag.get("pitchers") or [])
        if not ps:
            continue
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        ps.sort(key=lambda p: rank.get(p.get("name"), 999))
        if team == "CAG":
            for p in ps:
                if p.get("name") in CAG_PITCHER_JERSEY:
                    p["jersey"] = CAG_PITCHER_JERSEY[p["name"]]
                if p.get("name") in CAG_PITCHER_THROWS and not p.get("throws"):
                    p["throws"] = CAG_PITCHER_THROWS[p["name"]]
        bag["pitchers"] = ps
        one["teams"][team] = bag
    one["generated"] = NOW
    dump("pitcher_one_page.json", one)

    arsen = load("pregame_pitcher_arsenals.json")
    ps = arsen.get("pitchers") or []
    rest = [p for p in ps if p.get("team") not in ("SAN", "CAG")]
    san = sorted([p for p in ps if p.get("team") == "SAN"], key=key_for("SAN"))
    cag = sorted([p for p in ps if p.get("team") == "CAG"], key=key_for("CAG"))
    arsen["pitchers"] = rest + san + cag
    arsen["updated"] = NOW
    dump("pregame_pitcher_arsenals.json", arsen, compact=True)


def ensure_sp_ids() -> None:
    for fname, compact in (
        ("advance_opposing_pitchers.json", False),
        ("pregame_pitcher_arsenals.json", True),
    ):
        doc = load(fname)
        for p in doc.get("pitchers") or []:
            if p.get("team") == "CAG" and p.get("name") == "Adalberto Flores":
                p["player_id"] = CAG_SP
                p["mlb_id"] = p.get("mlb_id") or CAG_SP
                p["throws"] = p.get("throws") or "R"
            if p.get("team") == "SAN" and p.get("name") == "David Lebron":
                p["mlb_id"] = SAN_SP
                p["player_id"] = SAN_SP
                p["throws"] = p.get("throws") or "R"
        doc["updated"] = NOW
        dump(fname, doc, compact=compact)

    one = load("pitcher_one_page.json")
    for team, nm, pid, num in (("CAG", "Adalberto Flores", CAG_SP, "34"), ("SAN", "David Lebron", SAN_SP, "10")):
        for p in ((one.get("teams") or {}).get(team) or {}).get("pitchers") or []:
            if p.get("name") == nm:
                p["mlb_id"] = pid
                p["player_id"] = pid
                p["id"] = pid
                p["throws"] = p.get("throws") or "R"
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
    jobs = [("SAN", nm) for nm in SAN_ALL] + [("CAG", nm) for nm in CAG_ALL]
    copied_of, copied_inf, hands = {}, {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos.get("hands", {}).get(key) or (CAG_CARD_BATS.get(nm) if team == "CAG" else None)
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
    pos["lineups"]["CAG"] = pad(CAG_NAMES + CAG_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec22_publish"] = {
        "updated": NOW,
        "note": "Dec 22 SAN @ CAG official lineups; spray-derived INF/OF.",
        "san_order": SAN_CARD_NAMES + SAN_BENCH_NAMES[:6],
        "cag_order": CAG_NAMES + CAG_BENCH_NAMES[:6],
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
    s["opponent"] = "CAG"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["CAG"] = {
        "sp": CAG_SP,
        "pen": list(CAG_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in CAG_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in CAG_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-22 SAN @ CAG"
    d["date_key"] = "2026-12-22"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-22 official Schedule PDF (SP David Lebron, first pitch 7:21 PM at Caguas) + "
        "Criollos de Caguas 'Official Batting Order' card (December 22, 2026, SP Adalberto Flores R #34). "
        "SAN away at Caguas."
    )
    d["note"] = (
        "Dec 22 SAN @ CAG: SAN Cheng SS–Fargas CF (Hel. Ramos DH, Palacios LF, Navarreto C, Arroyo 2B, Hen. Ramos RF, "
        "Y. Morales 1B, Lopez 3B), SP David Lebron (R #10) from 12/22 PDF; CAG Dunston LF–Espinal C (Castillo 2B, "
        "Miranda DH, Machin 3B, Cancel RF, Vega 1B, Vazquez SS, J. Hernandez CF), SP Adalberto Flores (R #34) from official card. "
        "SAN bench = Dec 20 pool minus starters (no BP groups on PDF); pen = 12.21.26 active pitchers minus Lebron "
        "(Cruz back after 12/20 start, B. Salgado, J. Guerra). CAG pen/bench = card extras (14 P, 6 UTL); "
        "De Leon, Santiago, Santana, Burns not on card. Miranda/Castillo spray from StatsAPI (LBPRC + AAA 2026). "
        "Bullpen usage re-scraped from ligapr after the 10:00 UTC auto-refresh blanked it; Dec 20 lines from MLB StatsAPI "
        "(ligapr pitching tables empty). Strategy order syncs Hitter Advance, Pitcher Advance, INF/OF, and spray."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in JERSEY_OVERRIDES.items():
        jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_CARD_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["CAG"] = CAG_NAMES + CAG_BENCH_NAMES[:6]
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-22",
        "source": "Dec 22 SAN PDF + official CAG batting order card (on top of 12.21.26 official rosters)",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 22 SAN @ CAG published — SAN Cheng–Fargas (Hel. Ramos DH / Navarreto C), SP David Lebron (R #10) from 12/22 PDF. "
        "CAG Dunston–Espinal (Miranda DH / Espinal C), SP Adalberto Flores (R #34); Dunston #47 leads off in his CAG debut card. "
        "De Leon, Santiago, Santana and Burns are not on the CAG card."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = [
        "Junior Guerra (SAN) still has no jersey number on the official docs.",
        "Emanuel Hernandez (6 BIP) and Ismael Salgado (1 BIP) spray samples are too thin to shade; positioning stays near straight-up.",
    ]
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in JERSEY_OVERRIDES and p.get("team") in ("SAN", "CAG"):
            p["jersey"] = JERSEY_OVERRIDES[pid]
        if p.get("team") == "CAG":
            b = CAG_CARD_BATS.get(p.get("name"))
            if b and not p.get("bats"):
                p["bats"] = b
            t = CAG_PITCHER_THROWS.get(p.get("name"))
            if t and not p.get("throws"):
                p["throws"] = t
            if p.get("name") in CAG_MLBAM_FIX:
                p["mlbam"] = CAG_MLBAM_FIX[p["name"]]
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs)

    oap = load("official_active_pitchers.json")
    for p in ((oap.get("teams") or {}).get("CAG") or []):
        if p.get("name") in CAG_PITCHER_JERSEY:
            p["jersey"] = CAG_PITCHER_JERSEY[p["name"]]
        if p.get("name") in CAG_PITCHER_THROWS and not p.get("throws"):
            p["throws"] = CAG_PITCHER_THROWS[p["name"]]
    for p in ((oap.get("teams") or {}).get("SAN") or []):
        if p.get("name") == "David Lebron":
            p["id"] = SAN_SP
            p["jersey"] = "10"
            p["throws"] = p.get("throws") or "R"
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
        "date": "2026-12-22",
        "label": "SAN @ CAG",
        "santurce_home": False,
        "san_sp": "David Lebron",
        "cag_sp": "Adalberto Flores",
        "sources": {
            "san_pdf": "data/Schedule vs Caguas 12-22-26.pdf",
            "cag_card": "runs/dec22/CAG_lineup_card_2026-12-22.jpg",
            "cag_spray": "runs/dec22_cag_spray_data.json",
        },
    }
    ensure_sp_ids()
    apply_cag_spray(report)
    fill_cag_bats(report)
    reorder_hitters()
    reorder_pitchers()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_CARD_NAMES
    report["san_bench"] = SAN_BENCH_NAMES
    report["cag_lineup"] = CAG_NAMES
    report["cag_bench"] = CAG_BENCH_NAMES
    report["san_pen_ids"] = SAN_PEN
    report["cag_pen_ids"] = CAG_PEN
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        k: report[k]
        for k in (
            "ASSET_V", "san_sp", "cag_sp", "san_lineup", "san_bench",
            "cag_lineup", "cag_bench", "cag_bats_filled_from_card", "cag_spray",
        )
    }, indent=2, ensure_ascii=False))
    for row in report["positioning"]:
        print(row)


if __name__ == "__main__":
    main()
