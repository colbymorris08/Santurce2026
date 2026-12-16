#!/usr/bin/env python3
"""Rebuild official-active pitchers under the pure-Trackman IP floor.

Policy (paired with dec14_lbprc_trackman_refresh):
  - ≥30 IP of 2026-27 LBPRC/Trackman → pure Trackman (handled by refresh).
  - Under 30 IP → blend PR/LBPRC + most recent summer (MiLB/MLB/Synergy/Savant)
    up to 50 IP combined.

Starts with 2026-27 LBPRC innings, then adds the most recent innings from the
newest available league until 50 IP aggregate. Never invents pitches, velo, or
locations. Leaves spray/defense untouched.
"""
from __future__ import annotations

import csv
import io
import json
import re
import sys
import time
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_advance_synergy as bas
import build_ligapr_daily as ligapr
import fill_velo_bands as velo

DATA = ROOT / "data"
TM = DATA / "trackman"
RUNS = ROOT / "runs"
CACHE = RUNS / "dec14_last30_cache"
REPORT = RUNS / "dec14_last30_innings_fill_report.json"
REFRESH_REPORT = RUNS / "dec14_lbprc_trackman_refresh_report.json"
UA = {"User-Agent": "Santurce2026/pr-summer-blend"}
# Under 30 LBPRC IP: blend PR + most recent summer up to 50 IP combined (150 outs).
PURE_TRACKMAN_OUTS = 90
TARGET_OUTS = 150
PR_LEAGUE_ID = 133
PR_MARKERS = ("roberto clemente", "puerto rican", "lbprc")
WINDOW_LABEL = "PR+summer blend (≤50 IP)"

CODE = {
    "FourSeam": "FF",
    "Fastball": "FF",
    "Sinker": "SI",
    "TwoSeam": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Sweeper": "ST",
    "Curveball": "CU",
    "KnuckleCurve": "CU",
    "Changeup": "CH",
    "Splitter": "FS",
    "Knuckleball": "KN",
    "FF": "FF",
    "SI": "SI",
    "FC": "FC",
    "SL": "SL",
    "ST": "ST",
    "CU": "CU",
    "CH": "CH",
    "FS": "FS",
    "KC": "CU",
    "SV": "SL",
    "FA": "FF",
    "FT": "SI",
}
PITCHER_LABEL = {
    "FF": "4-Seam",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "ST": "Sweeper",
    "CU": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
    "KN": "Knuckleball",
}
CALL_MAP = {
    "Foul": "Foul",
    "In play, out(s)": "InPlay",
    "In play, run(s)": "InPlay",
    "In play, no out": "InPlay",
    "Swinging Strike": "StrikeSwinging",
    "Swinging Strike (Blocked)": "StrikeSwinging",
    "Foul Tip": "FoulTip",
    "Missed Bunt": "MissedBunt",
}
SWING = {"StrikeSwinging", "Foul", "FoulTip", "InPlay", "MissedBunt"}
WHIFF = {"StrikeSwinging", "MissedBunt", "FoulTip"}
SWING_TM = {"StrikeSwinging", "FoulBallNotFieldable", "FoulBallFieldable", "InPlay"}
WHIFF_TM = {"StrikeSwinging"}
SWING_SAV = {
    "swinging_strike",
    "swinging_strike_blocked",
    "foul",
    "foul_tip",
    "foul_bunt",
    "missed_bunt",
    "hit_into_play",
}
WHIFF_SAV = {"swinging_strike", "swinging_strike_blocked", "missed_bunt", "foul_tip"}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_TOP_FT = 3.5
SZ_BOT_FT = 1.5
TEAM_SLUG = {
    "SAN": "cangrejeros_de_santurce",
    "CAG": "criollos_de_caguas",
    "CAR": "gigantes_de_carolina",
    "MAY": "indios_de_mayaguez",
    "PON": "leones_de_ponce",
    "SJU": "senadores_de_san_juan",
}
# Search order after current LBPRC: MLB, AAA, AA, other pro, other winter, college.
SPORTS = (
    (1, "MLB", "mlb"),
    (11, "AAA", "aaa"),
    (12, "AA", "aa"),
    (13, "A+", "other_pro"),
    (14, "A", "other_pro"),
    (16, "ROK", "other_pro"),
    (23, "IND/LMB", "other_pro"),
    (31, "NPB", "other_pro"),
    (32, "KBO", "other_pro"),
    (51, "INT", "other_pro"),
    (17, "WIN", "winter"),
    (22, "NCAA", "college"),
)
SEASONS = (2026, 2025, 2024, 2023, 2022, 2021, 2020, 2019, 2018, 2017, 2016)
# 2026 StatsAPI LBPRC roster IDs when the official list ID is missing, negative, or a different person.
ROSTER_IDS = {
    ("CAG", "Edwin Sanchez"): 835958,
    ("CAG", "Juan Javier Echavarria"): 663499,
    ("CAR", "Jose Acosta"): 845182,
    ("CAR", "Josh Mollerus"): 802979,
    ("CAR", "Ramon Rodriguez"): 845252,
    ("MAY", "Luis Ramos"): 489228,
    ("MAY", "Shadai Colon"): 699718,
    ("PON", "John Aponte"): 845179,
    ("PON", "Junior Cerda"): 693702,
    ("PON", "Conner Floyd"): 845266,
    ("PON", "Hector Quinones"): 676952,
    ("PON", "Sydney Duprey"): 656389,
    ("SJU", "Anthony Borrero"): 845171,
    ("SJU", "Alexuan Vega"): 681583,
}
PRIOR_SUMMER: dict = {}
KNOWN_57 = [
    ("CAG", "Adalberto Flores"),
    ("CAG", "Marvin Gorgas"),
    ("CAG", "Tyler Myrick"),
    ("CAG", "Edwin Sanchez"),
    ("CAG", "Juan Javier Echavarria"),
    ("CAG", "Brendan O'Donnell"),
    ("CAG", "Nicholas Padilla"),
    ("CAR", "Eddy Reynoso"),
    ("CAR", "Joe Riley"),
    ("CAR", "Ramon Rodriguez"),
    ("CAR", "Ramesis Rosa"),
    ("CAR", "Jose Acosta"),
    ("CAR", "Gabriel Cotto"),
    ("CAR", "Luis Rodriguez"),
    ("CAR", "Devereaux Harrison"),
    ("CAR", "Josh Mollerus"),
    ("CAR", "Ryan Garcia"),
    ("CAR", "Ted Stuka"),
    ("MAY", "Miguel Ausua"),
    ("MAY", "Luis Ramos"),
    ("MAY", "Shadai Colon"),
    ("MAY", "Sebastian Bentz"),
    ("MAY", "Luis Quiñones"),
    ("MAY", "Luke Stofel"),
    ("MAY", "Samuel Reyes"),
    ("MAY", "Rafael Kelly"),
    ("MAY", "Lucas Vega"),
    ("MAY", "Michael Flynn"),
    ("MAY", "Fernando Abad"),
    ("MAY", "Keury Mella"),
    ("PON", "Omar Melendez"),
    ("PON", "Hector Quinones"),
    ("PON", "John Aponte"),
    ("PON", "Nick Trabacchi"),
    ("PON", "Conner Floyd"),
    ("PON", "Sydney Duprey"),
    ("PON", "Junior Cerda"),
    ("PON", "Alex Sanabria"),
    ("PON", "Alex Bustamante"),
    ("SJU", "Anthony Borrero"),
    ("SJU", "Jose Cruz"),
    ("SJU", "Agnel Miranda"),
    ("SJU", "Jean Ortega"),
    ("SJU", "Alexuan Vega"),
    ("SJU", "Ryan Velazquez"),
    ("SJU", "Giovanni Soto"),
    ("SJU", "Matthew Rivera"),
    ("SJU", "Freddie Cabrera"),
    ("SJU", "Andrew Peters"),
    ("SJU", "Cameron Gann"),
    ("SJU", "Joan Gonzalez"),
    ("SAN", "Bryan Escanio"),
    ("SAN", "Miguel Mejia"),
    ("SAN", "Ryan Munoz"),
    ("SAN", "Brian Moran"),
    ("SAN", "Endrys Briceno"),
    ("SAN", "Anthony Hoopii-Tuionetoa"),
]


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def ip_outs(ip) -> int:
    if ip in (None, ""):
        return 0
    s = str(ip).strip()
    if "." in s:
        a, b = s.split(".", 1)
        try:
            return int(a) * 3 + int((b or "0")[0])
        except ValueError:
            return 0
    try:
        return int(round(float(s) * 3))
    except ValueError:
        return 0


def outs_ip(outs: int) -> str:
    outs = max(int(outs or 0), 0)
    return f"{outs // 3}.{outs % 3}"


def ffloat(val):
    if val in (None, ""):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def kcode(pt: str | None) -> str | None:
    if not pt or pt in ("Undefined", "Other", "Auto", "Unknown", "PO", "IN", "EP", "AB"):
        return None
    raw = str(pt).strip()
    if raw in CODE:
        return CODE[raw]
    mapped = bas._pitch_code(raw)
    if mapped and mapped not in {"UN", "UNKNOWN"}:
        return CODE.get(mapped, mapped if mapped in PITCHER_LABEL else None)
    return None


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def http_json(url: str, timeout: float = 40.0):
    last = None
    for attempt in range(4):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode())
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(0.4 * (attempt + 1))
    raise last


def cached_json(path: Path, url: str, timeout: float = 40.0):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        try:
            return json.loads(path.read_text())
        except Exception:
            path.unlink()
    doc = http_json(url, timeout=timeout)
    path.write_text(json.dumps(doc, ensure_ascii=False))
    time.sleep(0.03)
    return doc


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump_pretty(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def dump_compact(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))


def find_rec(rows, name, pid=None, team=None):
    want = norm(name)
    hits = []
    for row in rows or []:
        rid = None
        for key in ("mlb_id", "player_id", "id"):
            if row.get(key) not in (None, ""):
                try:
                    rid = int(row.get(key))
                except (TypeError, ValueError):
                    rid = None
                if rid is not None:
                    break
        if pid not in (None, "") and rid == int(pid):
            hits.append(row)
            continue
        if norm(row.get("name") or "") == want and (team is None or row.get("team") in (None, "", team)):
            hits.append(row)
    if not hits:
        return None
    if team:
        team_hits = [r for r in hits if r.get("team") == team]
        if team_hits:
            return team_hits[0]
    return hits[0]


def official_pitchers() -> dict[tuple[str, str], dict]:
    doc = load("official_active_pitchers.json")
    out = {}
    for team, rows in (doc.get("teams") or {}).items():
        for pl in rows:
            out[(team, pl.get("name"))] = {"team": team, **pl}
    return out


def lbprc_index() -> dict:
    doc = load("lbprc_2026_27_pitching.json")
    by = {}
    for team, rows in (doc.get("teams") or {}).items():
        for r in rows:
            by[(team, norm(r.get("name")))] = r
    return by


def is_lbprc(split: dict) -> bool:
    league = split.get("league") or {}
    if int(league.get("id") or 0) == PR_LEAGUE_ID:
        return True
    blob = " ".join(
        str(x or "")
        for x in (
            league.get("name"),
            (split.get("team") or {}).get("name"),
            split.get("season"),
        )
    ).lower()
    return any(m in blob for m in PR_MARKERS)


def game_log(pid: int, season: int, sport: int, game_type: str | None = None) -> list[dict]:
    extra = f"&gameType={game_type}" if game_type else ""
    path = CACHE / "logs" / f"{pid}_{season}_{sport}{('_' + game_type) if game_type else ''}.json"
    url = (
        f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
        f"?stats=gameLog&group=pitching&season={season}&sportId={sport}{extra}"
    )
    try:
        doc = cached_json(path, url)
    except Exception:
        return []
    return ((doc.get("stats") or [{}])[0].get("splits") or [])


def year_by_year(pid: int, sport: int) -> list[dict]:
    path = CACHE / "yby" / f"{pid}_{sport}.json"
    url = f"https://statsapi.mlb.com/api/v1/people/{pid}/stats?stats=yearByYear&group=pitching&sportId={sport}"
    try:
        doc = cached_json(path, url)
    except Exception:
        return []
    return ((doc.get("stats") or [{}])[0].get("splits") or [])


def pack_game(split: dict, sport: int, family: str, season: int) -> dict | None:
    st = split.get("stat") or {}
    outs = int(st.get("outs") or 0) or ip_outs(st.get("inningsPitched"))
    if outs <= 0 and int(st.get("battersFaced") or 0) <= 0:
        return None
    pk = (split.get("game") or {}).get("gamePk")
    date = str(split.get("date") or "")[:10]
    league = (split.get("league") or {}).get("name")
    team = (split.get("team") or {}).get("name")
    lbprc = sport == 17 and is_lbprc(split)
    label_family = "lbprc" if lbprc else family
    if sport == 1:
        level = "MLB"
    elif sport == 11:
        level = "AAA"
    elif sport == 12:
        level = "AA"
    elif sport == 22:
        level = "NCAA"
    elif lbprc:
        level = "LBPRC"
    elif sport == 17:
        level = "Winter"
    else:
        level = family.replace("_", " ")
    return {
        "game_pk": int(pk) if pk else None,
        "date": date,
        "season": season,
        "sport": sport,
        "family": label_family,
        "level": level,
        "league": league,
        "team": team,
        "outs": outs,
        "ip": st.get("inningsPitched") or outs_ip(outs),
        "bf": int(st.get("battersFaced") or 0),
        "ab": int(st.get("atBats") or 0),
        "h": int(st.get("hits") or 0),
        "hr": int(st.get("homeRuns") or 0),
        "bb": int(st.get("baseOnBalls") or 0),
        "ibb": int(st.get("intentionalWalks") or 0),
        "hbp": int(st.get("hitByPitch") or st.get("hitBatsmen") or 0),
        "k": int(st.get("strikeOuts") or 0),
        "er": int(st.get("earnedRuns") or 0),
        "r": int(st.get("runs") or 0),
        "tb": int(st.get("totalBases") or 0),
        "go": int(st.get("groundOuts") or 0),
        "ao": int(st.get("airOuts") or 0),
        "gs": int(st.get("gamesStarted") or 0),
        "np": int(st.get("numberOfPitches") or 0),
        "game_type": split.get("gameType"),
    }


def collect_games(pid: int) -> list[dict]:
    games = []
    seen = set()
    seasons_needed: dict[int, set[int]] = defaultdict(set)
    for sport, _lab, _family in SPORTS:
        for split in year_by_year(pid, sport):
            try:
                season = int(split.get("season") or 0)
            except (TypeError, ValueError):
                continue
            if season not in SEASONS:
                continue
            st = split.get("stat") or {}
            if ip_outs(st.get("inningsPitched")) <= 0 and int(st.get("gamesPlayed") or 0) <= 0:
                continue
            seasons_needed[sport].add(season)
        if sport == 1:
            seasons_needed[sport].update({2026, 2025})
        if sport == 17:
            seasons_needed[sport].update({2026, 2025, 2024})
    for sport, _lab, family in SPORTS:
        for season in sorted(seasons_needed.get(sport) or [], reverse=True):
            types = [None]
            if sport == 1:
                types = [None, "S"]
            for gt in types:
                for split in game_log(pid, season, sport, gt):
                    rec = pack_game(split, sport, family, season)
                    if not rec:
                        continue
                    key = rec["game_pk"] or (rec["date"], rec["sport"], rec["ip"], rec["team"])
                    if key in seen:
                        continue
                    seen.add(key)
                    games.append(rec)
    games.sort(key=lambda g: (g["date"] or "", g["game_pk"] or 0), reverse=True)
    return games


def select_window(games: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    lbprc = [g for g in games if g["family"] == "lbprc" and int(g["season"]) == 2026]
    lbprc.sort(key=lambda g: (g["date"] or "", g["game_pk"] or 0), reverse=True)
    used = []
    outs = 0
    lbprc_used = []
    for g in lbprc:
        if outs >= TARGET_OUTS:
            break
        used.append(g)
        lbprc_used.append(g)
        outs += g["outs"]
    other_used = []
    if outs < TARGET_OUTS:
        rest = [g for g in games if g not in lbprc]
        rest.sort(key=lambda g: (g["date"] or "", g["game_pk"] or 0), reverse=True)
        for g in rest:
            if outs >= TARGET_OUTS:
                break
            rec = dict(g)
            if rec.get("synthetic") and outs + rec["outs"] > TARGET_OUTS:
                rec["outs"] = TARGET_OUTS - outs
                rec["ip"] = outs_ip(rec["outs"])
            used.append(rec)
            other_used.append(rec)
            outs += rec["outs"]
    used, lbprc_used, other_used = trim_window(used, lbprc_used, other_used)
    used.sort(key=lambda g: (g["date"] or "", g["game_pk"] or 0), reverse=True)
    return used, lbprc_used, other_used


def trim_window(used, lbprc_used, other_used):
    def total():
        return sum(g["outs"] for g in used)

    while used and total() > TARGET_OUTS:
        oldest = min(used, key=lambda g: (g.get("date") or "", g.get("game_pk") or 0))
        if total() - oldest["outs"] < TARGET_OUTS:
            break
        used.remove(oldest)
        if oldest in lbprc_used:
            lbprc_used.remove(oldest)
        if oldest in other_used:
            other_used.remove(oldest)
    return used, lbprc_used, other_used


def slash_from_games(games: list[dict], label: str) -> dict | None:
    if not games:
        return None
    outs = sum(g["outs"] for g in games)
    bf = sum(g["bf"] for g in games)
    ab = sum(g["ab"] for g in games)
    h = sum(g["h"] for g in games)
    hr = sum(g["hr"] for g in games)
    bb = sum(g["bb"] for g in games)
    hbp = sum(g["hbp"] for g in games)
    k = sum(g["k"] for g in games)
    er = sum(g["er"] for g in games)
    tb = sum(g["tb"] for g in games)
    go = sum(g["go"] for g in games)
    ao = sum(g["ao"] for g in games)
    gs = sum(g["gs"] for g in games)
    if bf <= 0:
        bf = outs + h + bb + hbp
    avg = round(h / ab, 3) if ab else None
    obp_den = ab + bb + hbp
    obp = round((h + bb + hbp) / obp_den, 3) if obp_den else None
    slg = round(tb / ab, 3) if ab else None
    ops = round((obp or 0) + (slg or 0), 3) if obp is not None and slg is not None else None
    era = round(er * 27 / outs, 2) if outs else None
    whip = round((h + bb) * 3 / outs, 3) if outs else None
    dates = sorted(g["date"] for g in games if g["date"])
    leagues = sorted({g["level"] for g in games})
    teams = []
    for g in games:
        if g.get("team") and g["team"] not in teams:
            teams.append(g["team"])
    season = games[0].get("season")
    newest = games[0]
    return {
        "team": None,
        "team_name": teams[0] if teams else None,
        "season": label,
        "league": newest.get("level"),
        "league_name": newest.get("league"),
        "level": newest.get("level"),
        "ip": outs_ip(outs),
        "outs": outs,
        "g": len(games),
        "gs": gs,
        "k": k,
        "bb": bb,
        "era": f"{era:.2f}" if era is not None else None,
        "whip": f"{whip:.3f}" if whip is not None else None,
        "h": h,
        "hr": hr,
        "bf": bf,
        "ab": ab,
        "avg": avg,
        "obp": obp,
        "slg": slg,
        "ops": ops,
        "k_pct": round(100.0 * k / bf, 1) if bf else None,
        "bb_pct": round(100.0 * bb / bf, 1) if bf else None,
        "gb_pct": round(100.0 * go / (go + ao), 1) if (go + ao) else None,
        "source": (
            f"{WINDOW_LABEL} window {dates[-1] if dates else '?'} → {dates[0] if dates else '?'}; "
            f"{outs_ip(outs)} IP from {', '.join(leagues)}"
        ),
        "window_dates": [dates[-1], dates[0]] if dates else [],
        "leagues": leagues,
        "season_year": season,
    }


def card_from_slash(slash: dict, src: str, wh: float | None = None) -> dict:
    return {
        "bf": slash.get("bf"),
        "k": slash.get("k_pct"),
        "gb": slash.get("gb_pct"),
        "bb": slash.get("bb_pct"),
        "ops": slash.get("ops"),
        "avg": slash.get("avg"),
        "wh": wh,
        "gs": slash.get("gs"),
        "src": src,
    }


def tm_person_keys(name: str) -> set[str]:
    name = str(name or "").replace("^", " ").replace(">", " ").strip()
    keys = {norm(name)}
    if "," in name:
        last, first = [x.strip() for x in name.split(",", 1)]
        keys.add(norm(first + " " + last))
        keys.add(norm(last + " " + first))
    parts = name.split()
    if len(parts) >= 2:
        keys.add(norm(parts[-1] + parts[0]))
        keys.add(norm(parts[0] + parts[-1]))
    return keys


def names_match(a: str, b: str) -> bool:
    return bool(tm_person_keys(a) & tm_person_keys(b))


def load_tm_pitchers() -> list[dict]:
    out = []
    folder = TM / "pitchers"
    if not folder.exists():
        return out
    for path in folder.glob("*.json"):
        try:
            d = json.loads(path.read_text())
        except Exception:
            continue
        rows = ((d.get("stats_by_pitch_type") or {}).get("statsByPitchType")) or []
        pitches = sum(int(r.get("pitches") or 0) for r in rows)
        out.append(
            {
                "path": path,
                "slug": path.stem,
                "name": d.get("name"),
                "keys": tm_person_keys(d.get("name") or path.stem.replace("_", " ")),
                "pitches": pitches,
                "located": int(d.get("located_pitches") or 0),
                "doc": d,
            }
        )
    return out


def find_pitcher_tm(files: list[dict], team: str, name: str) -> dict | None:
    keys = tm_person_keys(name)
    hits = [f for f in files if f["keys"] & keys or any(k in f["slug"] for k in keys if len(k) >= 6)]
    if not hits:
        last = norm(str(name).split()[-1]) if name else ""
        first = norm(str(name).split()[0]) if name else ""
        hits = [f for f in files if last and last in f["slug"] and first[:3] in f["slug"]]
    if not hits:
        return None
    slug = TEAM_SLUG.get(team, "")
    same = [f for f in hits if slug and f["slug"].startswith(slug)]
    pool = same or hits
    return max(pool, key=lambda x: (x["pitches"], x["located"]))


def find_pitcher_hand(team: str, name: str, tm_slug: str | None = None) -> dict | None:
    """Load Trackman pitcherAggregated L/R batter-hand mix when present on disk."""
    if tm_slug:
        path = TM / "pitchers_hand" / f"{tm_slug}.json"
        if path.exists():
            return json.loads(path.read_text())
    last = norm(str(name).split()[-1]) if name else ""
    first = norm(str(name).split()[0]) if name else ""
    slug = TEAM_SLUG.get(team, "")
    hits = []
    for path in (TM / "pitchers_hand").glob("*.json"):
        stem = path.stem
        if last and last in stem and first[:3] in stem:
            hits.append(path)
    if not hits:
        return None
    same = [p for p in hits if slug and p.stem.startswith(slug)]
    path = (same or hits)[0]
    return json.loads(path.read_text())


def mix_from_counter(cnt: Counter) -> list[dict]:
    tot = sum(cnt.values())
    if not tot:
        return []
    return [{"type": c, "pitches": n, "usage": round(100.0 * n / tot, 1)} for c, n in cnt.most_common()]


def mix_from_arsenal(arsenal: list[dict]) -> list[dict]:
    return [{"type": r["type"], "pitches": r.get("pitches"), "usage": r.get("usage")} for r in arsenal if r.get("type")]


def platoon_from_hand_file(hand: dict | None, arsenal: list[dict]) -> dict:
    if not hand:
        return {"vs_LHB": mix_from_arsenal(arsenal), "vs_RHB": mix_from_arsenal(arsenal)}
    out = {}
    for src, dest in (("vs_LHH", "vs_LHB"), ("vs_RHH", "vs_RHB")):
        counts = hand.get(src) or {}
        mapped = Counter()
        for pt, n in counts.items():
            code = kcode(pt)
            if code:
                mapped[code] += int(n or 0)
        out[dest] = mix_from_counter(mapped) or mix_from_arsenal(arsenal)
    return out


def merge_tm_stats(rows: list[dict]) -> list[dict]:
    buckets: dict[str, list[dict]] = defaultdict(list)
    for x in rows or []:
        c = kcode(x.get("pitchType"))
        if c:
            buckets[c].append(x)
    tot = sum(int(r.get("pitches") or 0) for grp in buckets.values() for r in grp)
    out = []
    for code in sorted(buckets, key=lambda c: -sum(int(r.get("pitches") or 0) for r in buckets[c])):
        grp = buckets[code]
        n = sum(int(r.get("pitches") or 0) for r in grp)
        if n <= 0:
            continue

        def wavg(key):
            pairs = [(int(r.get("pitches") or 0), r[key]) for r in grp if r.get(key) is not None]
            if not pairs:
                return None
            den = sum(p for p, _ in pairs)
            return sum(p * float(v) for p, v in pairs) / den if den else None

        velo = wavg("velocity")
        spin = wavg("spinRate")
        ivb = wavg("inducedVerticalBreak")
        hb = wavg("horizontalBreak")
        whiff = wavg("whiffPercent")
        out.append(
            {
                "type": code,
                "name": PITCHER_LABEL.get(code, code),
                "pitches": n,
                "usage": round(100.0 * n / tot, 1) if tot else None,
                "velo": round(velo, 1) if velo is not None else None,
                "spin": round(spin) if spin is not None else None,
                "ivb": round(ivb, 2) if ivb is not None else None,
                "hb_pitcher": round(hb, 2) if hb is not None else None,
                "hb_hitter": round(-hb, 2) if hb is not None else None,
                "whiff": round(whiff, 1) if whiff is not None else None,
            }
        )
    return out


def pbp_xy(r: dict):
    x = r.get("x_in")
    y = r.get("y_in")
    if x is None:
        x = r.get("plateLocX")
    if y is None:
        y = r.get("plateLocY")
    if x is None or y is None:
        return None
    try:
        return float(x), float(y)
    except (TypeError, ValueError):
        return None


STADIUM_PBP = None


def stadium_pbp() -> list[dict]:
    global STADIUM_PBP
    if STADIUM_PBP is not None:
        return STADIUM_PBP
    path = TM / "stadium_csv" / "santurce_pitcher_single_session_pbp.json"
    if not path.exists():
        STADIUM_PBP = []
        return STADIUM_PBP
    try:
        STADIUM_PBP = [r for r in json.loads(path.read_text()) if isinstance(r, dict)]
    except Exception:
        STADIUM_PBP = []
    return STADIUM_PBP


def collect_pbp(name: str, pid, team: str) -> list[dict]:
    rows: list[dict] = []

    def add(obj, pitcher_name=None, scoped=False):
        bag = []
        if isinstance(obj, list):
            bag = [r for r in obj if isinstance(r, dict)]
        elif isinstance(obj, dict):
            if isinstance(obj.get("rows"), list):
                bag = [r for r in obj["rows"] if isinstance(r, dict)]
                pitcher_name = pitcher_name or obj.get("name")
            elif isinstance(obj.get("pbp"), list):
                bag = [r for r in obj["pbp"] if isinstance(r, dict)]
        for r in bag:
            rec = dict(r)
            rec["_scoped"] = scoped
            if pitcher_name and not rec.get("pitcher"):
                rec["pitcher"] = pitcher_name
            rows.append(rec)

    dedicated = []
    last = norm(str(name).split()[-1]) if name else ""
    first = norm(str(name).split()[0]) if name else ""
    pid_token = str(abs(int(pid))) if pid not in (None, "") else ""
    for folder in (TM / "san_pen_dec10_cache", TM / "sju_dec10_cache", TM / "pbp"):
        if not folder.exists():
            continue
        for path in folder.glob("pbp*.json"):
            stem = path.stem.lower()
            if pid_token and pid_token in stem:
                dedicated.append(path)
            elif last and last in stem and first[:3] in stem:
                dedicated.append(path)
    for path in dedicated:
        try:
            add(json.loads(path.read_text()), name, scoped=True)
        except Exception:
            continue

    for r in stadium_pbp():
        who = r.get("reportPlayerName") or r.get("pitcher") or r.get("pitcher_display") or ""
        if who and names_match(who, name):
            rec = dict(r)
            rec["_scoped"] = True
            rec["pitcher"] = name
            rows.append(rec)

    matched = []
    seen = set()
    for r in rows:
        if not r.get("_scoped"):
            pitcher = r.get("pitcher") or r.get("pitcher_display") or r.get("reportPlayerName") or ""
            if pitcher and not names_match(str(pitcher), name):
                continue
        key = (
            str(r.get("sessionId") or r.get("session_id") or r.get("game") or ""),
            str(r.get("gameDate") or r.get("game_date") or "")[:10],
            str(r.get("pitchOfGame") or ""),
            str(r.get("pitchCall") or ""),
            str(r.get("x_in") if r.get("x_in") is not None else r.get("plateLocX")),
            str(r.get("y_in") if r.get("y_in") is not None else r.get("plateLocY")),
        )
        if key in seen:
            continue
        seen.add(key)
        rec = dict(r)
        rec["_source"] = "trackman_lbprc"
        rec["_date"] = str(r.get("gameDate") or r.get("game_date") or "")[:10]
        matched.append(rec)
    return matched


def bats_lookup() -> dict[str, str]:
    out = {}
    try:
        doc = load("advance_opposing_hitters.json")
    except Exception:
        return out
    for h in doc.get("hitters") or doc.get("players") or []:
        b = str(h.get("bats") or "").upper()[:1]
        if b in ("L", "R"):
            out[norm(h.get("name"))] = b
    try:
        hit = load("lbprc_2026_27_hitting.json")
        for rows in (hit.get("teams") or {}).values():
            for r in rows:
                b = str(r.get("bats") or "").upper()[:1]
                if b in ("L", "R"):
                    out[norm(r.get("name"))] = b
    except Exception:
        pass
    return out


def pa_result(event_type: str | None) -> str | None:
    return {
        "single": "Single",
        "double": "Double",
        "triple": "Triple",
        "home_run": "HomeRun",
        "strikeout": "Strikeout",
        "field_out": "Groundout",
        "force_out": "Forceout",
        "grounded_into_double_play": "DoublePlay",
        "walk": "Walk",
        "hit_by_pitch": "HitByPitch",
        "sac_fly": "SacFly",
        "sac_bunt": "SacBunt",
    }.get(str(event_type or ""))


def cached_feed(game_pk: int) -> dict:
    for folder in (CACHE / "feeds", RUNS / "dec14_extra_fill_feeds", RUNS / "inf_positioning_feeds"):
        path = folder / f"feed_{game_pk}.json"
        if path.exists():
            return json.loads(path.read_text())
    path = CACHE / "feeds" / f"feed_{game_pk}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    feed = http_json(f"https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live", timeout=45)
    path.write_text(json.dumps(feed, ensure_ascii=False))
    time.sleep(0.03)
    return feed


def pitches_from_feed(pid: int, name: str, throws: str, game_pk: int, game_date: str) -> tuple[list[dict], list[dict], bool]:
    feed = cached_feed(game_pk)
    events: list[dict] = []
    raw: list[dict] = []
    tracked = False
    inning_bases: dict[tuple, dict[str, bool]] = {}

    def inning_state(about: dict) -> dict[str, bool]:
        key = (about.get("inning"), about.get("halfInning"))
        if key not in inning_bases:
            inning_bases[key] = {"1B": False, "2B": False, "3B": False}
        return inning_bases[key]

    def apply_moves(bases, ev):
        for r in ev.get("runners") or []:
            mov = (r.get("movement") or {}) if isinstance(r, dict) else {}
            start, end, out_base = mov.get("start"), mov.get("end"), mov.get("outBase")
            if start in bases:
                bases[start] = False
            if end in bases:
                bases[end] = True
            if out_base in bases:
                bases[out_base] = False

    for play in ((feed.get("liveData") or {}).get("plays") or {}).get("allPlays") or []:
        matchup = play.get("matchup") or {}
        about = play.get("about") or {}
        in_key = (about.get("inning"), about.get("halfInning"))
        bases = dict(inning_state(about))
        is_pid = (matchup.get("pitcher") or {}).get("id") == pid
        pa_res = pa_result((play.get("result") or {}).get("eventType")) if is_pid else None
        for event in play.get("playEvents") or []:
            if not event.get("isPitch") or not is_pid:
                apply_moves(bases, event)
                continue
            details = event.get("details") or {}
            cnt = event.get("count") or {}
            pitch_data = event.get("pitchData") or {}
            coords = pitch_data.get("coordinates") or {}
            breaks = pitch_data.get("breaks") or {}
            code = kcode((details.get("type") or {}).get("code") or (details.get("type") or {}).get("description"))
            px = coords.get("pX")
            pz = coords.get("pZ")
            speed = pitch_data.get("startSpeed")
            if code and (px is not None or speed is not None):
                tracked = True
            if not code:
                apply_moves(bases, event)
                continue
            call = str((details.get("call") or {}).get("description") or "")
            pitch_result = CALL_MAP.get(
                call,
                "CalledStrike" if "Strike" in call and "Swinging" not in call else "Ball",
            )
            rec = {
                "eventType": "Pitch",
                "pitcher": {"id": pid, "name": name},
                "count": {"balls": cnt.get("balls"), "strikes": cnt.get("strikes")},
                "runners": {
                    "runnerConfigurationStart": {
                        "runnerOn2b": bases.get("2B"),
                        "runnerOn3b": bases.get("3B"),
                    }
                },
                "inning": about.get("inning"),
                "inningTop": str(about.get("halfInning") or "").lower() == "top",
                "inningPlateAppearanceNumber": play.get("atBatIndex"),
                "plateAppearanceResult": pa_res,
                "batterInfo": {"battingSide": (matchup.get("batSide") or {}).get("code")},
                "pitcherInfo": {"pitchingSide": "Left" if throws == "L" else "Right"},
                "game": {"id": game_pk, "season": int(str(game_date)[:4]) if game_date else None},
                "pitch": {
                    "pitchKind": code,
                    "pitchType": code,
                    "pitchResult": pitch_result,
                    "px": px,
                    "pz": pz,
                    "pitchSpeedMph": speed,
                    "strikeZoneInchesTop": (pitch_data.get("strikeZoneTop") or 3.5) * 12,
                    "strikeZoneInchesBottom": (pitch_data.get("strikeZoneBottom") or 1.5) * 12,
                },
                "_date": game_date,
                "_source": "statsapi_feed",
            }
            events.append(rec)
            raw.append(
                {
                    "type": code,
                    "velo": speed,
                    "spin": breaks.get("spinRate"),
                    "ivb": breaks.get("breakVerticalInduced"),
                    "hb_pitcher": breaks.get("breakHorizontal"),
                    "result": pitch_result,
                    "hand": (matchup.get("batSide") or {}).get("code"),
                    "count": f"{cnt.get('balls')}-{cnt.get('strikes')}",
                    "date": game_date,
                    "source": "statsapi_feed",
                    "px": px,
                    "pz": pz,
                }
            )
            apply_moves(bases, event)
        for r in play.get("runners") or []:
            apply_moves(bases, {"runners": [r]})
        inning_bases[in_key] = bases
    return events, raw, tracked


SAVANT_CACHE = {}


def savant_rows(pid: int) -> list[dict]:
    if pid in SAVANT_CACHE:
        return SAVANT_CACHE[pid]
    path = CACHE / "savant" / f"{pid}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        text = path.read_text()
    else:
        url = (
            "https://baseballsavant.mlb.com/statcast_search/csv?all=true"
            f"&player_type=pitcher&pitchers_lookup%5B%5D={pid}"
            "&game_date_gt=2022-01-01&game_date_lt=2026-12-31&type=details"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                text = resp.read().decode("utf-8-sig")
            path.write_text(text)
            time.sleep(0.2)
        except Exception:
            SAVANT_CACHE[pid] = []
            return []
    rows = list(csv.DictReader(io.StringIO(text)))
    rows = [r for r in rows if (r.get("pitch_type") or "").strip() not in ("", "PO", "IN", "EP", "AB")]
    SAVANT_CACHE[pid] = rows
    return rows


def savant_to_raw_events(rows: list[dict], throws: str, name: str, pid: int) -> tuple[list[dict], list[dict]]:
    events, raw = [], []
    for r in rows:
        code = kcode(r.get("pitch_type"))
        if not code:
            continue
        px, pz = ffloat(r.get("plate_x")), ffloat(r.get("plate_z"))
        speed = ffloat(r.get("release_speed"))
        desc = r.get("description") or ""
        result = {
            "swinging_strike": "StrikeSwinging",
            "swinging_strike_blocked": "StrikeSwinging",
            "foul": "Foul",
            "foul_tip": "FoulTip",
            "hit_into_play": "InPlay",
            "called_strike": "CalledStrike",
            "ball": "Ball",
            "blocked_ball": "Ball",
        }.get(desc, "Ball")
        events.append(
            {
                "eventType": "Pitch",
                "pitcher": {"id": pid, "name": name},
                "count": {"balls": r.get("balls"), "strikes": r.get("strikes")},
                "plateAppearanceResult": pa_result(r.get("events")),
                "batterInfo": {"battingSide": r.get("stand")},
                "pitcherInfo": {"pitchingSide": "Left" if throws == "L" else "Right"},
                "game": {"id": r.get("game_pk"), "season": r.get("game_year")},
                "inning": r.get("inning"),
                "pitch": {
                    "pitchKind": code,
                    "pitchType": code,
                    "pitchResult": result,
                    "px": px,
                    "pz": pz,
                    "pitchSpeedMph": speed,
                    "strikeZoneInchesTop": (ffloat(r.get("sz_top")) or 3.5) * 12,
                    "strikeZoneInchesBottom": (ffloat(r.get("sz_bot")) or 1.5) * 12,
                },
                "_date": str(r.get("game_date") or "")[:10],
                "_source": "savant",
            }
        )
        ivb = ffloat(r.get("pfx_z"))
        hb = ffloat(r.get("pfx_x"))
        raw.append(
            {
                "type": code,
                "velo": speed,
                "spin": ffloat(r.get("release_spin_rate")),
                "ivb": None if ivb is None else ivb * 12.0,
                "hb_pitcher": None if hb is None else -hb * 12.0,
                "result": result,
                "hand": r.get("stand"),
                "count": f"{r.get('balls')}-{r.get('strikes')}",
                "date": str(r.get("game_date") or "")[:10],
                "source": "savant",
                "px": px,
                "pz": pz,
            }
        )
    return events, raw


def tm_to_raw_events(rows: list[dict], throws: str, name: str, pid, bats: dict) -> tuple[list[dict], list[dict]]:
    events, raw = [], []
    pa_groups = defaultdict(list)
    for i, r in enumerate(rows):
        pa_groups[(r.get("sessionId") or r.get("game"), r.get("inning"), r.get("batter"), r.get("paOfInning"))].append(i)
    last_idx = {max(idxs) for idxs in pa_groups.values() if idxs}
    for i, r in enumerate(rows):
        code = kcode(r.get("pitchType") or r.get("pitch_type_chart"))
        if not code:
            continue
        xy = pbp_xy(r)
        px = pz = None
        if xy:
            px = -(xy[0] / 12.0)
            pz = xy[1] / 12.0
        call = r.get("pitchCall") or ""
        result = {
            "StrikeSwinging": "StrikeSwinging",
            "FoulBallNotFieldable": "Foul",
            "FoulBallFieldable": "Foul",
            "InPlay": "InPlay",
            "StrikeCalled": "CalledStrike",
            "BallCalled": "Ball",
            "BallinDirt": "Ball",
            "HitByPitch": "HitByPitch",
        }.get(call, call or "Ball")
        hand = bats.get(norm(r.get("batter") or ""))
        pa_res = None
        if i in last_idx and call == "InPlay":
            hr = str(r.get("hitResult") or r.get("playResult") or "").lower()
            if "home" in hr:
                pa_res = "HomeRun"
            elif "triple" in hr:
                pa_res = "Triple"
            elif "double" in hr:
                pa_res = "Double"
            elif "single" in hr:
                pa_res = "Single"
            else:
                pa_res = "Groundout"
        events.append(
            {
                "eventType": "Pitch",
                "pitcher": {"id": pid, "name": name},
                "count": {
                    "balls": int(str(r.get("count") or "0-0").split("-")[0] or 0),
                    "strikes": int((str(r.get("count") or "0-0").split("-") + ["0"])[1] or 0),
                },
                "plateAppearanceResult": pa_res,
                "batterInfo": {"battingSide": hand},
                "pitcherInfo": {"pitchingSide": "Left" if throws == "L" else "Right"},
                "game": {"id": r.get("sessionId") or r.get("game"), "season": 2026},
                "inning": r.get("inning"),
                "inningPlateAppearanceNumber": r.get("paOfInning"),
                "pitch": {
                    "pitchKind": code,
                    "pitchType": code,
                    "pitchResult": result,
                    "px": px,
                    "pz": pz,
                    "pitchSpeedMph": ffloat(r.get("velocity")),
                    "strikeZoneInchesTop": 42,
                    "strikeZoneInchesBottom": 18,
                },
                "_date": str(r.get("gameDate") or "")[:10],
                "_source": "trackman_lbprc",
            }
        )
        raw.append(
            {
                "type": code,
                "velo": ffloat(r.get("velocity")),
                "spin": ffloat(r.get("spinRate")),
                "ivb": ffloat(r.get("inducedVerticalBreak")),
                "hb_pitcher": ffloat(r.get("horizontalBreak")),
                "result": result,
                "hand": hand,
                "count": r.get("count"),
                "date": str(r.get("gameDate") or "")[:10],
                "source": "trackman_lbprc",
                "px": px,
                "pz": pz,
            }
        )
    return events, raw


def arsenal_from_raw(raw: list[dict]) -> list[dict]:
    by = defaultdict(list)
    for row in raw:
        if row.get("type"):
            by[row["type"]].append(row)
    total = sum(len(v) for v in by.values())
    out = []
    for code, rows in by.items():
        velos = [float(r["velo"]) for r in rows if r.get("velo") is not None]
        spins = [float(r["spin"]) for r in rows if r.get("spin") is not None]
        ivbs = [float(r["ivb"]) for r in rows if r.get("ivb") is not None]
        hbs = [float(r["hb_pitcher"]) for r in rows if r.get("hb_pitcher") is not None]
        swings = [r for r in rows if r.get("result") in SWING]
        whiffs = [r for r in swings if r.get("result") in WHIFF]
        hb = round(sum(hbs) / len(hbs), 2) if hbs else None
        gl = [r for r in rows if str(r.get("hand") or "").upper()[:1] == "L"]
        gr = [r for r in rows if str(r.get("hand") or "").upper()[:1] == "R"]
        n_l = sum(1 for r in raw if str(r.get("hand") or "").upper()[:1] == "L")
        n_r = sum(1 for r in raw if str(r.get("hand") or "").upper()[:1] == "R")
        out.append(
            {
                "type": code,
                "name": PITCHER_LABEL.get(code, code),
                "usage": round(100.0 * len(rows) / total, 1) if total else 0,
                "pitches": len(rows),
                "velo": round(sum(velos) / len(velos), 1) if velos else None,
                "spin": int(round(sum(spins) / len(spins))) if spins else None,
                "ivb": round(sum(ivbs) / len(ivbs), 2) if ivbs else None,
                "hb_pitcher": hb,
                "hb_hitter": None if hb is None else round(-hb, 2),
                "whiff": round(100.0 * len(whiffs) / len(swings), 1) if swings else None,
                "usage_l": round(100.0 * len(gl) / n_l, 1) if n_l else None,
                "pitches_l": len(gl) if n_l else None,
                "usage_r": round(100.0 * len(gr) / n_r, 1) if n_r else None,
                "pitches_r": len(gr) if n_r else None,
            }
        )
    out.sort(key=lambda p: -(p.get("pitches") or 0))
    return out


def mix_from_rows(rows: list[dict], pred=None) -> list[dict]:
    cnt = Counter()
    for r in rows:
        if pred and not pred(r):
            continue
        if r.get("type"):
            cnt[r["type"]] += 1
    tot = sum(cnt.values())
    if not tot:
        return []
    return [{"type": c, "pitches": n, "usage": round(100.0 * n / tot, 1)} for c, n in cnt.most_common()]


def count_mixes(raw: list[dict]) -> tuple[dict, dict]:
    def is00(r):
        return str(r.get("count") or "") in {"0-0", "0-0"}

    def is2k(r):
        return str(r.get("count") or "").endswith("-2") or str(r.get("count") or "").endswith("2")

    count_mix = {
        "overall": mix_from_rows(raw),
        "0-0": mix_from_rows(raw, is00),
        "2_strikes": mix_from_rows(raw, is2k),
    }
    count_hand = {
        "overall": {
            "vs_LHB": mix_from_rows(raw, lambda r: str(r.get("hand") or "").upper()[:1] == "L"),
            "vs_RHB": mix_from_rows(raw, lambda r: str(r.get("hand") or "").upper()[:1] == "R"),
        },
        "0-0": {
            "vs_LHB": mix_from_rows(raw, lambda r: is00(r) and str(r.get("hand") or "").upper()[:1] == "L"),
            "vs_RHB": mix_from_rows(raw, lambda r: is00(r) and str(r.get("hand") or "").upper()[:1] == "R"),
        },
        "2_strikes": {
            "vs_LHB": mix_from_rows(raw, lambda r: is2k(r) and str(r.get("hand") or "").upper()[:1] == "L"),
            "vs_RHB": mix_from_rows(raw, lambda r: is2k(r) and str(r.get("hand") or "").upper()[:1] == "R"),
        },
    }
    return count_mix, count_hand


def platoon_from_raw(raw: list[dict]) -> dict:
    return {
        "vs_LHB": mix_from_rows(raw, lambda r: str(r.get("hand") or "").upper()[:1] == "L"),
        "vs_RHB": mix_from_rows(raw, lambda r: str(r.get("hand") or "").upper()[:1] == "R"),
    }


def velo_bands_from_raw(raw: list[dict]) -> dict:
    by = defaultdict(list)
    for r in raw:
        if r.get("type") and r.get("velo") is not None:
            try:
                by[r["type"]].append(float(r["velo"]))
            except (TypeError, ValueError):
                continue
    packed = {}
    for code, speeds in by.items():
        band = velo.bands(speeds)
        if band:
            packed[code] = band
    return packed


def one_page_patch(ars_row: dict, throws: str, notes: str) -> dict:
    arsenal = ars_row.get("arsenal") or []
    platoon = ars_row.get("platoon") or {}
    velo_cols = {}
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
        velo_cols[col] = band
    vs_r = ligapr.freq_line(platoon.get("vs_RHB"))
    vs_l = ligapr.freq_line(platoon.get("vs_LHB"))
    overall = []
    if not vs_r and not vs_l and arsenal:
        overall = [{"type": p.get("type"), "usage": p.get("usage")} for p in arsenal if p.get("usage") is not None]
        overall.sort(key=lambda p: -float(p.get("usage") or 0))
    overall_freq = ligapr.freq_line(overall)
    chm = ars_row.get("count_hand_mix") or {}
    risp = chm.get("risp") or {}
    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
    if overall_freq and not vs_r and not vs_l:
        freq_html = ligapr._freq_html_overall(overall_freq, risp_r, risp_l)
    else:
        freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    return {
        "velo": velo_cols,
        "freq_r": vs_r or overall_freq,
        "freq_l": vs_l,
        "freq_risp_r": risp_r,
        "freq_risp_l": risp_l,
        "freq_html": freq_html,
        "notes": notes,
        "needs_data": not bool(arsenal),
        "throws": throws,
    }


def write_heat(heat_doc: dict, pid, name: str, team: str, events: list[dict], window: str) -> dict:
    heat = bas.aggregate_location_heat(events, split="batter_hand")
    rec = {
        "located": int(heat.get("located") or 0),
        "vs_r": heat.get("vs_r") or {},
        "vs_l": heat.get("vs_l") or {},
        "name": name,
        "team": team,
        "mlb_id": pid,
        "window": window,
        "window_used": window,
        "raw": len(events),
        "kept": int(heat.get("located") or 0),
        "sources": {window: int(heat.get("located") or 0)},
    }
    if rec["located"] > 0:
        key = str(pid) if pid not in (None, "") else None
        if key:
            heat_doc.setdefault("pitchers", {})[key] = rec
    return rec


def throws_for(pid, fallback: str) -> str:
    th = str(fallback or "").upper()[:1]
    if th in ("L", "R"):
        return th
    if pid in (None, "") or int(pid) <= 0:
        return "R"
    path = CACHE / "people" / f"{pid}.json"
    try:
        doc = cached_json(path, f"https://statsapi.mlb.com/api/v1/people/{int(pid)}")
        code = (((doc.get("people") or [{}])[0].get("pitchHand") or {}).get("code") or "").upper()[:1]
        if code in ("L", "R"):
            return code
    except Exception:
        pass
    return "R"


def bump_asset_v() -> str:
    path = ROOT / "pregame.html"
    text = path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, n = m.group(1), int(m.group(2))
    if old == "san439":
        return "san438 -> san439"
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    path.write_text(text)
    return f"{old} -> {new}"


def load_left_list() -> list[dict]:
    """All refresh pitchers_left (official-active under 30 IP, or ≥30 without Trackman)."""
    doc = json.loads(REFRESH_REPORT.read_text())
    left = doc.get("pitchers_left") or []
    if not left:
        raise SystemExit("no pitchers_left in refresh report — run dec14_lbprc_trackman_refresh first")
    # Dedupe by team+name; keep refresh order.
    seen = set()
    out = []
    for rec in left:
        key = (rec.get("team"), rec.get("name"))
        if key in seen or not key[0] or not key[1]:
            continue
        seen.add(key)
        out.append(rec)
    # Ensure historically known thin arms are still covered if refresh omitted them.
    by = {(r["team"], r["name"]): r for r in out}
    for team, name in KNOWN_57:
        if (team, name) not in by:
            out.append(
                {
                    "team": team,
                    "name": name,
                    "id": None,
                    "official_ip": None,
                    "reason": "listed in known thin set; missing from refresh pitchers_left",
                }
            )
    return out


def apply_pages(docs, target, fields, slash_src, window_note, rebuild_pitch, heat_events, lbprc_slash, other_slash):
    name, team, pid, throws = target["name"], target["team"], target.get("id"), target["throws"]
    for lst_name in ("arsenals", "advp"):
        rec = find_rec(docs[lst_name]["pitchers"], name, pid if pid not in (None, "") else None, team)
        if rec is None:
            rec = {"name": name, "team": team}
            docs[lst_name]["pitchers"].append(rec)
        keep = {k: rec.get(k) for k in ("lbprc_line", "winter_line", "summer_line", "jersey") if rec.get(k) is not None}
        if rebuild_pitch:
            rec.update({k: deepcopy(v) for k, v in fields.items() if v is not None})
        else:
            rec["source"] = slash_src
            rec["note"] = window_note
            rec["window_used"] = window_note
            rec["team"] = team
            rec["name"] = name
        if lbprc_slash:
            rec["lbprc_line"] = lbprc_slash
            rec["winter_line"] = lbprc_slash
        elif keep.get("lbprc_line") is not None:
            rec["lbprc_line"] = keep["lbprc_line"]
        if other_slash:
            rec["summer_line"] = other_slash
        elif keep.get("summer_line") is not None and not rebuild_pitch:
            rec["summer_line"] = keep["summer_line"]
        rec["note"] = window_note
        rec["window_used"] = window_note
        rec["source"] = slash_src if not rebuild_pitch else fields.get("source")
    if rebuild_pitch:
        stuff_rows = docs["stuff"] if isinstance(docs["stuff"], list) else docs["stuff"].get("pitchers") or []
        st = find_rec(stuff_rows, name, pid if pid not in (None, "") else None, team)
        if st is None:
            st = {"name": name, "player_id": pid, "team": team}
            stuff_rows.append(st)
        st.update(
            {
                "name": name,
                "player_id": pid,
                "team": team,
                "throws": throws,
                "arsenal": deepcopy(fields.get("arsenal") or []),
                "pitches": fields.get("pitches"),
                "source": fields.get("movement_source"),
            }
        )
        if isinstance(docs["stuff"], dict):
            docs["stuff"]["pitchers"] = stuff_rows
        write_heat(docs["heat"], pid, name, team, heat_events, fields.get("movement_source") or window_note)
    for team_pack in (docs["onepage"].get("teams") or {}).values():
        for pl in team_pack.get("pitchers") or []:
            if pl.get("name") == name or (pid not in (None, "") and pl.get("mlb_id") == pid):
                jersey = pl.get("jersey")
                name_display = pl.get("name_display")
                # Never write generated sample-talk / window_note into scout notes.
                # User originals live in data/pitcher_one_page_notes.json (UI publishes there).
                keep_notes = pl.get("notes")
                if rebuild_pitch:
                    patch = one_page_patch(fields, throws, "")
                    patch["notes"] = keep_notes if keep_notes is not None else ""
                    pl.update(patch)
                pl["mlb_id"] = pid if pid not in (None, "") else pl.get("mlb_id")
                pl["name"] = name
                if jersey is not None:
                    pl["jersey"] = jersey
                if name_display is not None:
                    pl["name_display"] = name_display
    card = find_rec(docs["card"].get("players") or [], name, pid if pid not in (None, "") else None, team)
    return card


def main() -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    left = load_left_list()
    official = official_pitchers()
    lbprc = lbprc_index()
    tm_files = load_tm_pitchers()
    bats = bats_lookup()
    prior_advp = json.loads(
        __import__("subprocess").check_output(["git", "show", "HEAD:data/advance_opposing_pitchers.json"], cwd=ROOT)
    )
    PRIOR_SUMMER.clear()
    for row in prior_advp.get("pitchers") or []:
        sl = row.get("summer_line")
        if isinstance(sl, dict) and sl.get("ip"):
            PRIOR_SUMMER[(row.get("team"), row.get("name"))] = sl
            PRIOR_SUMMER[(None, row.get("name"))] = sl
    docs = {
        "arsenals": load("pregame_pitcher_arsenals.json"),
        "advp": load("advance_opposing_pitchers.json"),
        "heat": load("advance_heatmaps.json"),
        "onepage": load("pitcher_one_page.json"),
        "card": load("pregame_card_stats.json"),
        "stuff": load("pregame_opposing_stuff.json"),
    }
    report = {
        "updated": now(),
        "rule": (
            "Under 30 LBPRC/Trackman IP: 2026-27 LBPRC innings plus most recent summer innings, "
            "clipped to 50 IP combined aggregate. ≥30 LBPRC IP uses pure Trackman via refresh."
        ),
        "pure_trackman_ip": 30,
        "blend_target_ip": 50,
        "players": [],
        "no_pitch_level": [],
        "ASSET_V": None,
    }

    for rec in left:
        team, name = rec["team"], rec["name"]
        off = official.get((team, name)) or {}
        pid = rec.get("id") if rec.get("id") not in (None, "") else off.get("id")
        try:
            pid_i = int(pid) if pid not in (None, "") else None
        except (TypeError, ValueError):
            pid_i = None
        official_id = pid_i
        if (team, name) in ROSTER_IDS:
            pid_i = ROSTER_IDS[(team, name)]
        throws = throws_for(pid_i, off.get("throws") or (find_rec(docs["advp"]["pitchers"], name, pid_i, team) or {}).get("throws"))
        official_row = lbprc.get((team, norm(name)))
        official_ip = rec.get("official_ip") or (official_row or {}).get("ip")
        print(f"== {team} {name} id={pid_i} official_ip={official_ip}", flush=True)

        games = collect_games(pid_i) if pid_i and pid_i > 0 else []
        prior = PRIOR_SUMMER.get((team, name)) or PRIOR_SUMMER.get((None, name))
        if prior and ip_outs(prior.get("ip")) > 0:
            season_txt = str(prior.get("season") or "")
            year = 2026 if "2026" in season_txt else 2025 if "2025" in season_txt else None
            if year:
                games.append(
                    {
                        "game_pk": None,
                        "date": f"{year}-08-31",
                        "season": year,
                        "sport": 23 if str(prior.get("level") or "").lower() in {"ind", "independent"} else 22,
                        "family": "college" if "NCAA" in str(prior.get("league") or "") or str(prior.get("level") or "") in {"NCAA", "NAIA"} else "other_pro",
                        "level": prior.get("level") or prior.get("league") or "other",
                        "league": prior.get("league_name") or prior.get("league"),
                        "team": prior.get("team_name") or prior.get("team"),
                        "outs": ip_outs(prior.get("ip")),
                        "ip": prior.get("ip"),
                        "bf": int(prior.get("bf") or 0),
                        "ab": 0,
                        "h": int(prior.get("h") or 0),
                        "hr": int(prior.get("hr") or 0),
                        "bb": int(prior.get("bb") or 0),
                        "ibb": 0,
                        "hbp": 0,
                        "k": int(prior.get("k") or 0),
                        "er": 0,
                        "r": 0,
                        "tb": 0,
                        "go": 0,
                        "ao": 0,
                        "gs": int(prior.get("gs") or 0),
                        "np": 0,
                        "game_type": "season_block",
                        "synthetic": True,
                        "slash": prior,
                    }
                )
                games.sort(key=lambda g: (g["date"] or "", g["game_pk"] or 0), reverse=True)
        used, lbprc_used, other_used = select_window(games)
        lbprc_outs = sum(g["outs"] for g in lbprc_used)
        other_outs = sum(g["outs"] for g in other_used)
        total_outs = lbprc_outs + other_outs
        if not games and official_ip:
            lbprc_outs = ip_outs(official_ip)
            total_outs = lbprc_outs

        window_dates = sorted({g["date"] for g in used if g.get("date")})
        date_lo = window_dates[0] if window_dates else None
        date_hi = window_dates[-1] if window_dates else None
        lbprc_dates = {g["date"] for g in lbprc_used if g.get("date")}
        other_pks = {g["game_pk"] for g in other_used if g.get("game_pk")}
        mlb_dates = {g["date"] for g in other_used if g.get("sport") == 1 and g.get("date")}

        raw = []
        events = []
        pitch_notes = []
        untracked_games = []

        tm_rows = collect_pbp(name, pid_i, team)
        tm_in_window = []
        winter_2026_dates = {d for d in ((r.get("_date") or "") for r in tm_rows) if d >= "2026-11-01"}
        if tm_rows:
            if lbprc_dates:
                tm_in_window = [r for r in tm_rows if (r.get("_date") or "") in lbprc_dates or not r.get("_date")]
                # keep undated Trackman only if it is the winter file and LBPRC is in the window
                if not any(r.get("_date") for r in tm_rows):
                    tm_in_window = tm_rows
            elif lbprc_outs or winter_2026_dates or official_ip:
                tm_in_window = [r for r in tm_rows if not r.get("_date") or r.get("_date") >= "2026-11-01"] or tm_rows
                if not lbprc_outs and (winter_2026_dates or official_ip):
                    # Trackman 2026-27 sample exists even if StatsAPI game logs were missing.
                    pass
        if tm_in_window:
            ev, rw = tm_to_raw_events(tm_in_window, throws, name, pid_i, bats)
            events.extend(ev)
            raw.extend(rw)
            pitch_notes.append(f"LBPRC Trackman PBP {len(rw)} pitches")
        else:
            tm = find_pitcher_tm(tm_files, team, name)
            tm_season = str(((tm or {}).get("doc") or {}).get("season") or "")
            tm_is_2026 = "2026" in tm_season
            if tm and tm["pitches"] and (lbprc_outs or official_ip or winter_2026_dates or tm_is_2026):
                # Season aggregate is the full 2026-27 Trackman winter file; winter IP is inside last-30.
                arsenal_tm = merge_tm_stats(((tm["doc"].get("stats_by_pitch_type") or {}).get("statsByPitchType")) or [])
                if arsenal_tm:
                    for row in arsenal_tm:
                        for _ in range(int(row.get("pitches") or 0)):
                            raw.append(
                                {
                                    "type": row["type"],
                                    "velo": row.get("velo"),
                                    "spin": row.get("spin"),
                                    "ivb": row.get("ivb"),
                                    "hb_pitcher": row.get("hb_pitcher"),
                                    "result": None,
                                    "hand": None,
                                    "source": "trackman_agg",
                                }
                            )
                    pitch_notes.append(f"LBPRC Trackman aggregated {tm['pitches']} pitches (no dated PBP in window)")

        savant_used = 0
        if pid_i and pid_i > 0 and mlb_dates:
            sav = [r for r in savant_rows(pid_i) if str(r.get("game_date") or "")[:10] in mlb_dates]
            if sav:
                ev, rw = savant_to_raw_events(sav, throws, name, pid_i)
                events.extend(ev)
                raw.extend(rw)
                savant_used = len(rw)
                pitch_notes.append(f"MLB Savant {savant_used} pitches")

        tracked_feed_games = 0
        if pid_i and pid_i > 0:
            for g in other_used:
                if not g.get("game_pk"):
                    untracked_games.append({**{k: g[k] for k in ("date", "level", "ip", "league")}, "reason": "no gamePk"})
                    continue
                if g.get("sport") == 1 and savant_used:
                    continue
                if g.get("sport") == 17:
                    untracked_games.append(
                        {
                            "date": g["date"],
                            "level": g["level"],
                            "league": g.get("league"),
                            "ip": g["ip"],
                            "reason": "winter live feeds have pitch counts but no type/location/velo",
                        }
                    )
                    continue
                if g.get("synthetic"):
                    untracked_games.append(
                        {
                            "date": g["date"],
                            "level": g["level"],
                            "league": g.get("league"),
                            "ip": g["ip"],
                            "reason": "labeled season slash only; no game-level pitch tracking",
                        }
                    )
                    continue
                try:
                    ev, rw, tracked = pitches_from_feed(pid_i, name, throws, g["game_pk"], g["date"])
                except Exception as exc:  # noqa: BLE001
                    untracked_games.append({"date": g["date"], "level": g["level"], "ip": g["ip"], "reason": str(exc)})
                    continue
                if tracked and rw:
                    events.extend(ev)
                    raw.extend(rw)
                    tracked_feed_games += 1
                else:
                    untracked_games.append(
                        {
                            "date": g["date"],
                            "level": g["level"],
                            "league": g.get("league"),
                            "ip": g["ip"],
                            "reason": "live feed has pitch counts but no type/location/velo",
                        }
                    )
            if tracked_feed_games:
                pitch_notes.append(f"StatsAPI tracked feeds {tracked_feed_games} games")

        # Current LBPRC games after Trackman dates still count in slash; feeds are untracked.
        extra_lbprc_untracked = [
            g for g in lbprc_used if tm_in_window and g.get("date") and g["date"] not in {r.get("_date") for r in tm_in_window if r.get("_date")}
        ]

        lbprc_slash = slash_from_games(lbprc_used, "Winter 2026-27") if lbprc_used else None
        if lbprc_slash:
            lbprc_slash["league"] = "LBPRC"
            lbprc_slash["level"] = "Winter"
            lbprc_slash["season"] = "Winter 2026-27"
        synth = [g for g in other_used if g.get("synthetic")]
        real_other = [g for g in other_used if not g.get("synthetic")]
        other_slash = slash_from_games(real_other, f"{WINDOW_LABEL} remainder") if real_other else None
        if synth:
            block = deepcopy(synth[0].get("slash") or {})
            used_ip = outs_ip(sum(g["outs"] for g in synth))
            # Keep labeled season rates; clip reported IP to the blend remainder.
            if ip_outs(block.get("ip")) > sum(g["outs"] for g in synth):
                block["ip_full_season"] = block.get("ip")
            block["ip"] = used_ip
            block["outs"] = sum(g["outs"] for g in synth)
            block["window_note"] = (
                f"{WINDOW_LABEL} remainder uses {used_ip} IP from labeled {block.get('season')} "
                f"{block.get('league_name') or block.get('league')} slash; game logs unavailable"
            )
            if other_slash:
                other_slash["independent_or_untracked_block"] = block
            else:
                other_slash = block
        window_slash = slash_from_games(used, WINDOW_LABEL) if used else None
        if window_slash is None and official_row:
            window_slash = {
                "ip": official_row.get("ip"),
                "era": official_row.get("era"),
                "whip": official_row.get("whip"),
                "k": official_row.get("k"),
                "bb": official_row.get("bb"),
                "h": official_row.get("h"),
                "hr": official_row.get("hr"),
                "g": official_row.get("g"),
                "source": "official 2026-27 LBPRC pitching table; no StatsAPI game logs for this ID",
            }

        leagues = []
        for g in used:
            season_lab = "2026-27" if g.get("family") == "lbprc" and int(g.get("season") or 0) == 2026 else (
                "2025-26" if g.get("level") == "LBPRC" and int(g.get("season") or 0) == 2025 else str(g.get("season") or "")
            )
            lab = f"{season_lab} {g['level']}" + (f" {g['league']}" if g.get("league") and g["level"] not in str(g.get("league")) else "")
            if lab not in leagues:
                leagues.append(lab)
        if not leagues and official_ip:
            leagues = ["LBPRC 2026-27 official table"]

        pitch_raw = [r for r in raw if r.get("type")]
        rebuild = bool(pitch_raw) and any(r.get("velo") is not None or r.get("ivb") is not None or r.get("source") == "trackman_agg" for r in pitch_raw)
        # Require actual pitch identities. Aggregated Trackman has type+velo.
        if rebuild and all(r.get("source") == "trackman_agg" for r in pitch_raw):
            rebuild = True
        elif rebuild:
            rebuild = any(r.get("source") in {"trackman_lbprc", "statsapi_feed", "savant", "trackman_agg"} for r in pitch_raw)

        changed = []
        no_pitch = False
        src = (
            f"Last {outs_ip(total_outs)} IP"
            f" ({outs_ip(lbprc_outs)} LBPRC + {outs_ip(other_outs)} other); "
            + (", ".join(leagues) if leagues else "no game logs")
        )
        if rebuild:
            arsenal = arsenal_from_raw(pitch_raw)
            # If aggregate-only, keep merge_tm_stats shape already encoded in raw averages.
            if arsenal and all(r.get("source") == "trackman_agg" for r in pitch_raw):
                tm = find_pitcher_tm(tm_files, team, name)
                arsenal = merge_tm_stats(((tm["doc"].get("stats_by_pitch_type") or {}).get("statsByPitchType")) or []) if tm else arsenal
            count_mix, count_hand = count_mixes(pitch_raw)
            platoon = platoon_from_raw(pitch_raw)
            # Blend windows often lack batter-hand on Trackman agg / untyped feeds.
            # Prefer on-disk Trackman L/R hand files when the window platoon is empty.
            if not (platoon.get("vs_LHB") or platoon.get("vs_RHB")):
                tm_hit = find_pitcher_tm(tm_files, team, name)
                hand_doc = find_pitcher_hand(team, name, (tm_hit or {}).get("slug"))
                if hand_doc and (hand_doc.get("vs_LHH") or hand_doc.get("vs_RHH")):
                    platoon = platoon_from_hand_file(hand_doc, arsenal)
                    if not (count_hand.get("overall") or {}).get("vs_LHB") and not (count_hand.get("overall") or {}).get("vs_RHB"):
                        count_hand = {
                            **count_hand,
                            "overall": {
                                "vs_LHB": platoon.get("vs_LHB") or [],
                                "vs_RHB": platoon.get("vs_RHB") or [],
                            },
                        }
                    pitch_notes.append("Trackman hand L/R file for platoon")
            bands = velo_bands_from_raw(pitch_raw)
            if bands:
                for pitch in arsenal:
                    band = bands.get(pitch.get("type"))
                    if band:
                        velo.apply_band(pitch, band)
            movement_source = (
                f"{WINDOW_LABEL} pitch sample: {'; '.join(pitch_notes) or 'tracked pitches'}; "
                f"window {outs_ip(total_outs)} IP"
            )
            note = (
                f"{WINDOW_LABEL}: {outs_ip(lbprc_outs)} LBPRC + {outs_ip(other_outs)} other recent = "
                f"{outs_ip(total_outs)} IP ({date_lo or 'n/a'} to {date_hi or 'n/a'}). "
                f"Under 30 LBPRC IP so PR Trackman is blended with most recent summer. "
                f"Slash/strategy from that window. Pitch mix/movement/usage/heat from tracked pitches in the window "
                f"({len(pitch_raw)} pitches; {'; '.join(pitch_notes)})."
            )
            if untracked_games or extra_lbprc_untracked:
                note += (
                    f" {len(untracked_games) + len(extra_lbprc_untracked)} window games have innings/slash only "
                    "and no pitch type, velo, or location; those innings are in the slash line only."
                )
            fields = {
                "name": name,
                "team": team,
                "throws": throws,
                "player_id": pid_i,
                "mlb_id": pid_i,
                "arsenal": arsenal,
                "pitches": sum(int(p.get("pitches") or 0) for p in arsenal),
                "platoon": platoon,
                "count_mix": count_mix,
                "count_hand_mix": count_hand,
                "movement_source": movement_source,
                "source": src,
                "note": note,
                "window_used": note,
                "view": "hitter",
            }
            card = apply_pages(docs, {"name": name, "team": team, "id": pid_i, "throws": throws}, fields, src, note, True, events, lbprc_slash, other_slash)
            changed = [
                "strategy/slash",
                "movement",
                "usage",
                "velo",
                "mix",
                "heat maps" if events else "heat maps unchanged (no locations in blend tracked pitches)",
            ]
            if not events:
                changed = [
                    "strategy/slash",
                    "movement",
                    "usage",
                    "velo",
                    "mix",
                    "heat maps unchanged (no locations in blend tracked pitches)",
                ]
        else:
            no_pitch = True
            note = (
                f"{WINDOW_LABEL}: {outs_ip(lbprc_outs)} LBPRC + {outs_ip(other_outs)} other recent = "
                f"{outs_ip(total_outs)} IP ({date_lo or 'n/a'} to {date_hi or 'n/a'}). "
                "Under 30 LBPRC IP so PR is blended with most recent summer. "
                "Slash/strategy updated from that window. Pitch mix, movement, velo, usage, and heat maps left as they were: "
                "no pitch-level type/location sample exists inside this blend window."
            )
            fields = {}
            card = apply_pages(docs, {"name": name, "team": team, "id": pid_i, "throws": throws}, fields, src, note, False, [], lbprc_slash, other_slash)
            changed = ["strategy/slash", "pitch sections left unchanged (no pitch-level data in blend window)"]

        if card and window_slash:
            prev = card.get("pitcher") if isinstance(card.get("pitcher"), dict) else {}
            wh = None
            swings = [r for r in pitch_raw if r.get("result") in SWING]
            whiffs = [r for r in swings if r.get("result") in WHIFF]
            if swings:
                wh = round(100.0 * len(whiffs) / len(swings), 1)
            packed = card_from_slash(window_slash, src, wh if rebuild else prev.get("wh"))
            card["pitcher"] = {**prev, **{k: v for k, v in packed.items() if v is not None}}
            if lbprc_slash:
                card["pitcher"]["lbprc_line"] = lbprc_slash
            if other_slash:
                card["pitcher"]["summer_line"] = other_slash

        player_rep = {
            "team": team,
            "name": name,
            "id": pid_i,
            "official_id": official_id,
            "throws": throws,
            "official_ip": official_ip,
            "lbprc_ip_used": outs_ip(lbprc_outs),
            "other_ip_used": outs_ip(other_outs),
            "total_ip": outs_ip(total_outs),
            "lbprc_games": len(lbprc_used),
            "other_games": len(other_used),
            "source_leagues": leagues,
            "window_dates": [date_lo, date_hi],
            "other_game_levels": [
                {"date": g["date"], "level": g["level"], "league": g.get("league"), "ip": g["ip"], "sport": g["sport"]}
                for g in other_used
            ],
            "pitch_notes": pitch_notes,
            "tracked_pitches": len(pitch_raw) if rebuild else 0,
            "untracked_window_games": untracked_games,
            "sections_changed": changed,
            "pitch_level": rebuild,
            "note": note,
        }
        report["players"].append(player_rep)
        if no_pitch:
            report["no_pitch_level"].append({"team": team, "name": name, "id": pid_i, "total_ip": outs_ip(total_outs), "reason": note})
        print(
            f"   LBPRC {outs_ip(lbprc_outs)} + other {outs_ip(other_outs)} = {outs_ip(total_outs)}; "
            f"pitch={rebuild} n={len(pitch_raw) if rebuild else 0}; leagues={leagues}",
            flush=True,
        )

    ts = now()
    docs["arsenals"]["updated"] = ts
    docs["advp"]["updated"] = ts
    docs["heat"]["updated"] = ts
    docs["onepage"]["updated"] = ts
    docs["card"]["generated"] = ts
    dump_compact("pregame_pitcher_arsenals.json", docs["arsenals"])
    dump_pretty("advance_opposing_pitchers.json", docs["advp"])
    dump_compact("advance_heatmaps.json", docs["heat"])
    dump_pretty("pitcher_one_page.json", docs["onepage"])
    dump_pretty("pregame_card_stats.json", docs["card"])
    if isinstance(docs["stuff"], list):
        (DATA / "pregame_opposing_stuff.json").write_text(json.dumps(docs["stuff"], indent=2, ensure_ascii=False) + "\n")
    else:
        dump_pretty("pregame_opposing_stuff.json", docs["stuff"])

    report["ASSET_V"] = bump_asset_v()
    report["counts"] = {
        "pitchers": len(report["players"]),
        "rebuilt_pitch": sum(1 for p in report["players"] if p["pitch_level"]),
        "slash_only": len(report["no_pitch_level"]),
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print("ASSET_V", report["ASSET_V"])
    print("counts", report["counts"])


if __name__ == "__main__":
    main()
