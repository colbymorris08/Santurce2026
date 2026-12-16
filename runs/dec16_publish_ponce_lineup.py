#!/usr/bin/env python3
"""Publish Dec 16 2026 SAN @ PON official lineups, advance order, and spray positioning.

SAN: Cangrejeros 2026-12-16 Schedule PDF (Schedule vs Ponce 12-16-26).
     PDF prints 1-9 + SP Luis Leroy Cruz. Bench from BP groups / prior pool
     minus today's starters; pen = prior pool with Cruz out and Rodriguez back.
PON: Official lineup card 12/16/2026 (SP Jorhan Laboy L #56).
     Bench/pen from PLAYERS AVAILABLE (hitters vs pitchers split).

Does not invent pitch types or spray. Preserves golden Arenado positioning cells.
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
REPORT = ROOT / "runs" / "dec16_publish_ponce_lineup_report.json"

# SAN 1-9 from Schedule vs Ponce 12-16-26.pdf
SAN_LINEUP = [
    (691907, "4"),       # Cheng 2B
    (-365874407, "6"),   # Arroyo SS
    (691002, "3"),       # Morales 1B
    (640459, "2"),       # Navarreto C
    (592656, "9"),       # Ramos RF
    (641943, "7"),       # Palacios LF
    (681023, "DH"),      # Rey DH
    (605346, "5"),       # Lopez 3B
    (623205, "8"),       # Velazquez CF
]
SAN_SP = 543071  # Luis Leroy Cruz L
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 815048, 605446, 681896,
]
# Carrero drops from start to bench; Lopez starts. Prior pool + Carrero, minus Lopez.
SAN_BENCH = [829166, 643418, 543877, -108026908, 518542, 571685, 641561]

# PON 1-9 from official 12/16 card image
PON_LINEUP = [
    (702501, "8"),   # Serrano CF 51
    (700083, "7"),   # Bay LF 44
    (571448, "3"),   # Arenado 1B 28
    (701360, "DH"),  # Arroyo DH 10
    (681868, "9"),   # Pagan RF 25
    (621044, "4"),   # Valentin 2B 2
    (686766, "2"),   # Simoneit C 2 (card)
    (667576, "5"),   # Santa 3B 3
    (686958, "6"),   # Jo. Torres SS 0
]
PON_SP = -259860308  # Jorhan Laboy L 56
PON_BENCH = [
    695467,  # Montero 8
    676560,  # Rosario 31
    702596,  # Y. Laboy 5
    689456,  # Murr 55
    703804,  # Sanabria 38
    703638,  # Ja. Ortiz 13
    664757,  # Burgos 16
]
PON_PEN = [
    676435,      # Cortijo 35
    806586,      # Garcia 53
    -886598351,  # Cerda 65
    806713,      # Trabacchi 40
    687817,      # Marrero 63
    678013,      # Torres Jr. 45
    -539643335,  # Aponte 57
    -346674215,  # Quinones 29
    806628,      # Bustamante 43
    592222,      # Claudio 58
    801018,      # Melendez 47
    692937,      # J. Torres 50
    656389,      # Duprey 70
]

SAN_NAMES = [
    "Tsung Che Cheng", "Edwin Arroyo", "Yohandy Morales", "Brian Navarreto",
    "Henry Ramos", "Joshua Palacios", "Brian Rey", "Jack Lopez",
    "Andrew Velazquez",
]
SAN_CARD_NAMES = [
    "Tsung Che Cheng", "Edwin Arroyo", "Yohandy Morales", "Brian Navaretto",
    "Henry Ramos", "Joshua Palacios", "Brian Rey", "Jack Lopez",
    "Andrew Velazquez",
]
SAN_BENCH_NAMES = [
    "Yamvier Carrero", "Shed Long", "Christian Vazquez", "Juan Cruz",
    "Juan Centeno", "Anthony Garcia", "Johneswy Fargas",
]
PON_NAMES = [
    "Eli Serrano", "John Bay", "Nolan Arenado", "Chris Arroyo",
    "Ezequiel Pagan", "Jesmuel Valentin", "William Simoneit", "Kevin Santa",
    "Jose Torres",
]
PON_BENCH_NAMES = [
    "Juan Montero", "Hemmanuel Rosario", "Yeniel Laboy", "Austin Murr",
    "Romeo Sanabria", "Jankel Ortiz", "Aldemar Burgos",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
PON_ALL = PON_NAMES + PON_BENCH_NAMES

JERSEY_OVERRIDES = {
    # SAN starters / SP
    543071: "55", 691907: "58", -365874407: "18", 691002: "81", 640459: "66",
    592656: "19", 641943: "31", 681023: "13", 605346: "5", 623205: "6",
    # SAN bench / pen
    829166: "28", 643418: "8", 543877: "0", -108026908: "80", 518542: "33",
    571685: "44", 641561: "16", 605446: "57", 572363: "34", 688965: "60",
    553968: "51", 531565: "47", 803596: "43", 800514: "71", -286366361: "35",
    572383: "78", 681154: "59", 684841: "75", 815048: "62",
    # PON starters / SP (card numbers)
    -259860308: "56", 702501: "51", 700083: "44", 571448: "28", 701360: "10",
    681868: "25", 621044: "2", 686766: "2", 667576: "3", 686958: "0",
    # PON bench
    695467: "8", 676560: "31", 702596: "5", 689456: "55", 703804: "38",
    703638: "13", 664757: "16",
    # PON pen (card available)
    676435: "35", 806586: "53", -886598351: "65", 806713: "40", 687817: "63",
    678013: "45", -539643335: "57", -346674215: "29", 806628: "43",
    592222: "58", 801018: "47", 692937: "50", 656389: "70",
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

    reorder("PON", PON_ALL)
    reorder("SAN", SAN_ALL)
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)


def reorder_pitchers() -> None:
    """Put today's SPs first within each team on advance + one-page."""
    # advance_opposing_pitchers
    adv = load("advance_opposing_pitchers.json")
    want = {
        "SAN": ["Luis Leroy Cruz"],
        "PON": ["Jorhan Laboy"],
    }

    def sort_team(team: str, names_first: list[str]):
        rank = {nm: i for i, nm in enumerate(names_first)}
        group = [p for p in adv["pitchers"] if p.get("team") == team]
        other = [p for p in adv["pitchers"] if p.get("team") != team]
        group.sort(key=lambda p: (rank.get(p.get("name"), 999), p.get("name") or ""))
        return other, group

    # Rebuild preserving non-SAN/PON order; SAN+PON groups sorted with SP first
    rest = [p for p in adv["pitchers"] if p.get("team") not in ("SAN", "PON")]
    _, san = sort_team("SAN", want["SAN"])
    _, pon = sort_team("PON", want["PON"])
    adv["pitchers"] = rest + san + pon
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv, compact=False)

    # pitcher_one_page — move SP to front of team list
    one = load("pitcher_one_page.json")
    for team, first in (("SAN", "Luis Leroy Cruz"), ("PON", "Jorhan Laboy")):
        bag = (one.get("teams") or {}).get(team) or {}
        ps = list(bag.get("pitchers") or [])
        if not ps:
            continue
        head = [p for p in ps if p.get("name") == first]
        tail = [p for p in ps if p.get("name") != first]
        bag["pitchers"] = head + tail
        one["teams"][team] = bag
    one["generated"] = NOW
    dump("pitcher_one_page.json", one, compact=False)

    # arsenals — SP first among team
    arsen = load("pregame_pitcher_arsenals.json")
    ps = arsen.get("pitchers") or []
    rest = [p for p in ps if p.get("team") not in ("SAN", "PON")]
    san = sorted(
        [p for p in ps if p.get("team") == "SAN"],
        key=lambda p: (0 if p.get("name") == "Luis Leroy Cruz" else 1, p.get("name") or ""),
    )
    pon = sorted(
        [p for p in ps if p.get("team") == "PON"],
        key=lambda p: (0 if p.get("name") == "Jorhan Laboy" else 1, p.get("name") or ""),
    )
    arsen["pitchers"] = rest + san + pon
    arsen["updated"] = NOW
    dump("pregame_pitcher_arsenals.json", arsen, compact=True)


def ensure_laboy_ids() -> None:
    """Stamp Laboy roster id onto advance / arsenal / one-page rows."""
    pid = PON_SP
    for fname, compact in (
        ("advance_opposing_pitchers.json", False),
        ("pregame_pitcher_arsenals.json", True),
    ):
        doc = load(fname)
        for p in doc.get("pitchers") or []:
            if p.get("team") == "PON" and p.get("name") == "Jorhan Laboy":
                p["mlb_id"] = pid
                p["player_id"] = pid
                p["throws"] = p.get("throws") or "L"
        if "updated" in doc or fname.startswith("advance"):
            doc["updated"] = NOW
        dump(fname, doc, compact=compact)

    one = load("pitcher_one_page.json")
    for p in ((one.get("teams") or {}).get("PON") or {}).get("pitchers") or []:
        if p.get("name") == "Jorhan Laboy":
            p["mlb_id"] = pid
            p["player_id"] = pid
            p["id"] = pid
            p["throws"] = p.get("throws") or "L"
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
    jobs = [("SAN", nm) for nm in SAN_ALL] + [("PON", nm) for nm in PON_ALL]
    jobs.append(("SAN", "Brian Navaretto"))
    copied_of, copied_inf = {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        lookup = nm
        if nm == "Brian Navaretto":
            lookup = "Brian Navarreto"
        h = adv.get((team, lookup)) or adv.get((team, nm)) or {}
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
    pos["lineups"]["PON"] = pad(PON_NAMES + PON_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec16_publish"] = {
        "updated": NOW,
        "note": "Dec 16 SAN@PON official lineups; spray-derived INF/OF. Golden Arenado cells preserved.",
        "san_order": SAN_CARD_NAMES + SAN_BENCH_NAMES[:6],
        "pon_order": PON_NAMES + PON_BENCH_NAMES[:6],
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
    s["opponent"] = "PON"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["PON"] = {
        "sp": PON_SP,
        "pen": list(PON_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in PON_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in PON_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-16 SAN @ PON"
    d["date_key"] = "2026-12-16"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-16 official Schedule PDF (SP Luis Leroy Cruz) + "
        "Leones de Ponce 2026-12-16 official lineup card (SP Jorhan Laboy L #56). SAN away at Ponce."
    )
    d["note"] = (
        "Dec 16 SAN @ PON: SAN Cheng–Velazquez (Lopez 3B), SP Luis Leroy Cruz from 12/16 PDF; "
        "PON Serrano–Torres (Arenado 1B, Bay LF, Santa 3B), SP Laboy from official card. "
        "SAN bench from BP groups / prior pool (Carrero now bench); pen = prior pool with Cruz out / Rodriguez in. "
        "PON bench/pen from card PLAYERS AVAILABLE. Arenado starts 1B and stays on Hitter Advance Select All. "
        "Strategy order syncs Hitter Advance and INF/OF positioning. Card lists Valentin and Simoneit both as #2."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in JERSEY_OVERRIDES.items():
        jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_CARD_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["PON"] = PON_NAMES + PON_BENCH_NAMES[:6]
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-16",
        "source": "Dec 16 SAN PDF + official PON lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 16 SAN @ PON published — SAN Cheng–Velazquez (Lopez 3B), SP Luis Leroy Cruz from 12/16 PDF. "
        "PON Serrano–Torres (Arenado 1B / Santa 3B), SP Jorhan Laboy (#56)."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in JERSEY_OVERRIDES and p.get("team") in ("SAN", "PON"):
            p["jersey"] = JERSEY_OVERRIDES[pid]
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs, compact=False)

    # Keep Laboy / Claudio jersey on official active pitchers
    oap = load("official_active_pitchers.json")
    for p in ((oap.get("teams") or {}).get("PON") or []):
        if p.get("name") == "Jorhan Laboy":
            p["id"] = PON_SP
            p["jersey"] = "56"
            p["throws"] = "L"
        if p.get("name") == "Alex Claudio":
            p["jersey"] = "58"
        if p.get("name") == "Alex Bustamante":
            p["jersey"] = "43"
            p["id"] = p.get("id") or 806628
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
    PREGAME.write_text(text)
    return f"{old} -> {new}"


def main() -> None:
    report = {
        "updated": NOW,
        "date": "2026-12-16",
        "label": "SAN @ PON",
        "san_sp": "Luis Leroy Cruz",
        "pon_sp": "Jorhan Laboy",
        "sources": {
            "san_pdf": "data/Schedule vs Ponce 12-16-26.pdf",
            "pon_card": "assets/IMG_7227 (Ponce lineup card 12/16/2026)",
            "laboy_sheet": "exports/Jorhan_Laboy_LBPRC.pdf",
        },
    }
    ensure_laboy_ids()
    reorder_hitters()
    reorder_pitchers()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_CARD_NAMES
    report["san_bench"] = SAN_BENCH_NAMES
    report["pon_lineup"] = PON_NAMES
    report["pon_bench"] = PON_BENCH_NAMES
    report["san_pen_ids"] = SAN_PEN
    report["pon_pen_ids"] = PON_PEN
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        k: report[k]
        for k in (
            "ASSET_V", "san_sp", "pon_sp", "san_lineup", "san_bench",
            "pon_lineup", "pon_bench",
        )
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
