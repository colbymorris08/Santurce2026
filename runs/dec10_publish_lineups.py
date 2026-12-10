#!/usr/bin/env python3
"""Publish first half of Dec 10 2026 SAN @ SJU game-day state.

SAN: Cangrejeros 2026-12-10 Daily Schedule PDF (Schedule vs San Juan 12-10-26).
SJU: SP River Ryan (689981) + this week's official active SJU pen (Dec 7 roster);
     existing SJU batting order kept unchanged until official lineup arrives.
"""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))
import fill_positioning_from_spray as fp  # noqa: E402
import nov23_synergy_pdf_fill_and_roster_gate as gate  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

# Exact SAN lineup from Schedule vs San Juan 12-10-26.pdf
SAN_LINEUP = [
    (691907, "6"),       # Tsung Che Cheng SS
    (-365874407, "4"),   # Edwin Arroyo 2B
    (691002, "3"),       # Yohandy Morales 1B
    (592656, "9"),       # Henry Ramos RF
    (643418, "DH"),      # Shed Long DH
    (605346, "7"),       # Jack Lopez LF
    (829166, "5"),       # Yamvier Carrero 3B
    (623205, "8"),       # Andrew Velazquez CF
    (543877, "2"),       # Christian Vazquez C
]
SAN_SP = 687560  # Bryant Salgado (#68, R)
SAN_GAME_PEN_IDS = [
    572363,      # Bryan Escanio 34
    688965,      # Francisco Mateo 60
    553968,      # Endrys Briceno 51
    531565,      # Miguel Mejia 47
    803596,      # Rafael Sanchez 43
    800514,      # Carlos Espinosa 71
    -286366361,  # Michael Martinez 35
    572383,      # Brian Moran 78
    681154,      # Keylan Killgore 59
    684841,      # Ryan Munoz 75
    815048,      # Josh Trentadue 62
    543071,      # Luis Leroy Cruz 55
    681896,      # Anthony Hoopii-Tuionetoa
]
SAN_BENCH = [
    681023,      # Brian Rey 13
    -108026908,  # Juan Cruz 80
    518542,      # Juan Centeno 33
    640459,      # Brian Navaretto 66
    571685,      # Anthony Garcia 44
    641561,      # Johneswy Fargas 16
]

SAN_NAMES = [
    "Tsung Che Cheng",
    "Edwin Arroyo",
    "Yohandy Morales",
    "Henry Ramos",
    "Shed Long",
    "Jack Lopez",
    "Yamvier Carrero",
    "Andrew Velazquez",
    "Christian Vazquez",
]

RIVER_RYAN_ID = 689981
SJU_SP = RIVER_RYAN_ID  # River Ryan (R, MLBAM 689981)
SJU_ACTIVE_PEN_IDS = [
    -579003596,  # Anthony Borrero 53
    692808,      # Jose Cruz 58
    671045,      # Ivan Houellemont 56
    695064,      # Agnel Miranda 22
    458960,      # Jean Ortega 99
    703211,      # Ruben Ramirez 52
    676219,      # Jerryell Rivera 70
    572077,      # Raul Rivera 45
    -426239217,  # Leonardo Rodriguez 0
    -846506108,  # Alexuan Vega 29
    693546,      # Ryan Velazquez 75
    -670692245,  # Haruse Narita 92
    543803,      # Giovanni Soto 67
    681344,      # Matthew Rivera 95
    656924,      # Ryder Ryan 54
    605167,      # Freddie Cabrera 46
    621343,      # Matt Tenuta 55
    621248,      # Ralph Garza Jr. 33
    -405746445,  # Victor Lopez 91
    687107,      # Andrew Peters 14
    665105,      # Cameron Gann 3
]

JERSEY_OVERRIDES = {
    687560: "68",     # Bryant Salgado (SAN #68)
    829166: "28",     # Yamvier Carrero (SAN #28)
    -365874407: "18",
    691002: "81",
    691907: "58",
    543877: "0",
}


def load(n: str):
    return json.loads((DATA / n).read_text())


def dump(n: str, d) -> None:
    (DATA / n).write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")


def ensure_river_ryan() -> None:
    # 1. official_active_pitchers.json
    oap = load("official_active_pitchers.json")
    sju_list = oap.setdefault("teams", {}).setdefault("SJU", [])
    if not any(int(p.get("id") or 0) == RIVER_RYAN_ID for p in sju_list):
        sju_list.insert(
            0,
            {
                "id": RIVER_RYAN_ID,
                "name": "River Ryan",
                "jersey": "",
                "throws": "R",
            },
        )
    oap["updated"] = NOW
    dump("official_active_pitchers.json", oap)

    # 2. pregame_card_stats.json (no invented LBPRC stats)
    pcs = load("pregame_card_stats.json")
    players = pcs.get("players") or []
    if not any(int(p.get("id") or 0) == RIVER_RYAN_ID for p in players):
        players.append(
            {
                "id": RIVER_RYAN_ID,
                "name": "River Ryan",
                "last": "RYAN",
                "team": "SJU",
                "roster_pos": "P",
                "jersey": "",
                "role": "P",
                "bats": "R",
                "throws": "R",
                "hitter": None,
                "pitcher": {},
                "status": "Active",
            }
        )
        pcs["players"] = players
        pcs["generated"] = NOW
        (DATA / "pregame_card_stats.json").write_text(
            json.dumps(pcs, separators=(",", ":"), ensure_ascii=False)
        )


def sync_note_aliases() -> None:
    # Ensure Freddie Cabrera (official roster spelling) inherits existing freddycabrera note
    notes_doc = load("pitcher_one_page_notes.json")
    nmap = notes_doc.setdefault("notes", {})
    if nmap.get("freddycabrera") and not nmap.get("freddiecabrera"):
        nmap["freddiecabrera"] = nmap["freddycabrera"]
        notes_doc["updated"] = NOW
        dump("pitcher_one_page_notes.json", notes_doc)


def publish_state() -> None:
    d = load("game_day_state.json")
    s = d["strategy"]
    s["exhibition"] = False
    s.pop("home_team", None)
    s.pop("away_team", None)
    s["opponent"] = "SJU"
    # StatsAPI game 872015: Cangrejeros de Santurce @ Senadores de San Juan (Hiram Bithorn)
    # Schedule PDF: "7:21 FIRST PITCH AT SAN JUAN" -> SJU is designated home team.
    s["santurceHome"] = False
    s["updated"] = NOW

    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_GAME_PEN_IDS),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }

    # Keep existing SJU batting order & bench untouched until user sends Dec 10 card
    sju_existing = s["teams"].get("SJU") or {}
    s["teams"]["SJU"] = {
        "sp": SJU_SP,
        "pen": list(SJU_ACTIVE_PEN_IDS),
        "lineup": sju_existing.get("lineup") or [],
        "bench": sju_existing.get("bench") or [],
    }

    d["updated"] = NOW
    d["label"] = "2026-12-10 SAN @ SJU"
    d["date_key"] = "2026-12-10"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-10 official Schedule PDF (SP Bryant Salgado) + "
        "SJU SP River Ryan (689981) & Dec 7 active SJU pen. SAN away at San Juan (Hiram Bithorn). "
        "SJU batting order pending."
    )
    d["note"] = (
        "Dec 10 SAN @ SJU (first half): SAN lineup/SP Salgado from 12/10 PDF; "
        "SJU SP River Ryan + active SJU pen (SJU batting order pending)."
    )
    jo = d.setdefault("jersey_overrides", {})
    for rid, j in JERSEY_OVERRIDES.items():
        jo[str(rid)] = j
    d["positioning"]["lineups"]["SAN"] = SAN_NAMES
    # Keep freddiecabrera synced in game_day_state one_page_notes as well
    opn = d.setdefault("one_page_notes", {})
    if opn.get("freddycabrera") and not opn.get("freddiecabrera"):
        opn["freddiecabrera"] = opn["freddycabrera"]
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-10",
        "source": "Dec 10 SAN PDF + SJU SP River Ryan + Dec 7 active SJU roster",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 10 SAN @ SJU (first half) published — SAN lineup from 12/10 PDF (SP Bryant Salgado). "
        "SJU SP River Ryan (689981) + Dec 7 active SJU pen; SJU batting order pending."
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

    for nm in SAN_NAMES:
        team = "SAN"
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
    pos["updated"] = NOW
    pos["meta"]["dec10_publish"] = {
        "updated": NOW,
        "note": "Dec 10 SAN@SJU first-half SAN lineup; spray-seeded INF/OF positioning cells.",
        "san_order": SAN_NAMES,
    }
    dump("positioning_v2.json", pos)


def rebuild_and_gate_one_page() -> None:
    import build_ligapr_daily as ligapr  # noqa: E402

    one = ligapr.build_pitcher_one_page()
    dump("pitcher_one_page.json", one)
    report: dict = {}
    gate.gate_one_page(report)

    # Hydrate any official-active pitcher whose roster spelling differed from arsenals/advance
    # (specifically Haruse Narita vs Narita Haruse on SJU).
    one = load("pitcher_one_page.json")
    arsenals = {
        ligapr.norm_name(p.get("name") or ""): p
        for p in (load("pregame_pitcher_arsenals.json") or {}).get("pitchers", [])
    }
    advance = {
        ligapr.norm_name(p.get("name") or ""): p
        for p in (load("advance_opposing_pitchers.json") or {}).get("pitchers", [])
    }
    notes_map = (load("pitcher_one_page_notes.json") or {}).get("notes") or {}
    appeared_by_team = ligapr._appeared_name_keys_by_team()

    for team, pack in (one.get("teams") or {}).items():
        appeared = appeared_by_team.get(team.upper(), set())
        for p in pack.get("pitchers") or []:
            nm = p.get("name") or ""
            key = ligapr.norm_name(nm)
            # Reversed-name appearance check (e.g. Haruse Narita <-> Narita Haruse)
            parts = nm.split()
            rev_key = ligapr.norm_name(f"{parts[-1]} {' '.join(parts[:-1])}") if len(parts) >= 2 else ""
            if not p.get("appeared_lbprc") and (key in appeared or (rev_key and rev_key in appeared)):
                p["appeared_lbprc"] = True
            if not p.get("notes"):
                note = notes_map.get(key) or notes_map.get(nm) or (notes_map.get(rev_key) if rev_key else "") or ""
                if note:
                    p["notes"] = note
            # Fill velo/freq from arsenals/advance if currently a blank stub
            if p.get("needs_data"):
                ar = arsenals.get(key) or {}
                adv = advance.get(key) or {}
                arsenal = ar.get("arsenal") or []
                if arsenal:
                    velo = {}
                    for col, codes in ligapr.PITCH_COL_MAP.items():
                        band = ligapr.velo_band(ligapr.pick_pitch(arsenal, codes))
                        if col == "FB":
                            si = ligapr.pick_pitch(arsenal, ("SI", "FT"))
                            ff = ligapr.pick_pitch(arsenal, ("FF", "FA", "4S"))
                            if si and (not ff or float(si.get("pitches") or 0) >= float(ff.get("pitches") or 0) * 0.6):
                                sb = ligapr.velo_band(si)
                                fb = ligapr.velo_band(ff) if ff else ""
                                if sb and fb and sb != fb:
                                    band = f"{fb}\nSNK {sb}" if fb else f"SNK {sb}"
                                elif sb:
                                    band = f"{sb}\nSNK"
                        velo[col] = band
                    p["velo"] = velo
                    platoon = adv.get("platoon") or {}
                    if not (platoon.get("vs_RHB") or platoon.get("vs_LHB")):
                        platoon = ar.get("platoon") or {}
                    vs_r = ligapr.freq_line(platoon.get("vs_RHB"))
                    vs_l = ligapr.freq_line(platoon.get("vs_LHB"))
                    chm = ar.get("count_hand_mix") or adv.get("count_hand_mix") or {}
                    risp = chm.get("risp") or {}
                    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
                    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
                    overall_freq = ""
                    if not vs_r and not vs_l:
                        overall = [
                            {"type": x.get("type"), "usage": x.get("usage")}
                            for x in arsenal
                            if x.get("usage") is not None
                        ]
                        overall.sort(key=lambda x: -float(x.get("usage") or 0))
                        overall_freq = ligapr.freq_line(overall)
                    if overall_freq and not vs_r and not vs_l:
                        p["freq_html"] = ligapr._freq_html_overall(overall_freq, risp_r, risp_l)
                    else:
                        p["freq_html"] = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
                    p["freq_r"] = vs_r or overall_freq
                    p["freq_l"] = vs_l
                    p["freq_risp_r"] = risp_r
                    p["freq_risp_l"] = risp_l
                    p["needs_data"] = False
            # Ensure name_display matches "Last, First (l)" style
            throws = p.get("throws") or ""
            l_mark = " (l)" if str(throws).upper().startswith("L") else ""
            if p.get("name_display") == nm:
                p["name_display"] = f"{ligapr._last_first(nm)}{l_mark}"
        pack["appeared_count"] = sum(1 for p in pack.get("pitchers") or [] if p.get("appeared_lbprc"))

    one["updated"] = NOW
    dump("pitcher_one_page.json", one)
    print("one_page_gate:", json.dumps(report.get("one_page_gate", {}), indent=2))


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


def main() -> None:
    ensure_river_ryan()
    sync_note_aliases()
    publish_state()
    positioning()
    rebuild_and_gate_one_page()
    av = bump_asset_v()
    print("ASSET_V:", av)


if __name__ == "__main__":
    main()
