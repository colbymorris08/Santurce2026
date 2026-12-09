#!/usr/bin/env python3
"""Publish Dec 9 2026 SAN @ PON game-day state from official lineup PDF + Ponce card image.

SAN: Cangrejeros 2026-12-09 Daily Schedule PDF (Schedule vs Ponce 12-9-26).
PON: Official batting-order card 2026-12-09 (image + roster ids).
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
    (-365874407, "6"),   # Edwin Arroyo SS
    (691002, "5"),       # Yohandy Morales 3B
    (681023, "7"),       # Brian Rey LF
    (592656, "9"),       # Henry Ramos RF
    (-108026908, "3"),   # Juan Cruz 1B
    (605346, "4"),       # Jack Lopez 2B
    (518542, "2"),       # Juan Centeno C
    (623205, "8"),       # Andrew Velazquez CF
    (691907, "DH"),      # Tsung Che Cheng DH
]
SAN_SP = 700842  # Eduardo Rivera
SAN_GAME_PEN_IDS = [
    572363,      # Bryan Escanio 34
    688965,      # Francisco Mateo 60
    553968,      # Endrys Briceno 51
    531565,      # Miguel Mejia 47
    803596,      # Rafael Sanchez 43
    800514,      # Carlos Espinosa 71
    -286366361,  # Michael Martinez 35
    687560,      # Bryant Salgado 68
    572383,      # Brian Moran 78
    681154,      # Keylan Killgore 59
    684841,      # Ryan Munoz 75
    815048,      # Josh Trentadue 62
    543071,      # Luis Leroy Cruz 55
]
SAN_BENCH = [
    640459,   # Brian Navaretto
    543877,   # Christian Vazquez
    643418,   # Shed Long
    571685,   # Anthony Garcia
    829166,   # Yamvier Carrero
    641561,   # Johneswy Fargas
]

PON_LINEUP = [
    (702501, "7"),   # Eli Serrano LF
    (700083, "8"),   # John Bay CF
    (689456, "DH"),  # Austin Murr DH
    (681868, "9"),   # Ezequiel Pagan RF
    (621044, "4"),   # Jesmuel Valentin 2B
    (703804, "3"),   # Romeo Sanabria 1B
    (686766, "2"),   # William Simoneit C
    (667576, "5"),   # Kevin Santa 3B
    (686958, "6"),   # Jose Torres SS
]
PON_SP = 642834  # Jonathan Bermudez (L, #41)
PON_GAME_PEN_IDS = [
    -346674215,  # Hector Quinones 29
    687817,      # Andrew Marrero 63
    678013,      # Lenny Torres 45
    676435,      # Harold Cortijo 35
    806586,      # Eric Garcia 53
    806713,      # Nick Trabacchi 40
    -560516092,  # Conner Floyd 60
    -886598351,  # Junior Cerda 65
    656389,      # Sydney Duprey 70 (L)
    692937,      # Julio Torres 50 (L)
    592222,      # Alex Claudio 58 (L)
    801018,      # Omar Melendez 47 (L)
]
PON_BENCH = [
    701360,   # Chris Arroyo 10
    676560,   # Hemmanuel Rosario 31
    656896,   # Emmanuel Rivera 9
    702596,   # Yeniel Laboy 5
    703638,   # Jankel Ortiz 13
    664757,   # Aldemar Burgos 16
    695467,   # Juan Montero 8
]

SAN_NAMES = [
    "Edwin Arroyo",
    "Yohandy Morales",
    "Brian Rey",
    "Henry Ramos",
    "Juan Cruz",
    "Jack Lopez",
    "Juan Centeno",
    "Andrew Velazquez",
    "Tsung Che Cheng",
]
PON_NAMES = [
    "Eli Serrano",
    "John Bay",
    "Austin Murr",
    "Ezequiel Pagan",
    "Jesmuel Valentin",
    "Romeo Sanabria",
    "William Simoneit",
    "Kevin Santa",
    "Jose Torres",
]

JERSEY_OVERRIDES = {
    -365874407: "18",
    700842: "99",
    642834: "41",
    700083: "44",
    703804: "38",
    686766: "33",
    686958: "0",
    691002: "81",
    691907: "58",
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
    s["santurceHome"] = False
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
    d["label"] = "2026-12-09 SAN @ PON"
    d["date_key"] = "2026-12-09"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-09 official Schedule PDF (SP Eduardo Rivera) + "
        "Leones de Ponce 2026-12-09 official lineup card (SP Jonathan Bermudez). SAN away at Ponce."
    )
    d["note"] = (
        "Dec 9 SAN @ PON: SAN lineup/SP Rivera from 12/9 PDF; PON lineup/SP Bermudez from official card. "
        "Strategy order syncs spray, INF/OF positioning, and hitter/pitcher advance."
    )
    jo = d.setdefault("jersey_overrides", {})
    for rid, j in JERSEY_OVERRIDES.items():
        jo[str(rid)] = j
    d["positioning"]["lineups"]["SAN"] = SAN_NAMES
    d["positioning"]["lineups"]["PON"] = PON_NAMES
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-09",
        "source": "Dec 9 SAN PDF + PON lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 9 SAN @ PON published — SAN lineup from 12/9 PDF (SP Eduardo Rivera). "
        "PON from official card: Serrano–Torres, SP Jonathan Bermudez (#41)."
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
    pos["meta"]["dec9_publish"] = {
        "updated": NOW,
        "note": "Dec 9 SAN@PON lineups; spray-seeded INF/OF positioning cells.",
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
