#!/usr/bin/env python3
"""Publish Dec 20 2026 SAN @ CAR official lineups, advance order, and spray positioning.

SAN: Cangrejeros 2026-12-20 Schedule PDF (Schedule vs Carolina 12-20-26), first pitch
     5:21 PM AT CAROLINA (SAN away). 1-9 + SP Luis Leroy Cruz (L #55). PDF has no
     BP groups: bench = prior bench/lineup pool minus today's starters. Pen = prior
     pool minus Cruz, plus Daryl Thompson (back from start) and David Lebron
     (pitched 12/19 per ligapr boxscore).
CAR: Official Gigantes lineup card "Lineup 12.20.2026" (home "H"; card header still
     prints December 19, 2026). SP Ramon Rodriguez L #41. Bench/pen from ALSO ELIGIBLE.

Does not invent pitch types or spray. Preserves golden positioning cells.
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
REPORT = ROOT / "runs" / "dec20_publish_carolina_lineup_report.json"

# SAN 1-9 from Schedule vs Carolina 12-20-26.pdf
SAN_LINEUP = [
    (691907, "4"),       # Cheng 2B
    (671218, "DH"),      # Heliot Ramos DH
    (641943, "7"),       # Palacios LF
    (592656, "9"),       # Henry Ramos RF
    (-365874407, "6"),   # Edwin Arroyo SS
    (518542, "2"),       # Juan Centeno C
    (571685, "3"),       # Anthony Garcia 1B
    (605346, "5"),       # Jack Lopez 3B
    (641561, "8"),       # Fargas CF
]
SAN_SP = 543071  # Luis Leroy Cruz L #55
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 815048, 700842, 681896, 605446,
    444354,  # Daryl Thompson (started 12/19)
    673933,  # David Lebron #10 (pitched 12/19)
]
# Dec 19 bench + Dec 19 starters, minus today's starters
SAN_BENCH = [640459, 691002, 829166, 543877, 623205, -533438595, -108026908]

# CAR 1-9 from official 12/20 card image
CAR_LINEUP = [
    (815464, "7"),       # Lisbel Diaz LF #8
    (694673, "3"),       # Abimelec Ortiz 1B #16 (L)
    (671286, "9"),       # Johnathan Rodriguez RF #32
    (641521, "6"),       # Edwin Diaz SS #14
    (805834, "4"),       # Javier Vaz 2B #29 (L)
    (694754, "5"),       # Sabin Ceballos 3B #25
    (-601861522, "DH"),  # Edian Espinal DH #18 (S)
    (815268, "8"),       # Patrick Lee CF #31
    (682196, "2"),       # Miguel Pabon C #48
]
CAR_SP = -129371721  # Ramon Rodriguez L #41
CAR_BENCH = [
    805125,       # Allende #61 (L)
    813844,       # Bush #26 (L)
    -654236427,   # Olivo #3
    691724,       # Ondina #1
    813939,       # Reyes JL #43 (L)
    703641,       # Rodriguez A #2
    828227,       # Rosa D #45
]
CAR_PEN = [
    -574529855,  # Acosta #39 (L)
    676047,      # Berrios #34
    -3872462934, # Castro #36
    681813,      # Cotto #44 (L)
    689214,      # Gozzo #38
    690148,      # Kachmar #46
    -173128057,  # Mollerus #62
    806309,      # Oliva #5
    664371,      # Reynoso #50
    805678,      # Riley #79
    693543,      # Rodriguez L #28
    545814,      # Rosa R #22 (L)
    682247,      # Stuka #67
]
CAR_PITCHER_ORDER = [
    "Ramon Rodriguez", "Jose Acosta", "Osvaldo Berrios", "Alexander Castro", "Gabriel Cotto",
    "Jake Gozzo", "Chris Kachmar", "Josh Mollerus", "Albert Oliva", "Eddy Reynoso", "Joe Riley",
    "Luis Rodriguez", "Ramesis Rosa", "Ted Stuka",
]
CAR_PITCHER_JERSEY = {
    "Ramon Rodriguez": "41", "Jose Acosta": "39", "Osvaldo Berrios": "34",
    "Alexander Castro": "36", "Gabriel Cotto": "44", "Jake Gozzo": "38",
    "Chris Kachmar": "46", "Josh Mollerus": "62", "Albert Oliva": "5",
    "Eddy Reynoso": "50", "Joe Riley": "79", "Luis Rodriguez": "28",
    "Ramesis Rosa": "22", "Ted Stuka": "67", "Bryan Marrero": "59",
}
SAN_PITCHER_ORDER = [
    "Luis Leroy Cruz", "Bryan Escanio", "Francisco Mateo", "Endrys Briceno", "Miguel Mejia",
    "Rafael Sanchez", "Carlos Espinosa", "Michael Martinez", "Brian Moran", "Keylan Killgore",
    "Ryan Munoz", "Josh Trentadue", "Eduardo Rivera", "Anthony Hoopii-Tuionetoa",
    "Dereck Rodriguez", "Daryl Thompson", "David Lebron",
]

SAN_NAMES = [
    "Tsung Che Cheng", "Heliot Ramos", "Joshua Palacios", "Henry Ramos",
    "Edwin Arroyo", "Juan Centeno", "Anthony Garcia", "Jack Lopez",
    "Johneswy Fargas",
]
SAN_CARD_NAMES = list(SAN_NAMES)
SAN_BENCH_NAMES = [
    "Brian Navarreto", "Yohandy Morales", "Yamvier Carrero", "Christian Vazquez",
    "Andrew Velazquez", "Derick Andiarena", "Juan Cruz",
]
CAR_NAMES = [
    "Lisbel Diaz", "Abimelec Ortiz", "Johnathan Rodriguez", "Edwin Diaz",
    "Javier Vaz", "Sabin Ceballos", "Edian Espinal", "Patrick Lee",
    "Miguel Pabon",
]
CAR_BENCH_NAMES = [
    "Giullianno Allende", "Will Bush", "Christian Olivo", "Steven Ondina",
    "Jan Luis Reyes", "Adrian Rodriguez", "Diego Rosa",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
CAR_ALL = CAR_NAMES + CAR_BENCH_NAMES

# Card color: red = L, blue = S, black = R. Only fills missing hands.
CAR_CARD_BATS = {
    "Abimelec Ortiz": "L", "Javier Vaz": "L", "Will Bush": "L", "Giullianno Allende": "L",
    "Jan Luis Reyes": "L", "Edian Espinal": "S",
    "Lisbel Diaz": "R", "Johnathan Rodriguez": "R", "Edwin Diaz": "R", "Christian Olivo": "R",
    "Steven Ondina": "R", "Sabin Ceballos": "R", "Patrick Lee": "R", "Miguel Pabon": "R",
    "Adrian Rodriguez": "R", "Diego Rosa": "R",
}

JERSEY_OVERRIDES = {
    # SAN starters / SP
    444354: "37", 691907: "58", 671218: "24", 641943: "31", 640459: "66",
    592656: "19", -365874407: "18", 691002: "81", 605346: "5", 641561: "16",
    # SAN bench / pen
    518542: "33", 571685: "44", 829166: "28", 543877: "0", 623205: "6",
    -533438595: "54", -108026908: "80", 543071: "55", 572363: "34", 688965: "60",
    553968: "51", 531565: "47", 803596: "43", 800514: "71", -286366361: "35",
    572383: "78", 681154: "59", 684841: "75", 815048: "62", 700842: "99",
    605446: "57", 673933: "10",
    # CAR starters / SP (card numbers) — Espinal wears 18 on the 12/20 card
    -129371721: "41", 815464: "8", 694673: "16", 671286: "32", 641521: "14",
    805834: "29", 694754: "25", -601861522: "18", 815268: "31", 682196: "48",
    # CAR bench
    805125: "61", 813844: "26", -654236427: "3", 691724: "1", 813939: "43",
    703641: "2", 828227: "45",
    # CAR pen
    -574529855: "39", 676047: "34", -3872462934: "36", 681813: "44",
    689214: "38", 690148: "46", -173128057: "62", 806309: "5", 664371: "50",
    805678: "79", 693543: "28", 545814: "22", 682247: "67", -176877749: "59",
}


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def fill_car_bats(report: dict) -> None:
    adv = load("advance_opposing_hitters.json")
    filled = []
    for h in adv.get("hitters") or []:
        if h.get("team") != "CAR":
            continue
        b = CAR_CARD_BATS.get(h.get("name"))
        if b and not h.get("bats"):
            h["bats"] = b
            filled.append(h["name"])
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)
    report["car_bats_filled_from_card"] = filled


def reorder_hitters() -> None:
    adv = load("advance_opposing_hitters.json")

    def reorder(team, names):
        rank = {nm: i for i, nm in enumerate(names)}
        group = [h for h in adv["hitters"] if h.get("team") == team]
        other = [h for h in adv["hitters"] if h.get("team") != team]
        group.sort(key=lambda h: (rank.get(h.get("name"), 999), h.get("name") or ""))
        adv["hitters"] = other + group

    reorder("CAR", CAR_ALL)
    reorder("SAN", SAN_ALL)
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)


def reorder_pitchers() -> None:
    """Today's SPs first; CAR follows the card's pitcher order."""
    firsts = {"SAN": SAN_PITCHER_ORDER, "CAR": CAR_PITCHER_ORDER}

    def key_for(team):
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        return lambda p: (rank.get(p.get("name"), 999), p.get("name") or "")

    adv = load("advance_opposing_pitchers.json")
    rest = [p for p in adv["pitchers"] if p.get("team") not in ("SAN", "CAR")]
    san = sorted([p for p in adv["pitchers"] if p.get("team") == "SAN"], key=key_for("SAN"))
    car = sorted([p for p in adv["pitchers"] if p.get("team") == "CAR"], key=key_for("CAR"))
    adv["pitchers"] = rest + san + car
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)

    one = load("pitcher_one_page.json")
    for team in ("SAN", "CAR"):
        bag = (one.get("teams") or {}).get(team) or {}
        ps = list(bag.get("pitchers") or [])
        if not ps:
            continue
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        ps.sort(key=lambda p: rank.get(p.get("name"), 999))
        if team == "CAR":
            for p in ps:
                if p.get("name") in CAR_PITCHER_JERSEY:
                    p["jersey"] = CAR_PITCHER_JERSEY[p["name"]]
        bag["pitchers"] = ps
        one["teams"][team] = bag
    one["generated"] = NOW
    dump("pitcher_one_page.json", one)

    arsen = load("pregame_pitcher_arsenals.json")
    ps = arsen.get("pitchers") or []
    rest = [p for p in ps if p.get("team") not in ("SAN", "CAR")]
    san = sorted([p for p in ps if p.get("team") == "SAN"], key=key_for("SAN"))
    car = sorted([p for p in ps if p.get("team") == "CAR"], key=key_for("CAR"))
    arsen["pitchers"] = rest + san + car
    arsen["updated"] = NOW
    dump("pregame_pitcher_arsenals.json", arsen, compact=True)


def ensure_sp_ids() -> None:
    for fname, compact in (
        ("advance_opposing_pitchers.json", False),
        ("pregame_pitcher_arsenals.json", True),
    ):
        doc = load(fname)
        for p in doc.get("pitchers") or []:
            if p.get("team") == "CAR" and p.get("name") == "Ramon Rodriguez":
                p["player_id"] = CAR_SP
                p["mlb_id"] = p.get("mlb_id") or CAR_SP
                p["throws"] = p.get("throws") or "L"
            if p.get("team") == "SAN" and p.get("name") == "Luis Leroy Cruz":
                p["mlb_id"] = SAN_SP
                p["player_id"] = SAN_SP
                p["throws"] = p.get("throws") or "L"
        doc["updated"] = NOW
        dump(fname, doc, compact=compact)

    one = load("pitcher_one_page.json")
    for team, nm, pid, num in (("CAR", "Ramon Rodriguez", CAR_SP, "41"), ("SAN", "Luis Leroy Cruz", SAN_SP, "55")):
        for p in ((one.get("teams") or {}).get(team) or {}).get("pitchers") or []:
            if p.get("name") == nm:
                if pid > 0:
                    p["mlb_id"] = pid
                p["player_id"] = pid
                p["id"] = pid
                p["throws"] = p.get("throws") or "L"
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
    jobs = [("SAN", nm) for nm in SAN_ALL] + [("CAR", nm) for nm in CAR_ALL]
    copied_of, copied_inf, hands = {}, {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos.get("hands", {}).get(key) or (CAR_CARD_BATS.get(nm) if team == "CAR" else None)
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
    pos["lineups"]["CAR"] = pad(CAR_NAMES + CAR_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec20_publish"] = {
        "updated": NOW,
        "note": "Dec 20 SAN @ CAR official lineups; spray-derived INF/OF.",
        "san_order": SAN_CARD_NAMES + SAN_BENCH_NAMES[:6],
        "car_order": CAR_NAMES + CAR_BENCH_NAMES[:6],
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
    s["opponent"] = "CAR"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["CAR"] = {
        "sp": CAR_SP,
        "pen": list(CAR_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in CAR_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in CAR_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-20 SAN @ CAR"
    d["date_key"] = "2026-12-20"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-20 official Schedule PDF (SP Luis Leroy Cruz, first pitch 5:21 PM at Carolina) + "
        "Gigantes de Carolina 'Lineup 12.20.2026' official batting order card (home 'H', SP Ramon Rodriguez L #41; "
        "card header still prints December 19). SAN away at Carolina."
    )
    d["note"] = (
        "Dec 20 SAN @ CAR: SAN Cheng 2B–Fargas CF (Hel. Ramos DH, Arroyo SS, Centeno C, A. Garcia 1B, Lopez 3B), "
        "SP Luis Leroy Cruz (L #55) from 12/20 PDF; CAR L. Diaz LF–Pabon C (Ortiz 1B, E. Diaz SS, Vaz 2B, Ceballos 3B, "
        "Espinal DH, Lee CF), SP Ramon Rodriguez (L #41) from official card. "
        "SAN bench = prior pool minus starters (no BP groups on PDF); pen = prior pool minus Cruz, plus Thompson and Lebron. "
        "CAR bench/pen from card ALSO ELIGIBLE (Kachmar #46 added, Marrero off card); card jerseys applied (Espinal #18). "
        "Bullpen usage re-scraped from ligapr after the 10:00 UTC auto-refresh blanked it. "
        "Strategy order syncs Hitter Advance, Pitcher Advance, INF/OF, and spray."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in JERSEY_OVERRIDES.items():
        jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_CARD_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["CAR"] = CAR_NAMES + CAR_BENCH_NAMES[:6]
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-20",
        "source": "Dec 20 SAN PDF + official CAR batting order card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 20 SAN @ CAR published — SAN Cheng–Fargas (Hel. Ramos DH / Centeno C), SP Luis Leroy Cruz (L #55) from 12/20 PDF. "
        "CAR Lisbel Diaz–Pabon (Espinal DH #18 / Pabon C), SP Ramon Rodriguez (L #41); Kachmar #46 in CAR pen."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in JERSEY_OVERRIDES and p.get("team") in ("SAN", "CAR"):
            p["jersey"] = JERSEY_OVERRIDES[pid]
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs)

    oap = load("official_active_pitchers.json")
    for p in ((oap.get("teams") or {}).get("CAR") or []):
        if p.get("name") in CAR_PITCHER_JERSEY:
            p["jersey"] = CAR_PITCHER_JERSEY[p["name"]]
        if p.get("name") == "Ramon Rodriguez":
            p["id"] = CAR_SP
            p["throws"] = p.get("throws") or "L"
    for p in ((oap.get("teams") or {}).get("SAN") or []):
        if p.get("name") == "Luis Leroy Cruz":
            p["id"] = SAN_SP
            p["jersey"] = "55"
            p["throws"] = p.get("throws") or "L"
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
        "date": "2026-12-20",
        "label": "SAN @ CAR",
        "santurce_home": False,
        "san_sp": "Luis Leroy Cruz",
        "car_sp": "Ramon Rodriguez",
        "sources": {
            "san_pdf": "data/Schedule vs Carolina 12-20-26.pdf",
            "car_pdf": "data/Lineup 12.20.2026.pdf",
            "car_card": "runs/dec20/CAR_lineup_card_2026-12-20.png",
        },
    }
    ensure_sp_ids()
    fill_car_bats(report)
    reorder_hitters()
    reorder_pitchers()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_CARD_NAMES
    report["san_bench"] = SAN_BENCH_NAMES
    report["car_lineup"] = CAR_NAMES
    report["car_bench"] = CAR_BENCH_NAMES
    report["san_pen_ids"] = SAN_PEN
    report["car_pen_ids"] = CAR_PEN
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        k: report[k]
        for k in (
            "ASSET_V", "san_sp", "car_sp", "san_lineup", "san_bench",
            "car_lineup", "car_bench", "car_bats_filled_from_card",
        )
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
