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

# MAY Dec 7 active arms (#45 → Yariel Rodriguez mlb 684320; Flynn not on pregame cards)
MAY_SP = 680725
MAY_PEN_IDS = [
    680725,
    687879,
    814477,
    681938,
    672795,
    670908,
    692350,
    687956,
    837223,
    684320,
]
MAY_OFFICIAL_PITCHERS = [
    {"id": 680725, "name": "Jackson Goddard", "jersey": "63", "throws": "R"},
    {"id": 687879, "name": "Luis Quiñones", "jersey": "51", "throws": "R"},
    {"id": 814477, "name": "Luke Stofel", "jersey": "64", "throws": "R"},
    {"id": 681938, "name": "Angel Reyes", "jersey": "34", "throws": "R"},
    {"id": 672795, "name": "Samuel Reyes", "jersey": "75", "throws": ""},
    {"id": 670908, "name": "Rafael Kelly", "jersey": "48", "throws": ""},
    {"id": 692350, "name": "Mikell Manzano", "jersey": "72", "throws": "R"},
    {"id": 687956, "name": "Carlos Francisco", "jersey": "66", "throws": "R"},
    {"id": 837223, "name": "Lucas Vega", "jersey": "52", "throws": "R"},
    {"id": 684320, "name": "Yariel Rodriguez", "jersey": "45", "throws": "R"},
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
MAY_BENCH = [703742, -402331610, 666128, 543611, 669909]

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
    687879: "51",
    814477: "64",
    681938: "34",
    672795: "75",
    670908: "48",
    692350: "72",
    687956: "66",
    837223: "52",
    684320: "45",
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
        "Dec 7 2026 MAY game roster (Excel Roster tab): 10 active arms only — "
        "Goddard SP + Quinones, Stofel, A. Reyes, S. Reyes, Kelly, Manzano, "
        "Francisco, Vega, Rodriguez (#45). Ausua, L. Ramos, Bentz scratched."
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
        "pen": [i for i in MAY_PEN_IDS if i != MAY_SP],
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
        "Dec 7 MAY game roster: pitchers Ausua, L. Ramos, Bentz unavailable. "
        "Hitters Castro, Isan Diaz, Rios scratched — lineup fills RF/SS/DH from bench "
        "(Y. Rivera, R. Morales, Merced). Exhibition off."
    )
    jo = d.setdefault("jersey_overrides", {})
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
        "Dec 7 SAN @ MAY — MAY game roster synced. SP Goddard; pen 9 (no Ausua/Ramos/Bentz). "
        "MAY lineup: Castro/Diaz/Rios out; Y. Rivera, R. Morales, Merced in. "
        "SAN unchanged."
    )
    ra["added"] = []
    ra["removed"] = [
        {"team": "MAY", "name": "Miguel Ausua", "id": 682118},
        {"team": "MAY", "name": "Luis Ramos", "id": 624401},
        {"team": "MAY", "name": "Sebastian Bentz", "id": 694547},
    ]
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


def gate_one_page() -> None:
    gate.gate_one_page({"one_page_gate": {}})


def main() -> None:
    sync_official_active()
    publish_state()
    positioning()
    gate_one_page()
    av = bump_asset_v()
    print("ASSET_V", av)


if __name__ == "__main__":
    main()