#!/usr/bin/env python3
"""Publish Dec 29 2026 SAN vs CAG lineups to strategy, spray order, and INF/OF.

SAN home at Hiram Bithorn. Santurce starting-lineup graphic, first pitch 7:21 PM,
SP David Lebron. Caguas Official Batting Order card dated December 29, 2026,
SP Jose De Leon. SAN bench = Dec 27 game-day pool minus tonight's starters.
CAG bench and pen = card extras. Nelson Molina spray from StatsAPI
(LBPRC 2026-27 + 2023-24). Does not invent pitch types.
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
REPORT = ROOT / "runs" / "dec29_publish_caguas_lineup_report.json"
MOLINA_SPRAY = ROOT / "runs" / "dec29_molina_spray.json"

SAN_LINEUP = [
    (623205, "8"),        # Andrew Velazquez CF
    (641943, "7"),        # Joshua Palacios LF
    (671218, "DH"),       # Heliot Ramos DH
    (-365874407, "6"),    # Edwin Arroyo SS
    (691002, "5"),        # Yohandy Morales 3B
    (571685, "3"),        # Anthony Garcia 1B
    (518542, "2"),        # Juan Centeno C
    (641561, "9"),        # Johneswy Fargas RF
    (829166, "4"),        # Yamvier Carrero 2B
]
SAN_SP = 673933  # David Lebron R #10
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 700842, 681896, 444354, 687560,
    605446, 448855, 543071,  # Cruz back in the pen after the Dec 27 start
]
SAN_BENCH = [640459, 605346, 691907, 592656, 543877, -533438595, -108026908]

CAG_LINEUP = [
    (663494, "8"),        # Bryan Torres CF #2 (L)
    (660636, "4"),        # Diego Castillo 2B #60
    (605353, "5"),        # Vimael Machin 3B #25 (L)
    (811368, "DH"),       # Jose Miranda DH #64
    (681974, "3"),        # Onix Vega 1B #43
    (676679, "6"),        # Luis Vazquez SS #8
    (543611, "7"),        # Danny Ortiz LF #14 (L)
    (641685, "9"),        # Jan Hernandez RF #26
    (694541, "2"),        # Alan Espinal C #56
]
CAG_SP = 592254  # Jose De Leon R #87
CAG_BENCH = [
    641891,        # Nelson Molina #37 (L)
    811314,        # Bryan Gonzalez Garcia #67
    663708,        # Gabriel Cancel #28
    605456,        # Ismael Salgado #31
    -185258086,    # Emanuel Hernandez #32 (S)
]
CAG_PEN = [
    670369,        # Christian Torres #50 (L)
    676221,        # Jorge Benitez #36 (L)
    669142,        # Tanner Burns #35
    812371,        # Brendan O'Donnell #52 (L)
    669416,        # Blayne Enlow #46
    686924,        # Tyler Myrick #40
    -831444931,    # Sebastian Rodriguez #65
    663989,        # Nick Vespi #62 (L) — tonight's card
    664744,        # Jose Espada #48
    646081,        # Rodrigo Benoit #55
    669111,        # John McMillon #49
    656479,        # Marvin Gorgas #69
    663499,        # Juan Javier Echavarria #66
    656820,        # Nicholas Padilla #38
    488880,        # Adalberto Flores #34
]

SAN_NAMES = [
    "Andrew Velazquez", "Joshua Palacios", "Heliot Ramos", "Edwin Arroyo",
    "Yohandy Morales", "Anthony Garcia", "Juan Centeno", "Johneswy Fargas",
    "Yamvier Carrero",
]
SAN_BENCH_NAMES = [
    "Brian Navarreto", "Jack Lopez", "Tsung Che Cheng", "Henry Ramos",
    "Christian Vazquez", "Derick Andiarena", "Juan Cruz",
]
CAG_NAMES = [
    "Bryan Torres", "Diego Castillo", "Vimael Machin", "Jose Miranda",
    "Onix Vega", "Luis Vazquez", "Danny Ortiz", "Jan Hernandez", "Alan Espinal",
]
CAG_BENCH_NAMES = [
    "Nelson Molina", "Bryan Gonzalez Garcia", "Gabriel Cancel",
    "Ismael Salgado", "Emanuel Hernandez",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
CAG_ALL = CAG_NAMES + CAG_BENCH_NAMES

CAG_CARD_BATS = {
    "Bryan Torres": "L", "Vimael Machin": "L", "Danny Ortiz": "L",
    "Nelson Molina": "L", "Emanuel Hernandez": "S",
    "Diego Castillo": "R", "Jose Miranda": "R", "Onix Vega": "R",
    "Luis Vazquez": "R", "Jan Hernandez": "R", "Alan Espinal": "R",
    "Bryan Gonzalez Garcia": "R", "Gabriel Cancel": "R", "Ismael Salgado": "R",
}
CAG_JERSEY = {
    663494: "2", 660636: "60", 605353: "25", 811368: "64", 681974: "43",
    676679: "8", 543611: "14", 641685: "26", 694541: "56", 592254: "87",
    641891: "37", 811314: "67", -508841944: "67", 663708: "28", 605456: "31",
    -185258086: "32", 670369: "50", 676221: "36", 669142: "35", 812371: "52",
    669416: "46", 686924: "40", -831444931: "65", 663989: "62", 664744: "48",
    646081: "55", 669111: "49", 656479: "69", 663499: "66", 656820: "38",
    488880: "34",
}
SAN_JERSEY = {
    623205: "6", 641943: "31", 671218: "24", -365874407: "18", 691002: "81",
    571685: "44", 518542: "33", 641561: "16", 829166: "28", 673933: "10",
    640459: "66", 605346: "5", 691907: "58", 592656: "19", 543877: "0",
    -533438595: "54", -108026908: "80", 543071: "55",
}


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def attach_molina_spray(report: dict) -> None:
    pull = json.loads(MOLINA_SPRAY.read_text())
    pts = pull["points"]
    src = "MLB StatsAPI hitData (Gameday coords → feet): " + ", ".join(pull["windows"])
    risp = [p for p in pts if p.get("risp")]
    two = [p for p in pts if p.get("two_strikes")]
    splits = [
        {"split": "all", "n": len(pts), "points": pts},
        {"split": "risp", "n": len(risp), "points": risp},
        {"split": "two_strikes", "n": len(two), "points": two},
    ]
    adv = load("advance_opposing_hitters.json")
    found = False
    for h in adv.get("hitters") or []:
        if h.get("team") == "CAG" and h.get("name") == "Nelson Molina":
            h["mlb_id"] = 641891
            h["bats"] = h.get("bats") or "L"
            h["spray_points"] = pts
            h["spray_splits"] = splits
            h["spray_source"] = src
            found = True
    if not found:
        raise SystemExit("Nelson Molina missing from advance hitters")
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)

    spray = load("pregame_spray_charts.json")
    syn = spray.setdefault("synergy", [])
    entry = {
        "name": "Nelson Molina", "synergy_id": None, "team": "CAG", "mlb_id": 641891,
        "source": src, "splits": splits, "points": pts,
    }
    i = next((i for i, e in enumerate(syn) if e.get("name") == "Nelson Molina" and e.get("team") == "CAG"), None)
    if i is None:
        syn.append(entry)
    else:
        syn[i] = {**syn[i], **entry}
        syn[i].pop("note", None)
    dump("pregame_spray_charts.json", spray)
    report["molina_spray"] = {"points": len(pts), "windows": pull["windows"]}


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
    for h in adv["hitters"]:
        if h.get("team") == "CAG" and h.get("name") in CAG_CARD_BATS and not h.get("bats"):
            h["bats"] = CAG_CARD_BATS[h["name"]]
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)

    spray = load("pregame_spray_charts.json")
    syn = spray.get("synergy") or []

    def reorder_spray(team, names):
        rank = {nm: i for i, nm in enumerate(names)}
        group = [e for e in syn if e.get("team") == team]
        other = [e for e in syn if e.get("team") != team]
        group.sort(key=lambda e: (rank.get(e.get("name"), 999), e.get("name") or ""))
        return other + group

    syn = reorder_spray("SAN", SAN_ALL)
    syn = reorder_spray("CAG", CAG_ALL)
    spray["synergy"] = syn
    dump("pregame_spray_charts.json", spray)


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
    pos.setdefault("lineups", {})["SAN"] = pad(SAN_NAMES + SAN_BENCH_NAMES[:6])
    pos["lineups"]["CAG"] = pad(CAG_NAMES + CAG_BENCH_NAMES)
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec29_publish"] = {
        "updated": NOW,
        "note": "Dec 29 SAN vs CAG lineups; spray-derived INF/OF. Santurce home.",
        "san_order": SAN_NAMES + SAN_BENCH_NAMES[:6],
        "cag_order": CAG_NAMES + CAG_BENCH_NAMES,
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
    s["santurceHome"] = True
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
    d["label"] = "2026-12-29 SAN vs CAG"
    d["date_key"] = "2026-12-29"
    d["published_from"] = (
        "Cangrejeros de Santurce starting lineup graphic (SAN home, first pitch 7:21 PM, SP David Lebron) + "
        "Criollos de Caguas Official Batting Order card (December 29, 2026, SP Jose De Leon R #87)."
    )
    d["note"] = (
        "Dec 29 SAN vs CAG: SAN Velazquez CF, Palacios LF, Hel. Ramos DH, Arroyo SS, Morales 3B, "
        "Garcia 1B, Centeno C, Fargas RF, Carrero 2B, SP David Lebron (R #10). "
        "CAG Torres CF, Castillo 2B, Machin 3B, Miranda DH, Vega 1B, Vazquez SS, Ortiz LF, "
        "J. Hernandez RF, Espinal C, SP Jose De Leon (R #87). "
        "SAN bench = Dec 27 game-day pool minus tonight's starters. "
        "CAG bench and pen = card extras. Strategy order syncs spray and INF/OF."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in {**SAN_JERSEY, **CAG_JERSEY}.items():
        jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["CAG"] = CAG_NAMES + CAG_BENCH_NAMES
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-29",
        "source": "Dec 29 SAN starting lineup graphic + CAG official batting order card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 29 SAN vs CAG published — SAN Velazquez–Carrero (Hel. Ramos DH, Centeno C), SP David Lebron. "
        "CAG Torres–Espinal (Miranda DH, Vega 1B), SP Jose De Leon. Santurce home."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = [
        "Ismael Salgado spray is 1 ball in play; positioning stays near straight-up.",
        "Nelson Molina spray is 51 balls, mostly LBPRC 2023-24, plus 1 from 2026-27.",
    ]
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    jerseys = {**SAN_JERSEY, **CAG_JERSEY}
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in jerseys and p.get("team") in ("SAN", "CAG"):
            p["jersey"] = jerseys[pid]
        if p.get("team") == "CAG":
            b = CAG_CARD_BATS.get(p.get("name"))
            if b and not p.get("bats"):
                p["bats"] = b
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs)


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
        "date": "2026-12-29",
        "label": "SAN vs CAG",
        "santurce_home": True,
        "san_sp": "David Lebron",
        "cag_sp": "Jose De Leon",
    }
    attach_molina_spray(report)
    reorder_hitters()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_NAMES
    report["san_bench"] = SAN_BENCH_NAMES
    report["cag_lineup"] = CAG_NAMES
    report["cag_bench"] = CAG_BENCH_NAMES
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in (
        "ASSET_V", "san_sp", "cag_sp", "san_lineup", "san_bench",
        "cag_lineup", "cag_bench", "molina_spray",
    )}, indent=2, ensure_ascii=False))
    for row in report["positioning"]:
        print(row)


if __name__ == "__main__":
    main()
