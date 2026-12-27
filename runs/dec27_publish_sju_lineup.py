#!/usr/bin/env python3
"""Publish Dec 27 2026 SAN vs SJU lineups, advance order, spray, and INF/OF positioning.

SAN: Schedule vs San Juan 12-27-26.pdf. Away at San Juan, first pitch 4:21 PM.
     1-9 Arroyo SS, Hel. Ramos CF, Palacios LF, Navarreto C,
     Morales 1B, Garcia DH, Lopez 3B, Carrero 2B, Fargas RF. SP L. Cruz.
     Bench = prior SAN group minus today's starters + Cheng and Hen. Ramos.
SJU: Official batting order card (Senadores). SP Ruben Ramirez.
     1-9 McDermott DH, Enriquez CF, Puig LF, M. Garcia 1B, Long 3B,
     R. Rodriguez C, Sanchez RF, Rosso 2B, Perez SS.
     Bench = prior SJU group minus today's starters + L. Hernandez.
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
REPORT = ROOT / "runs" / "dec27_publish_sju_lineup_report.json"

SAN_LINEUP = [
    (-365874407, "6"),   # Edwin Arroyo SS
    (671218, "8"),       # Heliot Ramos CF
    (641943, "7"),       # Joshua Palacios LF
    (640459, "2"),       # Brian Navarreto C
    (691002, "3"),       # Yohandy Morales 1B
    (571685, "DH"),      # Anthony Garcia DH
    (605346, "5"),       # Jack Lopez 3B
    (829166, "4"),       # Yamvier Carrero 2B
    (641561, "9"),       # Johneswy Fargas RF
]
SAN_SP = 543071  # Luis Leroy Cruz
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 700842, 681896, 673933, 444354,
    687560, 605446, 448855,  # Guerra back in the pen after the Dec 26 start
]
SAN_BENCH = [691907, 592656, 518542, 623205, 543877, -533438595, -108026908]

SJU_LINEUP = [
    (694942, "DH"),       # Matt McDermott DH
    (690702, "8"),        # Roberto Enriquez CF
    (624577, "7"),        # Yasiel Puig LF
    (-413913713, "3"),    # Manny Garcia 1B
    (643418, "5"),        # Shed Long 3B
    (670232, "2"),        # Ramon Rodriguez C
    (689909, "9"),        # Jadiel Sanchez RF
    (-376631912, "4"),    # Santino Rosso 2B
    (666206, "6"),        # Delvin Perez SS
]
SJU_SP = 703211  # Ruben Ramirez R #52
SJU_PEN = [
    543803, 621248, 687107, 572077, 671045, 692808,
    695064, 693546, -579003596, 681344, 676219,
    656924, -405746445,  # Victor Lopez back in pen after Dec 26 start
]
SJU_BENCH = [806128, 592629, 571681, 670582, 695538, 801346]

SAN_NAMES = [
    "Edwin Arroyo", "Heliot Ramos", "Joshua Palacios", "Brian Navarreto",
    "Yohandy Morales", "Anthony Garcia", "Jack Lopez",
    "Yamvier Carrero", "Johneswy Fargas",
]
SAN_BENCH_NAMES = [
    "Tsung Che Cheng", "Henry Ramos", "Juan Centeno", "Andrew Velazquez",
    "Christian Vazquez", "Derick Andiarena", "Juan Cruz",
]
SJU_NAMES = [
    "Matt McDermott", "Roberto Enriquez", "Yasiel Puig", "Manny Garcia",
    "Shed Long", "Ramon Rodriguez", "Jadiel Sanchez", "Santino Rosso",
    "Delvin Perez",
]
SJU_BENCH_NAMES = [
    "Antonio Jimenez", "Roberto Pena", "Reymond Fuentes",
    "Yariel Gonzalez", "Randal Diaz", "Luis Hernandez",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
SJU_ALL = SJU_NAMES + SJU_BENCH_NAMES

SJU_BATS = {
    "Matt McDermott": "R", "Roberto Enriquez": "L", "Robbie Enriquez": "L",
    "Yasiel Puig": "R", "Manny Garcia": "R", "Shed Long": "L",
    "Ramon Rodriguez": "R", "Jadiel Sanchez": "S", "Santino Rosso": "L",
    "Delvin Perez": "R", "Antonio Jimenez": "R", "Roberto Pena": "R",
    "Reymond Fuentes": "L", "Yariel Gonzalez": "S", "Randal Diaz": "R",
    "Luis Hernandez": "R",
}

SAN_PITCHER_ORDER = [
    "Luis Leroy Cruz", "Junior Guerra", "Dereck Rodriguez", "Bryan Escanio",
    "Francisco Mateo", "Endrys Briceno", "Miguel Mejia", "Rafael Sanchez",
    "Carlos Espinosa", "Michael Martinez", "Brian Moran", "Keylan Killgore",
    "Ryan Munoz", "Eduardo Rivera", "Anthony Hoopii-Tuionetoa",
    "David Lebron", "Daryl Thompson", "Bryant Salgado",
]
SJU_PITCHER_ORDER = [
    "Ruben Ramirez", "Victor Lopez", "Ryder Ryan", "Giovanni Soto",
    "Ralph Garza Jr.", "Andrew Peters", "Raul Rivera", "Ivan Houellemont",
    "Jose Cruz", "Agnel Miranda", "Ryan Velazquez", "Anthony Borrero",
    "Matthew Rivera", "Jerryell Rivera",
]

JERSEY_OVERRIDES = {
    -365874407: "18", 671218: "24", 641943: "31", 640459: "66",
    691002: "81", 571685: "44", 605346: "5", 829166: "28",
    641561: "16", 543071: "55",
    691907: "58", 592656: "19", 518542: "33", 623205: "6",
    543877: "0", -533438595: "54", -108026908: "80",
    448855: "", 605446: "57",
    694942: "36", 690702: "27", 624577: "66", -413913713: "69",
    643418: "4", 670232: "24", 689909: "20", -376631912: "4",
    666206: "1", 703211: "52", -405746445: "91", 656924: "54",
    806128: "61", 592629: "34", 571681: "17", 670582: "5",
    695538: "8", 801346: "63",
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
        if p.get("name") == "Ruben Ramirez":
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
    pos.setdefault("meta", {})["dec27_publish"] = {
        "updated": NOW,
        "note": "Dec 27 SAN vs SJU lineups; spray-derived INF/OF.",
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
    s["santurceHome"] = False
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
    d["label"] = "2026-12-27 SAN vs SJU"
    d["date_key"] = "2026-12-27"
    d["published_from"] = (
        "Cangrejeros de Santurce Schedule vs San Juan 12-27-26 "
        "(SAN away at San Juan, first pitch 4:21 PM, SP L. Cruz) + "
        "Official Batting Order card (Senadores, SP Ruben Ramirez)."
    )
    d["note"] = (
        "Dec 27 SAN vs SJU: SAN Arroyo SS, Hel. Ramos CF, Palacios LF, Navarreto C, "
        "Morales 1B, Garcia DH, Lopez 3B, Carrero 2B, Fargas RF, SP L. Cruz. "
        "SJU McDermott DH, Enriquez CF, Puig LF, M. Garcia 1B, Long 3B, R. Rodriguez C, "
        "Sanchez RF, Rosso 2B, Perez SS, SP Ruben Ramirez (#52). "
        "SAN bench = prior group minus today's starters + Cheng and Hen. Ramos. "
        "SJU bench = prior group minus Rosso + L. Hernandez. "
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
        "date": "2026-12-27",
        "source": "Dec 27 SAN schedule + SJU official batting order card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 27 SAN vs SJU published — SAN Arroyo–Fargas (Garcia DH, Palacios LF, Carrero 2B), SP L. Cruz. "
        "SJU McDermott–Perez (Puig LF, M. Garcia 1B, Rosso 2B), SP Ruben Ramirez (#52)."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = []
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
            if p.get("name") == "Ruben Ramirez":
                p["throws"] = p.get("throws") or "R"
                p["jersey"] = "52"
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
        "date": "2026-12-27",
        "label": "SAN vs SJU",
        "santurce_home": False,
        "san_sp": "Luis Leroy Cruz",
        "sju_sp": "Ruben Ramirez",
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
        "ASSET_V", "san_sp", "sju_sp", "san_lineup", "san_bench", "sju_lineup", "sju_bench",
    )}, indent=2, ensure_ascii=False))
    for row in report["positioning"]:
        print(row)


if __name__ == "__main__":
    main()
