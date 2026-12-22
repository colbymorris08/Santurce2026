#!/usr/bin/env python3
"""Apply the Monday Dec 21 2026 LBPRC roster moves and sync all six official 12.21.26 rosters.

Sources: runs/official_rosters/dec21/{SAN,CAR,CAG,PON,MAY}.docx + SJU.doc (textutil → SJU.txt),
parsed with the nov30 parsers into parsed_official.json.

Transactions (league communication, all confirmed in the docs):
  SAN  sign/activate Junior Guerra (RHP); Jorhan Castro (C) inactive.
  CAR  release Ted Stuka (RHP); sign/activate #23 Yoan López (RHP).
  CAG  release Yanquiel Fernández (OF); sign/activate #47 Shawon Dunston Jr.
  SJU  activate #29 Alexuan Vega (LHP); inactivate Leonardo Rodríguez (RHP).
  MAY  release Samuel Reyes (RHP); sign/activate Ryota Imai (RHP).
  PON  inactivate Nolan Arenado (INF); activate #72 Gabriel Rosado (C).

Every project Active row not on a doc active list is set Inactive (never deleted, so the
daily ligapr sync does not re-add a stub). New-player data comes from
runs/dec21_new_player_data.json (dec21_new_player_pull.py), DoradosLMB (Junior Guerra
Synergy LMB 2026 arsenal + heat map), and MLB StatsAPI season lines. Nothing is invented.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from copy import deepcopy
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import build_ligapr_daily as ligapr  # noqa: E402
from nov30_full_roster_sync import build_cur_index, canonicalize, last_first_key  # noqa: E402
from update_2026_27_rosters import stable_id  # noqa: E402

DATA = ROOT / "data"
DEST = ROOT / "runs" / "official_rosters" / "dec21"
CACHE = DATA / "_dec21_cache"
REPORT = ROOT / "runs" / "dec21_roster_sync_report.json"
PULL = ROOT / "runs" / "dec21_new_player_data.json"
DORADOS = Path.home() / "DoradosLMB" / "data"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

P_POS = {"P", "RHP", "LHP", "RHS", "LHS", "RHR", "LHR"}
IMAI_ID = stable_id("MAY", "Ryota Imai")

# Doc row (team, normalized doc name) → existing roster row id, or a new row spec.
MATCH_IDS = {
    ("MAY", "keury mella acosta"): 622492,
    ("PON", "alejandro bustamante"): 806628,  # official/advance/arsenal rows already use this id
    ("PON", "gabriel rosado"): -173185958,
    ("SJU", "alexuan vega"): -846506108,
}
MATCH_NAMES = {
    ("PON", "alejandro sanabia"): "Alex Sanabria",  # doc typo; only roster row has no id
}
NEW_ROWS = {
    ("SAN", "junior guerra"): {"id": 448855, "name": "Junior Guerra", "position": "P", "throws": "R", "bats": "R"},
    ("CAR", "yoan lopez"): {"id": 661255, "name": "Yoan López", "position": "P", "throws": "R", "bats": "R"},
    ("CAG", "shawon dunston"): {"id": 595937, "name": "Shawon Dunston Jr.", "position": "OF", "throws": "R", "bats": "L"},
    ("MAY", "imai ryota"): {"id": IMAI_ID, "name": "Ryota Imai", "position": "P", "throws": "R", "bats": None},
    ("SJU", "shed long"): {"id": 643418, "name": "Shed Long Jr.", "position": "INF", "throws": "R", "bats": "L"},
}

MOVES = [
    {"team": "SAN", "action": "sign_activate", "name": "Junior Guerra", "id": 448855, "jersey": "", "pos": "RHP"},
    {"team": "SAN", "action": "inactivate", "name": "Jorhan Castro", "id": -574284888, "pos": "C",
     "note": "Already Inactive on the site; not on the 12.21.26 SAN doc (MLBAM 835729)."},
    {"team": "CAR", "action": "release", "name": "Ted Stuka", "id": 682247, "pos": "RHP"},
    {"team": "CAR", "action": "sign_activate", "name": "Yoan López", "id": 661255, "jersey": "23", "pos": "RHP"},
    {"team": "CAG", "action": "release", "name": "Yanquiel Fernandez", "id": 692585, "pos": "OF"},
    {"team": "CAG", "action": "sign_activate", "name": "Shawon Dunston Jr.", "id": 595937, "jersey": "47", "pos": "OF",
     "note": "Listed OF on the CAG doc (StatsAPI primary LF)."},
    {"team": "SJU", "action": "activate", "name": "Alexuan Vega", "id": -846506108, "jersey": "29", "pos": "LHP",
     "note": "Already Active #29 on the site; MLBAM 681583."},
    {"team": "SJU", "action": "inactivate", "name": "Leonardo Rodriguez", "id": -426239217, "pos": "RHP"},
    {"team": "MAY", "action": "release", "name": "Samuel Reyes", "id": 672795, "pos": "RHP"},
    {"team": "MAY", "action": "sign_activate", "name": "Ryota Imai", "id": IMAI_ID, "jersey": "", "pos": "RHP",
     "note": "Doc lists 'Imai Ryota' (JAP, DOB 8/4/2002), no jersey. No MLBAM/StatsAPI record."},
    {"team": "PON", "action": "inactivate", "name": "Nolan Arenado", "id": 571448, "pos": "INF"},
    {"team": "PON", "action": "activate", "name": "Gabriel Rosado", "id": -173185958, "jersey": "72", "pos": "C",
     "note": "Doc and StatsAPI Ponce roster both list Rosado as #72 (#35 is Harold Cortijo). MLBAM 815531."},
]

MLBAM = {-173185958: 815531, -846506108: 681583, -574284888: 835729}


def load(name: str) -> Any:
    return json.loads((DATA / name).read_text())


def dump(name: str, doc: Any, *, compact: bool = False) -> None:
    if compact:
        text = json.dumps(doc, ensure_ascii=False, separators=(",", ":"))
    else:
        text = json.dumps(doc, indent=2, ensure_ascii=False) + "\n"
    (DATA / name).write_text(text)


def nk(name: str) -> str:
    return ligapr.norm_name(name or "")


def ival(v) -> int:
    try:
        return int(v)
    except (TypeError, ValueError):
        return 0


def get_json(name: str, url: str) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if p.exists():
        return json.loads(p.read_text())
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    doc = json.loads(urllib.request.urlopen(req, timeout=60).read())
    p.write_text(json.dumps(doc))
    return doc


def season_stat(pid: int, group: str, sport: int, season: int) -> tuple[dict, dict]:
    doc = get_json(f"yby_{pid}_{group}_{sport}.json",
                   f"https://statsapi.mlb.com/api/v1/people/{pid}/stats?stats=yearByYear&group={group}&sportId={sport}")
    for st in doc.get("stats") or []:
        for sp in st.get("splits") or []:
            if int(sp.get("season") or 0) == season and sp.get("team"):
                return sp["stat"], sp
    return {}, {}


def pitch_line(pid: int, sport: int, season: int, season_label: str, league: str, level: str) -> dict | None:
    st, sp = season_stat(pid, "pitching", sport, season)
    if not st:
        return None
    return {
        "team_name": sp["team"]["name"], "season": season_label, "league": league,
        "league_name": (sp.get("league") or {}).get("name"), "level": level,
        "ip": st.get("inningsPitched"), "g": st.get("gamesPlayed"), "gs": st.get("gamesStarted"),
        "k": st.get("strikeOuts"), "bb": st.get("baseOnBalls"), "era": st.get("era"), "whip": st.get("whip"),
        "h": st.get("hits"), "hr": st.get("homeRuns"), "bf": st.get("battersFaced"),
        "avg": st.get("avg"), "ops": st.get("ops"),
        "source": f"MLB Stats API {season} {(sp.get('league') or {}).get('name')} pitching (sportId {sport})",
    }


def hit_line(pid: int, sport: int, season: int, season_label: str, league: str, level: str) -> dict | None:
    st, sp = season_stat(pid, "hitting", sport, season)
    if not st:
        return None
    return {
        "team_name": sp["team"]["name"], "season": season_label, "league": league,
        "league_name": (sp.get("league") or {}).get("name"), "level": level,
        "g": st.get("gamesPlayed"), "pa": st.get("plateAppearances"), "ab": st.get("atBats"),
        "h": st.get("hits"), "doubles": st.get("doubles"), "triples": st.get("triples"), "hr": st.get("homeRuns"),
        "avg": float(st["avg"]) if st.get("avg") else None, "obp": float(st["obp"]) if st.get("obp") else None,
        "slg": float(st["slg"]) if st.get("slg") else None, "ops": float(st["ops"]) if st.get("ops") else None,
        "so": st.get("strikeOuts"), "bb": st.get("baseOnBalls"), "sb": st.get("stolenBases"),
        "source": f"MLB Stats API {season} {(sp.get('league') or {}).get('name')} hitting (sportId {sport})",
    }


# ---------------------------------------------------------------- rosters

def sync_rosters(official: dict, report: dict) -> dict[str, dict[str, list]]:
    rost = load("lbprc_2025_rosters.json")
    out: dict[str, dict[str, list]] = {}
    doc_rows: dict[str, list[tuple[dict, dict]]] = {}
    for pack in rost.values():
        team = pack.get("teamAbbrev")
        if team not in official:
            continue
        players = pack.setdefault("players", [])
        index = build_cur_index(players, team)
        matched: set[int] = set()
        log = {"added": [], "reactivated": [], "inactivated": [], "jersey": [], "unmatched": []}
        pairs: list[tuple[dict, dict]] = []
        for row in official[team]["active"]:
            key = (team, row["norm"].lower())
            hit = None
            if key in MATCH_IDS:
                hit = next((p for p in players if ival(p.get("id")) == MATCH_IDS[key]), None)
            elif key in MATCH_NAMES:
                hit = next((p for p in players if p.get("name") == MATCH_NAMES[key]), None)
            elif key in NEW_ROWS:
                spec = NEW_ROWS[key]
                hit = next((p for p in players if ival(p.get("id")) == spec["id"]), None)
                if hit is None:
                    hit = {"id": spec["id"], "name": spec["name"], "position": spec["position"],
                           "jersey": row.get("jersey") or "", "status": "Active", "source": "official_roster_dec21"}
                    if spec.get("throws"):
                        hit["throws"] = spec["throws"]
                    if spec.get("bats"):
                        hit["bats"] = spec["bats"]
                    players.append(hit)
                    log["added"].append({"id": spec["id"], "name": spec["name"], "jersey": hit["jersey"]})
            else:
                c = canonicalize(team, row["norm"])
                for k in (row["norm"], c, last_first_key(row["norm"]), last_first_key(c)):
                    if k in index:
                        hit = index[k]
                        break
                if hit is None:
                    parts = c.split()
                    cands = [p for p in players
                             if len(canonicalize(team, p.get("name") or "").split()) >= 2
                             and canonicalize(team, p.get("name") or "").split()[-1] == parts[-1]
                             and canonicalize(team, p.get("name") or "").split()[0][:3] == parts[0][:3]]
                    if len(cands) == 1:
                        hit = cands[0]
            if hit is None:
                log["unmatched"].append(row["name"])
                continue
            matched.add(id(hit))
            if (hit.get("status") or "Active") != "Active":
                hit["status"] = "Active"
                log["reactivated"].append({"id": hit.get("id"), "name": hit.get("name")})
            dj = str(row.get("jersey") or "")
            if dj and str(hit.get("jersey") or "") != dj:
                log["jersey"].append({"id": hit.get("id"), "name": hit.get("name"), "from": hit.get("jersey") or "", "to": dj})
                hit["jersey"] = dj
            if ival(hit.get("id")) in MLBAM:
                hit["mlbam"] = MLBAM[ival(hit.get("id"))]
            pairs.append((row, hit))
        for p in players:
            if id(p) in matched:
                continue
            if (p.get("status") or "Active") == "Active":
                p["status"] = "Inactive"
                log["inactivated"].append({"id": p.get("id"), "name": p.get("name"), "pos": p.get("position"),
                                           "jersey": p.get("jersey"), "stub": str(p.get("source") or "") == "ligapr_equipo_sync"
                                           or ival(p.get("id")) < 0})
        out[team] = log
        doc_rows[team] = pairs
    dump("lbprc_2025_rosters.json", rost)
    report["rosters"] = out
    return doc_rows


def sync_official(doc_rows: dict, report: dict) -> None:
    off = load("official_active_pitchers.json")
    teams = off.setdefault("teams", {})
    changes = {}
    for team, pairs in doc_rows.items():
        old = teams.get(team) or []
        old_by_id = {ival(r.get("id")): r for r in old if r.get("id") is not None}
        old_by_name = {nk(r.get("name")): r for r in old}
        doc_p = [(row, hit) for row, hit in pairs if row.get("pos") == "P" or str(hit.get("position") or "").upper() in P_POS]
        new_rows = []
        for row, hit in doc_p:
            pid = hit.get("id")
            prev = old_by_id.get(ival(pid)) if pid is not None else None
            prev = prev or old_by_name.get(nk(hit.get("name")))
            entry = dict(prev or {})
            entry["name"] = (prev or {}).get("name") or hit.get("name")
            if pid is not None:
                entry["id"] = ival(pid)
            entry["jersey"] = str(row.get("jersey") or hit.get("jersey") or entry.get("jersey") or "")
            entry["throws"] = entry.get("throws") or hit.get("throws") or ""
            new_rows.append(entry)
        old_order = {nk(r.get("name")): i for i, r in enumerate(old)}
        new_rows.sort(key=lambda r: old_order.get(nk(r.get("name")), 10_000))
        removed = [r.get("name") for r in old if nk(r.get("name")) not in {nk(x["name"]) for x in new_rows}]
        added = [r.get("name") for r in new_rows if nk(r.get("name")) not in old_order]
        jersey = [{"name": r["name"], "from": (old_by_name.get(nk(r["name"])) or {}).get("jersey"), "to": r["jersey"]}
                  for r in new_rows if nk(r["name"]) in old_by_name and str((old_by_name[nk(r["name"])]).get("jersey") or "") != r["jersey"]]
        teams[team] = new_rows
        changes[team] = {"n": len(new_rows), "added": added, "removed": removed, "jersey": jersey}
    off["updated"] = NOW
    off["note"] = (
        "Dec 21 2026 official LBPRC rosters (12.21.26 docs, all six teams). SAN +Junior Guerra; "
        "CAR -Stuka +Yoan López #23; MAY -Samuel Reyes +Ryota Imai; SJU -Leonardo Rodríguez (Alexuan Vega #29 active); "
        "CAG -Whorff (not on doc); SAN -Trentadue (not on doc)."
    )
    dump("official_active_pitchers.json", off)
    report["official_active_pitchers"] = changes


def active_keys() -> tuple[dict[str, set[int]], dict[str, set[str]]]:
    ids: dict[str, set[int]] = {}
    names: dict[str, set[str]] = {}
    for pack in load("lbprc_2025_rosters.json").values():
        team = pack.get("teamAbbrev")
        act = [p for p in pack.get("players") or [] if (p.get("status") or "Active") == "Active"]
        ids[team] = {ival(p.get("id")) for p in act} - {0}
        names[team] = {nk(p.get("name")) for p in act}
    return ids, names


def inactive_ids(report: dict) -> dict[str, set[int]]:
    act, _ = active_keys()
    return {team: {ival(r["id"]) for r in log["inactivated"] if ival(r.get("id"))} - act.get(team, set())
            for team, log in report["rosters"].items()}


def inactive_names(report: dict) -> dict[str, set[str]]:
    """Real players only: stale ligapr stub spellings (e.g. 'William Simoneit') must not knock out
    the active canonical row elsewhere."""
    _, act = active_keys()
    move_ids = {m["id"] for m in MOVES}
    return {team: {nk(r["name"]) for r in log["inactivated"] if not r.get("stub") or ival(r.get("id")) in move_ids}
            - act.get(team, set())
            for team, log in report["rosters"].items()}


# ---------------------------------------------------------------- new-player data

def guerra_from_dorados() -> tuple[dict, dict, dict]:
    ars = next(p for p in json.loads((DORADOS / "pregame_pitcher_arsenals.json").read_text())["pitchers"]
               if ival(p.get("player_id")) == 448855)
    heat = json.loads((DORADOS / "advance_heatmaps.json").read_text())["pitchers"]["448855"]
    card = next(p for p in json.loads((DORADOS / "pregame_card_stats.json").read_text())["players"]
                if ival(p.get("id")) == 448855)
    return deepcopy(ars), deepcopy(heat), deepcopy(card)


def build_new_players() -> dict[str, Any]:
    pull = json.loads(PULL.read_text())
    g_ars, g_heat, g_card = guerra_from_dorados()
    g_ars["arsenal"] = [a for a in g_ars["arsenal"] if a.get("type") not in {"PO"}]
    g_cm = g_ars.get("count_mix") or {}
    guerra_summer = pitch_line(448855, 23, 2026, "Summer 2026", "LMB", "LMB")
    guerra_winter = pitch_line(448855, 17, 2026, "Winter 2026-27", "LVBP", "Winter")
    g_src = "Synergy LMB 2026 Conspiradores de Querétaro (1,366 pitches; via DoradosLMB); movement MLB 2021"
    guerra = {
        "name": "Junior Guerra", "team": "SAN", "throws": "R", "player_id": 448855, "mlb_id": 448855,
        "synergy_id": g_ars.get("synergy_id"), "pitches": g_ars.get("pitches_n"),
        "arsenal": g_ars["arsenal"], "platoon": g_ars.get("platoon") or {}, "count_mix": g_cm,
        "usage_by_count": {k: v for k, v in g_cm.items() if k != "overall"},
        "count_hand_mix": g_ars.get("count_hand_mix") or {},
        "synergy_hand_n": {"vs_LHH": (g_ars.get("usage_vs_hand") or {}).get("vs_LHH", {}).get("n"),
                           "vs_RHH": (g_ars.get("usage_vs_hand") or {}).get("vs_RHH", {}).get("n")},
        "synergy_hand_source": "Synergy LMB 2026 (DoradosLMB)", "synergy_count_source": "Synergy LMB 2026 (DoradosLMB)",
        "movement_source": g_ars.get("movement_source"), "ps_season": g_ars.get("ps_season"), "ps_source": g_ars.get("ps_source"),
        "summer_line": guerra_summer, "winter_line": guerra_winter,
        "source": g_src, "window_used": "LMB 2026 (Synergy)", "view": "hitter", "roster_status": "Active",
        "note": ("Signed by Santurce Dec 21. No 2026-27 LBPRC sample yet. Pitch mix / usage / heat map: Synergy LMB 2026 "
                 "Querétaro (1,366 pitches). Winter 2026-27 LVBP Margarita: 12 GS, 61.2 IP, 5.84 ERA."),
    }
    g_heat.update({"team": "SAN", "mlb_id": 448855, "window": "LMB 2026 (Synergy)", "window_used": "LMB 2026 (Synergy)",
                   "complete": True, "sources": {"Synergy LMB 2026": g_heat.get("located")}})
    g_card_p = dict(g_card.get("pitcher") or {})
    g_card_p["src"] = "LMB 2026 Querétaro (Synergy; not LBPRC)"
    g_card_p["summer_line"] = guerra_summer
    g_card_p["winter_line"] = guerra_winter

    y = pull["yoan_lopez"]
    ya = y["arsenal"]
    yoan_winter = pitch_line(661255, 17, 2026, "Winter 2026-27", "LMP", "Winter")
    yoan_summer = pitch_line(661255, 23, 2025, "Summer 2025", "LMB", "LMB")
    y_note = ("Signed by Carolina Dec 21. No 2026-27 LBPRC sample. Winter 2026-27 LMP Los Mochis: 25 G, 25.2 IP, 5.26 ERA. "
              "Pitch mix / velo / movement are from his latest tracked pitch-type sample (2022 MLB Mets, 197 pitches); "
              "LMB 2025 and LMP 2026 feeds carry location only, which drives the heat map (1,203 located pitches).")
    yoan = {
        "name": "Yoan López", "team": "CAR", "throws": "R", "player_id": 661255, "mlb_id": 661255, "synergy_id": None,
        "pitches": ya["pitches"], "arsenal": ya["arsenal"], "platoon": ya["platoon"], "count_mix": ya["count_mix"],
        "usage_by_count": ya["usage_by_count"], "count_hand_mix": ya["count_hand_mix"],
        "synergy_hand_n": ya["hand_n"], "synergy_hand_source": y["arsenal_source"],
        "movement_source": y["arsenal_source"], "statcast_source": y["arsenal_source"],
        "summer_line": yoan_summer, "winter_line": yoan_winter, "source": y["arsenal_source"],
        "window_used": "Pitch mix MLB 2022; heat LMB 2025 + LMP 2026", "view": "hitter", "roster_status": "Active",
        "note": y_note,
    }
    yh = y["heat"]
    yoan_heat = {"located": yh["located"], "vs_r": yh["vs_r"], "vs_l": yh["vs_l"], "name": "Yoan López", "team": "CAR",
                 "synergy_id": None, "mlb_id": 661255, "window": y["heat_window"], "window_used": y["heat_window"],
                 "raw": yh["raw"], "kept": yh["kept"], "complete": True, "sources": yh["sources"]}
    yw = yoan_winter or {}
    bf = ival(yw.get("bf"))
    yoan_card_p = {
        "bf": bf, "k": round(100 * ival(yw.get("k")) / bf, 1) if bf else None,
        "bb": round(100 * ival(yw.get("bb")) / bf, 1) if bf else None, "gb": None,
        "avg": float(yw["avg"]) if yw.get("avg") else None, "ops": float(yw["ops"]) if yw.get("ops") else None,
        "wh": None, "gs": ival(yw.get("gs")), "src": "LMP 2026-27 Los Mochis (MLB StatsAPI; not LBPRC)",
        "summer_line": yoan_summer, "winter_line": yoan_winter,
    }

    d = pull["dunston"]
    d_line = hit_line(595937, 23, 2023, "Summer 2023", "ALPB", "IND")
    d_src = "ALPB 2023 Lancaster Barnstormers (MLB StatsAPI Trackman feeds); latest pro sample"
    dunston = {
        "name": "Shawon Dunston Jr.", "mlb_id": 595937, "team": "CAG", "bats": "L", "throws": "R", "position": "OF",
        "jersey": "47", "synergy_id": None, "overall": d["overall"],
        **{k: d[k] for k in d if k.endswith("_by_pitch_type") or k == "by_pitch_type"},
        "spray_points": d["spray_points"], "spray_splits": d["spray_splits"],
        "headshot_url": "https://img.mlbstatic.com/mlb-photos/image/upload/c_fill,g_face,h_320,w_200/v1/people/595937/headshot/67/current",
        "summer_line": d_line, "lbprc_line": None, "winter_line": None,
        "source": d_src, "window_used": "ALPB 2023 (latest pro sample)", "roster_status": "Active",
        "no_data_note": ("Signed by Caguas Dec 21 (FBAPR Double-A). No 2024-2026 pro or 2026-27 LBPRC sample on StatsAPI. "
                         "Profile, heat map and spray from 2023 Atlantic League Lancaster: 73 G, 264 PA, .809 OPS (pitch-level)."),
    }
    dh = d["heat"]
    dunston_heat = {"located": dh["located"], "vs_r": dh["vs_r"], "vs_l": dh["vs_l"], "name": "Shawon Dunston Jr.",
                    "team": "CAG", "synergy_id": None, "mlb_id": 595937, "window": "ALPB 2023",
                    "window_used": "ALPB 2023 (MLB StatsAPI Trackman)", "raw": dh["raw"], "kept": dh["kept"],
                    "complete": True, "sources": dh["sources"]}
    ov = d["overall"]
    d_pa = ival((d_line or {}).get("pa"))
    vs_r_sw = sum(b["swings"] for b in d["vs_r_by_pitch_type"])
    vs_l_sw = sum(b["swings"] for b in d["vs_l_by_pitch_type"])
    dunston_card_h = {
        "pa": d_pa or ov["pa"], "k": round(100 * ival((d_line or {}).get("so")) / d_pa, 1) if d_pa else None,
        "gb": ov["gb_pct"], "avg": (d_line or {}).get("avg"), "ops": (d_line or {}).get("ops"), "wh": ov["whiff_pct"],
        "wh_l": round(100 * sum(b["whiffs"] for b in d["vs_l_by_pitch_type"]) / vs_l_sw, 1) if vs_l_sw else None,
        "wh_r": round(100 * sum(b["whiffs"] for b in d["vs_r_by_pitch_type"]) / vs_r_sw, 1) if vs_r_sw else None,
        "sb": (d_line or {}).get("sb"), "src": "ALPB 2023 Lancaster (MLB StatsAPI; latest pro sample, not LBPRC)",
    }

    imai = {
        "name": "Ryota Imai", "team": "MAY", "throws": "R", "player_id": IMAI_ID, "mlb_id": IMAI_ID, "synergy_id": None,
        "pitches": 0, "arsenal": [], "platoon": {}, "count_mix": {}, "usage_by_count": {}, "count_hand_mix": {},
        "summer_line": None, "winter_line": None, "lbprc_line": None, "view": "hitter", "roster_status": "Active",
        "source": "no data", "note": ("Signed by Mayagüez Dec 21 (doc: 'Imai Ryota', RHP, JAP, DOB 8/4/2002). No MLB StatsAPI, "
                                      "Savant, Trackman or Synergy record found. No pitch mix, line or heat map attached."),
    }

    return {
        "guerra": guerra, "guerra_heat": g_heat, "guerra_card": g_card_p,
        "yoan": yoan, "yoan_heat": yoan_heat, "yoan_card": yoan_card_p,
        "dunston": dunston, "dunston_heat": dunston_heat, "dunston_card": dunston_card_h,
        "imai": imai,
        "vega_line": pitch_line(681583, 17, 2026, "Winter 2026-27", "LBPRC", "Winter"),
        "rosado_line": hit_line(815531, 16, 2026, "Summer 2026", "FCL", "Rk"),
    }


def upsert(rows: list[dict], new: dict, id_keys=("player_id", "mlb_id")) -> str:
    pid = ival(new.get("player_id") or new.get("mlb_id"))
    for i, r in enumerate(rows):
        if any(ival(r.get(k)) == pid for k in id_keys) or (nk(r.get("name")) == nk(new["name"]) and r.get("team") == new["team"]):
            keep = {k: v for k, v in r.items() if k in ("arm_slot_image", "arsenal_image", "arsenal_image_note")}
            rows[i] = {**new, **keep}
            return "update"
    rows.append(new)
    return "add"


def mark_inactive(rows: list[dict], gone_ids: dict[str, set[int]], gone_names: dict[str, set[str]],
                  id_keys=("player_id", "mlb_id", "id"), field="roster_status") -> list[str]:
    hits = []
    for r in rows:
        team = r.get("team")
        if team not in gone_ids:
            continue
        ids = {ival(r.get(k)) for k in id_keys} - {0}
        if ids & gone_ids[team] or nk(r.get("name")) in gone_names[team]:
            if r.get(field) != "Inactive":
                r[field] = "Inactive"
                hits.append(f"{team} {r.get('name')}")
    return hits


def sync_pitcher_files(np_: dict, report: dict, gone_ids, gone_names) -> None:
    adv = load("advance_opposing_pitchers.json")
    ars = load("pregame_pitcher_arsenals.json")
    log = {"advance": {}, "arsenal": {}}
    for key in ("guerra", "yoan", "imai"):
        row = np_[key]
        log["advance"][row["name"]] = upsert(adv["pitchers"], deepcopy(row))
        a_row = {k: v for k, v in deepcopy(row).items() if k not in {"roster_status"}}
        log["arsenal"][row["name"]] = upsert(ars["pitchers"], a_row)
    # Vega: already fully covered; refresh team flag, LBPRC line, MLBAM cross-ref.
    for rows in (adv["pitchers"], ars["pitchers"]):
        for r in rows:
            if nk(r.get("name")) == "alexuanvega":
                r["team"] = "SJU"
                r["roster_status"] = "Active"
                r["mlbam"] = 681583
                if np_["vega_line"]:
                    r["lbprc_line"] = {**(r.get("lbprc_line") or {}), **np_["vega_line"], "team": "SJU"}
    log["advance_inactive"] = mark_inactive(adv["pitchers"], gone_ids, gone_names)
    log["arsenal_inactive"] = mark_inactive(ars["pitchers"], gone_ids, gone_names)
    adv["updated"] = NOW
    ars["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)
    dump("pregame_pitcher_arsenals.json", ars, compact=True)
    report["pitcher_files"] = log


def sync_hitter_files(np_: dict, report: dict, gone_ids, gone_names) -> None:
    adv = load("advance_opposing_hitters.json")
    log = {"dunston": upsert(adv["hitters"], deepcopy(np_["dunston"]), id_keys=("mlb_id",))}
    for r in adv["hitters"]:
        if nk(r.get("name")) == "gabrielrosado" and r.get("team") == "PON":
            r["mlb_id"] = 815531
            r["jersey"] = "72"
            r["roster_status"] = "Active"
            r["headshot_url"] = ("https://img.mlbstatic.com/mlb-photos/image/upload/c_fill,g_face,h_320,w_200/v1/people/"
                                 "815531/headshot/milb/current")
            if np_["rosado_line"] and not (r.get("summer_line") or {}).get("pa"):
                r["summer_line"] = np_["rosado_line"]
            log["rosado"] = "update"
    log["inactive"] = mark_inactive(adv["hitters"], gone_ids, gone_names, id_keys=("mlb_id", "id"))
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)
    report["hitter_files"] = log


def sync_heatmaps(np_: dict, report: dict) -> None:
    hm = load("advance_heatmaps.json")
    hm["pitchers"]["448855"] = np_["guerra_heat"]
    hm["pitchers"]["661255"] = np_["yoan_heat"]
    hm["hitters"]["mlb:595937"] = np_["dunston_heat"]
    for rec in hm["hitters"].values():
        if isinstance(rec, dict) and nk(rec.get("name")) == "gabrielrosado":
            rec["mlb_id"] = 815531
    hm["updated"] = NOW
    dump("advance_heatmaps.json", hm, compact=True)
    report["heatmaps"] = {
        "Junior Guerra": np_["guerra_heat"]["located"], "Yoan López": np_["yoan_heat"]["located"],
        "Shawon Dunston Jr.": np_["dunston_heat"]["located"],
    }


def sync_cards(np_: dict, report: dict, gone_ids, gone_names) -> None:
    card = load("pregame_card_stats.json")
    players = card["players"]
    log = {"inactive": [], "upsert": []}
    for p in players:
        team = p.get("team")
        if team in gone_ids and (ival(p.get("id")) in gone_ids[team] or nk(p.get("name")) in gone_names[team]):
            if p.get("roster_status") != "Inactive":
                p["roster_status"] = "Inactive"
                p["status"] = "Inactive"
                log["inactive"].append(f"{team} {p.get('name')}")
    new_rows = [
        {"id": 448855, "name": "Junior Guerra", "team": "SAN", "roster_pos": "P", "jersey": "", "role": "P",
         "bats": "R", "throws": "R", "hitter": None, "pitcher": np_["guerra_card"]},
        {"id": 661255, "name": "Yoan López", "team": "CAR", "roster_pos": "P", "jersey": "23", "role": "P",
         "bats": "R", "throws": "R", "hitter": None, "pitcher": np_["yoan_card"]},
        {"id": IMAI_ID, "name": "Ryota Imai", "team": "MAY", "roster_pos": "P", "jersey": "", "role": "P",
         "bats": None, "throws": "R", "hitter": None, "pitcher": {"src": "no data (no StatsAPI / Savant / Synergy record)"}},
        {"id": 595937, "name": "Shawon Dunston Jr.", "team": "CAG", "roster_pos": "OF", "jersey": "47", "role": "H",
         "bats": "L", "throws": "R", "hitter": np_["dunston_card"], "pitcher": None},
    ]
    for row in new_rows:
        row["last"] = row["name"].replace(" Jr.", "").split()[-1].upper()
        row["roster_status"] = "Active"
        row["status"] = "Active"
        hit = next((i for i, p in enumerate(players) if ival(p.get("id")) == row["id"]
                    or (nk(p.get("name")) == nk(row["name"]) and p.get("team") == row["team"])), None)
        if hit is None:
            players.append(row)
            log["upsert"].append(("add", row["name"]))
        else:
            players[hit].update(row)
            log["upsert"].append(("update", row["name"]))
    for p in players:
        if nk(p.get("name")) == "gabrielrosado" and p.get("team") == "PON":
            p.update({"roster_status": "Active", "status": "Active", "jersey": "72", "mlbam": 815531})
        if nk(p.get("name")) == "alexuanvega" and p.get("team") == "SJU":
            p.update({"roster_status": "Active", "status": "Active", "jersey": "29", "mlbam": 681583})
    card["generated"] = NOW
    dump("pregame_card_stats.json", card)
    report["card_stats"] = log


def sync_whiff(np_: dict, report: dict) -> None:
    doc = load("card_whiff.json")
    rows = doc.setdefault("players", [])
    have = {ival(r.get("id")) for r in rows}
    g = np_["guerra_card"]
    d = np_["dunston_card"]
    adds = [
        {"id": 448855, "name": "Junior Guerra", "team": "SAN", "role": "P", "wh": g.get("wh"), "wh_l": None, "wh_r": None,
         "swings": None, "window": "LMB 2026 (Synergy)", "synergy_id": np_["guerra"].get("synergy_id")},
        {"id": 595937, "name": "Shawon Dunston Jr.", "team": "CAG", "role": "H", "wh": d.get("wh"), "wh_l": d.get("wh_l"),
         "wh_r": d.get("wh_r"), "swings": np_["dunston"]["overall"]["swings"], "window": "ALPB 2023", "synergy_id": None},
    ]
    added = []
    for a in adds:
        if a["id"] not in have:
            rows.append(a)
            added.append(a["name"])
    dump("card_whiff.json", doc)
    report["card_whiff"] = added


def sync_tth(report: dict, gone_ids, gone_names) -> None:
    doc = load("pregame_tth_pop.json")
    rows = doc.setdefault("players", [])
    log = {"inactive": mark_inactive(rows, gone_ids, gone_names, id_keys=("player_id",), field="status"), "added": []}
    for pid, name, team, pos, jersey in (
        (448855, "Junior Guerra", "SAN", "P", ""), (661255, "Yoan López", "CAR", "P", "23"),
        (IMAI_ID, "Ryota Imai", "MAY", "P", ""), (595937, "Shawon Dunston Jr.", "CAG", "OF", "47"),
        (643418, "Shed Long Jr.", "SJU", "INF", "33"),
    ):
        if any(ival(r.get("player_id")) == pid and r.get("team") == team for r in rows):
            continue
        rows.append({"player_id": pid, "name": name, "team": team, "position": pos, "jersey": jersey, "status": "Active",
                     "time_to_home": None, "catcher_pop_time": None, "catcher_arm": None, "notes": ""})
        log["added"].append(name)
    for r in rows:
        if nk(r.get("name")) == "gabrielrosado" and r.get("team") == "PON":
            r["status"] = "Active"
            r["jersey"] = "72"
    doc["updated"] = NOW
    dump("pregame_tth_pop.json", doc)
    report["tth"] = log


def sync_spray(np_: dict, report: dict) -> None:
    doc = load("pregame_spray_charts.json")
    syn = doc.setdefault("synergy", [])
    d = np_["dunston"]
    entry = {"name": d["name"], "synergy_id": None, "team": "CAG", "mlb_id": 595937,
             "source": "MLB StatsAPI ALPB 2023 hitData (Gameday coords → feet)", "splits": d["spray_splits"],
             "points": d["spray_points"], "note": "Latest pro sample (2023 Atlantic League); not LBPRC."}
    i = next((i for i, r in enumerate(syn) if ival(r.get("mlb_id")) == 595937 or nk(r.get("name")) == nk(d["name"])), None)
    if i is None:
        syn.append(entry)
    else:
        syn[i] = entry
    dump("pregame_spray_charts.json", doc)
    report["spray"] = {"Shawon Dunston Jr.": len(d["spray_points"])}


def move_shed_long(report: dict) -> None:
    """SJU 12.21.26 doc lists Shed Long #33 active (released by SAN Dec 14); reuse his existing profile."""
    moved = []
    adv = load("advance_opposing_hitters.json")
    for r in adv["hitters"]:
        if ival(r.get("mlb_id")) == 643418:
            r.update({"team": "SJU", "roster_status": "Active", "jersey": "33"})
            moved.append("advance_opposing_hitters")
    dump("advance_opposing_hitters.json", adv, compact=True)
    hm = load("advance_heatmaps.json")
    for key, rec in hm["hitters"].items():
        if isinstance(rec, dict) and (key == "mlb:643418" or ival(rec.get("mlb_id")) == 643418 or nk(rec.get("name")) == "shedlong"):
            rec["team"] = "SJU"
            moved.append(f"advance_heatmaps[{key}]")
    dump("advance_heatmaps.json", hm, compact=True)
    card = load("pregame_card_stats.json")
    for p in card["players"]:
        if ival(p.get("id")) == 643418:
            p.update({"team": "SJU", "roster_status": "Active", "status": "Active", "jersey": "33"})
            moved.append("pregame_card_stats")
    dump("pregame_card_stats.json", card)
    report["shed_long_to_sju"] = moved


def sync_game_day(report: dict, gone_ids) -> None:
    gd = load("game_day_state.json")
    teams = (gd.get("strategy") or {}).get("teams") or {}
    drops = {}
    for team, slot in teams.items():
        gone = gone_ids.get(team) or set()
        if not gone:
            continue
        before = {"sp": slot.get("sp"), "pen": list(slot.get("pen") or []),
                  "lineup": list(slot.get("lineup") or []), "bench": list(slot.get("bench") or [])}
        if ival(slot.get("sp")) in gone:
            slot["sp"] = None
        slot["pen"] = [x for x in slot.get("pen") or [] if ival(x) not in gone]
        slot["lineup"] = [x for x in slot.get("lineup") or [] if ival(x.get("id") if isinstance(x, dict) else x) not in gone]
        slot["bench"] = [x for x in slot.get("bench") or [] if ival(x.get("id") if isinstance(x, dict) else x) not in gone]
        d = {
            "sp": before["sp"] if before["sp"] != slot.get("sp") else None,
            "pen": [x for x in before["pen"] if x not in slot["pen"]],
            "lineup": [x.get("id") if isinstance(x, dict) else x for x in before["lineup"] if x not in slot["lineup"]],
            "bench": [x.get("id") if isinstance(x, dict) else x for x in before["bench"] if x not in slot["bench"]],
        }
        if any(d.values()):
            drops[team] = d
    gd["roster_sync"] = {
        "date": "2026-12-21", "updated": NOW, "source": "official roster docs 12.21.26 (all six teams)",
        "note": "Inactive / released ids dropped from strategy pools. No replacement lineup or bullpen names invented.",
    }
    dump("game_day_state.json", gd)
    report["game_day_state"] = drops


def sync_positioning(report: dict, gone_names) -> None:
    pos = load("positioning_v2.json")
    drops = {}
    for team, names in (pos.get("lineups") or {}).items():
        gone = gone_names.get(team) or set()
        kept = [n for n in names or [] if nk(n) not in gone]
        if len(kept) != len(names or []):
            drops[team] = [n for n in names if nk(n) in gone]
            pos["lineups"][team] = kept
    if drops:
        pos["updated"] = NOW
        dump("positioning_v2.json", pos)
    report["positioning_v2"] = drops


def rebuild_one_page(report: dict) -> None:
    prev = load("pitcher_one_page.json")
    one = ligapr.build_pitcher_one_page()
    for k in ("note",):
        if prev.get(k):
            one[k] = prev[k]
    dump("pitcher_one_page.json", one)
    off = load("official_active_pitchers.json")["teams"]
    cover = {}
    for team, rows in off.items():
        page = {nk(r.get("name")): r for r in (one["teams"].get(team) or {}).get("pitchers") or []}
        page_ids = {ival(r.get("mlb_id")): r for r in (one["teams"].get(team) or {}).get("pitchers") or []}
        missing = [r["name"] for r in rows if nk(r["name"]) not in page and ival(r.get("id")) not in page_ids]
        needs = [r["name"] for r in rows if (page.get(nk(r["name"])) or page_ids.get(ival(r.get("id"))) or {}).get("needs_data")]
        cover[team] = {"official": len(rows), "missing_on_one_page": missing, "needs_data": needs}
    report["one_page"] = cover


def sync_alert(report: dict) -> None:
    added = [{"team": m["team"], "name": m["name"], "id": m["id"], "jersey": m.get("jersey", "")}
             for m in MOVES if m["action"] in {"sign_activate", "activate"}]
    removed = [{"team": m["team"], "name": m["name"], "id": m["id"], "action": m["action"]}
               for m in MOVES if m["action"] in {"release", "inactivate"}]
    extra = []
    for team, log in report["rosters"].items():
        move_ids = {m["id"] for m in MOVES if m["team"] == team}
        for r in log["inactivated"]:
            if ival(r.get("id")) not in move_ids and not r.get("stub"):
                extra.append(f"{team} {r['name']} inactive (not on 12.21.26 doc)")
        for r in log["added"]:
            if ival(r.get("id")) not in move_ids:
                extra.append(f"{team} {r['name']} added #{r.get('jersey') or '—'} (on 12.21.26 doc)")
        for r in log["reactivated"]:
            if ival(r.get("id")) not in move_ids:
                extra.append(f"{team} {r['name']} reactivated (on 12.21.26 doc)")
    alert = {
        "updated": NOW,
        "season": "2026-27 LBPRC",
        "source": "Dec 21 2026 roster transactions + official 12.21.26 roster docs (all six teams)",
        "changed": True,
        "ligapr_stats_ready": True,
        "added": added,
        "removed": removed,
        "message": (
            "Dec 21 roster moves applied. SAN: Junior Guerra (RHP) signed/active; Jorhan Castro (C) inactive. "
            "CAR: Ted Stuka released; Yoan López #23 (RHP) signed/active. "
            "CAG: Yanquiel Fernández released; Shawon Dunston Jr. #47 (OF) signed/active. "
            "SJU: Alexuan Vega #29 (LHP) active; Leonardo Rodríguez inactive. "
            "MAY: Samuel Reyes released; Ryota Imai (RHP) signed/active. "
            "PON: Nolan Arenado inactive; Gabriel Rosado #72 (C) active."
        ),
        "other_doc_diffs": extra,
        "action_needed": [
            "Ryota Imai (MAY): no StatsAPI / Savant / Trackman / Synergy record — one-page and advance are stubs.",
            "Junior Guerra (SAN) and Ryota Imai (MAY) have no jersey number on the 12.21.26 docs.",
            "Yoan López pitch mix is 2022 MLB (latest tracked pitch types); heat map is LMB 2025 + LMP 2026 locations.",
            "Shawon Dunston Jr. profile is 2023 Atlantic League (latest pro sample).",
        ],
    }
    dump("roster_change_alert.json", alert)
    report["alert"] = alert


def verify(report: dict) -> None:
    off = load("official_active_pitchers.json")["teams"]
    rost = load("lbprc_2025_rosters.json")
    active = {p["teamAbbrev"]: {nk(x.get("name")) for x in p["players"] if (x.get("status") or "Active") == "Active"}
              for p in rost.values() if p.get("teamAbbrev")}
    problems = []
    want_on = {"SAN": ["Junior Guerra"], "CAR": ["Yoan López"], "MAY": ["Ryota Imai"], "SJU": ["Alexuan Vega"]}
    want_off = {"SAN": ["Josh Trentadue"], "CAR": ["Ted Stuka"], "MAY": ["Samuel Reyes"], "SJU": ["Leonardo Rodriguez"]}
    for team, names in want_on.items():
        for n in names:
            if nk(n) not in {nk(r["name"]) for r in off[team]}:
                problems.append(f"{n} missing from {team} official pitchers")
    for team, names in want_off.items():
        for n in names:
            if nk(n) in {nk(r["name"]) for r in off[team]}:
                problems.append(f"{n} still in {team} official pitchers")
    for team, n in (("CAG", "Shawon Dunston Jr."), ("PON", "Gabriel Rosado"), ("SJU", "Alexuan Vega")):
        if nk(n) not in active[team]:
            problems.append(f"{n} not Active on {team}")
    for team, n in (("CAG", "Yanquiel Fernandez"), ("PON", "Nolan Arenado"), ("SAN", "Jorhan Castro")):
        if nk(n) in active[team]:
            problems.append(f"{n} still Active on {team}")
    official = json.loads((DEST / "parsed_official.json").read_text())
    for team, doc in official.items():
        n_active = len(active[team])
        if n_active != len(doc["active"]):
            problems.append(f"{team}: project active {n_active} vs doc {len(doc['active'])}")
    report["verify_problems"] = problems


def main() -> None:
    official = json.loads((DEST / "parsed_official.json").read_text())
    report: dict[str, Any] = {"updated": NOW, "source": "runs/official_rosters/dec21 (12.21.26 docs)", "moves": MOVES}
    doc_rows = sync_rosters(official, report)
    sync_official(doc_rows, report)
    gone_ids, gone_names = inactive_ids(report), inactive_names(report)
    np_ = build_new_players()
    sync_pitcher_files(np_, report, gone_ids, gone_names)
    sync_hitter_files(np_, report, gone_ids, gone_names)
    sync_heatmaps(np_, report)
    sync_cards(np_, report, gone_ids, gone_names)
    sync_whiff(np_, report)
    sync_tth(report, gone_ids, gone_names)
    sync_spray(np_, report)
    move_shed_long(report)
    sync_game_day(report, gone_ids)
    sync_positioning(report, gone_names)
    rebuild_one_page(report)
    sync_alert(report)
    verify(report)
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False, default=str) + "\n")
    print(json.dumps({
        "verify_problems": report["verify_problems"],
        "rosters": {t: {k: (len(v) if k != "unmatched" else v) for k, v in log.items()} for t, log in report["rosters"].items()},
        "official": report["official_active_pitchers"],
        "game_day_drops": report["game_day_state"],
        "positioning": report["positioning_v2"],
        "one_page": report["one_page"],
        "other_doc_diffs": report["alert"]["other_doc_diffs"],
    }, indent=1, ensure_ascii=False, default=str))


if __name__ == "__main__":
    main()
