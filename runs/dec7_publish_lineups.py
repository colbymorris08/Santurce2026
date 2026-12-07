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
    (-365874407, "4"),
    (671218, "DH"),
    (691002, "3"),
    (640459, "2"),
    (592656, "9"),
    (681023, "7"),
    (643418, "6"),
    (571685, "8"),
    (605346, "5"),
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
    694547,
    -198603702,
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

# Castro / Diaz / Rios scratched; bench fill RF/SS/DH
MAY_LINEUP = [
    (592680, "9"),
    (683090, "8"),
    (641896, "6"),
    (656896, "5"),
    (815697, "3"),
    (680107, "DH"),
    (676566, "2"),
    (-1082299000, "7"),
    (671080, "4"),
]
MAY_BENCH = [703742, -402331610, 666128, 668776, 669909]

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
    "Yadiel Rivera",
    "Matthew Lugo",
    "Roy Morales",
    "Emmanuel Rivera",
    "Arturo Disla",
    "Roberto Merced",
    "Shawn Ross",
    "Edison Mora",
    "Jeremy Arocho",
]

MAY_JERSEYS = {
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
        "Dec 7 MAY game roster: released Martinez, Nieves, Yariel Rodriguez; "
        "activated Colon (pen), Bentz (pen), Flynn (pen), Devin Ortiz (bench #56). "
        "Ausua, L. Ramos still unavailable. Hitters Castro, Isan Diaz, Rios scratched — "
        "bench fills RF/SS/DH (Y. Rivera, R. Morales, Merced). Exhibition off."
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
        "Dec 7 SAN @ MAY — MAY released Martinez, Nieves, Yariel Rodriguez; "
        "activated Colon, Devin Ortiz, Bentz, Flynn. Game pen includes Bentz/Colon/Flynn; "
        "Ausua/L. Ramos still out. Castro/Diaz/Rios scratched (Y. Rivera, R. Morales, Merced). "
        "SAN unchanged."
    )
    ra["added"] = [{"team": "MAY", **a} for a in MAY_ACTIVATED]
    ra["removed"] = [{"team": "MAY", **r} for r in MAY_RELEASED]
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)


def positioning() -> None:
    pos = load("positioning_v2.json")
    pad = lambda names: names + [""] * (15 - len(names))
    pos["lineups"]["SAN"] = pad(SAN_NAMES)
    pos["lineups"]["MAY"] = pad(MAY_NAMES)
    pos["updated"] = NOW
    pos["meta"]["dec7_publish"] = {
        "updated": NOW,
        "note": "Dec 7 MAY roster scratches applied; positioning cells reused from spray seeds",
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