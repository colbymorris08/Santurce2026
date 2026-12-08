#!/usr/bin/env python3
"""Publish Dec 8 2026 PON @ SAN game-day state from official lineup PDF + Ponce card image.

SAN: Cangrejeros 2026-12-08 Daily Schedule PDF (Lineup vs Ponce 12-8-26).
PON: Official batting-order card 2026-12-08 (image + roster ids).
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
    (605346, "9"),
    (640459, "DH"),
    (691002, "5"),
    (681023, "7"),
    (571685, "3"),
    (643418, "4"),
    (641561, "8"),
    (543877, "2"),
]
SAN_SP = 444354
SAN_STRATEGY_PEN_EXCLUDE = {605446, 543071, 673933}
SAN_GAME_PEN_IDS = [
    572363,
    803596,
    691907,
    688965,
    800514,
    553968,
    -286366361,
    687560,
]
SAN_BENCH = [
    518542,
    592656,
    623205,
    829166,
    -533438595,
    -108026908,
]

PON_LINEUP = [
    (702501, "8"),
    (689456, "DH"),
    (681868, "9"),
    (701360, "7"),
    (621044, "4"),
    (703804, "3"),
    (667576, "5"),
    (686766, "2"),
    (686958, "6"),
]
PON_SP = -173172553
PON_GAME_PEN_IDS = [
    676435,
    806586,
    592222,
    -886598351,
    806713,
    801018,
    -560516092,
    692937,
    687817,
    678013,
    656389,
    -172871700,
    -346674215,
]
PON_BENCH = [
    695467,
    676560,
    656896,
    700083,
    702596,
    703638,
    664757,
]

SAN_NAMES = [
    "Edwin Arroyo",
    "Jack Lopez",
    "Brian Navarreto",
    "Yohandy Morales",
    "Brian Rey",
    "Anthony Garcia",
    "Shed Long",
    "Johneswy Fargas",
    "Christian Vazquez",
]
PON_NAMES = [
    "Eli Serrano",
    "Austin Murr",
    "Ezequiel Pagan",
    "Chris Arroyo",
    "Jesmuel Valentin",
    "Romeo Sanabria",
    "Kevin Santa",
    "William Simoneit",
    "Jose Torres",
]

JERSEY_OVERRIDES = {
    -365874407: "18",
    444354: "37",
    -173172553: "43",
    703804: "38",
    686766: "33",
    686958: "0",
    543877: "0",
    641561: "16",
    640459: "66",
    691002: "81",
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


def publish_state() -> None:
    d = load("game_day_state.json")
    s = d["strategy"]
    s["exhibition"] = False
    s.pop("home_team", None)
    s.pop("away_team", None)
    s["opponent"] = "PON"
    s["santurceHome"] = True
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_GAME_PEN_IDS),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["PON"] = {
        "sp": PON_SP,
        "pen": list(PON_GAME_PEN_IDS),
        "lineup": [{"id": i, "pos": p} for i, p in PON_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in PON_BENCH],
    }

    d["updated"] = NOW
    d["label"] = "2026-12-08 PON @ SAN"
    d["date_key"] = "2026-12-08"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-08 official batting-order PDF + "
        "Leones de Ponce 2026-12-08 lineup card (Yokogawa SP). SAN home per lbprc_2026_27_schedule."
    )
    d["note"] = (
        "Dec 8 PON @ SAN: SAN lineup/SP Thompson from 12/8 PDF; PON lineup/SP Yokogawa from official card. "
        "Pens from available arms on both sheets (excluding SPs). Exhibition off."
    )
    jo = d.setdefault("jersey_overrides", {})
    for rid, j in JERSEY_OVERRIDES.items():
        jo[str(rid)] = j
    d["positioning"]["lineups"]["SAN"] = SAN_NAMES
    d["positioning"]["lineups"]["PON"] = PON_NAMES
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-08",
        "source": "Dec 8 SAN PDF + PON lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 8 PON @ SAN published — SAN lineup from 12/8 PDF (SP Thompson #37). "
        "PON from official card: Serrano–Torres, SP Yokogawa; pen Cortijo–Quinones per available list."
    )
    ra["added"] = []
    ra["removed"] = []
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

    for nm, team in [(n, "SAN") for n in SAN_NAMES] + [(n, "PON") for n in PON_NAMES]:
        key = f"{team}|{fp.norm_name(nm)}"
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
    pos["lineups"]["PON"] = pad(PON_NAMES)
    pos["updated"] = NOW
    pos["meta"]["dec8_publish"] = {
        "updated": NOW,
        "note": (
            "Dec 8 PON@SAN lineups; spray-seeded cells. GB hole 3-4 not elevated vs LBPRC pool "
            "(runs/dec8_gb_hole_analysis.json) — no global shift threshold change."
        ),
        "san_order": SAN_NAMES,
        "pon_order": PON_NAMES,
    }
    dump("positioning_v2.json", pos)


def rebuild_one_page() -> None:
    import build_ligapr_daily as ligapr  # noqa: E402

    one = ligapr.build_pitcher_one_page()
    dump("pitcher_one_page.json", one)
    gate.gate_one_page({"one_page_gate": {}})


def main() -> None:
    publish_state()
    positioning()
    rebuild_one_page()
    av = bump_asset_v()
    print("ASSET_V", av)


if __name__ == "__main__":
    main()