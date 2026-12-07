#!/usr/bin/env python3
"""Publish Dec 7 2026 SAN @ MAY game-day state from official schedule + lineup card.

SAN lineup/SP/pen: Cangrejeros 2026-12-07 Daily Schedule PDF.
MAY lineup/SP: Indios lineup card (GAME LINE UP, J. Goddard P).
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

# Strategy card position codes match prior Dec 3 SAN @ MAY publish (not raw MLB 1–9).
SAN_LINEUP = [
    (-365874407, "4"),   # Edwin Arroyo SS
    (671218, "DH"),      # Heliot Ramos DH
    (691002, "3"),       # Yohandy Morales 3B
    (640459, "2"),       # Brian Navarreto C
    (592656, "9"),       # Henry Ramos RF
    (681023, "7"),       # Brian Rey LF
    (643418, "6"),       # Shed Long 2B
    (571685, "8"),       # Anthony Garcia 1B
    (605346, "5"),       # Jack Lopez CF
]
SAN_SP = 605446  # Dereck Rodriguez
SAN_BENCH = [
    (543877, ""),    # Christian Vazquez
    (518542, ""),    # Juan Centeno
    (641561, ""),    # Johneswy Fargas
    (623205, ""),    # Andrew Velazquez
    (829166, ""),    # Yamvier Carrero
    (-108026908, ""),  # Juan Cruz
]

MAY_LINEUP = [
    (657538, "9"),       # Ruben Castro RF
    (683090, "8"),       # Matthew Lugo CF
    (656896, "5"),       # Emmanuel Rivera SS
    (656371, "6"),       # Isan Diaz 3B
    (815697, "3"),       # Arturo Disla 1B
    (676566, "8"),       # Shawn Ross (card: CF)
    (621458, "DH"),      # Edwin Rios DH
    (-1082299000, "7"),  # Edison Mora LF
    (671080, "4"),       # Jeremy Arocho 2B
]
MAY_SP = 680725  # Jackson Goddard
MAY_BENCH = [641896, 703742, 669909, 680107, -840209350, 592680, 666128, -402331610]
MAY_PEN = [
    624401, 682118, 605347, 687879, 684320, 687956, 692350, 681938,
    837223, 670908, 683803, 672795, 623485,
]

SAN_NAMES = [
    "Edwin Arroyo", "Heliot Ramos", "Yohandy Morales", "Brian Navarreto",
    "Henry Ramos", "Brian Rey", "Shed Long", "Anthony Garcia", "Jack Lopez",
]
MAY_NAMES = [
    "Ruben Castro", "Matthew Lugo", "Emmanuel Rivera", "Isan Diaz", "Arturo Disla",
    "Shawn Ross", "Edwin Rios", "Edison Mora", "Jeremy Arocho",
]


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


def publish_state() -> None:
    d = load("game_day_state.json")
    off = load("official_active_pitchers.json")
    san_active = [p["id"] for p in off["teams"]["SAN"]]
    san_pen = [i for i in san_active if i != SAN_SP]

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
        "pen": [i for i in MAY_PEN if i != MAY_SP],
        "lineup": [{"id": i, "pos": p} for i, p in MAY_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in MAY_BENCH],
    }

    d["updated"] = NOW
    d["label"] = "2026-12-07 SAN @ MAY"
    d["date_key"] = "2026-12-07"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-07 Daily Schedule (away @ Mayagüez, FP 7:21) + "
        "Indios de Mayagüez lineup card (Sun Dec 7 2026). MAY SP J. Goddard; SAN SP D. Rodriguez."
    )
    d["note"] = (
        "Official Dec. 7 SAN lineup and rotation from daily schedule (opponent starter Goddard on card). "
        "MAY batting order from Indios GAME LINE UP card; Roy Morales (Dec 3 starter) on bench; "
        "Disla 1B, Rios DH. Exhibition off — LBPRC regular season only."
    )
    d["positioning"]["lineups"]["SAN"] = SAN_NAMES
    d["positioning"]["lineups"]["MAY"] = MAY_NAMES
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-07",
        "source": "Dec 7 SAN schedule PDF + MAY lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 7 SAN @ MAY published. SAN SP Dereck Rodriguez; MAY SP Jackson Goddard. "
        "SAN: Heliot Ramos DH, Y. Morales 3B, Shed Long 2B, A. Garcia 1B. "
        "MAY: Disla 1B, Rios DH, Arocho 2B."
    )
    ra["added"] = []
    ra["removed"] = []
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
        "note": "Dec 7 SAN @ MAY lineup names; positioning cells reused from spray seeds",
    }
    dump("positioning_v2.json", pos)


def main() -> None:
    publish_state()
    positioning()
    av = bump_asset_v()
    print("ASSET_V", av)


if __name__ == "__main__":
    main()