#!/usr/bin/env python3
"""Publish Dec 17 2026 SAN @ CAR official lineups, advance order, and spray positioning.

SAN: Cangrejeros 2026-12-17 Schedule PDF (Schedule vs Carolina 12-17-26).
     1-9 + SP Eduardo Rivera. Bench = BP groups minus starters.
     Pen = prior pool with Rivera starting (Cruz returns to pen).
CAR: Official Gigantes lineup card 12/17/2026 (SP Matt Givin R #35).
     Bench/pen from PLAYERS AVAILABLE (hitters vs pitchers split).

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
REPORT = ROOT / "runs" / "dec17_publish_carolina_lineup_report.json"

# SAN 1-9 from Schedule vs Carolina 12-17-26.pdf
SAN_LINEUP = [
    (691907, "6"),       # Cheng SS
    (641943, "7"),       # Palacios LF
    (592656, "9"),       # Ramos RF
    (691002, "3"),       # Morales 1B
    (518542, "2"),       # Centeno C
    (-365874407, "4"),   # Arroyo 2B
    (571685, "DH"),      # Garcia DH
    (623205, "8"),       # Velazquez CF
    (829166, "5"),       # Carrero 3B
]
SAN_SP = 700842  # Eduardo Rivera R #99
# Prior pen + Luis Leroy Cruz back; Rivera is SP so stays out of pen.
SAN_PEN = [
    543071, 572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 815048, 605446, 681896,
]
# BP groups minus starters (Vazquez, Hel. Ramos, Fargas, Navarreto, Andiarena, Cruz, Lopez)
SAN_BENCH = [543877, 671218, 641561, 640459, -533438595, -108026908, 605346]

# CAR 1-9 from official 12/17 card image
CAR_LINEUP = [
    (815464, "8"),       # Lisbel Diaz CF #8
    (671286, "9"),       # Johnathan Rodriguez RF #32
    (694673, "3"),       # Abimelec Ortiz 1B #16
    (641521, "6"),       # Edwin Diaz SS #14
    (805834, "7"),       # Javier Vaz LF #29
    (694754, "5"),       # Sabin Ceballos 3B #25
    (-601861522, "DH"),  # Edian Espinal DH #18
    (-654236427, "4"),   # Christian Olivo 2B #3
    (682196, "2"),       # Miguel Pabon C #48
]
CAR_SP = 676769  # Matt Givin R #35
CAR_BENCH = [
    805125,   # Allende #61
    813844,   # Bush #26
    815268,   # Lee #31
    691724,   # Ondina #1
    813939,   # Reyes JL #43
    703641,   # Rodriguez A #2
    828227,   # Rosa D #45
]
CAR_PEN = [
    -574529855,  # Acosta #39
    676047,      # Berrios #34
    -3872462934, # Castro #36
    681813,      # Cotto #44
    689214,      # Gozzo #38
    -173128057,  # Mollerus #62 (card; official was 43)
    806309,      # Oliva #5
    664371,      # Reynoso #50
    805678,      # Riley #79
    693543,      # Rodriguez L #28
    -129371721,  # Rodriguez R #41
    545814,      # Rosa R #22
    682247,      # Stuka #67
]

SAN_NAMES = [
    "Tsung Che Cheng", "Joshua Palacios", "Henry Ramos", "Yohandy Morales",
    "Juan Centeno", "Edwin Arroyo", "Anthony Garcia", "Andrew Velazquez",
    "Yamvier Carrero",
]
SAN_CARD_NAMES = list(SAN_NAMES)
SAN_BENCH_NAMES = [
    "Christian Vazquez", "Heliot Ramos", "Johneswy Fargas", "Brian Navarreto",
    "Derick Andiarena", "Juan Cruz", "Jack Lopez",
]
CAR_NAMES = [
    "Lisbel Diaz", "Johnathan Rodriguez", "Abimelec Ortiz", "Edwin Diaz",
    "Javier Vaz", "Sabin Ceballos", "Edian Espinal", "Christian Olivo",
    "Miguel Pabon",
]
CAR_BENCH_NAMES = [
    "Giullianno Allende", "Will Bush", "Patrick Lee", "Steven Ondina",
    "Jan Luis Reyes", "Adrian Rodriguez", "Diego Rosa",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
CAR_ALL = CAR_NAMES + CAR_BENCH_NAMES

JERSEY_OVERRIDES = {
    # SAN starters / SP
    700842: "99", 691907: "58", 641943: "31", 592656: "19", 691002: "81",
    518542: "33", -365874407: "18", 571685: "44", 623205: "6", 829166: "28",
    # SAN bench / pen
    543877: "0", 671218: "24", 641561: "16", 640459: "66", -533438595: "54",
    -108026908: "80", 605346: "5", 543071: "55", 572363: "34", 688965: "60",
    553968: "51", 531565: "47", 803596: "43", 800514: "71", -286366361: "35",
    572383: "78", 681154: "59", 684841: "75", 815048: "62", 605446: "57",
    # CAR starters / SP (card numbers)
    676769: "35", 815464: "8", 671286: "32", 694673: "16", 641521: "14",
    805834: "29", 694754: "25", -601861522: "18", -654236427: "3", 682196: "48",
    # CAR bench
    805125: "61", 813844: "26", 815268: "31", 691724: "1", 813939: "43",
    703641: "2", 828227: "45",
    # CAR pen (card available) — Mollerus wears 62 tonight
    -574529855: "39", 676047: "34", -3872462934: "36", 681813: "44",
    689214: "38", -173128057: "62", 806309: "5", 664371: "50", 805678: "79",
    693543: "28", -129371721: "41", 545814: "22", 682247: "67",
}


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def reorder_hitters() -> None:
    adv = load("advance_opposing_hitters.json")
    for h in adv.get("hitters") or []:
        if h.get("team") == "SAN" and h.get("name") == "Yamvier Carrier":
            h["name"] = "Yamvier Carrero"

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
    """Put today's SPs first within each team on advance + one-page + arsenals."""
    adv = load("advance_opposing_pitchers.json")
    want = {
        "SAN": ["Eduardo Rivera"],
        "CAR": ["Matt Givin", "Josh Mollerus"],
    }

    def sort_team(team: str, names_first: list[str]):
        rank = {nm: i for i, nm in enumerate(names_first)}
        group = [p for p in adv["pitchers"] if p.get("team") == team]
        other = [p for p in adv["pitchers"] if p.get("team") != team]
        group.sort(key=lambda p: (rank.get(p.get("name"), 999), p.get("name") or ""))
        return other, group

    rest = [p for p in adv["pitchers"] if p.get("team") not in ("SAN", "CAR")]
    _, san = sort_team("SAN", want["SAN"])
    _, car = sort_team("CAR", want["CAR"])
    adv["pitchers"] = rest + san + car
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv, compact=False)

    one = load("pitcher_one_page.json")
    for team, firsts in (("SAN", ["Eduardo Rivera"]), ("CAR", ["Matt Givin", "Josh Mollerus"])):
        bag = (one.get("teams") or {}).get(team) or {}
        ps = list(bag.get("pitchers") or [])
        if not ps:
            continue
        head, seen = [], set()
        for nm in firsts:
            for p in ps:
                if p.get("name") == nm and nm not in seen:
                    head.append(p)
                    seen.add(nm)
        tail = [p for p in ps if p.get("name") not in seen]
        bag["pitchers"] = head + tail
        one["teams"][team] = bag
    one["generated"] = NOW
    dump("pitcher_one_page.json", one, compact=False)

    arsen = load("pregame_pitcher_arsenals.json")
    ps = arsen.get("pitchers") or []
    rest = [p for p in ps if p.get("team") not in ("SAN", "CAR")]
    san = sorted(
        [p for p in ps if p.get("team") == "SAN"],
        key=lambda p: (0 if p.get("name") == "Eduardo Rivera" else 1, p.get("name") or ""),
    )
    car = sorted(
        [p for p in ps if p.get("team") == "CAR"],
        key=lambda p: (
            0 if p.get("name") == "Matt Givin" else 1 if p.get("name") == "Josh Mollerus" else 2,
            p.get("name") or "",
        ),
    )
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
            if p.get("team") == "CAR" and p.get("name") == "Matt Givin":
                p["mlb_id"] = CAR_SP
                p["player_id"] = CAR_SP
                p["throws"] = p.get("throws") or "R"
            if p.get("team") == "SAN" and p.get("name") == "Eduardo Rivera":
                p["mlb_id"] = SAN_SP
                p["player_id"] = SAN_SP
                p["throws"] = p.get("throws") or "R"
            if p.get("team") == "CAR" and p.get("name") == "Josh Mollerus":
                p["player_id"] = -173128057
                p["mlb_id"] = p.get("mlb_id") or 802979
        if "updated" in doc or fname.startswith("advance"):
            doc["updated"] = NOW
        dump(fname, doc, compact=compact)

    one = load("pitcher_one_page.json")
    for team, nm, pid, throws in (
        ("CAR", "Matt Givin", CAR_SP, "R"),
        ("SAN", "Eduardo Rivera", SAN_SP, "R"),
        ("CAR", "Josh Mollerus", -173128057, "R"),
    ):
        for p in ((one.get("teams") or {}).get(team) or {}).get("pitchers") or []:
            if p.get("name") == nm:
                p["mlb_id"] = pid if pid > 0 else p.get("mlb_id")
                if nm == "Josh Mollerus":
                    p["mlb_id"] = 802979
                p["player_id"] = pid
                p["id"] = pid
                p["throws"] = p.get("throws") or throws
                if nm == "Josh Mollerus":
                    p["jersey"] = "62"
                if nm == "Matt Givin":
                    p["jersey"] = "35"
    dump("pitcher_one_page.json", one, compact=False)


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
    adv = {(h["team"], h["name"]): h for h in adv_list}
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
    copied_of, copied_inf = {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos.get("hands", {}).get(key)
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
        summary.append({
            "name": nm, "team": team, "bats": bats, "spray": len(pts),
            "preserved_golden": preserve,
            "non_straight_of": sum(1 for v in of_map.values() if v != "STRAIGHT"),
        })

    pad = lambda names: names + [""] * max(0, 15 - len(names))
    pos.setdefault("lineups", {})["SAN"] = pad(SAN_CARD_NAMES + SAN_BENCH_NAMES[:6])
    pos["lineups"]["CAR"] = pad(CAR_NAMES + CAR_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec17_publish"] = {
        "updated": NOW,
        "note": "Dec 17 SAN@CAR official lineups; spray-derived INF/OF.",
        "san_order": SAN_CARD_NAMES + SAN_BENCH_NAMES[:6],
        "car_order": CAR_NAMES + CAR_BENCH_NAMES[:6],
    }
    dump("positioning_v2.json", pos)
    report["positioning"] = summary
    return {
        "of": copied_of,
        "inf": copied_inf,
        "hands": {
            f"{team}|{fp.norm_name(nm)}": (adv.get((team, nm)) or {}).get("bats")
            for team, nm in jobs if (adv.get((team, nm)) or {}).get("bats")
        },
    }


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
    d["label"] = "2026-12-17 SAN @ CAR"
    d["date_key"] = "2026-12-17"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-17 official Schedule PDF (SP Eduardo Rivera) + "
        "Gigantes de Carolina 2026-12-17 official lineup card (SP Matt Givin R #35). SAN away at Carolina."
    )
    d["note"] = (
        "Dec 17 SAN @ CAR: SAN Cheng–Carrero (Centeno C, Garcia DH), SP Eduardo Rivera from 12/17 PDF; "
        "CAR Diaz L–Pabon (Ortiz 1B, Vaz LF, Espinal DH), SP Matt Givin from official card. "
        "SAN bench from BP groups minus starters; pen = prior pool with Cruz back / Rivera out. "
        "CAR bench/pen from card PLAYERS AVAILABLE. Mollerus card jersey #62. "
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
        "date": "2026-12-17",
        "source": "Dec 17 SAN PDF + official CAR lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 17 SAN @ CAR published — SAN Cheng–Carrero (Centeno C / Garcia DH), SP Eduardo Rivera from 12/17 PDF. "
        "CAR Lisbel Diaz–Pabon (Ortiz 1B / Vaz LF / Espinal DH), SP Matt Givin (#35)."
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
    dump("pregame_card_stats.json", pcs, compact=False)

    oap = load("official_active_pitchers.json")
    for p in ((oap.get("teams") or {}).get("CAR") or []):
        if p.get("name") == "Matt Givin":
            p["id"] = CAR_SP
            p["jersey"] = "35"
            p["throws"] = "R"
        if p.get("name") == "Josh Mollerus":
            p["jersey"] = "62"
            p["throws"] = p.get("throws") or "R"
    for p in ((oap.get("teams") or {}).get("SAN") or []):
        if p.get("name") == "Eduardo Rivera":
            p["id"] = SAN_SP
            p["jersey"] = "99"
            p["throws"] = "R"
    oap["updated"] = NOW
    dump("official_active_pitchers.json", oap, compact=False)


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
        "date": "2026-12-17",
        "label": "SAN @ CAR",
        "san_sp": "Eduardo Rivera",
        "car_sp": "Matt Givin",
        "sources": {
            "san_pdf": "runs/dec17/Schedule_vs_Carolina_12-17-26.pdf",
            "car_card": "runs/dec17/CAR_lineup_card_2026-12-17.png",
        },
    }
    ensure_sp_ids()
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
            "car_lineup", "car_bench",
        )
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
