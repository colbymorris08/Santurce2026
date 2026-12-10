#!/usr/bin/env python3
"""Publish official Dec 10 2026 SJU lineup card for SAN @ SJU.

Keeps SAN lineup, bench, SP (Bryant Salgado), and bullpen untouched.
Updates:
  - data/game_day_state.json: SJU 1-9 lineup, 5 bench, SP Ryder Ryan (656924),
    15 bullpen in exact card order, jersey overrides (#42 Ralph Garza Jr., etc.),
    and positioning.lineups.SJU.
  - data/pregame_card_stats.json: link Robbie/Roberto Enriquez -> MLBAM 690702
    with Synergy summary stats, fill missing bats (R/L) per official card, and
    hydrate Santino Rosso summary stats from Synergy.
  - data/advance_opposing_hitters.json: set missing/card bats for SJU hitters
    and order SJU hitters in exact 1-9 + 5 bench game-day order.
  - data/positioning_v2.json: update SJU lineup (1-9 + 5 bench) and spray-derived
    INF/OF positioning cells for all 14 SJU hitters.
  - pregame.html: bump ASSET_V (san427 -> san428).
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

# Official SJU Dec 10, 2026 Starting Lineup (1-9)
SJU_LINEUP = [
    (694942, "4"),      # 1. Matt McDermott (#36, 2B, R)
    (806128, "6"),      # 2. Antonio Jimenez (#61, SS, R)
    (690702, "8"),      # 3. Robbie/Roberto Enriquez (#27, CF, L)
    (624577, "7"),      # 4. Yasiel Puig (#66, LF, R)
    (-413913713, "3"),  # 5. Manny Garcia (#69, 1B, R)
    (689909, "9"),      # 6. Jadiel Sanchez (#20, RF, S)
    (670232, "DH"),     # 7. Ramon Rodriguez (#24, DH, R)
    (592629, "2"),      # 8. Roberto Pena (#34, C, R)
    (-376631912, "5"),  # 9. Santino Rosso (#4, 3B, L)
]

# Official SJU SP
SJU_SP = 656924  # Ryder Ryan (#54, RHP)

# Official SJU Bench (5)
SJU_BENCH = [
    571681,  # 11. Reymond Fuentes (#17, OF, L)
    670582,  # 12. Yariel Gonzalez (#5, INF, S)
    801346,  # 13. Luis Hernandez (#63, C, R)
    666206,  # 14. Delvin Perez (#1, INF, R)
    695538,  # 15. Randal Diaz (#8, INF/C, R)
]

# Official SJU Bullpen on Lineup Card (15, exact order)
SJU_PEN = [
    543803,      # Giovanni Soto (#67, LHP)
    621343,      # Matt Tenuta (#55, LHP)
    -670692245,  # Haruse Narita (#92, RHP)
    -426239217,  # Leonardo Rodriguez (#0, RHP)
    621248,      # Ralph Garza Jr. (#42, RHP)
    687107,      # Andrew Peters (#14, RHP)
    572077,      # Raul Rivera (#45, RHP)
    671045,      # Ivan Houellemont (#56, RHP)
    692808,      # Jose Cruz (#58, RHP)
    703211,      # Ruben Ramirez (#52, RHP)
    695064,      # Agnel Miranda (#22, RHP)
    693546,      # Ryan Velazquez (#75, RHP)
    -579003596,  # Anthony Borrero (#53, RHP)
    681344,      # Matthew Rivera (#95, RHP)
    676219,      # Jerryell Rivera (#70, LHP)
]

# Canonical advance/positioning names in exact 1-9 + 5 bench order
SJU_STARTER_NAMES = [
    "Matt McDermott",
    "Antonio Jimenez",
    "Roberto Enriquez",
    "Yasiel Puig",
    "Manny Garcia",
    "Jadiel Sanchez",
    "Ramon Rodriguez",
    "Roberto Pena",
    "Santino Rosso",
]
SJU_BENCH_NAMES = [
    "Reymond Fuentes",
    "Yariel Gonzalez",
    "Luis Hernandez",
    "Delvin Perez",
    "Randal Diaz",
]
SJU_ALL_14_NAMES = SJU_STARTER_NAMES + SJU_BENCH_NAMES

# Official card handedness for all 14 SJU hitters
SJU_BATS = {
    "Matt McDermott": "R",
    "Antonio Jimenez": "R",
    "Roberto Enriquez": "L",
    "Robbie Enriquez": "L",
    "Yasiel Puig": "R",
    "Manny Garcia": "R",
    "Jadiel Sanchez": "S",
    "Ramon Rodriguez": "R",
    "Roberto Pena": "R",
    "Santino Rosso": "L",
    "Reymond Fuentes": "L",
    "Yariel Gonzalez": "S",
    "Luis Hernandez": "R",
    "Delvin Perez": "R",
    "Randal Diaz": "R",
}

# Jersey overrides to ensure exact match with Dec 10 official card
SJU_JERSEY_OVERRIDES = {
    694942: "36",      # Matt McDermott
    806128: "61",      # Antonio Jimenez
    690702: "27",      # Robbie/Roberto Enriquez
    624577: "66",      # Yasiel Puig
    -413913713: "69",  # Manny Garcia
    689909: "20",      # Jadiel Sanchez
    670232: "24",      # Ramon Rodriguez
    592629: "34",      # Roberto Pena
    -376631912: "4",   # Santino Rosso
    656924: "54",      # Ryder Ryan
    571681: "17",      # Reymond Fuentes
    670582: "5",       # Yariel Gonzalez
    801346: "63",      # Luis Hernandez
    666206: "1",       # Delvin Perez
    695538: "8",       # Randal Diaz
    543803: "67",      # Giovanni Soto
    621343: "55",      # Matt Tenuta
    -670692245: "92",  # Haruse Narita
    -426239217: "0",   # Leonardo Rodriguez
    621248: "42",      # Ralph Garza Jr. (#42 on card)
    687107: "14",      # Andrew Peters
    572077: "45",      # Raul Rivera
    671045: "56",      # Ivan Houellemont
    692808: "58",      # Jose Cruz
    703211: "52",      # Ruben Ramirez
    695064: "22",      # Agnel Miranda
    693546: "75",      # Ryan Velazquez
    -579003596: "53",  # Anthony Borrero
    681344: "95",      # Matthew Rivera
    676219: "70",      # Jerryell Rivera
}


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    if compact:
        (DATA / name).write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        (DATA / name).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def update_advance_and_card_stats() -> None:
    adv = load("advance_opposing_hitters.json")
    pcs = load("pregame_card_stats.json")

    adv_sju_by_name = {
        h["name"]: h for h in adv.get("hitters", []) if h.get("team") == "SJU"
    }

    # 1. Update bats in advance_opposing_hitters.json & reorder SJU hitters
    for h in adv.get("hitters", []):
        if h.get("team") == "SJU" and h.get("name") in SJU_BATS:
            h["bats"] = SJU_BATS[h["name"]]

    rank = {nm: i for i, nm in enumerate(SJU_ALL_14_NAMES)}
    sju_hitters = [h for h in adv.get("hitters", []) if h.get("team") == "SJU"]
    other_hitters = [h for h in adv.get("hitters", []) if h.get("team") != "SJU"]
    sju_hitters.sort(key=lambda h: (rank.get(h.get("name"), 999), h.get("name", "")))
    adv["hitters"] = other_hitters + sju_hitters
    dump("advance_opposing_hitters.json", adv, compact=True)

    # 2. Update pregame_card_stats.json for SJU hitters + Ralph Garza Jr. jersey
    for p in pcs.get("players", []):
        if p.get("team") != "SJU":
            continue
        nm = p.get("name")
        # Link Robbie Enriquez (-3935985344) -> MLBAM 690702 so Strategy Card,
        # Hitter Advance, and INF/OF Positioning all resolve cleanly.
        if p.get("id") == -3935985344 or nm == "Robbie Enriquez":
            p["id"] = 690702
            p["bats"] = "L"
            p["jersey"] = "27"
            h_adv = adv_sju_by_name.get("Roberto Enriquez") or {}
            ov = h_adv.get("overall") or {}
            hi = p.get("hitter") or {}
            if not hi.get("pa") and ov.get("pa"):
                ab = ov.get("ab") or 0
                hits = ov.get("h") or 0
                hi["pa"] = int(ov["pa"])
                if ab:
                    hi["avg"] = round(hits / ab, 3)
                if ov.get("ops") is not None:
                    hi["ops"] = ov["ops"]
                if ov.get("gb_pct") is not None:
                    hi["gb"] = ov["gb_pct"]
                if ov.get("whiff_pct") is not None:
                    hi["wh"] = ov["whiff_pct"]
                hi["in_synergy"] = True
                hi["src"] = "Synergy"
                p["hitter"] = hi
        elif nm == "Santino Rosso":
            p["bats"] = "L"
            h_adv = adv_sju_by_name.get("Santino Rosso") or {}
            ov = h_adv.get("overall") or {}
            hi = p.get("hitter") or {}
            if not hi.get("pa") and ov.get("pa"):
                ab = ov.get("ab") or 0
                hits = ov.get("h") or 0
                hi["pa"] = int(ov["pa"])
                if ab:
                    hi["avg"] = round(hits / ab, 3)
                if ov.get("ops") is not None:
                    hi["ops"] = ov["ops"]
                if ov.get("gb_pct") is not None:
                    hi["gb"] = ov["gb_pct"]
                if ov.get("whiff_pct") is not None:
                    hi["wh"] = ov["whiff_pct"]
                hi["in_synergy"] = True
                hi["src"] = "Synergy"
                p["hitter"] = hi
        elif nm in SJU_BATS:
            p["bats"] = SJU_BATS[nm]
        if p.get("id") == 621248:
            p["jersey"] = "42"

    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs, compact=False)


def update_game_day_state() -> None:
    d = load("game_day_state.json")
    s = d["strategy"]
    s["exhibition"] = False
    s["opponent"] = "SJU"
    s["santurceHome"] = False
    s["updated"] = NOW

    # Keep SAN completely untouched; update SJU to official Dec 10 card
    s["teams"]["SJU"] = {
        "sp": SJU_SP,
        "pen": list(SJU_PEN),
        "lineup": [{"id": pid, "pos": pos} for pid, pos in SJU_LINEUP],
        "bench": [{"id": pid, "pos": ""} for pid in SJU_BENCH],
    }

    d["updated"] = NOW
    d["label"] = "2026-12-10 SAN @ SJU"
    d["date_key"] = "2026-12-10"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-10 official Schedule PDF (SP Bryant Salgado) + "
        "Senadores de San Juan 2026-12-10 official lineup card (SP Ryder Ryan #54, 1-9 lineup, 5 bench, 15 bullpen). "
        "SAN away at San Juan (Hiram Bithorn)."
    )
    d["note"] = (
        "Dec 10 SAN @ SJU: SAN lineup/SP Salgado from 12/10 PDF; SJU official lineup card "
        "(McDermott-Rosso, SP Ryder Ryan #54, 5 bench, 15 pen). Strategy order syncs Hitter Advance & INF/OF positioning."
    )

    jo = d.setdefault("jersey_overrides", {})
    for pid, num in SJU_JERSEY_OVERRIDES.items():
        jo[str(pid)] = num

    d.setdefault("positioning", {}).setdefault("lineups", {})["SJU"] = list(SJU_ALL_14_NAMES)
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-10",
        "source": "Dec 10 SAN PDF + official SJU Dec 10 lineup card (SP Ryder Ryan)",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 10 SAN @ SJU published — SAN lineup from 12/10 PDF (SP Bryant Salgado); "
        "SJU official lineup card: McDermott–Rosso, SP Ryder Ryan (#54), 5 bench, 15 pen."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)


def pos_cells(name: str, team: str, pts: list[dict], bats: str | None):
    of_map, inf_map = {}, {}
    if not pts:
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


def update_positioning() -> None:
    pos = load("positioning_v2.json")
    adv = {
        (h["team"], h["name"]): h
        for h in load("advance_opposing_hitters.json")["hitters"]
    }
    spray_doc = load("pregame_spray_charts.json")

    def spray_pts(name: str) -> list[dict]:
        ent = spray_doc.get(name)
        return (ent or {}).get("points") or []

    team = "SJU"
    summary = []
    for nm in SJU_ALL_14_NAMES:
        key = f"{team}|{fp.norm_name(nm)}"
        h = adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = SJU_BATS.get(nm) or h.get("bats") or pos["hands"].get(key)
        of_map, inf_map = pos_cells(nm, team, pts, bats)
        pos["of"].update(of_map)
        pos["inf"].update(inf_map)
        if bats:
            pos["hands"][key] = bats
        # Also seed alias for Robbie Enriquez -> Roberto Enriquez so both spellings resolve
        if nm == "Roberto Enriquez":
            of_alias, inf_alias = pos_cells("Robbie Enriquez", team, pts, bats)
            pos["of"].update(of_alias)
            pos["inf"].update(inf_alias)
            pos["hands"][f"{team}|{fp.norm_name('Robbie Enriquez')}"] = bats
        non_straight = sum(1 for v in of_map.values() if v != "STRAIGHT")
        non_default_inf = sum(
            1 for k, v in inf_map.items()
            if not (v == "N" or ("|3B|DP|" in k and v == "H") or ("|1B|DP|" in k and v == "BAG"))
        )
        summary.append((nm, bats, len(pts), non_straight, non_default_inf))

    pad = lambda names: names + [""] * max(0, 15 - len(names))
    pos["lineups"]["SJU"] = pad(SJU_ALL_14_NAMES)
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec10_sju_publish"] = {
        "updated": NOW,
        "note": "Dec 10 SAN@SJU official SJU lineup (1-9 + 5 bench); spray-derived INF/OF positioning cells.",
        "sju_order": SJU_ALL_14_NAMES,
    }
    dump("positioning_v2.json", pos)

    print("=== SJU Positioning Summary (14 hitters) ===")
    for nm, bats, npts, n_of, n_inf in summary:
        print(f"  {nm:20s} bats={bats} spray_pts={npts:3d} non_straight_OF={n_of:2d}/12 shaded_INF={n_inf:2d}/24")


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
    return f"{old} -> {new}"


def main() -> None:
    update_advance_and_card_stats()
    update_game_day_state()
    update_positioning()
    av = bump_asset_v()
    print("ASSET_V:", av)


if __name__ == "__main__":
    main()
