#!/usr/bin/env python3
"""Publish Dec 26 2026 SAN vs SJU lineups, advance order, spray, and INF/OF positioning.

SAN: Schedule vs San Juan 12-26-26.pdf. Home, first pitch 7:21 PM.
     1-9 Cheng SS, Hel. Ramos CF, Navarreto C, Hen. Ramos RF, Arroyo 2B,
     Morales 1B, Garcia DH, Lopez 3B, Fargas LF. SP Junior Guerra.
     Bench = PDF BP groups minus today's starters. Pen = prior SAN pen
     minus Guerra, plus Dereck Rodriguez (Dec 23 starter, id 605446).
SJU: user lineup card. SP Victor Lopez. Perez listed as 5; set to SS (6)
     because Long is 3B and Perez played SS on Dec 23. Bench = prior SJU
     14 minus today's starters (no SJU bench card provided).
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
REPORT = ROOT / "runs" / "dec26_publish_sju_lineup_report.json"

SAN_LINEUP = [
    (691907, "6"),       # Cheng SS
    (671218, "8"),       # Heliot Ramos CF
    (640459, "2"),       # Navarreto C
    (592656, "9"),       # Henry Ramos RF
    (-365874407, "4"),   # Edwin Arroyo 2B
    (691002, "3"),       # Yohandy Morales 1B
    (571685, "DH"),      # Anthony Garcia DH
    (605346, "5"),       # Jack Lopez 3B
    (641561, "7"),       # Fargas LF
]
SAN_SP = 448855  # Junior Guerra R
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 700842, 681896, 673933, 444354,
    543071, 687560, 605446,  # Rodriguez back in the pen after the Dec 23 start
]
SAN_BENCH = [641943, 518542, 623205, 829166, 543877, -533438595, -108026908]

SJU_LINEUP = [
    (694942, "4"),        # Matt McDermott 2B
    (690702, "8"),        # Roberto / Robbie Enriquez CF
    (-413913713, "7"),    # Manny Garcia LF
    (624577, "DH"),       # Yasiel Puig DH
    (643418, "5"),        # Shed Long 3B
    (670232, "2"),        # Ramon Rodriguez C
    (689909, "9"),        # Jadiel Sanchez RF
    (801346, "3"),        # Luis Hernandez 1B
    (666206, "6"),        # Delvin Perez SS (card typed 5; SS on Dec 23)
]
SJU_SP = -405746445  # Victor Lopez R #91 (site id; StatsAPI 685734)
SJU_PEN = [
    543803, 621248, 687107, 572077, 671045, 692808,
    703211, 695064, 693546, -579003596, 681344, 676219,
    656924,  # Ryder Ryan, previous listed SP
]
SJU_BENCH = [806128, 592629, -376631912, 571681, 670582, 695538]

SAN_NAMES = [
    "Tsung Che Cheng", "Heliot Ramos", "Brian Navarreto", "Henry Ramos",
    "Edwin Arroyo", "Yohandy Morales", "Anthony Garcia", "Jack Lopez",
    "Johneswy Fargas",
]
SAN_BENCH_NAMES = [
    "Joshua Palacios", "Juan Centeno", "Andrew Velazquez", "Yamvier Carrero",
    "Christian Vazquez", "Derick Andiarena", "Juan Cruz",
]
SJU_NAMES = [
    "Matt McDermott", "Roberto Enriquez", "Manny Garcia", "Yasiel Puig",
    "Shed Long", "Ramon Rodriguez", "Jadiel Sanchez", "Luis Hernandez",
    "Delvin Perez",
]
SJU_BENCH_NAMES = [
    "Antonio Jimenez", "Roberto Pena", "Santino Rosso", "Reymond Fuentes",
    "Yariel Gonzalez", "Randal Diaz",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
SJU_ALL = SJU_NAMES + SJU_BENCH_NAMES

SJU_BATS = {
    "Matt McDermott": "R", "Roberto Enriquez": "L", "Robbie Enriquez": "L",
    "Manny Garcia": "R", "Yasiel Puig": "R", "Shed Long": "L",
    "Ramon Rodriguez": "R", "Jadiel Sanchez": "S", "Luis Hernandez": "R",
    "Delvin Perez": "R", "Antonio Jimenez": "R", "Roberto Pena": "R",
    "Santino Rosso": "L", "Reymond Fuentes": "L", "Yariel Gonzalez": "S",
    "Randal Diaz": "R",
}

SAN_PITCHER_ORDER = [
    "Junior Guerra", "Dereck Rodriguez", "Bryan Escanio", "Francisco Mateo",
    "Endrys Briceno", "Miguel Mejia", "Rafael Sanchez", "Carlos Espinosa",
    "Michael Martinez", "Brian Moran", "Keylan Killgore", "Ryan Munoz",
    "Eduardo Rivera", "Anthony Hoopii-Tuionetoa", "David Lebron",
    "Daryl Thompson", "Luis Leroy Cruz", "Bryant Salgado",
]
SJU_PITCHER_ORDER = [
    "Victor Lopez", "Ryder Ryan", "Giovanni Soto", "Ralph Garza Jr.",
    "Andrew Peters", "Raul Rivera", "Ivan Houellemont", "Jose Cruz",
    "Ruben Ramirez", "Agnel Miranda", "Ryan Velazquez", "Anthony Borrero",
    "Matthew Rivera", "Jerryell Rivera",
]

JERSEY_OVERRIDES = {
    691907: "58", 671218: "24", 640459: "66", 592656: "19", -365874407: "18",
    691002: "81", 571685: "44", 605346: "5", 641561: "16", 448855: "",
    641943: "31", 518542: "33", 623205: "6", 829166: "28", 543877: "0",
    -533438595: "54", -108026908: "80", 605446: "57",
    694942: "36", 690702: "27", -413913713: "69", 624577: "66",
    643418: "4", 670232: "24", 689909: "20", 801346: "63", 666206: "1",
    -405746445: "91", 656924: "54",
    806128: "61", 592629: "34", -376631912: "4", 571681: "17",
    670582: "5", 695538: "8",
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

    def reorder(team, names):
        rank = {nm: i for i, nm in enumerate(names)}
        group = [h for h in adv["hitters"] if h.get("team") == team]
        other = [h for h in adv["hitters"] if h.get("team") != team]
        group.sort(key=lambda h: (rank.get(h.get("name"), 999), h.get("name") or ""))
        adv["hitters"] = other + group

    reorder("SJU", SJU_ALL)
    reorder("SAN", SAN_ALL)
    for h in adv["hitters"]:
        if h.get("team") == "SJU" and h.get("name") in SJU_BATS:
            h["bats"] = h.get("bats") or SJU_BATS[h["name"]]
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)


def reorder_pitchers() -> None:
    firsts = {"SAN": SAN_PITCHER_ORDER, "SJU": SJU_PITCHER_ORDER}

    def key_for(team):
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        return lambda p: (rank.get(p.get("name"), 999), p.get("name") or "")

    adv = load("advance_opposing_pitchers.json")
    rest = [p for p in adv["pitchers"] if p.get("team") not in ("SAN", "SJU")]
    san = sorted([p for p in adv["pitchers"] if p.get("team") == "SAN"], key=key_for("SAN"))
    sju = sorted([p for p in adv["pitchers"] if p.get("team") == "SJU"], key=key_for("SJU"))
    for p in sju:
        if p.get("name") == "Victor Lopez":
            p["throws"] = p.get("throws") or "R"
            p["mlb_id"] = p.get("mlb_id") or SJU_SP
    adv["pitchers"] = rest + san + sju
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)

    one = load("pitcher_one_page.json")
    for team in ("SAN", "SJU"):
        bag = (one.get("teams") or {}).get(team) or {}
        ps = list(bag.get("pitchers") or [])
        if not ps:
            continue
        rank = {nm: i for i, nm in enumerate(firsts[team])}
        ps.sort(key=lambda p: rank.get(p.get("name"), 999))
        bag["pitchers"] = ps
        one["teams"][team] = bag
    one["generated"] = NOW
    dump("pitcher_one_page.json", one)

    arsen = load("pregame_pitcher_arsenals.json")
    ps = arsen.get("pitchers") or []
    rest = [p for p in ps if p.get("team") not in ("SAN", "SJU")]
    san = sorted([p for p in ps if p.get("team") == "SAN"], key=key_for("SAN"))
    sju = sorted([p for p in ps if p.get("team") == "SJU"], key=key_for("SJU"))
    arsen["pitchers"] = rest + san + sju
    arsen["updated"] = NOW
    dump("pregame_pitcher_arsenals.json", arsen, compact=True)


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
        if name in ("Roberto Enriquez", "Robbie Enriquez"):
            aliases.update({"Roberto Enriquez", "Robbie Enriquez", "Roby Enriquez"})
        if name in ("Brian Navarreto", "Brian Navaretto"):
            aliases.update({"Brian Navarreto", "Brian Navaretto"})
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
    jobs = [("SAN", nm) for nm in SAN_ALL] + [("SJU", nm) for nm in SJU_ALL]
    copied_of, copied_inf, hands = {}, {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos.get("hands", {}).get(key) or (SJU_BATS.get(nm) if team == "SJU" else None)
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
        if nm == "Roberto Enriquez":
            of_alias, inf_alias = pos_cells("Robbie Enriquez", team, pts, bats)
            pos["of"].update(of_alias)
            pos["inf"].update(inf_alias)
            copied_of.update(of_alias)
            copied_inf.update(inf_alias)
            pos["hands"][f"{team}|{fp.norm_name('Robbie Enriquez')}"] = bats
        summary.append({
            "name": nm, "team": team, "bats": bats, "spray": len(pts),
            "preserved_golden": preserve,
            "non_straight_of": sum(1 for v in of_map.values() if v != "STRAIGHT"),
        })

    pad = lambda names: names + [""] * max(0, 15 - len(names))
    pos.setdefault("lineups", {})["SAN"] = pad(SAN_NAMES + SAN_BENCH_NAMES[:6])
    pos["lineups"]["SJU"] = pad(SJU_NAMES + SJU_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec26_publish"] = {
        "updated": NOW,
        "note": "Dec 26 SAN vs SJU lineups; spray-derived INF/OF.",
        "san_order": SAN_NAMES + SAN_BENCH_NAMES[:6],
        "sju_order": SJU_NAMES + SJU_BENCH_NAMES[:6],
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
    s["opponent"] = "SJU"
    s["santurceHome"] = True
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["SJU"] = {
        "sp": SJU_SP,
        "pen": list(SJU_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SJU_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SJU_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-26 SAN vs SJU"
    d["date_key"] = "2026-12-26"
    d["published_from"] = (
        "Cangrejeros de Santurce Schedule vs San Juan 12-26-26.pdf "
        "(SAN home, first pitch 7:21 PM, SP Junior Guerra) + SJU lineup from the game-day message "
        "(SP Victor Lopez). Perez listed as 5; published at SS."
    )
    d["note"] = (
        "Dec 26 SAN vs SJU: SAN Cheng SS, Hel. Ramos CF, Navarreto C, Hen. Ramos RF, Arroyo 2B, "
        "Morales 1B, Garcia DH, Lopez 3B, Fargas LF, SP Junior Guerra. "
        "SJU McDermott 2B, Enriquez CF, M. Garcia LF, Puig DH, Long 3B, R. Rodriguez C, "
        "Sanchez RF, L. Hernandez 1B, Perez SS, SP Victor Lopez (R #91). "
        "SAN bench from PDF BP groups. SJU bench inferred from the prior 14 minus today's starters. "
        "Strategy order syncs Hitter Advance, Pitcher Advance, INF/OF, and spray."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in JERSEY_OVERRIDES.items():
        if num:
            jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["SJU"] = SJU_NAMES + SJU_BENCH_NAMES[:6]
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-26",
        "source": "Dec 26 SAN schedule PDF + SJU lineup from game-day message",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 26 SAN vs SJU published — SAN Cheng–Fargas (Garcia DH), SP Junior Guerra. "
        "SJU McDermott–Perez (Puig DH, Long 3B, L. Hernandez 1B), SP Victor Lopez (R #91). "
        "Perez was typed as 5 and published at SS."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = [
        "Junior Guerra (SAN) still has no jersey number.",
        "SJU bench was not on a card; using the prior San Juan group minus today's starters.",
        "Confirm Delvin Perez is SS. The message listed him as 5, same as Shed Long.",
    ]
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in JERSEY_OVERRIDES and JERSEY_OVERRIDES[pid] and p.get("team") in ("SAN", "SJU"):
            p["jersey"] = JERSEY_OVERRIDES[pid]
        if p.get("team") == "SJU":
            b = SJU_BATS.get(p.get("name"))
            if b and not p.get("bats"):
                p["bats"] = b
            if p.get("name") == "Victor Lopez":
                p["throws"] = p.get("throws") or "R"
                p["jersey"] = "91"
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
        "date": "2026-12-26",
        "label": "SAN vs SJU",
        "santurce_home": True,
        "san_sp": "Junior Guerra",
        "sju_sp": "Victor Lopez",
        "perez_pos_note": "message listed 9-Perez-5; published as SS (6)",
    }
    reorder_hitters()
    reorder_pitchers()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_NAMES
    report["san_bench"] = SAN_BENCH_NAMES
    report["sju_lineup"] = SJU_NAMES
    report["sju_bench"] = SJU_BENCH_NAMES
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in (
        "ASSET_V", "san_sp", "sju_sp", "san_lineup", "san_bench", "sju_lineup", "sju_bench", "perez_pos_note"
    )}, indent=2, ensure_ascii=False))
    for row in report["positioning"]:
        print(row)


if __name__ == "__main__":
    main()
