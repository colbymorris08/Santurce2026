#!/usr/bin/env python3
"""Apply Monday Dec 14 2026 LBPRC roster transactions to site active lists."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec14_roster_sync_report.json"

NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

TEAM_IDS = {
    "SAN": "685",
    "CAG": "686",
    "CAR": "687",
    "MAY": "688",
    "PON": "689",
    "SJU": "4087",
}

RELEASES = [
    {"team": "SJU", "id": 621343, "name": "Matt Tenuta", "role": "P"},
    {"team": "SJU", "id": -670692245, "name": "Haruse Narita", "role": "P", "aliases": ["Narita Haruse"]},
    {"team": "SJU", "id": -3814123481, "name": "Narita Haruse", "role": "P", "aliases": ["Haruse Narita"]},
    {"team": "SAN", "id": 643418, "name": "Shed Long", "role": "H", "aliases": ["Shed Long Jr."]},
    {"team": "MAY", "id": 666128, "name": "Mario Feliciano", "role": "H"},
    {"team": "MAY", "id": 815697, "name": "Arturo Disla", "role": "H", "aliases": ["Andres Disla", "Adrian Disla"]},
    {"team": "MAY", "id": -858813861, "name": "Andres Disla", "role": "H", "aliases": ["Arturo Disla", "Adrian Disla"]},
    {"team": "MAY", "id": 692350, "name": "Mikell Manzano", "role": "P"},
    {"team": "PON", "id": -799554792, "name": "Keito Matsuura", "role": "P"},
    {"team": "PON", "id": -172871700, "name": "Kyohei Yamashiro", "role": "P"},
    {"team": "PON", "id": -173172553, "name": "Kai Yokogawa", "role": "P"},
    {"team": "PON", "id": 689748, "name": "Jose Rivera", "role": "H", "aliases": ["José Rivera"]},
    {"team": "CAR", "id": -522170762, "name": "Kaito Uchino", "role": "P"},
    {"team": "CAR", "id": -758984765, "name": "Yusei Tobita", "role": "P"},
    {"team": "CAG", "id": 701831, "name": "Carson DeMartini", "role": "H"},
]

ACTIVATIONS = [
    {
        "team": "SJU",
        "id": 802993,
        "name": "Joan Gonzalez",
        "jersey": "55",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "SAN",
        "id": 681896,
        "name": "Anthony Hoopii-Tuionetoa",
        "jersey": "",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "MAY",
        "id": 472551,
        "name": "Fernando Abad",
        "jersey": "44",
        "role": "P",
        "throws": "L",
        "bats": "L",
        "position": "P",
    },
    {
        "team": "MAY",
        "id": 622492,
        "name": "Keury Mella",
        "jersey": "40",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "PON",
        "id": 807620,
        "name": "Juan Marcano",
        "jersey": "49",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "PON",
        "id": None,
        "name": "Alejandro Sanabria",
        "jersey": "46",
        "role": "P",
        "throws": "R",
        "bats": None,
        "position": "P",
        "unmatched": True,
    },
    {
        "team": "PON",
        "id": 834289,
        "name": "Alejandro Bustamante",
        "jersey": "43",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "PON",
        "id": 805749,
        "name": "Brady Tedesco",
        "jersey": "48",
        "role": "P",
        "throws": "L",
        "bats": "S",
        "position": "P",
    },
    {
        "team": "CAR",
        "id": 674114,
        "name": "Ryan Garcia",
        "jersey": "59",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "CAR",
        "id": 682247,
        "name": "Ted Stuka",
        "jersey": "67",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
    },
    {
        "team": "CAG",
        "id": 812371,
        "name": "Brendan O'Donnell",
        "jersey": "52",
        "role": "P",
        "throws": "L",
        "bats": "L",
        "position": "P",
    },
    {
        "team": "CAG",
        "id": 660636,
        "name": "Diego Castillo",
        "jersey": "60",
        "role": "H",
        "throws": "R",
        "bats": "R",
        "position": "INF",
    },
    {
        "team": "CAG",
        "id": 656820,
        "name": "Nicholas Padilla",
        "jersey": "38",
        "role": "P",
        "throws": "R",
        "bats": "R",
        "position": "P",
        "aliases": ["Nick Padilla"],
    },
    {
        "team": "CAG",
        "id": 641891,
        "name": "Nelson Molina",
        "jersey": "37",
        "role": "H",
        "throws": "R",
        "bats": "L",
        "position": "INF",
    },
]

# Labeled season lines. No invented pitch mixes or heatmaps.
PITCHER_FILLS = {
    802993: {
        "summer_line": {
            "team": "QUE",
            "team_name": "Tigres de Quintana Roo",
            "season": "Summer 2026",
            "league": "LMB",
            "league_name": "Mexican League",
            "level": "IND",
            "ip": "44.1",
            "g": 33,
            "gs": 0,
            "k": 32,
            "bb": 25,
            "era": "4.67",
            "whip": "1.60",
            "h": 46,
            "hr": 4,
            "bf": 204,
            "source": "MLB Stats API 2026 LMB pitching (sportId 23)",
        },
        "winter_line": {
            "team_name": "Leones del Caracas",
            "season": "Winter 2026-27",
            "league_name": "Liga Venezolana de Beisbol Profesional",
            "ip": "0.0",
            "g": 1,
            "gs": 0,
            "k": 0,
            "bb": 3,
            "era": None,
            "bf": 3,
            "source": "MLB Stats API 2026 LVBP pitching (sportId 17); 0.0 IP, 3 BB",
        },
        "note": "No 2026-27 LBPRC sample yet. Summer line is 2026 LMB Tigres de Quintana Roo (33 G, 44.1 IP, 4.67 ERA). Winter 2026-27 LVBP Caracas: 1 G, 0.0 IP, 3 BB. No tracked pitch mix attached.",
        "src": "LMB 2026 + LVBP 2026-27 (MLB Stats API; not LBPRC)",
    },
    472551: {
        "summer_line": {
            "team_name": "Mexican League",
            "season": "Summer 2026",
            "league": "LMB",
            "league_name": "Mexican League",
            "level": "IND",
            "ip": "21.2",
            "g": 22,
            "gs": 0,
            "k": 16,
            "bb": 5,
            "era": "5.40",
            "whip": "1.66",
            "h": 31,
            "hr": 0,
            "bf": 103,
            "source": "MLB Stats API 2026 LMB pitching (sportId 23); Laguna + Queretaro",
        },
        "winter_line": {
            "team_name": "Liga de Beisbol Dominicano",
            "season": "Winter 2025-26",
            "league_name": "LIDOM",
            "ip": "14.0",
            "g": 16,
            "gs": 0,
            "k": 18,
            "bb": 3,
            "era": "7.71",
            "bf": 66,
            "source": "MLB Stats API 2025 LIDOM pitching (sportId 17)",
        },
        "note": "No 2026-27 LBPRC sample yet. Summer line is 2026 LMB (22 G, 21.2 IP, 5.40 ERA). Prior winter LIDOM 2025: 16 G, 14.0 IP, 7.71 ERA. No 2025-26 MLB Statcast pitches returned. No tracked pitch mix attached.",
        "src": "LMB 2026 + LIDOM 2025 (MLB Stats API; not LBPRC)",
    },
    622492: {
        "summer_line": {
            "team_name": "Olmecas de Tabasco",
            "season": "Summer 2025",
            "league": "LMB",
            "league_name": "Mexican League",
            "level": "IND",
            "ip": "15.1",
            "g": 19,
            "gs": 0,
            "k": 12,
            "bb": 9,
            "era": "8.80",
            "whip": "1.63",
            "h": 16,
            "hr": 1,
            "bf": 71,
            "source": "MLB Stats API 2025 LMB pitching (sportId 23); no 2026 season split returned",
        },
        "winter_line": {
            "team_name": "Leones del Escogido",
            "season": "Winter 2025-26",
            "league_name": "LIDOM",
            "ip": "2.2",
            "g": 3,
            "gs": 0,
            "k": 1,
            "bb": 0,
            "era": "16.88",
            "bf": 16,
            "source": "MLB Stats API 2025 LIDOM pitching (sportId 17)",
        },
        "note": "No 2026-27 LBPRC sample and no 2026 StatsAPI season split. Latest usable lines: 2025 LMB Tabasco 19 G, 15.1 IP, 8.80 ERA; 2025 LIDOM Escogido 3 G, 2.2 IP. No tracked pitch mix attached.",
        "src": "LMB 2025 + LIDOM 2025 (MLB Stats API; not LBPRC)",
    },
    807620: {
        "lbprc_line": {
            "team": "PON",
            "season": "2026-27 LBPRC",
            "ip": "11.1",
            "g": 6,
            "gs": 0,
            "k": 5,
            "bb": 5,
            "era": "3.18",
            "whip": "1.41",
            "h": 11,
            "hr": 0,
            "bf": 48,
            "source": "MLB Stats API 2026-27 LBPRC pitching (sportId 17) + ligapr.com PON table",
        },
        "note": "2026-27 LBPRC Ponce: 6 G, 11.1 IP, 3.18 ERA, 48 BF. Existing arsenal/heatmap retained.",
        "src": "2026-27 LBPRC Ponce (MLB Stats API / ligapr)",
    },
    834289: {
        "summer_line": {
            "team_name": "DSL Brewers Blue",
            "season": "Summer 2026",
            "league": "DSL",
            "league_name": "Dominican Summer League",
            "level": "ROK",
            "ip": "13.1",
            "g": 5,
            "gs": 3,
            "k": 9,
            "bb": 15,
            "era": "2.70",
            "whip": "1.58",
            "h": 6,
            "hr": 0,
            "bf": 59,
            "source": "MLB Stats API 2026 DSL pitching (sportId 16)",
        },
        "note": "No 2026-27 LBPRC sample yet. Only StatsAPI Alejandro Bustamante RHP is 834289 (born 2007-08-29, DSL Brewers Blue). 2026 DSL: 5 G, 13.1 IP, 2.70 ERA. No tracked pitch mix attached.",
        "src": "DSL 2026 (MLB Stats API; not LBPRC)",
    },
    805749: {
        "lbprc_line": {
            "team": "SJU",
            "season": "2026-27 LBPRC",
            "ip": "20.0",
            "g": 6,
            "gs": 5,
            "k": 16,
            "bb": 12,
            "era": "8.10",
            "whip": "2.00",
            "h": 28,
            "hr": 1,
            "bf": 99,
            "source": "MLB Stats API 2026-27 LBPRC pitching for San Juan (sportId 17); activated for Ponce Dec 14",
        },
        "summer_line": {
            "team_name": "Tigres de Quintana Roo",
            "season": "Summer 2026",
            "league": "LMB",
            "league_name": "Mexican League",
            "ip": "17.2",
            "g": 7,
            "gs": 7,
            "k": 15,
            "bb": 8,
            "era": "12.74",
            "bf": 91,
            "source": "MLB Stats API 2026 LMB pitching (sportId 23)",
        },
        "note": "2026-27 LBPRC San Juan line before the Ponce activation: 6 G, 20.0 IP, 8.10 ERA. Summer 2026 LMB Tigres: 7 GS, 17.2 IP, 12.74 ERA. Existing arsenal/heatmap retained; team flag moved to PON.",
        "src": "2026-27 LBPRC SJU + LMB 2026 (MLB Stats API)",
    },
    674114: {
        "summer_line": {
            "team_name": "Chattanooga Lookouts",
            "season": "Summer 2026",
            "league": "SOU",
            "league_name": "Southern League",
            "level": "AA",
            "ip": "37.2",
            "g": 8,
            "gs": 8,
            "k": 35,
            "bb": 11,
            "era": "6.45",
            "whip": "1.43",
            "h": 43,
            "hr": 10,
            "bf": 169,
            "source": "MLB Stats API 2026 AA pitching (sportId 12)",
        },
        "note": "No 2026-27 LBPRC sample yet. 2026 AA Chattanooga: 8 GS, 37.2 IP, 6.45 ERA. Also 2026 LMB Campeche 3 GS, 11.0 IP, 10.64 ERA and 2025 AAA Round Rock 27 G, 55.1 IP, 7.64 ERA. No tracked pitch mix attached.",
        "src": "MiLB AA 2026 (MLB Stats API; not LBPRC)",
    },
    682247: {
        "summer_line": {
            "team_name": "FCL Tigers",
            "season": "Summer 2023",
            "league": "FCL",
            "league_name": "Florida Complex League",
            "level": "ROK",
            "ip": "17.0",
            "g": 15,
            "gs": 0,
            "k": 19,
            "bb": 25,
            "era": "7.94",
            "whip": "2.12",
            "h": 11,
            "hr": 1,
            "bf": 85,
            "source": "MLB Stats API 2023 FCL pitching (sportId 16); no 2024-2026 season split returned",
        },
        "note": "No 2026-27 LBPRC sample and no 2024-2026 StatsAPI season split. Latest usable line: 2023 FCL Tigers 15 G, 17.0 IP, 7.94 ERA. No tracked pitch mix attached.",
        "src": "FCL 2023 (MLB Stats API; not LBPRC)",
    },
    812371: {
        "summer_line": {
            "team_name": "Houston Cougars",
            "season": "College 2023-2024",
            "league": "NCAA",
            "league_name": "College Baseball",
            "ip": "4.2",
            "g": 4,
            "gs": 0,
            "k": 9,
            "bb": 2,
            "era": None,
            "bf": 20,
            "source": "MLB Stats API college pitching (sportId 22): 2023 4.0 IP / 0.00 ERA / 7 K; 2024 0.2 IP / 13.50 ERA / 2 K. No 2025-2026 split returned.",
        },
        "note": "User spelling O'Donell mapped to StatsAPI LHP Brendan O'Donnell 812371 (born 2001-05-17). No 2026-27 LBPRC sample. Only usable StatsAPI sample is Houston college 2023-24 (4 G, 4.2 IP). No tracked pitch mix attached.",
        "src": "NCAA Houston 2023-24 (MLB Stats API; not LBPRC)",
    },
    656820: {
        "lbprc_line": {
            "team": "CAG",
            "season": "2025-26 LBPRC",
            "ip": "1.0",
            "g": 1,
            "gs": 0,
            "k": 2,
            "bb": 0,
            "era": "0.00",
            "bf": 6,
            "source": "MLB Stats API 2025 LBPRC pitching (sportId 17); no 2026-27 Caguas pitching row yet",
        },
        "summer_line": {
            "team_name": "Lehigh Valley IronPigs",
            "season": "Summer 2025",
            "league": "INT",
            "league_name": "International League",
            "level": "AAA",
            "ip": "42.1",
            "g": 34,
            "gs": 2,
            "k": 41,
            "bb": 29,
            "era": "5.10",
            "whip": "1.54",
            "h": 36,
            "hr": 4,
            "bf": 190,
            "source": "MLB Stats API 2025 AAA pitching (sportId 11)",
        },
        "note": "No 2026-27 LBPRC Caguas pitching row yet. Prior LBPRC 2025-26: 1.0 IP. Summer 2025 AAA Lehigh Valley: 34 G, 42.1 IP, 5.10 ERA. Existing arsenal/heatmap retained.",
        "src": "LBPRC 2025-26 + AAA 2025 (MLB Stats API)",
    },
    681896: {
        "note": "Already filled: no 2026-27 LBPRC appearances. Card/advance use MiLB 2024 AA/AAA + 2026 A+.",
        "src": "MiLB 2024 AA/AAA + 2026 A+ (not LBPRC)",
    },
}

HITTER_FILLS = {
    660636: {
        "bats": "R",
        "throws": "R",
        "position": "INF",
        "summer_line": {
            "team_name": "Round Rock Express",
            "season": "Summer 2026",
            "league": "PCL",
            "league_name": "Pacific Coast League",
            "level": "AAA",
            "g": 95,
            "pa": 405,
            "ab": None,
            "avg": 0.304,
            "obp": 0.374,
            "slg": 0.422,
            "ops": 0.796,
            "so": 43,
            "bb": 41,
            "hr": 5,
            "sb": 7,
            "source": "MLB Stats API 2026 AAA hitting (sportId 11)",
        },
        "winter_line": {
            "team_name": "Cardenales de Lara",
            "season": "Winter 2026-27",
            "league_name": "LVBP",
            "g": 11,
            "pa": 30,
            "avg": 0.185,
            "ops": 0.492,
            "source": "MLB Stats API 2026 LVBP hitting (sportId 17)",
        },
        "no_data_note": "No 2026-27 LBPRC sample yet. Primary fill is 2026 AAA Round Rock: 95 G, 405 PA, .304/.374/.422. Also 2026 LVBP Lara 30 PA and 2026 LMB Laguna 40 PA. No Synergy/Trackman spray attached.",
        "source": "milb_2026_aaa",
        "window_used": "AAA 2026 Round Rock (MLB Stats API); not LBPRC",
        "card": {
            "pa": 405,
            "k": 10.6,
            "avg": 0.304,
            "ops": 0.796,
            "sb": 7,
            "src": "AAA 2026 Round Rock (MLB Stats API; not LBPRC)",
        },
    },
    641891: {
        "bats": "L",
        "throws": "R",
        "position": "INF",
        "lbprc_line": {
            "team": "CAG",
            "season": "2023-24 LBPRC",
            "g": 24,
            "pa": 62,
            "avg": 0.086,
            "obp": 0.100,
            "slg": 0.086,
            "ops": 0.186,
            "so": 11,
            "bb": 1,
            "source": "MLB Stats API 2023 LBPRC hitting (sportId 17); no 2024-2026 hitting split returned",
        },
        "no_data_note": "No 2026-27 LBPRC sample and no 2024-2026 StatsAPI hitting split. Latest usable line is 2023-24 LBPRC Caguas/RA12: 24 G, 62 PA, .086/.100/.086. No Synergy/Trackman spray attached.",
        "source": "lbprc_2023_24",
        "window_used": "LBPRC 2023-24 (MLB Stats API); no 2026-27 sample",
        "card": {
            "pa": 62,
            "k": 17.7,
            "avg": 0.086,
            "ops": 0.186,
            "sb": 1,
            "src": "LBPRC 2023-24 (MLB Stats API; no 2026-27 sample)",
        },
    },
}


def load(name: str) -> Any:
    return json.loads((DATA / name).read_text())


def dump(name: str, doc: Any, *, compact: bool = False) -> None:
    if compact:
        text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    (DATA / name).write_text(text)


def norm(name: str) -> str:
    return " ".join(str(name or "").lower().replace(".", " ").replace("'", "").split())


def names_of(row: dict) -> set[str]:
    out = {norm(row.get("name"))}
    for alias in row.get("aliases") or []:
        out.add(norm(alias))
    return out


RELEASE_IDS = {int(r["id"]) for r in RELEASES if r.get("id") is not None}
RELEASE_NAME_TEAM = {(r["team"], n) for r in RELEASES for n in names_of(r)}
RELEASE_HITTER_NAMES = {
    n
    for r in RELEASES
    if r["role"] == "H"
    for n in names_of(r)
}


def is_released_id(pid: Any) -> bool:
    try:
        return int(pid) in RELEASE_IDS
    except (TypeError, ValueError):
        return False


def is_released_name(team: str, name: str) -> bool:
    return (str(team or "").upper(), norm(name)) in RELEASE_NAME_TEAM


def last_name(name: str) -> str:
    parts = str(name or "").split()
    return (parts[-1] if parts else "").upper()


def name_display(name: str, throws: str | None) -> str:
    parts = str(name or "").split()
    if not parts:
        return ""
    last = parts[-1]
    first = " ".join(parts[:-1])
    base = f"{last}, {first}" if first else last
    if str(throws or "").upper().startswith("L"):
        return base + " (l)"
    return base


def find_roster_row(players: list, *, pid: int | None, name: str) -> dict | None:
    want = norm(name)
    if pid is not None:
        for row in players:
            try:
                if int(row.get("id")) == int(pid):
                    return row
            except (TypeError, ValueError):
                continue
    for row in players:
        if norm(row.get("name")) == want:
            return row
    return None


def sync_rosters(report: dict) -> None:
    rost = load("lbprc_2025_rosters.json")
    changed = []
    for rel in RELEASES:
        pack = rost[TEAM_IDS[rel["team"]]]
        row = find_roster_row(pack["players"], pid=rel.get("id"), name=rel["name"])
        if not row:
            for alias in rel.get("aliases") or []:
                row = find_roster_row(pack["players"], pid=None, name=alias)
                if row:
                    break
        if not row:
            changed.append({"action": "release_miss", **rel})
            continue
        row["status"] = "Inactive"
        changed.append({"action": "release", "team": rel["team"], "id": row.get("id"), "name": row.get("name")})

    # Tedesco stays on SJU as Inactive.
    sju = rost[TEAM_IDS["SJU"]]
    ted = find_roster_row(sju["players"], pid=805749, name="Brady Tedesco")
    if ted:
        ted["status"] = "Inactive"

    for act in ACTIVATIONS:
        pack = rost[TEAM_IDS[act["team"]]]
        row = find_roster_row(pack["players"], pid=act.get("id"), name=act["name"])
        if row:
            row["status"] = "Active"
            if act.get("jersey") is not None:
                row["jersey"] = str(act.get("jersey") or row.get("jersey") or "")
            if act.get("throws") and not row.get("throws"):
                row["throws"] = act["throws"]
            if act.get("bats") and not row.get("bats"):
                row["bats"] = act["bats"]
            if act.get("id") and not row.get("id"):
                row["id"] = act["id"]
            changed.append({"action": "activate_existing", "team": act["team"], "id": row.get("id"), "name": row.get("name"), "jersey": row.get("jersey")})
            continue
        new_row = {
            "name": act["name"],
            "position": act.get("position") or ("P" if act["role"] == "P" else "INF"),
            "jersey": str(act.get("jersey") or ""),
            "status": "Active",
        }
        if act.get("id") is not None:
            new_row["id"] = act["id"]
        if act.get("throws"):
            new_row["throws"] = act["throws"]
        if act.get("bats"):
            new_row["bats"] = act["bats"]
        pack["players"].append(new_row)
        changed.append({"action": "activate_add", "team": act["team"], "id": act.get("id"), "name": act["name"], "jersey": act.get("jersey")})
    dump("lbprc_2025_rosters.json", rost)
    report["rosters"] = changed


def sync_official(report: dict) -> None:
    off = load("official_active_pitchers.json")
    teams = off.setdefault("teams", {})
    removed = []
    added = []
    for team, rows in list(teams.items()):
        keep = []
        for row in rows:
            if is_released_id(row.get("id")) or is_released_name(team, row.get("name") or ""):
                removed.append({"team": team, "id": row.get("id"), "name": row.get("name")})
                continue
            if team == "SJU" and (int(row.get("id") or 0) == 805749 or norm(row.get("name")) == "brady tedesco"):
                removed.append({"team": team, "id": row.get("id"), "name": row.get("name"), "reason": "moved_to_PON"})
                continue
            keep.append(row)
        teams[team] = keep

    for act in ACTIVATIONS:
        if act["role"] != "P":
            continue
        rows = teams.setdefault(act["team"], [])
        hit = None
        for row in rows:
            if act.get("id") is not None and row.get("id") == act["id"]:
                hit = row
                break
            if norm(row.get("name")) == norm(act["name"]):
                hit = row
                break
        payload = {
            "name": act["name"],
            "jersey": str(act.get("jersey") or ""),
            "throws": act.get("throws") or "",
        }
        if act.get("id") is not None:
            payload["id"] = act["id"]
        if hit:
            hit.update(payload)
            added.append({"action": "update", **payload, "team": act["team"]})
        else:
            rows.append(payload)
            added.append({"action": "add", **payload, "team": act["team"]})

    off["updated"] = NOW
    off["note"] = (
        "Dec 14 2026 transactions: SJU released Tenuta/Haruse, activated Joan Gonzalez (#55). "
        "SAN confirmed Hoopii-Tuionetoa active. MAY released Manzano, activated Abad (#44) and Mella (#40). "
        "PON released Matsuura/Yamashiro/Yokogawa, activated Marcano (#49), Sanabria (#46, ID unmatched), "
        "Bustamante (#43), Tedesco (#48, moved from inactive SJU). CAR released Uchino/Tobita, activated "
        "Ryan Garcia (#59) and Stuka (#67). CAG activated O'Donnell (#52) and Padilla (#38)."
    )
    dump("official_active_pitchers.json", off)
    report["official_active_pitchers"] = {"removed": removed, "upserted": added}


def card_index(players: list) -> dict:
    by_id = {}
    by_name = {}
    for i, p in enumerate(players):
        try:
            by_id[int(p.get("id"))] = i
        except (TypeError, ValueError):
            pass
        by_name[(p.get("team"), norm(p.get("name")))] = i
    return {"id": by_id, "name": by_name}


def sync_cards(report: dict) -> None:
    card = load("pregame_card_stats.json")
    players = card.setdefault("players", [])
    idx = card_index(players)
    inactivated = []
    upserted = []

    for rel in RELEASES:
        i = None
        if rel.get("id") in idx["id"]:
            i = idx["id"][rel["id"]]
        else:
            i = idx["name"].get((rel["team"], norm(rel["name"])))
            if i is None:
                for alias in rel.get("aliases") or []:
                    i = idx["name"].get((rel["team"], norm(alias)))
                    if i is not None:
                        break
        if i is None:
            continue
        players[i]["roster_status"] = "Inactive"
        players[i]["status"] = "Inactive"
        inactivated.append({"id": players[i].get("id"), "name": players[i].get("name"), "team": players[i].get("team")})

    # Tedesco card, if present, must not stay an active SJU arm.
    for p in players:
        if int(p.get("id") or 0) == 805749 or norm(p.get("name")) == "brady tedesco":
            if p.get("team") == "SJU":
                p["roster_status"] = "Inactive"
                p["status"] = "Inactive"

    for act in ACTIVATIONS:
        i = None
        if act.get("id") is not None and act["id"] in idx["id"]:
            i = idx["id"][act["id"]]
        if i is None:
            i = idx["name"].get((act["team"], norm(act["name"])))
        if i is None and act["team"] == "PON" and act.get("id") == 805749:
            # existing SJU card row, if any, is inactivated above; add a PON row
            i = None
        row = {
            "name": act["name"],
            "last": last_name(act["name"]),
            "team": act["team"],
            "roster_pos": "P" if act["role"] == "P" else act.get("position") or "INF",
            "jersey": str(act.get("jersey") or ""),
            "role": act["role"],
            "bats": act.get("bats"),
            "throws": act.get("throws"),
            "roster_status": "Active",
            "status": "Active",
            "hitter": None if act["role"] == "P" else {},
            "pitcher": {} if act["role"] == "P" else None,
        }
        if act.get("id") is not None:
            row["id"] = act["id"]
        fill = PITCHER_FILLS.get(act.get("id") or -1) if act["role"] == "P" else HITTER_FILLS.get(act.get("id") or -1)
        if i is None:
            if act["role"] == "P" and fill:
                row["pitcher"] = {"src": fill.get("src"), "lbprc_line": fill.get("lbprc_line"), "summer_line": fill.get("summer_line")}
            if act["role"] == "H" and fill:
                row["hitter"] = dict(fill.get("card") or {})
                row["hitter"]["src"] = (fill.get("card") or {}).get("src") or fill.get("window_used")
            players.append(row)
            upserted.append({"action": "add", "id": act.get("id"), "name": act["name"], "team": act["team"]})
        else:
            cur = players[i]
            cur["team"] = act["team"]
            cur["roster_status"] = "Active"
            cur["status"] = "Active"
            cur["jersey"] = str(act.get("jersey") if act.get("jersey") is not None else cur.get("jersey") or "")
            if act.get("throws"):
                cur["throws"] = act["throws"]
            if act.get("bats"):
                cur["bats"] = act["bats"]
            if act["role"] == "P":
                cur["role"] = "P"
                cur["roster_pos"] = "P"
                pit = cur.get("pitcher") if isinstance(cur.get("pitcher"), dict) else {}
                if fill and not pit.get("src"):
                    pit["src"] = fill.get("src")
                if fill and fill.get("lbprc_line") and not pit.get("lbprc_line"):
                    pit["lbprc_line"] = fill["lbprc_line"]
                if fill and fill.get("summer_line") and not pit.get("summer_line"):
                    pit["summer_line"] = fill["summer_line"]
                cur["pitcher"] = pit
                cur["hitter"] = None
            else:
                cur["role"] = "H"
                hit = cur.get("hitter") if isinstance(cur.get("hitter"), dict) else {}
                if fill and not hit.get("pa"):
                    hit.update(fill.get("card") or {})
                cur["hitter"] = hit
                cur["pitcher"] = None
            upserted.append({"action": "update", "id": cur.get("id"), "name": cur.get("name"), "team": cur.get("team")})
        idx = card_index(players)

    card["generated"] = NOW
    dump("pregame_card_stats.json", card)
    report["card_stats"] = {"inactivated": inactivated, "upserted": upserted}


def drop_ids(seq, released: set[int]):
    out = []
    for item in seq or []:
        if isinstance(item, dict):
            if is_released_id(item.get("id")):
                continue
            out.append(item)
        else:
            if is_released_id(item):
                continue
            out.append(item)
    return out


def sync_game_day(report: dict) -> None:
    gd = load("game_day_state.json")
    strategy = (gd.get("strategy") or {}).get("teams") or {}
    drops = {}
    for team, slot in strategy.items():
        before = {
            "sp": slot.get("sp"),
            "pen": list(slot.get("pen") or []),
            "lineup": list(slot.get("lineup") or []),
            "bench": list(slot.get("bench") or []),
        }
        if is_released_id(slot.get("sp")):
            slot["sp"] = None
        slot["pen"] = drop_ids(slot.get("pen") or [], RELEASE_IDS)
        slot["lineup"] = drop_ids(slot.get("lineup") or [], RELEASE_IDS)
        slot["bench"] = drop_ids(slot.get("bench") or [], RELEASE_IDS)
        drops[team] = {
            "sp_cleared": before["sp"] if before["sp"] != slot.get("sp") else None,
            "pen_removed": [x for x in before["pen"] if x not in slot["pen"]],
            "lineup_removed": [x.get("id") if isinstance(x, dict) else x for x in before["lineup"] if x not in slot["lineup"]],
            "bench_removed": [x.get("id") if isinstance(x, dict) else x for x in before["bench"] if x not in slot["bench"]],
        }

    pos = gd.get("positioning") or {}
    lineups = pos.get("lineups") or {}
    pos_drops = {}
    for team, names in list(lineups.items()):
        kept = []
        removed = []
        for name in names or []:
            if name and (norm(name) in RELEASE_HITTER_NAMES or is_released_name(team, name)):
                removed.append(name)
            else:
                kept.append(name)
        lineups[team] = kept
        if removed:
            pos_drops[team] = removed

    gd["updated"] = NOW
    gd["roster_sync"] = {
        "updated": NOW,
        "note": "Dec 14 roster transactions applied. Released players dropped from the published Dec 13 strategy pool. No replacement lineup or bullpen names were invented.",
    }
    dump("game_day_state.json", gd)
    report["game_day_state"] = {"strategy_drops": drops, "positioning_drops": pos_drops}


def sync_positioning(report: dict) -> None:
    pos = load("positioning_v2.json")
    drops = {}
    lineups = pos.get("lineups") or {}
    for team, names in list(lineups.items()):
        kept = []
        removed = []
        for name in names or []:
            if name and (norm(name) in RELEASE_HITTER_NAMES or is_released_name(team, name)):
                removed.append(name)
            else:
                kept.append(name)
        lineups[team] = kept
        if removed:
            drops[team] = removed
    pos["updated"] = NOW
    dump("positioning_v2.json", pos)
    report["positioning_v2"] = drops


def pitcher_stub(act: dict) -> dict:
    fill = PITCHER_FILLS.get(act.get("id") or -1) or {}
    row = {
        "name": act["name"],
        "team": act["team"],
        "throws": act.get("throws"),
        "player_id": act.get("id"),
        "mlb_id": act.get("id"),
        "synergy_id": None,
        "pitches": 0,
        "count_mix": {},
        "platoon": {},
        "summer_line": fill.get("summer_line"),
        "winter_line": fill.get("winter_line"),
        "lbprc_line": fill.get("lbprc_line"),
        "note": fill.get("note") or "Official active roster stub — needs Synergy / PDF fill",
        "source": fill.get("src"),
    }
    return row


def sync_advance_pitchers(report: dict) -> None:
    adv = load("advance_opposing_pitchers.json")
    rows = adv.setdefault("pitchers", [])
    filled = []
    for act in ACTIVATIONS:
        if act["role"] != "P":
            continue
        hit = None
        for row in rows:
            ids = []
            for key in ("player_id", "mlb_id"):
                try:
                    ids.append(int(row.get(key)))
                except (TypeError, ValueError):
                    pass
            if act.get("id") is not None and act["id"] in ids:
                hit = row
                break
            if norm(row.get("name")) == norm(act["name"]) and (row.get("team") in {act["team"], "SJU", None, ""}):
                hit = row
                break
        fill = PITCHER_FILLS.get(act.get("id") or -1) or {}
        if hit:
            hit["team"] = act["team"]
            if act.get("throws"):
                hit["throws"] = act["throws"]
            if act.get("id") is not None:
                hit["player_id"] = hit.get("player_id") or act["id"]
                hit["mlb_id"] = hit.get("mlb_id") or act["id"]
            if fill.get("lbprc_line") and not hit.get("lbprc_line"):
                hit["lbprc_line"] = fill["lbprc_line"]
            if fill.get("summer_line") and not hit.get("summer_line"):
                hit["summer_line"] = fill["summer_line"]
            if fill.get("winter_line") and not hit.get("winter_line"):
                hit["winter_line"] = fill["winter_line"]
            if fill.get("note") and (not hit.get("note") or "stub" in str(hit.get("note")).lower() or act["id"] in {807620, 805749, 656820}):
                # Keep richer existing Hoopii note.
                if act.get("id") != 681896:
                    hit["note"] = fill["note"]
            if fill.get("src"):
                hit["source"] = hit.get("source") or fill["src"]
            filled.append({"action": "update", "name": act["name"], "id": act.get("id"), "team": act["team"], "source": fill.get("src")})
        else:
            rows.append(pitcher_stub(act))
            filled.append({"action": "add", "name": act["name"], "id": act.get("id"), "team": act["team"], "source": fill.get("src")})
    # Released pitchers stay in the historical advance file; mark inactive.
    for row in rows:
        if is_released_id(row.get("player_id")) or is_released_id(row.get("mlb_id")) or is_released_name(row.get("team") or "", row.get("name") or ""):
            row["roster_status"] = "Inactive"
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)
    report["advance_pitchers"] = filled


def sync_arsenals(report: dict) -> None:
    doc = load("pregame_pitcher_arsenals.json")
    rows = doc.setdefault("pitchers", [])
    changed = []
    for act in ACTIVATIONS:
        if act["role"] != "P":
            continue
        hit = None
        for row in rows:
            try:
                pid = int(row.get("player_id"))
            except (TypeError, ValueError):
                pid = None
            if act.get("id") is not None and pid == act["id"]:
                hit = row
                break
            if norm(row.get("name")) == norm(act["name"]):
                hit = row
                break
        fill = PITCHER_FILLS.get(act.get("id") or -1) or {}
        if hit:
            hit["team"] = act["team"]
            if act.get("throws"):
                hit["throws"] = act["throws"]
            if fill.get("src") and not hit.get("source"):
                hit["source"] = fill["src"]
            if fill.get("note") and not hit.get("note"):
                hit["note"] = fill["note"]
            changed.append({"action": "update", "name": act["name"], "id": act.get("id"), "team": act["team"], "arsenal_n": len(hit.get("arsenal") or [])})
        else:
            stub = {
                "name": act["name"],
                "player_id": act.get("id"),
                "mlb_id": act.get("id"),
                "team": act["team"],
                "throws": act.get("throws"),
                "arsenal": [],
                "count_mix": {},
                "platoon": {},
                "usage_by_count": {},
                "view": "hitter",
                "source": fill.get("src") or "roster activation stub — no tracked pitch mix yet",
                "note": fill.get("note") or "No tracked arsenal sample attached.",
            }
            rows.append(stub)
            changed.append({"action": "add_stub", "name": act["name"], "id": act.get("id"), "team": act["team"]})
    for row in rows:
        if is_released_id(row.get("player_id")) or is_released_id(row.get("mlb_id")) or is_released_name(row.get("team") or "", row.get("name") or ""):
            row["roster_status"] = "Inactive"
    doc["updated"] = NOW
    dump("pregame_pitcher_arsenals.json", doc, compact=True)
    report["arsenals"] = changed


def sync_heatmaps(report: dict) -> None:
    doc = load("advance_heatmaps.json")
    pitchers = doc.setdefault("pitchers", {})
    moved = []
    # Tedesco heatmap stays; team flag moves to PON.
    for key, row in pitchers.items():
        if not isinstance(row, dict):
            continue
        if str(key) == "805749" or norm(row.get("name")) == "brady tedesco":
            row["team"] = "PON"
            moved.append({"key": key, "name": row.get("name"), "team": "PON"})
        if is_released_id(key) or is_released_name(row.get("team") or "", row.get("name") or ""):
            row["roster_status"] = "Inactive"
    hitters = doc.setdefault("hitters", {})
    for key, row in hitters.items():
        if isinstance(row, dict) and (is_released_id(key) or is_released_id(row.get("mlb_id")) or norm(row.get("name")) in RELEASE_HITTER_NAMES):
            row["roster_status"] = "Inactive"
    doc["updated"] = NOW
    dump("advance_heatmaps.json", doc, compact=True)
    report["heatmaps"] = {"tedesco_moved": moved}


def hitter_stub(act: dict) -> dict:
    fill = HITTER_FILLS.get(act.get("id") or -1) or {}
    overall = {}
    line = fill.get("summer_line") or fill.get("lbprc_line") or {}
    if line:
        overall = {
            "pa": line.get("pa"),
            "avg": line.get("avg"),
            "ops": line.get("ops"),
            "so": line.get("so"),
            "bb": line.get("bb"),
            "source": line.get("source"),
        }
    return {
        "name": act["name"],
        "mlb_id": act.get("id"),
        "team": act["team"],
        "bats": act.get("bats"),
        "throws": act.get("throws"),
        "position": act.get("position"),
        "jersey": act.get("jersey"),
        "synergy_id": None,
        "overall": overall,
        "by_pitch_type": {},
        "vs_l_by_pitch_type": {},
        "vs_r_by_pitch_type": {},
        "risp_by_pitch_type": {},
        "headshot_url": (
            f"https://img.mlbstatic.com/mlb-photos/image/upload/c_fill,g_face,h_320,w_200/v1/people/{act['id']}/headshot/67/current"
            if act.get("id")
            else ""
        ),
        "spray_points": [],
        "spray_splits": {},
        "summer_line": fill.get("summer_line"),
        "lbprc_line": fill.get("lbprc_line"),
        "winter_line": fill.get("winter_line"),
        "source": fill.get("source"),
        "window_used": fill.get("window_used"),
        "no_data_note": fill.get("no_data_note"),
        "roster_status": "Active",
    }


def sync_advance_hitters(report: dict) -> None:
    doc = load("advance_opposing_hitters.json")
    rows = doc.setdefault("hitters", [])
    inactivated = []
    filled = []
    for row in rows:
        if is_released_id(row.get("mlb_id")) or is_released_name(row.get("team") or "", row.get("name") or "") or norm(row.get("name")) in RELEASE_HITTER_NAMES:
            row["roster_status"] = "Inactive"
            inactivated.append({"name": row.get("name"), "id": row.get("mlb_id"), "team": row.get("team")})
    for act in ACTIVATIONS:
        if act["role"] != "H":
            continue
        hit = None
        for row in rows:
            try:
                if act.get("id") is not None and int(row.get("mlb_id") or 0) == act["id"]:
                    hit = row
                    break
            except (TypeError, ValueError):
                pass
            if norm(row.get("name")) == norm(act["name"]) and row.get("team") == act["team"]:
                hit = row
                break
        if hit:
            hit["roster_status"] = "Active"
            hit["team"] = act["team"]
            hit["jersey"] = act.get("jersey")
            filled.append({"action": "update", "name": act["name"], "id": act.get("id")})
        else:
            rows.append(hitter_stub(act))
            fill = HITTER_FILLS.get(act.get("id") or -1) or {}
            filled.append({
                "action": "add",
                "name": act["name"],
                "id": act.get("id"),
                "source": fill.get("window_used"),
                "note": fill.get("no_data_note"),
            })
    doc["updated"] = NOW
    dump("advance_opposing_hitters.json", doc, compact=True)
    report["advance_hitters"] = {"inactivated": inactivated, "filled": filled}


def existing_one_page_row(one: dict, name: str, pid: int | None) -> dict | None:
    for pack in (one.get("teams") or {}).values():
        for row in pack.get("pitchers") or []:
            if pid is not None and row.get("mlb_id") == pid:
                return dict(row)
            if norm(row.get("name")) == norm(name):
                return dict(row)
    return None


def stub_one_page(act: dict, prior: dict | None) -> dict:
    row = prior or {}
    fill = PITCHER_FILLS.get(act.get("id") or -1) or {}
    return {
        "jersey": str(act.get("jersey") or row.get("jersey") or ""),
        "name": act["name"],
        "name_display": name_display(act["name"], act.get("throws") or row.get("throws")),
        "throws": act.get("throws") or row.get("throws") or "",
        "mlb_id": act.get("id") if act.get("id") is not None else row.get("mlb_id"),
        "velo": row.get("velo") or {"FB": "", "CB": "", "SL": "", "CH": "", "CT": "", "SPL": ""},
        "freq_r": row.get("freq_r") or "",
        "freq_l": row.get("freq_l") or "",
        "freq_risp_r": row.get("freq_risp_r") or "",
        "freq_risp_l": row.get("freq_risp_l") or "",
        "freq_html": row.get("freq_html") or "",
        "notes": row.get("notes") or fill.get("src") or "",
        "needs_data": not bool(row.get("velo") and any((row.get("velo") or {}).values())),
        "appeared_lbprc": bool(row.get("appeared_lbprc") or fill.get("lbprc_line")),
    }


def sync_one_page(report: dict) -> None:
    one = load("pitcher_one_page.json")
    off = load("official_active_pitchers.json")
    removed = []
    added = []
    for team, pack in (one.get("teams") or {}).items():
        official = off.get("teams", {}).get(team) or []
        old = pack.get("pitchers") or []
        by_name = {norm(r.get("name")): r for r in old}
        by_id = {}
        for r in old:
            try:
                by_id[int(r.get("mlb_id"))] = r
            except (TypeError, ValueError):
                pass
        new = []
        have = set()
        for o in official:
            prior = None
            try:
                prior = by_id.get(int(o.get("id")))
            except (TypeError, ValueError):
                prior = None
            if prior is None:
                prior = by_name.get(norm(o.get("name")))
            if prior is None:
                prior = existing_one_page_row(one, o.get("name") or "", o.get("id"))
            act = next((a for a in ACTIVATIONS if a["role"] == "P" and a["team"] == team and (a.get("id") == o.get("id") or norm(a["name"]) == norm(o.get("name")))), None)
            if act:
                row = stub_one_page(act, prior)
            else:
                row = dict(prior or {})
                row["name"] = o.get("name")
                row["jersey"] = o.get("jersey") or row.get("jersey") or ""
                if o.get("throws") and not row.get("throws"):
                    row["throws"] = o.get("throws")
                if o.get("id") is not None:
                    row["mlb_id"] = o.get("id")
                row.setdefault("name_display", name_display(row.get("name") or "", row.get("throws")))
                row.setdefault("velo", {"FB": "", "CB": "", "SL": "", "CH": "", "CT": "", "SPL": ""})
            new.append(row)
            have.add(norm(o.get("name")))
            if prior is None:
                added.append({"team": team, "name": o.get("name"), "id": o.get("id")})
        for old_row in old:
            if norm(old_row.get("name")) not in have:
                removed.append({"team": team, "name": old_row.get("name"), "id": old_row.get("mlb_id")})
        pack["pitchers"] = new
        pack["appeared_count"] = sum(1 for p in new if p.get("appeared_lbprc"))
    one["updated"] = NOW
    one["note"] = (
        "Velo bands from pregame arsenals when tracked. "
        "Roster gate: Dec 14 2026 official active pitchers only."
    )
    one["dec14_official_active_gate"] = {
        "updated": NOW,
        "removed_n": len(removed),
        "added_n": len(added),
        "removed": removed,
        "added": added,
    }
    dump("pitcher_one_page.json", one)
    report["one_page"] = {"removed": removed, "added": added}


def sync_tth(report: dict) -> None:
    doc = load("pregame_tth_pop.json")
    rows = doc.setdefault("players", [])
    changed = []
    for row in rows:
        if is_released_id(row.get("player_id")) or is_released_name(row.get("team") or "", row.get("name") or ""):
            row["status"] = "Inactive"
            changed.append({"action": "inactive", "name": row.get("name"), "id": row.get("player_id")})
        if int(row.get("player_id") or 0) == 805749:
            row["status"] = "Inactive"
    for act in ACTIVATIONS:
        hit = None
        for row in rows:
            if act.get("id") is not None and row.get("player_id") == act["id"] and row.get("team") == act["team"]:
                hit = row
                break
            if norm(row.get("name")) == norm(act["name"]) and row.get("team") == act["team"]:
                hit = row
                break
        if hit:
            hit["status"] = "Active"
            hit["jersey"] = str(act.get("jersey") or hit.get("jersey") or "")
            hit["team"] = act["team"]
            changed.append({"action": "activate", "name": act["name"], "id": act.get("id")})
        else:
            rows.append({
                "player_id": act.get("id"),
                "name": act["name"],
                "team": act["team"],
                "position": "P" if act["role"] == "P" else act.get("position") or "INF",
                "jersey": str(act.get("jersey") or ""),
                "status": "Active",
                "time_to_home": None,
                "catcher_pop_time": None,
                "catcher_arm": None,
                "notes": "",
            })
            changed.append({"action": "add", "name": act["name"], "id": act.get("id")})
    doc["updated"] = NOW
    dump("pregame_tth_pop.json", doc)
    report["tth"] = changed


def sync_spray(report: dict) -> None:
    doc = load("pregame_spray_charts.json")
    syn = doc.setdefault("synergy", [])
    added = []
    have = {(r.get("team"), norm(r.get("name"))) for r in syn}
    for act in ACTIVATIONS:
        if act["role"] != "H":
            continue
        key = (act["team"], norm(act["name"]))
        if key in have:
            continue
        syn.append({
            "name": act["name"],
            "synergy_id": None,
            "team": act["team"],
            "mlb_id": act.get("id"),
            "source": (HITTER_FILLS.get(act.get("id") or -1) or {}).get("window_used") or "no spray sample",
            "splits": [],
            "points": [],
            "note": (HITTER_FILLS.get(act.get("id") or -1) or {}).get("no_data_note") or "No spray sample attached.",
        })
        added.append(act["name"])
    dump("pregame_spray_charts.json", doc)
    report["spray"] = {"added_stubs": added}


def sync_whiff(report: dict) -> None:
    doc = load("card_whiff.json")
    rows = doc.setdefault("players", [])
    have = {int(r.get("id")) for r in rows if r.get("id") is not None}
    added = []
    if 681896 not in have:
        rows.append({
            "id": 681896,
            "name": "Anthony Hoopii-Tuionetoa",
            "team": "SAN",
            "role": "P",
            "wh": None,
            "wh_l": None,
            "wh_r": None,
            "swings": None,
            "window": "MiLB 2024 AA/AAA + 2026 A+ (not LBPRC)",
            "synergy_id": None,
        })
        added.append("Anthony Hoopii-Tuionetoa")
    dump("card_whiff.json", doc)
    report["card_whiff"] = {"added": added}


def sync_alert(report: dict) -> None:
    alert = {
        "updated": NOW,
        "season": "2026-27 LBPRC",
        "source": "Dec 14 2026 roster transactions",
        "changed": True,
        "ligapr_stats_ready": True,
        "added": [
            {"team": a["team"], "id": a.get("id"), "name": a["name"], "jersey": a.get("jersey")}
            for a in ACTIVATIONS
        ],
        "removed": [
            {"team": r["team"], "id": r.get("id"), "name": r["name"]}
            for r in RELEASES
            if r["name"] not in {"Narita Haruse", "Andres Disla"}
        ],
        "message": (
            "Dec 14 roster moves applied. SJU: Tenuta/Haruse out, Joan Gonzalez #55 in. "
            "SAN: Shed Long out, Hoopii confirmed active. MAY: Feliciano/Disla/Manzano out, Abad #44 and Mella #40 in. "
            "PON: Matsuura/Yamashiro/Yokogawa/Jose Rivera out; Marcano #49, Sanabria #46, Bustamante #43, Tedesco #48 in. "
            "CAR: Uchino/Tobita out, Ryan Garcia #59 and Stuka #67 in. "
            "CAG: DeMartini out; O'Donnell #52, Castillo #60, Padilla #38, Molina #37 in. "
            "Adrian Disla matched to Mayaguez 1B Arturo/Andres Disla. Alejandro Sanabria has no StatsAPI/Trackman/repo ID."
        ),
        "action_needed": [
            "Alejandro Sanabria activated by name/#46 only; no MLBAM/Trackman ID matched.",
            "Do not invent a Dec 14 lineup. Released names were dropped from the Dec 13 strategy pool.",
        ],
    }
    dump("roster_change_alert.json", alert)
    report["alert"] = alert["message"]


def verify(report: dict) -> None:
    off = load("official_active_pitchers.json")
    names = {(team, norm(r.get("name"))) for team, rows in off["teams"].items() for r in rows}
    ids = {(team, r.get("id")) for team, rows in off["teams"].items() for r in rows}
    problems = []
    for rel in RELEASES:
        if rel["role"] != "P":
            continue
        if (rel["team"], norm(rel["name"])) in names or (rel["team"], rel.get("id")) in ids:
            problems.append(f"released still official: {rel['team']} {rel['name']}")
    if ("SJU", 805749) in ids or ("SJU", "brady tedesco") in names:
        problems.append("Tedesco still official on SJU")
    if ("PON", 805749) not in ids:
        problems.append("Tedesco missing from PON official")
    if ("SAN", 681896) not in ids:
        problems.append("Hoopii missing from SAN official")
    rost = load("lbprc_2025_rosters.json")
    san = find_roster_row(rost["685"]["players"], pid=681896, name="Anthony Hoopii-Tuionetoa")
    if not san or san.get("status") != "Active":
        problems.append("Hoopii not Active on SAN roster")
    pon_ted = find_roster_row(rost["689"]["players"], pid=805749, name="Brady Tedesco")
    sju_ted = find_roster_row(rost["4087"]["players"], pid=805749, name="Brady Tedesco")
    if not pon_ted or pon_ted.get("status") != "Active":
        problems.append("Tedesco not Active on PON roster")
    if sju_ted and sju_ted.get("status") == "Active":
        problems.append("Tedesco still Active on SJU roster")
    one = load("pitcher_one_page.json")
    san_names = {norm(p.get("name")) for p in one["teams"]["SAN"]["pitchers"]}
    if "anthony hoopii-tuionetoa" not in san_names:
        problems.append("Hoopii missing from SAN one-page")
    pon_names = {norm(p.get("name")) for p in one["teams"]["PON"]["pitchers"]}
    if "brady tedesco" not in pon_names:
        problems.append("Tedesco missing from PON one-page")
    sju_names = {norm(p.get("name")) for p in one["teams"]["SJU"]["pitchers"]}
    if "brady tedesco" in sju_names:
        problems.append("Tedesco still on SJU one-page")
    gd = load("game_day_state.json")
    for team, slot in gd["strategy"]["teams"].items():
        ids_now = []
        if slot.get("sp") is not None:
            ids_now.append(slot.get("sp"))
        ids_now += slot.get("pen") or []
        ids_now += [x.get("id") if isinstance(x, dict) else x for x in (slot.get("lineup") or [])]
        ids_now += [x.get("id") if isinstance(x, dict) else x for x in (slot.get("bench") or [])]
        for pid in ids_now:
            if is_released_id(pid):
                problems.append(f"released id {pid} still in {team} strategy")
    report["verify_problems"] = problems


def main() -> None:
    report: dict[str, Any] = {
        "updated": NOW,
        "unmatched": [
            {
                "name": "Alejandro Sanabria",
                "team": "PON",
                "jersey": "46",
                "reason": "No StatsAPI, Trackman, or repo ID. Romeo Sanabria 703804 is a different player. Activated by name/jersey only.",
            }
        ],
        "name_notes": [
            "Adrian Disla matched to Mayaguez 1B Arturo Disla 815697 / Andres Disla -858813861.",
            "O'Donell mapped to Brendan O'Donnell LHP 812371.",
            "Alejandro Bustamante matched to the unique StatsAPI RHP 834289 (DSL Brewers Blue).",
            "Nick Padilla mapped to Nicholas Padilla 656820.",
            "Narita Haruse released via official/card ID -670692245; roster stub -3814123481 remains Inactive.",
        ],
    }
    sync_rosters(report)
    sync_official(report)
    sync_cards(report)
    sync_game_day(report)
    sync_positioning(report)
    sync_advance_pitchers(report)
    sync_arsenals(report)
    sync_heatmaps(report)
    sync_advance_hitters(report)
    sync_one_page(report)
    sync_tth(report)
    sync_spray(report)
    sync_whiff(report)
    sync_alert(report)
    verify(report)
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"verify_problems": report["verify_problems"], "unmatched": report["unmatched"]}, indent=2))


if __name__ == "__main__":
    main()
