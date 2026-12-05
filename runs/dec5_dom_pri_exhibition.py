#!/usr/bin/env python3
"""Wire Dominican Republic vs Puerto Rico exhibition for 2026-12-05.

Strategy card (this game only):
  - DOM side = Dominican hitters only
  - PRI side = Puerto Rico pitchers only

Also adds team=DOM rows into advance_opposing_hitters.json from MLB Stats API
(no invented rates — missing GB/whiff stay null).
"""
from __future__ import annotations

import json
import time
import urllib.parse
import urllib.request
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
UA = {"User-Agent": "SanturcePregame/1.0"}

DOM_HITTERS = [
    # name, mlb_id, default_pos code for strategy card, bats override if needed
    ("Francisco Mejía", 642336, "2"),
    ("Chris Suero", 801523, "2"),
    ("Webster Rivas", 593590, "2"),
    ("Robinson Canó", 429664, "4"),
    ("Pascanel Ferreras", 814299, "6"),
    ("Erik González", 570481, "5"),
    ("José Marmolejos", 592530, "3"),
    ("Yamal Encarnacion", 699043, "4"),
    ("Jonathan Guzmán", 666695, "6"),
    ("Adael Amador", 691182, "4"),
    ("Steward Berroa", 672642, "8"),
    ("Vidal Bruján", 660644, "6"),
    ("Starling Marte", 516782, "9"),
    ("Junior Lake", 516809, "7"),
    ("Mel Rojas Jr.", 592692, "8"),
    ("Joshua Báez", 695491, "7"),
]

# Provisional order — no official batting order was provided with the roster graphic.
DOM_LINEUP = [
    (660644, "6"),   # Bruján
    (691182, "4"),   # Amador
    (516782, "9"),   # Marte
    (429664, "DH"),  # Canó
    (592530, "3"),   # Marmolejos
    (642336, "2"),   # Mejía
    (695491, "7"),   # Báez
    (570481, "5"),   # González
    (592692, "8"),   # Rojas Jr.
]

PRI_PITCHERS = [
    ("Héctor Santiago", 502327),
    ("José De León", 592254),
    ("Jorge López", 605347),
    ("Luis Quiñones", 687879),
    ("Lenny Torres Jr.", 678013),
    ("Angel Reyes", 681938),
    ("Andrew Marrero", 687817),
    ("Ricardo Velez", 703106),
    ("Dereck Rodríguez", 605446),
    ("Osvaldo Berrios", 676047),
    ("Jose Espada", 664744),
]

SPORTS = [
    (1, "MLB"),
    (11, "AAA"),
    (12, "AA"),
    (13, "A+"),
    (14, "A"),
    (16, "Rookie"),
]


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj) -> None:
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def fnum(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def pct(n, d):
    if not d:
        return None
    return round(100.0 * n / d, 1)


def person(pid: int) -> dict:
    return get(f"https://statsapi.mlb.com/api/v1/people/{pid}")["people"][0]


def season_hitting(pid: int, season: int, sport_id: int) -> dict | None:
    url = (
        f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
        f"?stats=season&group=hitting&season={season}&sportId={sport_id}"
    )
    try:
        d = get(url)
    except Exception:
        return None
    splits = (d.get("stats") or [{}])[0].get("splits") or []
    if not splits:
        return None
    # Prefer the aggregate row if present; else first team row.
    for sp in splits:
        if not sp.get("team"):
            return sp
    return splits[0]


def best_line(pid: int) -> tuple[dict | None, str]:
    """Pick the most useful recent season line. Prefer 2026 MLB, then 2026 MiLB, then 2025."""
    for season in (2026, 2025):
        for sport_id, label in SPORTS:
            sp = season_hitting(pid, season, sport_id)
            time.sleep(0.12)
            if not sp:
                continue
            st = sp.get("stat") or {}
            pa = int(st.get("plateAppearances") or 0)
            if pa < 10 and sport_id != 1:
                continue
            if pa <= 0:
                continue
            team = (sp.get("team") or {}).get("name") or ""
            src = f"{label} {season}" + (f" ({team})" if team else "")
            return sp, src
    return None, ""


def vs_hand_splits(pid: int, season: int) -> dict:
    """MLB vs LHP / vs RHP for a season when available."""
    out = {}
    for code, key in (("vs LHP", "vs_l"), ("vs RHP", "vs_r")):
        url = (
            f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
            f"?stats=statSplits&group=hitting&season={season}&sportId=1"
            f"&sitCodes={urllib.parse.quote(code)}"
        )
        try:
            d = get(url)
            time.sleep(0.12)
        except Exception:
            continue
        splits = (d.get("stats") or [{}])[0].get("splits") or []
        if not splits:
            continue
        st = splits[0].get("stat") or {}
        pa = int(st.get("plateAppearances") or 0)
        so = int(st.get("strikeOuts") or 0)
        ab = int(st.get("atBats") or 0)
        out[key] = {
            "pa": pa or None,
            "k": pct(so, pa),
            "gb": None,
            "avg": fnum(st.get("avg")),
            "ops": fnum(st.get("ops")),
            "sample": pa or None,
        }
    return out


def hitter_card_row(name: str, pid: int, pos: str, bats: str | None, throws: str | None, line: dict | None, src: str) -> dict:
    st = (line or {}).get("stat") or {}
    pa = int(st.get("plateAppearances") or 0)
    so = int(st.get("strikeOuts") or 0)
    ab = int(st.get("atBats") or 0)
    sb = int(st.get("stolenBases") or 0)
    cs = int(st.get("caughtStealing") or 0)
    sac = int(st.get("sacBunts") or 0)
    last = name.split()[-1].upper().replace(".", "")
    if name.endswith("Jr."):
        parts = name.replace(" Jr.", "").split()
        last = (parts[-1] + " JR").upper() if parts else last
    hitter = {
        "pa": pa or None,
        "k": pct(so, pa),
        "gb": None,
        "avg": fnum(st.get("avg")),
        "ops": fnum(st.get("ops")),
        "wh": None,
        "wh_l": None,
        "wh_r": None,
        "wh_l_pa": None,
        "wh_r_pa": None,
        "sb": sb,
        "cs": cs,
        "sac": sac,
        "summer_sb": sb if "2026" in src else None,
        "summer_cs": cs if "2026" in src else None,
        "summer_sac": sac if "2026" in src else None,
        "summer_sources": [src] if src else [],
        "summer_levels": [],
        "vs_l": None,
        "vs_r": None,
        "sb2": None,
        "sb3": None,
        "sb_split": False,
        "bunts": None,
        "bunts_risp": None,
        "bunts_vl": None,
        "bunts_vr": None,
        "in_synergy": False,
        "src": src or "MLB Stats API",
    }
    return {
        "id": pid,
        "name": name,
        "last": last,
        "team": "DOM",
        "roster_pos": pos if pos != "DH" else "DH",
        "jersey": None,
        "role": "H",
        "bats": bats,
        "throws": throws,
        "roster_status": "Active",
        "hitter": hitter,
        "pitcher": None,
    }


def advance_row(name: str, pid: int, bats: str | None, line: dict | None, src: str, hands: dict) -> dict:
    st = (line or {}).get("stat") or {}
    pa = int(st.get("plateAppearances") or 0)
    ab = int(st.get("atBats") or 0)
    h = int(st.get("hits") or 0)
    bb = int(st.get("baseOnBalls") or 0)
    so = int(st.get("strikeOuts") or 0)
    hbp = int(st.get("hitByPitch") or 0)
    sf = int(st.get("sacFlies") or 0)
    doubles = int(st.get("doubles") or 0)
    triples = int(st.get("triples") or 0)
    hr = int(st.get("homeRuns") or 0)
    singles = max(0, h - doubles - triples - hr)
    tb = singles + 2 * doubles + 3 * triples + 4 * hr
    g = int(st.get("gamesPlayed") or 0)
    sb = int(st.get("stolenBases") or 0)
    cs = int(st.get("caughtStealing") or 0)
    overall = {
        "pa": pa or None,
        "ab": ab or None,
        "h": h or None,
        "bb": bb or None,
        "hbp": hbp or None,
        "sf": sf or None,
        "ibb": int(st.get("intentionalWalks") or 0) or None,
        "singles": singles or None,
        "doubles": doubles or None,
        "triples": triples or None,
        "hr": hr or None,
        "tb": tb or None,
        "games": g or None,
        "games_season": g or None,
        "pitches": None,
        "swings": None,
        "whiffs": None,
        "whiff_pct": None,
        "swing_pct": None,
        "first_pitches": None,
        "first_pitch_swings": None,
        "first_pitch_swing_pct": None,
        "gb": None,
        "bip": None,
        "gb_pct": None,
        "bunts": None,
        "bunts_per_162": None,
        "bunt_sample": None,
        "bunt_sample_per_162": None,
        "ops": fnum(st.get("ops")),
        "woba": None,
        "sb_from_1b": None,
        "sb_from_2b": None,
        "sb_from_3b": None,
        "sb_1b_per_162": None,
        "sb_2b_per_162": None,
        "sb_3b_per_162": None,
    }
    return {
        "name": name,
        "team": "DOM",
        "mlb_id": pid,
        "synergy_id": f"mlb:{pid}",
        "bats": bats,
        "headshot_url": f"https://img.mlbstatic.com/mlb-photos/image/upload/w_180,q_auto:best/v1/people/{pid}/headshot/67/current",
        "overall": overall,
        "by_pitch_type": [],
        "vs_r_by_pitch_type": [],
        "vs_l_by_pitch_type": [],
        "risp_by_pitch_type": [],
        "risp_vs_r_by_pitch_type": [],
        "risp_vs_l_by_pitch_type": [],
        "non_risp_vs_r_by_pitch_type": [],
        "non_risp_vs_l_by_pitch_type": [],
        "twok_vs_r_by_pitch_type": [],
        "twok_vs_l_by_pitch_type": [],
        "pre2k_vs_r_by_pitch_type": [],
        "pre2k_vs_l_by_pitch_type": [],
        "spray_points": [],
        "spray_splits": [],
        "summer_line": {
            "src": src,
            "g": g or None,
            "pa": pa or None,
            "avg": st.get("avg"),
            "obp": st.get("obp"),
            "slg": st.get("slg"),
            "ops": st.get("ops"),
            "hr": hr or None,
            "sb": sb or None,
            "cs": cs or None,
        },
        "winter_line": None,
        "lbprc_line": None,
        "summer_games": g or None,
        "summer_sb": sb or None,
        "summer_cs": cs or None,
        "sb_total": None,
        "sb_cs": None,
        "window_used": src,
        "no_data_note": (
            "Exhibition DOM roster. Slash / K from MLB Stats API season line "
            f"({src or 'none'}). No Synergy/Trackman pitch-type, heat map, or spray for this pull."
        ),
        "card_vs_l": hands.get("vs_l"),
        "card_vs_r": hands.get("vs_r"),
    }


def main():
    card = load("pregame_card_stats.json")
    adv = load("advance_opposing_hitters.json")
    gds = load("game_day_state.json")

    # --- teams ---
    teams = card["teams"]
    if not any(t["abbrev"] == "DOM" for t in teams):
        teams.append({"abbrev": "DOM", "name": "Dominican Republic", "color": "#C8102E", "logo": None})
    if not any(t["abbrev"] == "PRI" for t in teams):
        teams.append({"abbrev": "PRI", "name": "Puerto Rico", "color": "#0050F0", "logo": None})

    # Drop prior DOM/PRI copies so re-runs are clean.
    card["players"] = [p for p in card["players"] if p.get("team") not in ("DOM", "PRI")]
    adv["hitters"] = [h for h in adv["hitters"] if h.get("team") != "DOM"]

    by_existing = {int(p["id"]): p for p in card["players"] if p.get("id") is not None}

    dom_rows = []
    adv_rows = []
    for name, pid, pos in DOM_HITTERS:
        print(f"DOM {name} ({pid})…")
        try:
            prof = person(pid)
            time.sleep(0.1)
        except Exception as e:
            print("  profile fail", e)
            prof = {}
        bats = (prof.get("batSide") or {}).get("code")
        throws = (prof.get("pitchHand") or {}).get("code")
        line, src = best_line(pid)
        print(" ", src or "no season line")
        season = 2026 if "2026" in src else (2025 if "2025" in src else 2026)
        hands = vs_hand_splits(pid, season) if "MLB" in (src or "") else {}
        row = hitter_card_row(name, pid, pos, bats, throws, line, src)
        if hands.get("vs_l"):
            row["hitter"]["vs_l"] = hands["vs_l"]
        if hands.get("vs_r"):
            row["hitter"]["vs_r"] = hands["vs_r"]
        dom_rows.append(row)
        adv_rows.append(advance_row(name, pid, bats, line, src, hands))

    pri_rows = []
    for name, pid in PRI_PITCHERS:
        base = deepcopy(by_existing.get(pid))
        if base and base.get("role") == "P":
            row = deepcopy(base)
            row["team"] = "PRI"
            row["name"] = name
            row["roster_status"] = "Active"
            pri_rows.append(row)
            print(f"PRI {name} ({pid}) copied from {base.get('team')}")
        else:
            try:
                prof = person(pid)
                time.sleep(0.1)
            except Exception:
                prof = {}
            throws = (prof.get("pitchHand") or {}).get("code")
            last = name.split()[-1].upper().replace(".", "")
            if "Jr" in name:
                last = name.replace(" Jr.", "").split()[-1].upper() + " JR"
            pri_rows.append({
                "id": pid,
                "name": name,
                "last": last,
                "team": "PRI",
                "roster_pos": "P",
                "jersey": None,
                "role": "P",
                "bats": (prof.get("batSide") or {}).get("code"),
                "throws": throws,
                "roster_status": "Active",
                "hitter": None,
                "pitcher": {
                    "bf": None, "k": None, "gb": None, "bb": None, "ops": None, "avg": None,
                    "wh": None, "wh_l": None, "wh_r": None, "gs": 0, "hand_split": False,
                    "src": "Exhibition PRI roster — no LBPRC card line on file",
                },
            })
            print(f"PRI {name} ({pid}) stub")

    card["players"].extend(dom_rows)
    card["players"].extend(pri_rows)
    card["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    dump("pregame_card_stats.json", card)

    adv["hitters"].extend(adv_rows)
    adv["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    notes = adv.get("notes")
    if isinstance(notes, list):
        notes.append("2026-12-05: added Dominican Republic (DOM) hitters from MLB Stats API for PRI exhibition.")
    elif isinstance(notes, str):
        adv["notes"] = notes + " | 2026-12-05 DOM exhibition hitters from Stats API."
    else:
        adv["notes"] = ["2026-12-05: added Dominican Republic (DOM) hitters from MLB Stats API for PRI exhibition."]
    dump("advance_opposing_hitters.json", adv)

    lineup_ids = {pid for pid, _ in DOM_LINEUP}
    bench = [{"id": pid, "pos": pos} for name, pid, pos in DOM_HITTERS if pid not in lineup_ids]
    pri_pen = [pid for _, pid in PRI_PITCHERS[1:]]
    pri_sp = PRI_PITCHERS[0][1]

    gds["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    gds["label"] = "2026-12-05 DOM vs PRI"
    gds["date_key"] = "2026-12-05"
    gds["published_from"] = "Dominican Republic vs Puerto Rico roster graphic (exhibition)."
    gds["note"] = (
        "Exhibition card: Dominican hitters only vs Puerto Rico pitchers only. "
        "DOM batting order is provisional (no official lineup on the roster graphic). "
        "PRI SP default = Héctor Santiago; remaining PR arms in the pen. "
        "Hitter slash lines from MLB Stats API — GB/whiff blank without Synergy/Trackman."
    )
    strat = gds.setdefault("strategy", {})
    strat["exhibition"] = True
    strat["home_team"] = "DOM"
    strat["away_team"] = "PRI"
    strat["opponent"] = "PRI"
    strat["santurceHome"] = True  # home_team (DOM) on the left when exhibition
    strat["updated"] = gds["updated"]
    teams_map = strat.setdefault("teams", {})
    teams_map["DOM"] = {
        "sp": None,
        "pen": [],
        "lineup": [{"id": pid, "pos": pos} for pid, pos in DOM_LINEUP],
        "bench": bench,
    }
    teams_map["PRI"] = {
        "sp": pri_sp,
        "pen": pri_pen,
        "lineup": [],
        "bench": [],
    }
    dump("game_day_state.json", gds)
    print("done", len(dom_rows), "DOM hitters,", len(pri_rows), "PRI pitchers")


if __name__ == "__main__":
    main()
