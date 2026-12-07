#!/usr/bin/env python3
"""Publish Dec 7 2026 SAN @ MAY game-day state from official schedule + roster sheet.

SAN lineup/SP/pen: Cangrejeros 2026-12-07 Daily Schedule PDF.
MAY: Dec 7 Excel Roster tab (struck-through = unavailable). SP Goddard + 9 relievers only.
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
import nov23_synergy_pdf_fill_and_roster_gate as gate  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

SAN_LINEUP = [
    (-365874407, "6"),
    (671218, "DH"),
    (691002, "5"),
    (640459, "2"),
    (592656, "9"),
    (681023, "7"),
    (643418, "4"),
    (571685, "3"),
    (605346, "8"),
]
SAN_SP = 605446
# Dec 1 trade natives — on weekly roster but not Nov 30 official; omit from strategy pen.
SAN_STRATEGY_PEN_EXCLUDE = {543071, 687560}
SAN_BENCH = [
    (543877, ""),
    (518542, ""),
    (641561, ""),
    (623205, ""),
    (829166, ""),
    (-108026908, ""),
]

# MAY Dec 7 active arms (released Martinez 446651, Yariel Rodriguez 684320; activated Colon, Bentz, Flynn)
MAY_SP = 680725
MAY_GAME_PEN_IDS = [
    687879,
    814477,
    681938,
    672795,
    670908,
    692350,
    687956,
    837223,
    663901,
]
MAY_PEN_IDS = [MAY_SP, *MAY_GAME_PEN_IDS]
MAY_OFFICIAL_PITCHERS = [
    {"id": 680725, "name": "Jackson Goddard", "jersey": "63", "throws": "R"},
    {"id": 682118, "name": "Miguel Ausua", "jersey": "61", "throws": "L"},
    {"id": 624401, "name": "Luis Ramos", "jersey": "39", "throws": "L"},
    {"id": -198603702, "name": "Shadai Colon", "jersey": "69", "throws": "L"},
    {"id": 694547, "name": "Sebastian Bentz", "jersey": "46", "throws": "L"},
    {"id": 687879, "name": "Luis Quiñones", "jersey": "51", "throws": "R"},
    {"id": 814477, "name": "Luke Stofel", "jersey": "64", "throws": "R"},
    {"id": 681938, "name": "Angel Reyes", "jersey": "34", "throws": "R"},
    {"id": 672795, "name": "Samuel Reyes", "jersey": "75", "throws": ""},
    {"id": 670908, "name": "Rafael Kelly", "jersey": "48", "throws": ""},
    {"id": 692350, "name": "Mikell Manzano", "jersey": "72", "throws": "R"},
    {"id": 687956, "name": "Carlos Francisco", "jersey": "66", "throws": "R"},
    {"id": 837223, "name": "Lucas Vega", "jersey": "52", "throws": "R"},
    {"id": 663901, "name": "Michael Flynn", "jersey": "45", "throws": "R"},
]

MAY_RELEASED_IDS = {446651, 684320, 695758}
MAY_ACTIVATED = [
    {"id": -198603702, "name": "Shadai Colon", "jersey": "69", "role": "P"},
    {"id": 668776, "name": "Devin Ortiz", "jersey": "56", "role": "H"},
    {"id": 694547, "name": "Sebastian Bentz", "jersey": "46", "role": "P"},
    {"id": 663901, "name": "Michael Flynn", "jersey": "45", "role": "P"},
]
MAY_RELEASED = [
    {"id": 446651, "name": "Miguel Martinez"},
    {"id": 684320, "name": "Yariel Rodriguez"},
    {"id": 695758, "name": "Hector Nieves"},
]

# Dec 7 MAY Excel Roster tab (MON) — batting order 1–9 + bench 10–17.
MAY_LINEUP = [
    (657538, "9"),
    (683090, "8"),
    (656371, "6"),
    (656896, "5"),
    (815697, "3"),
    (621458, "DH"),
    (676566, "2"),
    (-1082299000, "7"),
    (671080, "4"),
]
MAY_BENCH = [
    680107,
    -402331610,
    666128,
    703742,
    668776,
    592680,
    669909,
    641896,
]

SAN_NAMES = [
    "Edwin Arroyo",
    "Heliot Ramos",
    "Yohandy Morales",
    "Brian Navarreto",
    "Henry Ramos",
    "Brian Rey",
    "Shed Long",
    "Anthony Garcia",
    "Jack Lopez",
]
MAY_NAMES = [
    "Ruben Castro",
    "Matthew Lugo",
    "Isan Diaz",
    "Emmanuel Rivera",
    "Arturo Disla",
    "Edwin Rios",
    "Shawn Ross",
    "Edison Mora",
    "Jeremy Arocho",
]

MAY_JERSEYS = {
    657538: "5",
    656371: "28",
    621458: "43",
    671080: "2",
    680725: "63",
    682118: "61",
    624401: "39",
    -198603702: "69",
    694547: "46",
    687879: "51",
    814477: "64",
    681938: "34",
    672795: "75",
    670908: "48",
    692350: "72",
    687956: "66",
    837223: "52",
    663901: "45",
    668776: "56",
}


def load(n: str):
    return json.loads((DATA / n).read_text())


def dump(n: str, d) -> None:
    (DATA / n).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")


def bump_asset_v() -> str:
    text = PREGAME.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found in pregame.html")
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    text = text.replace(f"?v={old}", f"?v={new}")
    PREGAME.write_text(text)
    return new


def sync_official_active() -> None:
    off = load("official_active_pitchers.json")
    off["updated"] = NOW
    off["note"] = (
        "Dec 7 2026 MAY transactions: released Martinez/Nieves/Yariel Rodriguez; "
        "activated Colon (#69), Devin Ortiz (#56), Bentz (#46), Flynn (#45). "
        "14 pitchers on one-page/export (Goddard set + Colon/Bentz/Flynn). "
        "Game pen: Bentz + Colon + Flynn with Ausua/L. Ramos still unavailable."
    )
    off["teams"]["MAY"] = list(MAY_OFFICIAL_PITCHERS)
    dump("official_active_pitchers.json", off)


def publish_state() -> None:
    d = load("game_day_state.json")
    off = load("official_active_pitchers.json")
    san_active = [p["id"] for p in off["teams"]["SAN"]]
    san_pen = [
        i
        for i in san_active
        if i != SAN_SP and i not in SAN_STRATEGY_PEN_EXCLUDE
    ]

    s = d["strategy"]
    s["exhibition"] = False
    s.pop("home_team", None)
    s.pop("away_team", None)
    s["opponent"] = "MAY"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": san_pen,
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": p} for i, p in SAN_BENCH],
    }
    s["teams"]["MAY"] = {
        "sp": MAY_SP,
        "pen": list(MAY_GAME_PEN_IDS),
        "lineup": [{"id": i, "pos": p} for i, p in MAY_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in MAY_BENCH],
    }

    d["updated"] = NOW
    d["label"] = "2026-12-07 SAN @ MAY"
    d["date_key"] = "2026-12-07"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-07 Daily Schedule (away @ Mayagüez, FP 7:21) + "
        "Indios de Mayagüez Dec 7 2026 Excel Roster tab (MON). MAY SP J. Goddard; SAN SP D. Rodriguez."
    )
    d["note"] = (
        "Dec 7 SAN @ MAY: SAN lineup/SP from 12/7 daily schedule (D. Rodriguez). "
        "MAY lineup/pen from Dec 7 Excel Roster tab (MON): Castro RF, Diaz SS, Rios DH, Arocho 2B; "
        "SP Goddard; Ausua/L. Ramos/Bentz scratched; pen Quinones–Flynn. Exhibition off."
    )
    jo = d.setdefault("jersey_overrides", {})
    for rid in MAY_RELEASED_IDS:
        jo.pop(str(rid), None)
    for i, j in MAY_JERSEYS.items():
        jo[str(i)] = j
    d["positioning"]["lineups"]["SAN"] = SAN_NAMES
    d["positioning"]["lineups"]["MAY"] = MAY_NAMES
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-07",
        "source": "Dec 7 SAN schedule PDF + MAY Excel Roster tab",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 7 SAN @ MAY published — SAN lineup from 12/7 schedule (SP D. Rodriguez). "
        "MAY batting order from Excel Roster tab: Castro, Lugo, Diaz, E. Rivera, Disla, Rios, Ross, "
        "Mora, Arocho. SP Goddard; pen Quinones/Stofel/Reyes/Kelly/Manzano/Francisco/Vega/Flynn "
        "(Ausua/L. Ramos/Bentz scratched)."
    )
    ra["added"] = [{"team": "MAY", **a} for a in MAY_ACTIVATED]
    ra["removed"] = [{"team": "MAY", **r} for r in MAY_RELEASED]
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)


def pos_cells(name: str, team: str, pts: list[dict], bats: str | None, force_default: bool = False):
    of_map, inf_map = {}, {}
    if force_default or not pts:
        for hand in ("L", "R"):
            for count in fp.OF_COUNTS:
                for pos in fp.OF_POS:
                    of_map[fp.of_key(team, name, pos, count, hand)] = "STRAIGHT"
            for pos in fp.INF_POS:
                for sit in fp.INF_SITS:
                    code = (
                        "H"
                        if (sit == "DP" and pos == "3B")
                        else "BAG"
                        if (sit == "DP" and pos == "1B")
                        else "N"
                    )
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
                inf_map[fp.inf_key(team, name, pos, sit, hand)] = (
                    fp.inf_code_for(use, pos, sit, bh, dp) or "N"
                )
    return of_map, inf_map


def positioning() -> None:
    pos = load("positioning_v2.json")
    adv = {
        (h["team"], h["name"]): h
        for h in load("advance_opposing_hitters.json")["hitters"]
    }
    spray_doc = load("pregame_spray_charts.json")

    def spray_pts(name: str) -> list[dict]:
        ent = spray_doc.get(name) or spray_doc.get(name.replace("Navarreto", "Navaretto"))
        return (ent or {}).get("points") or []

    for nm in ("Roy Morales",):
        k = fp.norm_name(nm)
        src_of = {kk: v for kk, v in pos["of"].items() if kk.startswith(f"SAN|{k}|")}
        src_inf = {kk: v for kk, v in pos["inf"].items() if kk.startswith(f"SAN|{k}|")}
        pos["of"].update({kk.replace("SAN|", "MAY|", 1): v for kk, v in src_of.items()})
        pos["inf"].update({kk.replace("SAN|", "MAY|", 1): v for kk, v in src_inf.items()})
        h = pos["hands"].get(f"SAN|{k}")
        if h:
            pos["hands"][f"MAY|{k}"] = h

    for nm, team in [(n, "SAN") for n in SAN_NAMES] + [(n, "MAY") for n in MAY_NAMES]:
        key = f"{team}|{fp.norm_name(nm)}"
        if any(k.startswith(f"{key}|") for k in pos["of"]):
            continue
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos["hands"].get(key)
        of_map, inf_map = pos_cells(nm, team, pts, bats)
        pos["of"].update(of_map)
        pos["inf"].update(inf_map)
        if bats:
            pos["hands"][key] = bats

    pad = lambda names: names + [""] * (15 - len(names))
    pos["lineups"]["SAN"] = pad(SAN_NAMES)
    pos["lineups"]["MAY"] = pad(MAY_NAMES)
    pos["updated"] = NOW
    pos["meta"]["dec7_publish"] = {
        "updated": NOW,
        "note": "Dec 7 SAN@MAY lineups; spray-seeded cells for any missing hitters",
        "san_order": SAN_NAMES,
        "may_order": MAY_NAMES,
    }
    dump("positioning_v2.json", pos)


def sync_card_jerseys() -> None:
    fixes = {670908: "48", 837223: "52", 668776: "56", -198603702: "69"}
    path = DATA / "pregame_card_stats.json"
    card = json.loads(path.read_text())
    kept = []
    for p in card.get("players") or []:
        pid = p.get("id")
        if pid in MAY_RELEASED_IDS:
            continue
        if pid in fixes:
            p["jersey"] = fixes[pid]
        kept.append(p)
    card["players"] = kept
    have = {p.get("id") for p in kept}
    if -198603702 not in have:
        raise SystemExit("Shadai Colon (-198603702) missing from pregame_card_stats — add before publish")
    for p in kept:
        if p.get("id") == -198603702:
            p["team"] = "MAY"
            p["jersey"] = "69"
            p["role"] = "P"
            p["roster_pos"] = p.get("roster_pos") or "P"
    for p in kept:
        if p.get("id") == 668776:
            p["team"] = "MAY"
            p["jersey"] = "56"
    for p in kept:
        if p.get("id") == 687879:
            p["team"] = "MAY"
            p["jersey"] = "51"
            p["roster_status"] = "Active"
    card["generated"] = NOW
    path.write_text(json.dumps(card, ensure_ascii=False) + "\n")


def ensure_may_bentz_advance() -> None:
    adv = load("advance_opposing_pitchers.json")
    pitchers = adv.get("pitchers") or []
    if any((p.get("player_id") or p.get("mlb_id")) == 694547 for p in pitchers):
        return
    ar = None
    for p in (load("pregame_pitcher_arsenals.json").get("pitchers") or []):
        if p.get("player_id") == 694547:
            ar = p
            break
    stub = {
        "name": "Sebastian Bentz",
        "team": "MAY",
        "throws": (ar or {}).get("throws") or "L",
        "mlb_id": 694547,
        "player_id": 694547,
        "synergy_id": (ar or {}).get("synergy_id"),
        "pitches": sum(int(x.get("pitches") or 0) for x in (ar or {}).get("arsenal") or []),
        "arsenal": (ar or {}).get("arsenal") or [],
        "platoon": (ar or {}).get("platoon") or {},
        "count_mix": {},
        "summer_line": None,
        "note": "Dec 7 MAY — activated for game pen",
    }
    pitchers.append(stub)
    adv["pitchers"] = pitchers
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)


def rebuild_one_page() -> None:
    import build_ligapr_daily as ligapr  # noqa: E402

    one = ligapr.build_pitcher_one_page()
    dump("pitcher_one_page.json", one)
    gate.gate_one_page({"one_page_gate": {}})


def main() -> None:
    sync_official_active()
    sync_card_jerseys()
    publish_state()
    positioning()
    ensure_may_bentz_advance()
    rebuild_one_page()
    av = bump_asset_v()
    ids = [p["id"] for p in MAY_OFFICIAL_PITCHERS]
    print("MAY_OFFICIAL_PITCHER_IDS", ids)
    print("ASSET_V", av)


if __name__ == "__main__":
    main()