#!/usr/bin/env python3
"""Dec 14 identity fixes + 2026-27 LBPRC Trackman refresh for official active rosters.

Live Trackman token is expired (401). Uses on-disk 2026-27 LBPRC Trackman.
Never invents IDs, pitch mixes, heat maps, or slash lines.
Leaves spray charts and defense/positioning untouched.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import time
import unicodedata
import urllib.request
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TM = DATA / "trackman"
REPORT = ROOT / "runs" / "dec14_lbprc_trackman_refresh_report.json"
# Pure Trackman/PR switchover: ≥30.0 official LBPRC IP (90 outs). Under that → blend path.
PURE_TRACKMAN_OUTS = 90
BLEND_TARGET_OUTS = 150  # documented pair: blend up to 50 IP when under pure floor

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
}
HITTER_LABEL = {
    "FF": "Fastball",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "ST": "Sweeper",
    "CU": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
    "KN": "Knuckleball",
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
ONEPAGE_GROUP = {
    "FF": "FB",
    "SI": "FB",
    "FC": "CT",
    "SL": "SL",
    "ST": "SL",
    "CU": "CB",
    "CH": "CH",
    "FS": "SPL",
}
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
WHIFF_SAV = {"swinging_strike", "swinging_strike_blocked", "missed_bunt"}
NON_AB = {
    "walk",
    "intent_walk",
    "hit_by_pitch",
    "sac_fly",
    "sac_bunt",
    "sac_fly_double_play",
    "catcher_interf",
}
TB_MAP = {"single": 1, "double": 2, "triple": 3, "home_run": 4}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_TOP_FT = 3.5
SZ_BOT_FT = 1.5
NAME_ALIASES = {
    "robbieenriquez": "robertoenriquez",
    "robertoenriquez": "robbieenriquez",
    "reymondfuentes": "reyfuentes",
    "reyfuentes": "reymondfuentes",
    "johneswyfargas": "johnneswyfargas",
    "johnneswyfargas": "johneswyfargas",
    "jarrettwhorff": "jarretwhorff",
    "jarretwhorff": "jarrettwhorff",
    "bryanmarrero": "bryanmarrrero",
    "bryanmarrrero": "bryanmarrero",
}
TEAM_SLUG = {
    "SAN": "cangrejeros_de_santurce",
    "CAG": "criollos_de_caguas",
    "CAR": "gigantes_de_carolina",
    "MAY": "indios_de_mayaguez",
    "PON": "leones_de_ponce",
    "SJU": "senadores_de_san_juan",
}
TABLE_KEYS = [
    "by_pitch_type",
    "risp_by_pitch_type",
    "vs_r_by_pitch_type",
    "vs_l_by_pitch_type",
    "risp_vs_r_by_pitch_type",
    "risp_vs_l_by_pitch_type",
    "non_risp_vs_r_by_pitch_type",
    "non_risp_vs_l_by_pitch_type",
    "pre2k_vs_r_by_pitch_type",
    "pre2k_vs_l_by_pitch_type",
    "twok_vs_r_by_pitch_type",
    "twok_vs_l_by_pitch_type",
]
RATE_KEYS = [
    "avg",
    "slg",
    "ops",
    "woba",
    "whiff_pct",
    "swing_pct",
    "chase_pct",
    "gb_pct",
    "fb_pct",
    "first_pitch_swing_pct",
    "exit_speed",
    "launch_angle",
]
NEW_NO_LBPRC = {
    ("SJU", "Joan Gonzalez"),
    ("SAN", "Anthony Hoopii-Tuionetoa"),
    ("MAY", "Fernando Abad"),
    ("MAY", "Keury Mella"),
    ("PON", "Alex Sanabria"),
    ("PON", "Alex Bustamante"),
    ("CAR", "Ryan Garcia"),
    ("CAR", "Ted Stuka"),
    ("CAG", "Brendan O'Donnell"),
    ("CAG", "Diego Castillo"),
    ("CAG", "Nelson Molina"),
}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    s = s.replace("^", " ").replace(">", " ")
    return re.sub(r"[^a-z0-9]", "", s.lower())


def clean_name(s: str | None) -> str:
    return re.sub(r"[\^>]+", "", str(s or "")).strip()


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


def ffloat(val):
    if val in (None, ""):
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def kcode(pt: str | None) -> str | None:
    if not pt or pt in ("Undefined", "Other", "Auto", "Unknown"):
        return None
    return CODE.get(pt, pt if pt in PITCHER_LABEL else None)


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump_json(path: Path, doc, compact: bool) -> None:
    if compact:
        path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))
    else:
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")


def http_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "SanturcePregame/1.0"})
    with urllib.request.urlopen(req, timeout=40) as resp:
        return json.loads(resp.read().decode())


def savant_rows(pid: int, kind: str) -> list[dict]:
    key = "batters_lookup" if kind == "batter" else "pitchers_lookup"
    url = (
        "https://baseballsavant.mlb.com/statcast_search/csv?all=true"
        f"&player_type={kind}&{key}%5B%5D={pid}"
        "&game_date_gt=2020-01-01&game_date_lt=2026-12-31&type=details"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        text = resp.read().decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    return [r for r in rows if (r.get("pitch_type") or "").strip() not in ("", "PO", "IN", "EP", "AB")]


def load_hitting_index() -> dict:
    doc = json.loads((DATA / "lbprc_2026_27_hitting.json").read_text())
    by_team = {}
    by_name = defaultdict(list)
    for team, rows in (doc.get("teams") or {}).items():
        for r in rows:
            rec = dict(r)
            rec["_team"] = team
            by_team[(team, norm(r.get("name")))] = rec
            by_name[norm(r.get("name"))].append(rec)
    return {"doc": doc, "by_team": by_team, "by_name": by_name}


def load_pitching_index() -> dict:
    doc = json.loads((DATA / "lbprc_2026_27_pitching.json").read_text())
    by_team = {}
    by_name = defaultdict(list)
    for team, rows in (doc.get("teams") or {}).items():
        for r in rows:
            rec = dict(r)
            rec["_team"] = team
            by_team[(team, norm(r.get("name")))] = rec
            by_name[norm(r.get("name"))].append(rec)
    return {"doc": doc, "by_team": by_team, "by_name": by_name}


def lookup_stat(idx: dict, team: str, name: str) -> dict | None:
    nn = norm(name)
    rec = idx["by_team"].get((team, nn))
    if rec:
        return rec
    alias = NAME_ALIASES.get(nn)
    if alias:
        rec = idx["by_team"].get((team, alias))
        if rec:
            return rec
    cands = list(idx["by_name"].get(nn) or [])
    if alias:
        cands.extend(idx["by_name"].get(alias) or [])
    if not cands:
        hits = []
        for rows in idx["by_name"].values():
            for row in rows:
                if names_compatible(name, row.get("name") or ""):
                    hits.append(row)
        if len({norm(x.get("name")) for x in hits}) == 1:
            cands = hits
    if not cands:
        return None
    team_hits = [c for c in cands if c.get("_team") == team]
    pool = team_hits or cands
    if "ab" in (pool[0] or {}):
        return max(pool, key=lambda x: int(x.get("ab") or 0))
    return max(pool, key=lambda x: ip_outs(x.get("ip")))


def active_hitters(rosters: dict) -> list[dict]:
    out = []
    for t in rosters.values():
        abbr = t.get("teamAbbrev")
        for pl in t.get("players") or []:
            if pl.get("status") == "Active" and pl.get("position") not in ("P", "PITCHER"):
                out.append({"team": abbr, **pl, "name": clean_name(pl.get("name"))})
    return out


def active_pitchers(official: dict) -> list[dict]:
    out = []
    for team, rows in (official.get("teams") or {}).items():
        for pl in rows:
            out.append({"team": team, **pl, "name": clean_name(pl.get("name"))})
    return out


def tm_person_keys(name: str) -> set[str]:
    name = clean_name(name)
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
    ka, kb = tm_person_keys(a), tm_person_keys(b)
    if ka & kb:
        return True
    for key in list(ka):
        alias = NAME_ALIASES.get(key)
        if alias and alias in kb:
            return True
    return False


GEN_SUFFIXES = {"jr", "sr", "ii", "iii", "iv", "v"}


def strip_gen_suffix(name: str) -> str:
    parts = [p for p in re.split(r"\s+", clean_name(name).replace(",", " ")) if p]
    while parts and norm(parts[-1].strip(".")) in GEN_SUFFIXES:
        parts.pop()
    return " ".join(parts)


def first_last(name: str) -> tuple[str, str]:
    raw = strip_gen_suffix(name)
    parts = [p for p in re.split(r"\s+", raw) if p]
    if not parts:
        return "", ""
    if "," in str(name or ""):
        last, first = [x.strip() for x in str(name).split(",", 1)]
        last = strip_gen_suffix(last)
        return norm(first), norm(last)
    return norm(parts[0]), norm(parts[-1])


def names_compatible(a: str, b: str) -> bool:
    if names_match(a, b):
        return True
    fa, la = first_last(a)
    fb, lb = first_last(b)
    if not la or la != lb:
        # allow one-letter last-name typos such as Marrrero
        if not la or not lb or abs(len(la) - len(lb)) > 1:
            return False
        if not (la.startswith(lb) or lb.startswith(la) or la.replace("rr", "r") == lb.replace("rr", "r")):
            return False
    if not fa or not fb:
        return False
    return fa == fb or fa[:4] == fb[:4] or fa.startswith(fb) or fb.startswith(fa)


def parse_tm_batter(path: Path) -> dict:
    d = json.loads(path.read_text())
    m = d.get("merged") or {}
    t1 = (m.get("batterSessionTimelineChartData_1") or {}).get("values") or []
    dates = sorted({str(v.get("date") or v.get("gameDate") or v.get("x") or "")[:10] for v in t1 if v})
    raw_rows = (m.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    buckets: dict[str, list[dict]] = defaultdict(list)
    tot_p = tot_pa = tot_ab = tot_h = tot_hr = tot_so = 0
    for r in raw_rows:
        tot_p += int(r.get("pitches") or 0)
        tot_pa += int(r.get("plateAppearances") or 0)
        tot_ab += int(r.get("atBats") or 0)
        tot_h += int(r.get("hits") or 0)
        tot_hr += int(r.get("homeRuns") or 0)
        tot_so += int(r.get("strikeouts") or 0)
        code = kcode(r.get("pitchType"))
        if code:
            buckets[HITTER_LABEL.get(code, code)].append(r)

    def wavg(grp, key, weight_fn):
        pairs = []
        for x in grp:
            v = x.get(key)
            w = weight_fn(x)
            if v is not None and w > 0:
                pairs.append((w, float(v)))
        if not pairs:
            return None
        den = sum(w for w, _ in pairs)
        return sum(w * v for w, v in pairs) / den if den else None

    rows_out = []
    for lab, grp in buckets.items():
        p = sum(int(x.get("pitches") or 0) for x in grp)
        pa = sum(int(x.get("plateAppearances") or 0) for x in grp)
        ab = sum(int(x.get("atBats") or 0) for x in grp)
        h = sum(int(x.get("hits") or 0) for x in grp)
        hr = sum(int(x.get("homeRuns") or 0) for x in grp)
        so = sum(int(x.get("strikeouts") or 0) for x in grp)
        rows_out.append(
            {
                "pitch_type": lab,
                "pitches": p,
                "pa": pa,
                "ab": ab,
                "h": h,
                "hr": hr,
                "so": so,
                "avg": round(h / ab, 3) if ab else None,
                "slg": round(wavg(grp, "slugging", lambda x: int(x.get("atBats") or 0)), 3)
                if wavg(grp, "slugging", lambda x: int(x.get("atBats") or 0)) is not None
                else None,
                "exit_speed": round(wavg(grp, "exitSpeed", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
                if wavg(grp, "exitSpeed", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
                else None,
                "launch_angle": round(wavg(grp, "launchAngle", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
                if wavg(grp, "launchAngle", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
                else None,
                "swing_pct": round(wavg(grp, "swingPercent", lambda x: int(x.get("pitches") or 0)), 1)
                if wavg(grp, "swingPercent", lambda x: int(x.get("pitches") or 0)) is not None
                else None,
                "chase_pct": round(wavg(grp, "chasePercent", lambda x: int(x.get("pitches") or 0)), 1)
                if wavg(grp, "chasePercent", lambda x: int(x.get("pitches") or 0)) is not None
                else None,
                "whiff_pct": round(
                    wavg(grp, "whiffPercent", lambda x: float(x.get("pitches") or 0) * float(x.get("swingPercent") or 0) / 100.0),
                    1,
                )
                if wavg(grp, "whiffPercent", lambda x: float(x.get("pitches") or 0) * float(x.get("swingPercent") or 0) / 100.0) is not None
                else None,
                "gb_pct": round(wavg(grp, "groundBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
                if wavg(grp, "groundBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
                else None,
                "fb_pct": round(wavg(grp, "flyBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
                if wavg(grp, "flyBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
                else None,
                "source": "trackman_lbprc_2026",
            }
        )
    rows_out.sort(key=lambda x: -x["pitches"])
    ov_slg = wavg(raw_rows, "slugging", lambda x: int(x.get("atBats") or 0))
    summary = {
        "pitches": tot_p,
        "pa": tot_pa,
        "ab": tot_ab,
        "h": tot_h,
        "hr": tot_hr,
        "so": tot_so,
        "avg": round(tot_h / tot_ab, 3) if tot_ab else None,
        "slg": round(ov_slg, 3) if ov_slg is not None else None,
        "exit_speed": round(wavg(raw_rows, "exitSpeed", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
        if wavg(raw_rows, "exitSpeed", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
        else None,
        "launch_angle": round(wavg(raw_rows, "launchAngle", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
        if wavg(raw_rows, "launchAngle", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
        else None,
        "swing_pct": round(wavg(raw_rows, "swingPercent", lambda x: int(x.get("pitches") or 0)), 1)
        if wavg(raw_rows, "swingPercent", lambda x: int(x.get("pitches") or 0)) is not None
        else None,
        "chase_pct": round(wavg(raw_rows, "chasePercent", lambda x: int(x.get("pitches") or 0)), 1)
        if wavg(raw_rows, "chasePercent", lambda x: int(x.get("pitches") or 0)) is not None
        else None,
        "whiff_pct": round(
            wavg(raw_rows, "whiffPercent", lambda x: float(x.get("pitches") or 0) * float(x.get("swingPercent") or 0) / 100.0),
            1,
        )
        if wavg(raw_rows, "whiffPercent", lambda x: float(x.get("pitches") or 0) * float(x.get("swingPercent") or 0) / 100.0) is not None
        else None,
        "gb_pct": round(wavg(raw_rows, "groundBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
        if wavg(raw_rows, "groundBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
        else None,
        "fb_pct": round(wavg(raw_rows, "flyBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)), 1)
        if wavg(raw_rows, "flyBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)) is not None
        else None,
        "date_min": dates[0] if dates else None,
        "date_max": dates[-1] if dates else None,
        "games": len(dates),
    }
    summary_name = ((d.get("summary") or {}).get("name") if isinstance(d.get("summary"), dict) else None) or d.get("name")
    return {
        "path": str(path.relative_to(ROOT)),
        "name": summary_name,
        "summary": summary,
        "by_pitch_type": rows_out,
        "window": f"Trackman LBPRC 2026-27 ({summary['date_min']} → {summary['date_max']})",
    }


def index_batter_files() -> list[dict]:
    out = []
    for path in sorted((TM / "batters").glob("*.json")):
        parsed = parse_tm_batter(path)
        parsed["slug"] = path.stem
        parsed["keys"] = tm_person_keys(parsed.get("name") or path.stem.replace("_", " "))
        # also slug tokens
        parsed["keys"].add(norm(path.stem))
        out.append(parsed)
    return out


def find_batter_tm(files: list[dict], team: str, name: str) -> dict | None:
    keys = tm_person_keys(name)
    hits = [f for f in files if f["keys"] & keys]
    if not hits:
        last = norm(clean_name(name).split()[-1]) if clean_name(name) else ""
        first = norm(clean_name(name).split()[0]) if clean_name(name) else ""
        hits = [f for f in files if last and last in f["slug"] and first[:3] in f["slug"]]
    if not hits:
        return None
    slug = TEAM_SLUG.get(team, "")
    same = [f for f in hits if slug and f["slug"].startswith(slug)]
    pool = same or hits
    return max(pool, key=lambda x: (x["summary"]["ab"], x["summary"]["pitches"]))


def index_pitcher_files() -> list[dict]:
    out = []
    for path in sorted((TM / "pitchers").glob("*.json")):
        d = json.loads(path.read_text())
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
        last = norm(clean_name(name).split()[-1]) if clean_name(name) else ""
        first = norm(clean_name(name).split()[0]) if clean_name(name) else ""
        hits = [f for f in files if last and last in f["slug"] and first[:3] in f["slug"]]
    if not hits:
        return None
    slug = TEAM_SLUG.get(team, "")
    same = [f for f in hits if slug and f["slug"].startswith(slug)]
    pool = same or hits
    return max(pool, key=lambda x: (x["pitches"], x["located"]))


def find_hand_batter(team: str, name: str, side: str) -> dict | None:
    suffix = "vs_rhp" if side == "R" else "vs_lhp"
    slug = TEAM_SLUG.get(team, "")
    parts = clean_name(name).split()
    last = norm(parts[-1]) if parts else ""
    first = norm(parts[0]) if parts else ""
    cands = []
    for path in (TM / "batters_hand").glob(f"*_{suffix}.json"):
        if last and last in path.stem and first[:3] in path.stem:
            cands.append(path)
    if not cands:
        return None
    same = [p for p in cands if slug and p.stem.startswith(slug)]
    path = (same or cands)[0]
    return parse_tm_batter(path)


def find_pitcher_hand(team: str, name: str, tm_slug: str | None) -> dict | None:
    if tm_slug:
        path = TM / "pitchers_hand" / f"{tm_slug}.json"
        if path.exists():
            return json.loads(path.read_text())
    last = norm(clean_name(name).split()[-1]) if clean_name(name) else ""
    first = norm(clean_name(name).split()[0]) if clean_name(name) else ""
    for path in (TM / "pitchers_hand").glob("*.json"):
        if last and last in path.stem and first[:3] in path.stem:
            return json.loads(path.read_text())
    return None


def collect_pbp() -> list[dict]:
    rows: list[dict] = []

    def add(obj):
        if isinstance(obj, list):
            rows.extend([r for r in obj if isinstance(r, dict)])
        elif isinstance(obj, dict):
            if isinstance(obj.get("rows"), list):
                rows.extend([r for r in obj["rows"] if isinstance(r, dict)])
            elif isinstance(obj.get("pbp"), list):
                rows.extend([r for r in obj["pbp"] if isinstance(r, dict)])

    for folder in (TM / "pbp", TM / "sju_dec10_cache", TM / "san_pen_dec10_cache"):
        if not folder.exists():
            continue
        for path in folder.glob("*.json"):
            if path.name in ("INDEX.json",):
                continue
            try:
                add(json.loads(path.read_text()))
            except Exception:
                continue
    opp = TM / "stadium_csv" / "santurce_opponent_batter_single_session_pbp.json"
    if opp.exists():
        add(json.loads(opp.read_text()))
    joined = TM / "pbp" / "all_joined_rows.json"
    if joined.exists():
        add(json.loads(joined.read_text()))
    for path in (TM / "batters_hand").glob("*pbp*.json"):
        try:
            add(json.loads(path.read_text()))
        except Exception:
            continue
    # dedupe
    seen = set()
    out = []
    for r in rows:
        key = (
            norm(r.get("pitcher")),
            norm(r.get("batter") or r.get("reportPlayerName")),
            str(r.get("session_id") or r.get("sessionId") or r.get("game") or r.get("gameDate") or r.get("game_date") or ""),
            str(r.get("pitchOfGame") or r.get("pitch_of_game") or ""),
            str(r.get("pitchCall") or ""),
            str(r.get("x_in") if r.get("x_in") is not None else r.get("plateLocX")),
            str(r.get("y_in") if r.get("y_in") is not None else r.get("plateLocY")),
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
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
    return float(x), float(y)


def heat_from_tm_rows(rows: list[dict], pitcher_view_inches: bool = True) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        xy = pbp_xy(r)
        if not xy:
            continue
        x_in, y_in = xy
        # Trackman x_in / plateLocX is pitcher-view inches (+ = 3B). Heat maps are catcher view.
        px = -(x_in / 12.0) if pitcher_view_inches else x_in
        pz = y_in / 12.0 if pitcher_view_inches else y_in
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        idx = row * 5 + col
        located += 1
        call = r.get("pitchCall") or ""
        if call in SWING_TM:
            g["swings"][idx] += 1
        if call in WHIFF_TM:
            g["whiffs"][idx] += 1
        if call == "InPlay":
            g["ab"][idx] += 1
            hr = str(r.get("hitResult") or "").lower()
            tb = 4 if "home" in hr else 3 if "triple" in hr else 2 if "double" in hr else 1 if "single" in hr else 0
            g["tb"][idx] += tb
    g["located"] = located
    return g


def heat_from_savant(rows: list[dict]) -> tuple[dict, dict]:
    def grid(sub):
        g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
        located = 0
        for r in sub:
            px, pz = ffloat(r.get("plate_x")), ffloat(r.get("plate_z"))
            if px is None or pz is None:
                continue
            sz_bot = ffloat(r.get("sz_bot")) or SZ_BOT_FT
            sz_top = ffloat(r.get("sz_top")) or SZ_TOP_FT
            if sz_top <= sz_bot:
                sz_bot, sz_top = SZ_BOT_FT, SZ_TOP_FT
            zn = (pz - sz_bot) / (sz_top - sz_bot)
            col = binof(max(px, X_EDGES[0]), X_EDGES)
            row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
            idx = row * 5 + col
            located += 1
            desc = (r.get("description") or "").strip()
            if desc in SWING_SAV:
                g["swings"][idx] += 1
            if desc in WHIFF_SAV:
                g["whiffs"][idx] += 1
            ev = (r.get("events") or "").strip()
            if ev and ev not in NON_AB:
                g["ab"][idx] += 1
                g["tb"][idx] += TB_MAP.get(ev, 0)
        g["located"] = located
        return g

    return grid([r for r in rows if r.get("stand") == "R"]), grid([r for r in rows if r.get("stand") == "L"])


def blend_rate(old, new, w):
    if old is None and new is None:
        return None
    if old is None:
        return new
    if new is None:
        return old
    return old * (1.0 - w) + new * w


def round_rate(key, val):
    if val is None:
        return None
    if key in ("avg", "slg", "ops", "woba"):
        return round(float(val), 3)
    return round(float(val), 1)


def blend_overall(old: dict, tm: dict, keep_ab: int, w: float) -> dict:
    out = dict(old or {})
    for k in RATE_KEYS:
        out[k] = round_rate(k, blend_rate(old.get(k) if old else None, tm.get(k), w))
    if out.get("avg") is not None and keep_ab:
        out["h"] = int(round(out["avg"] * keep_ab))
    out["ab"] = keep_ab
    if old and old.get("pa") is not None:
        out["pa"] = old.get("pa")
    if old and old.get("pitches") is not None:
        out["pitches"] = old.get("pitches")
    out["source"] = "lbprc_2026_27_trackman_blend"
    return out


def table_ab(rows: list[dict]) -> int:
    return sum(int(r.get("ab") or 0) for r in rows or [])


def blend_pitch_table(old_rows: list[dict], tm_rows: list[dict], keep_ab: int, w: float) -> list[dict]:
    old_map = {r.get("pitch_type"): r for r in old_rows or [] if r.get("pitch_type")}
    tm_map = {r.get("pitch_type"): r for r in tm_rows or [] if r.get("pitch_type")}
    labels = list(dict.fromkeys([*(old_map.keys()), *(tm_map.keys())]))
    if keep_ab <= 0:
        return deepcopy(tm_rows or old_rows or [])
    shares = {}
    for lab in labels:
        old_share = (int((old_map.get(lab) or {}).get("ab") or 0) / keep_ab) if keep_ab else 0
        tm_ab = sum(int(r.get("ab") or 0) for r in tm_rows or []) or 0
        tm_share = (int((tm_map.get(lab) or {}).get("ab") or 0) / tm_ab) if tm_ab else 0
        shares[lab] = (1 - w) * old_share + w * tm_share
    tot_share = sum(shares.values()) or 1
    assigned = {}
    remain = keep_ab
    ordered = sorted(labels, key=lambda lab: -shares[lab])
    for i, lab in enumerate(ordered):
        if i == len(ordered) - 1:
            assigned[lab] = remain
        else:
            n = int(round(keep_ab * shares[lab] / tot_share))
            n = max(0, min(remain, n))
            assigned[lab] = n
            remain -= n
    out = []
    old_total_p = sum(int(r.get("pitches") or 0) for r in old_rows or []) or keep_ab
    for lab in labels:
        old = old_map.get(lab) or {}
        tm = tm_map.get(lab) or {}
        row = dict(old) if old else {"pitch_type": lab}
        row["pitch_type"] = lab
        for k in RATE_KEYS:
            row[k] = round_rate(k, blend_rate(old.get(k), tm.get(k), w))
        row["ab"] = assigned.get(lab, 0)
        if row.get("avg") is not None:
            row["h"] = int(round(row["avg"] * row["ab"])) if row["ab"] else 0
        share = (row["ab"] / keep_ab) if keep_ab else 0
        if old.get("pitches") is not None or tm.get("pitches") is not None:
            row["pitches"] = int(round(old_total_p * share))
        if old.get("pa") is not None:
            old_pa = sum(int(r.get("pa") or 0) for r in old_rows or [])
            if old_pa:
                row["pa"] = int(round(old_pa * share))
        row["source"] = "lbprc_2026_27_trackman_blend"
        if row["ab"] or row.get("pitches"):
            out.append(row)
    out.sort(key=lambda r: -int(r.get("pitches") or r.get("ab") or 0))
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


def mix_from_counter(cnt: Counter) -> list[dict]:
    tot = sum(cnt.values())
    if not tot:
        return []
    return [{"type": c, "pitches": n, "usage": round(100.0 * n / tot, 1)} for c, n in cnt.most_common()]


def mix_from_arsenal(arsenal: list[dict]) -> list[dict]:
    return [{"type": r["type"], "pitches": r.get("pitches"), "usage": r.get("usage")} for r in arsenal]


def count_mixes_from_pbp(rows: list[dict], bats_lookup: dict[str, str]):
    overall = Counter()
    c00 = Counter()
    c2k = Counter()
    hand = {"vs_LHB": Counter(), "vs_RHB": Counter()}
    hand00 = {"vs_LHB": Counter(), "vs_RHB": Counter()}
    hand2k = {"vs_LHB": Counter(), "vs_RHB": Counter()}
    for r in rows:
        code = kcode(r.get("pitchType") or r.get("pitch_type_chart"))
        if not code:
            continue
        overall[code] += 1
        cnt = str(r.get("count") or "")
        if cnt == "0-0":
            c00[code] += 1
        if cnt.endswith("-2"):
            c2k[code] += 1
        bh = bats_lookup.get(norm(r.get("batter") or ""))
        if bh in ("L", "R"):
            hk = "vs_LHB" if bh == "L" else "vs_RHB"
            hand[hk][code] += 1
            if cnt == "0-0":
                hand00[hk][code] += 1
            if cnt.endswith("-2"):
                hand2k[hk][code] += 1
    count_mix = {"overall": mix_from_counter(overall), "0-0": mix_from_counter(c00), "2_strikes": mix_from_counter(c2k)}
    count_hand = {
        "overall": {"vs_LHB": mix_from_counter(hand["vs_LHB"]), "vs_RHB": mix_from_counter(hand["vs_RHB"])},
        "0-0": {"vs_LHB": mix_from_counter(hand00["vs_LHB"]), "vs_RHB": mix_from_counter(hand00["vs_RHB"])},
        "2_strikes": {"vs_LHB": mix_from_counter(hand2k["vs_LHB"]), "vs_RHB": mix_from_counter(hand2k["vs_RHB"])},
    }
    return count_mix, count_hand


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


def savant_arsenal(rows: list[dict]) -> list[dict]:
    by = defaultdict(list)
    for r in rows:
        code = (r.get("pitch_type") or "").strip()
        if code:
            by[code].append(r)
    n_tot = len(rows)
    n_l = sum(1 for r in rows if r.get("stand") == "L")
    n_r = sum(1 for r in rows if r.get("stand") == "R")
    arsenal = []
    for code, grp in sorted(by.items(), key=lambda kv: -len(kv[1])):
        velos = [v for r in grp if (v := ffloat(r.get("release_speed"))) is not None]
        spins = [v for r in grp if (v := ffloat(r.get("release_spin_rate"))) is not None]
        ivbs = [v * 12.0 for r in grp if (v := ffloat(r.get("pfx_z"))) is not None]
        hbs = [-v * 12.0 for r in grp if (v := ffloat(r.get("pfx_x"))) is not None]
        swings = sum(1 for r in grp if (r.get("description") or "") in SWING_SAV)
        whiffs = sum(1 for r in grp if (r.get("description") or "") in WHIFF_SAV)
        gl = sum(1 for r in grp if r.get("stand") == "L")
        gr = sum(1 for r in grp if r.get("stand") == "R")
        hb_p = round(sum(hbs) / len(hbs), 2) if hbs else None
        arsenal.append(
            {
                "type": code,
                "name": PITCHER_LABEL.get(code, code),
                "usage": round(100.0 * len(grp) / n_tot, 1) if n_tot else None,
                "pitches": len(grp),
                "velo": round(sum(velos) / len(velos), 1) if velos else None,
                "max_velo": round(max(velos), 1) if velos else None,
                "spin": round(sum(spins) / len(spins)) if spins else None,
                "ivb": round(sum(ivbs) / len(ivbs), 2) if ivbs else None,
                "hb_pitcher": hb_p,
                "hb_hitter": round(-hb_p, 2) if hb_p is not None else None,
                "whiff": round(100.0 * whiffs / swings, 1) if swings else None,
                "usage_l": round(100.0 * gl / n_l, 1) if n_l else None,
                "pitches_l": gl,
                "usage_r": round(100.0 * gr / n_r, 1) if n_r else None,
                "pitches_r": gr,
            }
        )
    return arsenal


def savant_hitter_tables(rows: list[dict]) -> dict:
    def summarize(sub):
        pitches = len(sub)
        swings = sum(1 for r in sub if (r.get("description") or "") in SWING_SAV)
        whiffs = sum(1 for r in sub if (r.get("description") or "") in WHIFF_SAV)
        abs_ = [r for r in sub if (r.get("events") or "") and r.get("events") not in NON_AB]
        hits = [r for r in abs_ if r.get("events") in TB_MAP]
        tb = sum(TB_MAP.get(r.get("events"), 0) for r in abs_)
        ab = len(abs_)
        return {
            "pitches": pitches,
            "pa": len({(r.get("game_pk"), r.get("at_bat_number")) for r in sub}),
            "ab": ab,
            "h": len(hits),
            "avg": round(len(hits) / ab, 3) if ab else None,
            "slg": round(tb / ab, 3) if ab else None,
            "whiff_pct": round(100.0 * whiffs / swings, 1) if swings else None,
            "swing_pct": round(100.0 * swings / pitches, 1) if pitches else None,
            "source": "statcast",
        }

    by = defaultdict(list)
    by_r = defaultdict(list)
    by_l = defaultdict(list)
    for r in rows:
        lab = HITTER_LABEL.get(r.get("pitch_type"), r.get("pitch_name") or r.get("pitch_type"))
        by[lab].append(r)
        if r.get("p_throws") == "R":
            by_r[lab].append(r)
        elif r.get("p_throws") == "L":
            by_l[lab].append(r)
    def table(groups):
        out = []
        for lab, grp in groups.items():
            row = summarize(grp)
            row["pitch_type"] = lab
            out.append(row)
        out.sort(key=lambda x: -x["pitches"])
        return out
    overall = summarize(rows)
    return {
        "overall": overall,
        "by_pitch_type": table(by),
        "vs_r_by_pitch_type": table(by_r),
        "vs_l_by_pitch_type": table(by_l),
    }


def find_rec(lst: list[dict], name: str, pid=None, team=None):
    if pid not in (None, "", 0):
        for r in lst:
            if r.get("mlb_id") == pid or r.get("player_id") == pid or r.get("id") == pid:
                if team and r.get("team") and r.get("team") != team:
                    continue
                return r
        for r in lst:
            if r.get("mlb_id") == pid or r.get("player_id") == pid or r.get("id") == pid:
                return r
    nn = norm(name)
    alias = NAME_ALIASES.get(nn)
    want = {nn, alias} - {None}
    for r in lst:
        if norm(r.get("name")) in want and (not team or r.get("team") in (None, team)):
            return r
    for r in lst:
        if norm(r.get("name")) in want:
            return r
    return None


def heat_key_for_hitter(h: dict) -> str | None:
    if h.get("synergy_id"):
        return str(h["synergy_id"])
    mlb = h.get("mlb_id")
    if mlb not in (None, "", 0) and int(mlb) > 0:
        return f"mlb:{int(mlb)}"
    return None


def heat_keys_for_pitcher(p: dict) -> list[str]:
    keys = []
    for raw in (p.get("mlb_id"), p.get("player_id"), p.get("synergy_id")):
        if raw not in (None, ""):
            keys.append(str(raw))
    return keys


def onepage_freq(mix: list[dict]) -> str:
    groups = Counter()
    tot = 0
    for r in mix or []:
        g = ONEPAGE_GROUP.get(r.get("type"))
        n = int(r.get("pitches") or 0)
        if g and n:
            groups[g] += n
            tot += n
    if not tot:
        return ""
    parts = [f"{g} {round(100.0 * n / tot)}%" for g, n in groups.most_common()]
    return ", ".join(parts)


def onepage_velo(arsenal: list[dict]) -> dict:
    bands = {k: [] for k in ("FB", "CB", "SL", "CH", "CT", "SPL")}
    for r in arsenal or []:
        g = ONEPAGE_GROUP.get(r.get("type"))
        v = r.get("velo")
        if g and v is not None:
            bands[g].append(float(v))
    out = {}
    for g, vals in bands.items():
        if not vals:
            out[g] = ""
        else:
            lo, hi = min(vals), max(vals)
            out[g] = f"{lo:.0f}-{hi:.0f}" if lo != hi else f"{lo:.0f}-{hi:.0f}"
    return out


def replace_identity_text(obj):
    if isinstance(obj, dict):
        return {k: replace_identity_text(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [replace_identity_text(v) for v in obj]
    if isinstance(obj, str):
        return (
            obj.replace("Alejandro Sanabria", "Alex Sanabria")
            .replace("Sanabria, Alejandro", "Sanabria, Alex")
            .replace("Alejandro Bustamante", "Alex Bustamante")
            .replace("Bustamante, Alejandro", "Bustamante, Alex")
        )
    return obj


def apply_identity(docs: dict) -> None:
    # names
    for key in (
        "official",
        "rosters",
        "alert",
        "advp",
        "arsenals",
        "card",
        "onepage",
        "tth",
        "heat",
    ):
        docs[key] = replace_identity_text(docs[key])

    def patch_pitcher_records(lst, name, **fields):
        rec = find_rec(lst, name) or find_rec(lst, "Alejandro " + name.split()[-1])
        if rec is None:
            return None
        rec.update(fields)
        rec["name"] = name
        return rec

    # Bustamante identity 806628
    bust_fields = {
        "name": "Alex Bustamante",
        "id": 806628,
        "player_id": 806628,
        "mlb_id": 806628,
        "throws": "R",
        "bats": "R",
        "jersey": "43",
    }
    for lst_name, key in (
        ("official PON", None),
    ):
        pass
    for pl in docs["official"]["teams"].get("PON") or []:
        if "Sanabria" in (pl.get("name") or ""):
            pl["name"] = "Alex Sanabria"
            pl["jersey"] = "46"
            pl.pop("id", None)
        if "Bustamante" in (pl.get("name") or ""):
            pl.update({"name": "Alex Bustamante", "id": 806628, "jersey": "43", "throws": "R"})
    for t in docs["rosters"].values():
        if t.get("teamAbbrev") != "PON":
            continue
        for pl in t.get("players") or []:
            if "Sanabria" in (pl.get("name") or "") and pl.get("position") == "P":
                pl["name"] = "Alex Sanabria"
                pl["jersey"] = "46"
                pl.pop("id", None)
            if "Bustamante" in (pl.get("name") or ""):
                pl.update({"name": "Alex Bustamante", "id": 806628, "jersey": "43", "throws": "R", "bats": "R"})
    for rec in docs["alert"].get("added") or []:
        if "Sanabria" in (rec.get("name") or "") and rec.get("team") == "PON":
            rec["name"] = "Alex Sanabria"
            rec["id"] = None
            rec["jersey"] = "46"
        if "Bustamante" in (rec.get("name") or ""):
            rec["name"] = "Alex Bustamante"
            rec["id"] = 806628
            rec["jersey"] = "43"
    docs["alert"]["message"] = (
        "Dec 14 roster moves applied. SJU: Tenuta/Haruse out, Joan Gonzalez #55 in. "
        "SAN: Shed Long out, Hoopii confirmed active. MAY: Feliciano/Disla/Manzano out, Abad #44 and Mella #40 in. "
        "PON: Matsuura/Yamashiro/Yokogawa/Jose Rivera out; Marcano #49, Alex Sanabria #46, Alex Bustamante #43, Tedesco #48 in. "
        "CAR: Uchino/Tobita out, Ryan Garcia #59 and Stuka #67 in. CAG: DeMartini out; O'Donnell #52, Castillo #60, Padilla #38, Molina #37 in. "
        "Alex Sanabria activated by name/#46; no StatsAPI, Baseball-Reference, Trackman, or repo ID matched. "
        "Alex Bustamante matched to Baseball-Reference bustam001ale and StatsAPI 806628; prior DSL 834289 was a different player."
    )
    docs["alert"]["action_needed"] = [
        "Alex Sanabria activated by name/#46 only; no MLBAM/Trackman/Baseball-Reference ID matched. Do not use Romeo Sanabria 703804.",
        "Alex Bustamante is BRef bustam001ale / StatsAPI 806628, jersey #43.",
        "Do not invent a Dec 14 lineup. Released names were dropped from the Dec 13 strategy pool.",
    ]
    docs["official"]["note"] = (
        "Dec 14 2026 transactions: SJU released Tenuta/Haruse, activated Joan Gonzalez (#55). "
        "SAN confirmed Hoopii-Tuionetoa active. MAY released Manzano, activated Abad (#44) and Mella (#40). "
        "PON released Matsuura/Yamashiro/Yokogawa, activated Marcano (#49), Alex Sanabria (#46, ID unmatched), "
        "Alex Bustamante (#43, 806628), Tedesco (#48, moved from inactive SJU). "
        "CAR released Uchino/Tobita, activated Ryan Garcia (#59) and Stuka (#67). "
        "CAG activated O'Donnell (#52) and Padilla (#38)."
    )

    patch_pitcher_records(docs["advp"]["pitchers"], "Alex Sanabria", player_id=None, mlb_id=None, team="PON", throws="R")
    patch_pitcher_records(
        docs["advp"]["pitchers"],
        "Alex Bustamante",
        player_id=806628,
        mlb_id=806628,
        team="PON",
        throws="R",
    )
    patch_pitcher_records(docs["arsenals"]["pitchers"], "Alex Sanabria", player_id=None, mlb_id=None, team="PON")
    patch_pitcher_records(docs["arsenals"]["pitchers"], "Alex Bustamante", player_id=806628, mlb_id=806628, team="PON")
    for pl in docs["card"].get("players") or []:
        if "Sanabria" in (pl.get("name") or "") and pl.get("team") == "PON" and pl.get("role") == "P":
            pl["name"] = "Alex Sanabria"
            pl["last"] = "SANABRIA"
            pl.pop("id", None)
        if "Bustamante" in (pl.get("name") or ""):
            pl["name"] = "Alex Bustamante"
            pl["last"] = "BUSTAMANTE"
            pl["id"] = 806628
            pl["bats"] = "R"
            pl["throws"] = "R"
    for team in (docs["onepage"].get("teams") or {}).values():
        for pl in team.get("pitchers") or []:
            if "Sanabria" in (pl.get("name") or ""):
                pl["name"] = "Alex Sanabria"
                pl["name_display"] = "Sanabria, Alex"
                pl["mlb_id"] = None
            if "Bustamante" in (pl.get("name") or ""):
                pl["name"] = "Alex Bustamante"
                pl["name_display"] = "Bustamante, Alex"
                pl["mlb_id"] = 806628
    gate = docs["onepage"].get("dec14_official_active_gate") or {}
    for rec in gate.get("added") or gate.get("pitchers") or []:
        if isinstance(rec, dict) and "Sanabria" in (rec.get("name") or ""):
            rec["name"] = "Alex Sanabria"
            rec["id"] = None
        if isinstance(rec, dict) and "Bustamante" in (rec.get("name") or ""):
            rec["name"] = "Alex Bustamante"
            rec["id"] = 806628
    # walk remaining gate structures
    def walk_gate(node):
        if isinstance(node, dict):
            if "Sanabria" in str(node.get("name") or ""):
                node["name"] = "Alex Sanabria"
                if "id" in node:
                    node["id"] = None
            if "Bustamante" in str(node.get("name") or ""):
                node["name"] = "Alex Bustamante"
                if "id" in node:
                    node["id"] = 806628
            for v in node.values():
                walk_gate(v)
        elif isinstance(node, list):
            for v in node:
                walk_gate(v)
    walk_gate(docs["onepage"].get("dec14_official_active_gate"))
    for rec in docs["tth"].get("players") or docs["tth"].get("rows") or []:
        if isinstance(rec, dict) and "Sanabria" in (rec.get("name") or ""):
            rec["name"] = "Alex Sanabria"
            rec["player_id"] = None
        if isinstance(rec, dict) and "Bustamante" in (rec.get("name") or ""):
            rec["name"] = "Alex Bustamante"
            rec["player_id"] = 806628
    # tth may store players under another key
    def walk_tth(node):
        if isinstance(node, dict):
            if "Sanabria" in str(node.get("name") or ""):
                node["name"] = "Alex Sanabria"
                if "player_id" in node:
                    node["player_id"] = None
            if "Bustamante" in str(node.get("name") or ""):
                node["name"] = "Alex Bustamante"
                if "player_id" in node:
                    node["player_id"] = 806628
            for v in node.values():
                walk_tth(v)
        elif isinstance(node, list):
            for v in node:
                walk_tth(v)
    walk_tth(docs["tth"])
    # heatmap 834289 -> 806628 if present
    hm_p = docs["heat"].setdefault("pitchers", {})
    if "834289" in hm_p:
        rec = hm_p.pop("834289")
        rec["name"] = "Alex Bustamante"
        rec["mlb_id"] = 806628
        hm_p["806628"] = rec


def fill_bustamante(docs: dict, savant: list[dict]) -> dict:
    summer = {
        "team_name": "Glacier Range Riders",
        "season": "Summer 2026",
        "league": "PION",
        "league_name": "Pioneer League",
        "level": "Ind",
        "ip": "47.0",
        "g": 36,
        "gs": 0,
        "k": 56,
        "bb": 21,
        "era": "2.49",
        "whip": "1.383",
        "h": 44,
        "hr": 3,
        "sv": 4,
        "source": "Baseball-Reference register bustam001ale 2026 Pioneer League Glacier Range Riders",
    }
    prior = [
        "2025 Atlantic League York 17 G, 21.2 IP, 5.82 ERA (BRef)",
        "2025 Mexican League Jalisco 4 G, 4.2 IP, 7.71 ERA (StatsAPI/BRef)",
        "2025 Florida State League Tampa 6 G, 5.2 IP, 4.76 ERA (StatsAPI/BRef)",
        "2023 Florida State League Tampa 41 G, 56.2 IP, 4.61 ERA (StatsAPI/BRef)",
        "2022 FCL/A 5.0 IP (StatsAPI/BRef)",
    ]
    arsenal = savant_arsenal(savant) if savant else []
    src = f"Baseball Savant 2024 spring training Statcast ({len(savant)} pitches); not LBPRC"
    note = (
        "No 2026-27 LBPRC sample. Identity: Alex Bustamante, BRef bustam001ale, StatsAPI 806628, "
        "R/R, 6-3 195, born 2000-06-22 Tucson AZ. 2026 Pioneer League Glacier: 36 G, 47.0 IP, 2.49 ERA, 4 SV. "
        + " Prior: " + "; ".join(prior) + ". "
        + (f"Pitch mix/heat maps from {src}." if arsenal else "No tracked pitch mix attached.")
    )
    rec_fields = {
        "name": "Alex Bustamante",
        "team": "PON",
        "throws": "R",
        "player_id": 806628,
        "mlb_id": 806628,
        "summer_line": summer,
        "source": "Pioneer League 2026 (Baseball-Reference; not LBPRC)",
        "note": note,
        "pitches": len(savant) if savant else 0,
        "arsenal": arsenal,
        "movement_source": src if arsenal else None,
    }
    if arsenal:
        rec_fields["platoon"] = {
            "vs_LHB": mix_from_counter(Counter({r["type"]: r.get("pitches_l") or 0 for r in arsenal})),
            "vs_RHB": mix_from_counter(Counter({r["type"]: r.get("pitches_r") or 0 for r in arsenal})),
        }
        rec_fields["count_mix"] = {"overall": mix_from_arsenal(arsenal)}
    for lst in (docs["advp"]["pitchers"], docs["arsenals"]["pitchers"]):
        rec = find_rec(lst, "Alex Bustamante", 806628, "PON") or find_rec(lst, "Alex Bustamante")
        if rec is None:
            rec = {"name": "Alex Bustamante", "team": "PON"}
            lst.append(rec)
        rec.update(rec_fields)
    if savant:
        vs_r, vs_l = heat_from_savant(savant)
        docs["heat"]["pitchers"]["806628"] = {
            "located": vs_r["located"] + vs_l["located"],
            "vs_r": vs_r,
            "vs_l": vs_l,
            "name": "Alex Bustamante",
            "team": "PON",
            "mlb_id": 806628,
            "window": src,
            "window_used": src,
            "raw": len(savant),
            "kept": vs_r["located"] + vs_l["located"],
            "sources": {"MLB spring 2024 Statcast": len(savant)},
        }
    card = find_rec(docs["card"].get("players") or [], "Alex Bustamante", 806628, "PON")
    if card:
        card["pitcher"] = {
            "src": "Pioneer League 2026 (Baseball-Reference; not LBPRC)",
            "lbprc_line": None,
            "summer_line": summer,
        }
        card["id"] = 806628
    for team in (docs["onepage"].get("teams") or {}).values():
        for pl in team.get("pitchers") or []:
            if pl.get("name") == "Alex Bustamante":
                pl["mlb_id"] = 806628
                if arsenal:
                    pl["velo"] = onepage_velo(arsenal)
                    pl["freq_r"] = onepage_freq(rec_fields["platoon"]["vs_RHB"])
                    pl["freq_l"] = onepage_freq(rec_fields["platoon"]["vs_LHB"])
                    pl["freq_html"] = (
                        f"<span class=\"freq-r\">RHH: {pl['freq_r']}</span><br>"
                        f"<span class=\"freq-l\">LHH: {pl['freq_l']}</span>"
                    )
                    pl["needs_data"] = False
                    pl["notes"] = "2024 ST Statcast mix; 2026 Pioneer League line. 0 LBPRC pitches."
    return {"savant_pitches": len(savant), "arsenal_n": len(arsenal), "summer": summer}


def fill_sanabria_blank(docs: dict) -> None:
    note = (
        "Alex Sanabria, Ponce #46. No StatsAPI, Baseball-Reference, Trackman, or repo ID matched. "
        "Romeo Sanabria 703804 is a different player and was not used. Pages left blank."
    )
    for lst in (docs["advp"]["pitchers"], docs["arsenals"]["pitchers"]):
        rec = find_rec(lst, "Alex Sanabria", team="PON")
        if rec:
            rec.update(
                {
                    "name": "Alex Sanabria",
                    "team": "PON",
                    "player_id": None,
                    "mlb_id": None,
                    "pitches": 0,
                    "arsenal": [],
                    "summer_line": None,
                    "lbprc_line": None,
                    "winter_line": None,
                    "note": note,
                    "source": None,
                }
            )
    card = find_rec(docs["card"].get("players") or [], "Alex Sanabria", team="PON")
    if card:
        card["pitcher"] = {}
        card.pop("id", None)
    for team in (docs["onepage"].get("teams") or {}).values():
        for pl in team.get("pitchers") or []:
            if pl.get("name") == "Alex Sanabria":
                pl["mlb_id"] = None
                pl["needs_data"] = True
                pl["notes"] = "ID unmatched; no league sample attached."


def statsapi_hitter_latest(pid: int) -> dict | None:
    best = None
    for season in (2026, 2025, 2024, 2023):
        for sport, label in ((1, "MLB"), (11, "AAA"), (12, "AA"), (13, "A+"), (14, "A"), (16, "ROK"), (17, "LBPRC"), (23, "MEX")):
            url = f"https://statsapi.mlb.com/api/v1/people/{pid}/stats?stats=season&group=hitting&season={season}&sportId={sport}"
            try:
                d = http_json(url)
            except Exception:
                continue
            splits = ((d.get("stats") or [{}])[0].get("splits") or [])
            for s in splits:
                st = s.get("stat") or {}
                pa = int(st.get("plateAppearances") or 0)
                if pa <= 0:
                    continue
                rec = {
                    "season": season,
                    "sport": label,
                    "team_name": (s.get("team") or {}).get("name"),
                    "league_name": (s.get("league") or {}).get("name"),
                    "pa": pa,
                    "ab": st.get("atBats"),
                    "avg": ffloat(st.get("avg")),
                    "obp": ffloat(st.get("obp")),
                    "slg": ffloat(st.get("slg")),
                    "ops": ffloat(st.get("ops")),
                    "so": st.get("strikeOuts"),
                    "bb": st.get("baseOnBalls"),
                    "hr": st.get("homeRuns"),
                    "sb": st.get("stolenBases"),
                    "source": f"MLB Stats API {season} {label} hitting (sportId {sport})",
                }
                if best is None or (season, pa) > (best["season"], best["pa"]):
                    best = rec
    return best


def fill_new_hitter(docs: dict, name: str, pid: int, savant: list[dict], fallback_note: str) -> dict:
    h = find_rec(docs["advh"]["hitters"], name, pid)
    info = {"name": name, "id": pid, "savant_pitches": len(savant), "filled": []}
    if h is None:
        info["blank"] = "missing advance hitter row"
        return info
    if savant:
        tables = savant_hitter_tables(savant)
        years = sorted({r.get("game_year") for r in savant if r.get("game_year")})
        label = f"MLB/Statcast {years[0]}-{years[-1]} ({len(savant)} pitches); not LBPRC" if years else f"Statcast ({len(savant)} pitches); not LBPRC"
        # Keep existing slash if present; fill scouting tables from Statcast.
        if not (h.get("overall") or {}).get("ab"):
            h["overall"] = {**(h.get("overall") or {}), **tables["overall"], "source": label}
        else:
            # still attach Statcast rates without replacing official slash fields already labeled
            for k, v in tables["overall"].items():
                if h["overall"].get(k) in (None, "", 0) or k in ("whiff_pct", "swing_pct", "avg", "slg"):
                    if h["overall"].get(k) in (None, ""):
                        h["overall"][k] = v
        h["by_pitch_type"] = tables["by_pitch_type"]
        h["vs_r_by_pitch_type"] = tables["vs_r_by_pitch_type"]
        h["vs_l_by_pitch_type"] = tables["vs_l_by_pitch_type"]
        h["window_used"] = label
        h["source"] = label
        h["no_data_note"] = fallback_note + " Strategy/scouting/heat maps filled from labeled Statcast."
        vs_r, vs_l = heat_from_savant(savant)
        key = heat_key_for_hitter(h) or f"mlb:{pid}"
        docs["heat"]["hitters"][key] = {
            "located": vs_r["located"] + vs_l["located"],
            "vs_r": vs_r,
            "vs_l": vs_l,
            "name": name,
            "team": h.get("team"),
            "window": label,
            "window_used": label,
            "raw": len(savant),
            "kept": vs_r["located"] + vs_l["located"],
            "sources": {label: len(savant)},
        }
        info["filled"] = ["strategy", "scouting", "heatmaps", "source=" + label]
        info["heatmap_key"] = key
    else:
        latest = statsapi_hitter_latest(pid)
        if latest and not (h.get("overall") or {}).get("pa"):
            h["overall"] = {
                "pa": latest["pa"],
                "ab": latest.get("ab"),
                "avg": latest.get("avg"),
                "ops": latest.get("ops"),
                "so": latest.get("so"),
                "bb": latest.get("bb"),
                "source": latest["source"],
            }
            h["window_used"] = latest["source"]
            info["filled"].append(latest["source"])
        info["latest_statsapi"] = latest
        info["blank_mix"] = "no Statcast pitches; slash left from existing labeled league line"
    return info


def fill_pitcher_savant(docs: dict, name: str, pid: int, savant: list[dict], label: str) -> dict:
    info = {"name": name, "id": pid, "savant_pitches": len(savant)}
    if not savant:
        info["mix"] = "no Statcast pitches; existing labeled slash retained; mix/heat left blank"
        return info
    arsenal = savant_arsenal(savant)
    src = f"{label} ({len(savant)} pitches); not LBPRC"
    fields = {
        "arsenal": arsenal,
        "pitches": len(savant),
        "movement_source": src,
        "statcast_source": src,
        "platoon": {
            "vs_LHB": mix_from_counter(Counter({r["type"]: r.get("pitches_l") or 0 for r in arsenal})),
            "vs_RHB": mix_from_counter(Counter({r["type"]: r.get("pitches_r") or 0 for r in arsenal})),
        },
        "count_mix": {"overall": mix_from_arsenal(arsenal)},
        "note": None,
    }
    for lst in (docs["advp"]["pitchers"], docs["arsenals"]["pitchers"]):
        rec = find_rec(lst, name, pid)
        if rec is None:
            rec = {"name": name, "player_id": pid, "mlb_id": pid}
            lst.append(rec)
        old_note = rec.get("note") or ""
        rec.update({k: v for k, v in fields.items() if v is not None})
        rec["note"] = (old_note + " " if old_note else "") + f"Pitch mix/heat maps from {src}."
        rec["source"] = rec.get("source") or src
    vs_r, vs_l = heat_from_savant(savant)
    docs["heat"]["pitchers"][str(pid)] = {
        "located": vs_r["located"] + vs_l["located"],
        "vs_r": vs_r,
        "vs_l": vs_l,
        "name": name,
        "mlb_id": pid,
        "window": src,
        "window_used": src,
        "raw": len(savant),
        "kept": vs_r["located"] + vs_l["located"],
        "sources": {src: len(savant)},
    }
    for team in (docs["onepage"].get("teams") or {}).values():
        for pl in team.get("pitchers") or []:
            if pl.get("name") == name or pl.get("mlb_id") == pid:
                pl["velo"] = onepage_velo(arsenal)
                pl["freq_r"] = onepage_freq(fields["platoon"]["vs_RHB"])
                pl["freq_l"] = onepage_freq(fields["platoon"]["vs_LHB"])
                pl["needs_data"] = False
    info["mix"] = src
    info["arsenal_n"] = len(arsenal)
    return info


def main() -> None:
    ts = now()
    spray_hash = file_sha(DATA / "pregame_spray_charts.json")
    pos_hash = file_sha(DATA / "positioning_v2.json")

    docs = {
        "official": json.loads((DATA / "official_active_pitchers.json").read_text()),
        "rosters": json.loads((DATA / "lbprc_2025_rosters.json").read_text()),
        "alert": json.loads((DATA / "roster_change_alert.json").read_text()),
        "advh": json.loads((DATA / "advance_opposing_hitters.json").read_text()),
        "advp": json.loads((DATA / "advance_opposing_pitchers.json").read_text()),
        "arsenals": json.loads((DATA / "pregame_pitcher_arsenals.json").read_text()),
        "heat": json.loads((DATA / "advance_heatmaps.json").read_text()),
        "card": json.loads((DATA / "pregame_card_stats.json").read_text()),
        "onepage": json.loads((DATA / "pitcher_one_page.json").read_text()),
        "tth": json.loads((DATA / "pregame_tth_pop.json").read_text()),
    }
    apply_identity(docs)

    hitting = load_hitting_index()
    pitching = load_pitching_index()
    bat_files = index_batter_files()
    pit_files = index_pitcher_files()
    pbp = collect_pbp()
    bats_lookup = {}
    for h in docs["advh"]["hitters"]:
        b = str(h.get("bats") or "").upper()[:1]
        if b in ("L", "R", "S"):
            bats_lookup[norm(h.get("name"))] = "R" if b == "S" else b
            parts = str(h.get("name") or "").split()
            if len(parts) >= 2:
                bats_lookup[norm(parts[-1] + ", " + parts[0])] = bats_lookup[norm(h.get("name"))]

    hitters = active_hitters(docs["rosters"])
    pitchers = active_pitchers(docs["official"])

    report = {
        "updated": ts,
        "trackman_live": "401 Unauthorized; expired token; on-disk fallback",
        "official_stats_updated": hitting["doc"].get("updated"),
        "trackman_batter_coverage": None,
        "spray_sha_before": spray_hash,
        "positioning_sha_before": pos_hash,
        "identity": {},
        "hitters_updated": [],
        "pitchers_updated": [],
        "hitters_left": [],
        "pitchers_left": [],
        "new_no_lbprc": [],
        "still_blank": [],
    }

    dates = []
    for f in bat_files:
        if f["summary"].get("date_min"):
            dates.append(f["summary"]["date_min"])
        if f["summary"].get("date_max"):
            dates.append(f["summary"]["date_max"])
    report["trackman_batter_coverage"] = f"{min(dates)} → {max(dates)}" if dates else "unknown"

    # Hitters
    for pl in hitters:
        team, name = pl["team"], pl["name"]
        stat = lookup_stat(hitting, team, name)
        off_ab = int((stat or {}).get("ab") or 0)
        tm = find_batter_tm(bat_files, team, name)
        tm_ab = int((tm or {}).get("summary", {}).get("ab") or 0)
        rec = {
            "team": team,
            "name": name,
            "id": pl.get("id"),
            "official_ab": off_ab,
            "trackman_ab": tm_ab,
            "trackman_file": (tm or {}).get("path"),
            "trackman_window": (tm or {}).get("window"),
        }
        new_key = (team, name)
        if off_ab > 50 and tm and tm_ab > 0:
            h = find_rec(docs["advh"]["hitters"], name, pl.get("id"), team)
            if h is None:
                rec["status"] = "qualified but advance row missing"
                report["hitters_left"].append(rec)
                continue
            old_overall = dict(h.get("overall") or {})
            keep_ab = int(old_overall.get("ab") or 0)
            if keep_ab <= 0:
                keep_ab = tm_ab
                w = 1.0
                added = tm_ab
                removed = 0
            else:
                added = min(tm_ab, keep_ab)
                removed = added
                w = added / keep_ab
            spray_before = deepcopy(h.get("spray_points"))
            splits_before = deepcopy(h.get("spray_splits"))
            h["overall"] = blend_overall(old_overall, tm["summary"], keep_ab, w)
            # overall by_pitch_type blend
            old_table_ab = table_ab(h.get("by_pitch_type") or []) or keep_ab
            h["by_pitch_type"] = blend_pitch_table(h.get("by_pitch_type") or [], tm["by_pitch_type"], old_table_ab, w)
            # hand splits if Trackman hand files exist
            for side, key in (("R", "vs_r_by_pitch_type"), ("L", "vs_l_by_pitch_type")):
                hand = find_hand_batter(team, name, side)
                if hand and hand["by_pitch_type"]:
                    keep_side = table_ab(h.get(key) or []) or keep_ab
                    w_side = min(hand["summary"]["ab"], keep_side) / keep_side if keep_side else 1
                    h[key] = blend_pitch_table(h.get(key) or [], hand["by_pitch_type"], keep_side, w_side)
            # other strategy tables: blend winter overall pitch-type rates into existing samples, keep each table AB
            for key in TABLE_KEYS:
                if key in ("by_pitch_type", "vs_r_by_pitch_type", "vs_l_by_pitch_type"):
                    continue
                rows = h.get(key) or []
                if not rows:
                    continue
                keep_side = table_ab(rows) or keep_ab
                h[key] = blend_pitch_table(rows, tm["by_pitch_type"], keep_side, w)
            h["window_used"] = (
                f"LBPRC Trackman blend · displayed AB {keep_ab} kept · "
                f"added {added} winter AB · removed {removed} prior AB · {tm['window']}"
            )
            h["source"] = "lbprc_2026_27_trackman_blend"
            h["spray_points"] = spray_before
            h["spray_splits"] = splits_before
            # heat maps from winter PBP
            batter_rows = [r for r in pbp if names_match(r.get("batter") or r.get("reportPlayerName") or "", name)]
            located_rows = [r for r in batter_rows if pbp_xy(r) and r.get("pitchCall")]
            heat_note = "left prior heat map; no located 2026-27 Trackman PBP with pitch calls"
            if located_rows:
                vs_r = heat_from_tm_rows([r for r in located_rows if bats_lookup.get(norm(name)) != "L"])
                # split by pitcher throws if available, else all located on both sides as winter sample
                throws = {}
                for pdoc in docs["advp"]["pitchers"]:
                    th = str(pdoc.get("throws") or "").upper()[:1]
                    if th in ("L", "R"):
                        throws[norm(pdoc.get("name"))] = th
                r_rows, l_rows = [], []
                unknown = []
                for r in located_rows:
                    th = throws.get(norm(r.get("pitcher") or ""))
                    if th == "R":
                        r_rows.append(r)
                    elif th == "L":
                        l_rows.append(r)
                    else:
                        unknown.append(r)
                if not r_rows and not l_rows:
                    vs_r = heat_from_tm_rows(located_rows)
                    vs_l = heat_from_tm_rows(located_rows)
                else:
                    vs_r = heat_from_tm_rows(r_rows or located_rows)
                    vs_l = heat_from_tm_rows(l_rows or located_rows)
                key = heat_key_for_hitter(h)
                if key:
                    docs["heat"]["hitters"][key] = {
                        "located": vs_r["located"] + vs_l["located"],
                        "vs_r": vs_r,
                        "vs_l": vs_l,
                        "name": h.get("name"),
                        "team": team,
                        "window": tm["window"],
                        "window_used": f"Puerto Rico winter Trackman PBP ({len(located_rows)} located pitches)",
                        "raw": len(located_rows),
                        "kept": vs_r["located"] + vs_l["located"],
                        "sources": {"LBPRC 2026-27 Trackman PBP": len(located_rows)},
                    }
                    heat_note = f"replaced with winter PBP located={len(located_rows)}"
            rec.update(
                {
                    "status": "updated",
                    "displayed_ab_kept": keep_ab,
                    "lbprc_ab_added": added,
                    "old_ab_removed": removed,
                    "blend_weight_lbprc": round(w, 3),
                    "replaced": ["strategy", "scouting", "heat maps" if located_rows else "heat maps unchanged"],
                    "heat": heat_note,
                    "spray_defense": "unchanged",
                }
            )
            report["hitters_updated"].append(rec)
        else:
            rec["status"] = "old data left"
            if off_ab <= 50:
                rec["reason"] = f"official 2026-27 AB {off_ab} is 50 or fewer"
            elif not tm:
                rec["reason"] = "official AB over 50 but no on-disk Trackman batter file"
            else:
                rec["reason"] = "no usable Trackman AB"
            report["hitters_left"].append(rec)

    # Pitchers
    for pl in pitchers:
        team, name = pl["team"], pl["name"]
        stat = lookup_stat(pitching, team, name)
        ip = (stat or {}).get("ip")
        outs = ip_outs(ip)
        tm = find_pitcher_tm(pit_files, team, name)
        rec = {
            "team": team,
            "name": name,
            "id": pl.get("id"),
            "official_ip": ip,
            "trackman_pitches": (tm or {}).get("pitches") or 0,
            "trackman_file": str((tm or {}).get("path").relative_to(ROOT)) if tm else None,
        }
        # Pure Trackman/PR only once official LBPRC IP reaches 30.0+; under that, leave for
        # PR + most-recent-summer blend (up to 50 IP combined) in dec14_last30_innings_fill.
        if outs >= PURE_TRACKMAN_OUTS and tm and (tm["pitches"] > 0 or tm["located"] > 0):
            arsenal = merge_tm_stats(((tm["doc"].get("stats_by_pitch_type") or {}).get("statsByPitchType")) or [])
            hand = find_pitcher_hand(team, name, tm["slug"])
            pit_rows = [r for r in pbp if names_match(r.get("pitcher") or "", name) or names_match(r.get("pitcher") or "", tm.get("name") or "")]
            count_mix, count_hand = count_mixes_from_pbp(pit_rows, bats_lookup) if pit_rows else (
                {"overall": mix_from_arsenal(arsenal)},
                {"overall": platoon_from_hand_file(hand, arsenal)},
            )
            platoon = platoon_from_hand_file(hand, arsenal)
            if pit_rows and any(count_hand["overall"][k] for k in ("vs_LHB", "vs_RHB")):
                platoon = count_hand["overall"]
            src = f"Trackman LBPRC 2026-27 pitcherAggregated ({tm['pitches']} pitches); official IP {ip}"
            fields = {
                "arsenal": arsenal,
                "pitches": tm["pitches"],
                "platoon": platoon,
                "count_mix": count_mix if count_mix.get("overall") else {"overall": mix_from_arsenal(arsenal)},
                "count_hand_mix": count_hand,
                "movement_source": src,
                "source": src,
                "statcast_source": "trackman_lbprc_2026",
                "trackman_usage": {
                    "source": src,
                    "updated": ts,
                    "n": tm["pitches"],
                    "ip_lbprc_2026_27": ip,
                    "vs_LHB": platoon.get("vs_LHB"),
                    "vs_RHB": platoon.get("vs_RHB"),
                },
                "note": f"Replaced movement, usages, strategy, and scouting from {src}.",
            }
            for lst in (docs["advp"]["pitchers"], docs["arsenals"]["pitchers"]):
                recp = find_rec(lst, name, pl.get("id"), team)
                if recp is None:
                    recp = {"name": name, "team": team, "player_id": pl.get("id"), "mlb_id": pl.get("id")}
                    lst.append(recp)
                recp.update(fields)
                recp["team"] = team
            located_rows = [r for r in pit_rows if pbp_xy(r) and r.get("pitchCall")]
            heat_note = "left prior heat map; no located Trackman PBP with pitch calls"
            if located_rows:
                throws = {}
                for h in docs["advh"]["hitters"]:
                    b = str(h.get("bats") or "").upper()[:1]
                    if b in ("L", "R"):
                        throws[norm(h.get("name"))] = b
                r_rows, l_rows = [], []
                for r in located_rows:
                    bh = bats_lookup.get(norm(r.get("batter") or ""))
                    if bh == "R":
                        r_rows.append(r)
                    elif bh == "L":
                        l_rows.append(r)
                vs_r = heat_from_tm_rows(r_rows or located_rows)
                vs_l = heat_from_tm_rows(l_rows or located_rows)
                heat_rec = {
                    "located": vs_r["located"] + vs_l["located"],
                    "vs_r": vs_r,
                    "vs_l": vs_l,
                    "name": name,
                    "team": team,
                    "mlb_id": pl.get("id"),
                    "window": src,
                    "window_used": f"Puerto Rico winter Trackman PBP ({len(located_rows)} located pitches)",
                    "raw": len(located_rows),
                    "kept": vs_r["located"] + vs_l["located"],
                    "sources": {"LBPRC 2026-27 Trackman PBP": len(located_rows)},
                }
                keys = heat_keys_for_pitcher({"mlb_id": pl.get("id"), "player_id": pl.get("id")})
                if keys:
                    docs["heat"]["pitchers"][keys[0]] = heat_rec
                    heat_note = f"replaced with winter PBP located={len(located_rows)}"
            elif tm["located"]:
                heat_note = (
                    f"aggregated location_points n={tm['located']} have no pitch calls, "
                    "so SLG/whiff maps were left unchanged"
                )
            for team_doc in (docs["onepage"].get("teams") or {}).values():
                for row in team_doc.get("pitchers") or []:
                    if row.get("name") == name or (pl.get("id") and row.get("mlb_id") == pl.get("id")):
                        row["velo"] = onepage_velo(arsenal)
                        row["freq_r"] = onepage_freq(platoon.get("vs_RHB") or mix_from_arsenal(arsenal))
                        row["freq_l"] = onepage_freq(platoon.get("vs_LHB") or mix_from_arsenal(arsenal))
                        row["freq_html"] = (
                            f"<span class=\"freq-r\">RHH: {row['freq_r']}</span><br>"
                            f"<span class=\"freq-l\">LHH: {row['freq_l']}</span>"
                        )
                        row["needs_data"] = False
                        row["appeared_lbprc"] = True
            rec.update(
                {
                    "status": "updated",
                    "replaced": ["movement", "usages", "strategy", "scouting", "heat maps" if located_rows else "heat maps unchanged"],
                    "heat": heat_note,
                    "source": src,
                }
            )
            report["pitchers_updated"].append(rec)
        else:
            rec["status"] = "old data left"
            if outs < PURE_TRACKMAN_OUTS:
                rec["reason"] = (
                    f"official 2026-27 IP {ip} is under 30 "
                    "(blend PR Trackman + most recent summer up to 50 IP)"
                )
            elif not tm:
                rec["reason"] = "official IP ≥30 but no on-disk Trackman pitcher file"
            else:
                rec["reason"] = "Trackman file has no pitch sample"
            report["pitchers_left"].append(rec)

    # New no-LBPRC fills
    savant_cache = {}
    def get_savant(pid, kind):
        key = (pid, kind)
        if key not in savant_cache:
            try:
                savant_cache[key] = savant_rows(pid, kind)
            except Exception as e:
                savant_cache[key] = []
                savant_cache[(pid, kind, "err")] = str(e)
        return savant_cache[key]

    fill_sanabria_blank(docs)
    bust_sav = get_savant(806628, "pitcher")
    report["identity"] = {
        "sanabria": {
            "requested": "Alex Sanabria #46",
            "matched_id": None,
            "romeo_703804_used": False,
            "bref_search_alex_sanabria": "0 hits",
            "statsapi_search": "no Alex/Alejandro Sanabria pitcher",
            "trackman": "no Sanabria pitcher; only Romeo Sanabria batter rows",
            "result": "unmatched; name corrected to Alex Sanabria; pages left blank",
        },
        "bustamante": {
            "bref": "Alex Bustamante bustam001ale, R/R, 6-3 195, born 2000-06-22 Tucson AZ",
            "statsapi": 806628,
            "replaced_id": 834289,
            "jersey": "43",
            "fill": fill_bustamante(docs, bust_sav),
        },
    }

    new_fills = []
    new_fills.append({"name": "Alex Sanabria", "fallback": "none; unmatched; pages blank"})
    new_fills.append({"name": "Alex Bustamante", "fallback": "BRef Pioneer League 2026 + StatsAPI history; Statcast 2024 ST mix"})
    new_fills.append(fill_pitcher_savant(docs, "Fernando Abad", 472551, get_savant(472551, "pitcher"), "MLB Statcast 2020-2023"))
    new_fills.append(fill_pitcher_savant(docs, "Keury Mella", 622492, get_savant(622492, "pitcher"), "MLB Statcast 2020-2021"))
    new_fills.append(fill_new_hitter(docs, "Diego Castillo", 660636, get_savant(660636, "batter"), "No 2026-27 LBPRC sample. AAA 2026 Round Rock slash retained."))
    new_fills.append(fill_new_hitter(docs, "Nelson Molina", 641891, get_savant(641891, "batter"), "No 2026-27 LBPRC sample."))
    for name, pid, note in (
        ("Joan Gonzalez", 802993, "LMB 2026 slash already attached; Savant returned 0 pitches"),
        ("Anthony Hoopii-Tuionetoa", 681896, "existing Prospect Savant/ST mix retained"),
        ("Ryan Garcia", 674114, "AA 2026 slash already attached; Savant returned 0 pitches"),
        ("Ted Stuka", 682247, "FCL 2023 slash already attached; Savant returned 0 pitches"),
        ("Brendan O'Donnell", 812371, "NCAA 2023-24 slash already attached; Savant returned 0 pitches"),
    ):
        rec = find_rec(docs["advp"]["pitchers"], name, pid)
        new_fills.append(
            {
                "name": name,
                "id": pid,
                "fallback": note,
                "arsenal_n": len((rec or {}).get("arsenal") or []),
                "source": (rec or {}).get("source"),
            }
        )
    report["new_no_lbprc"] = new_fills

    # blank check
    blanks = []
    for name, pid in (
        ("Alex Sanabria", None),
        ("Alex Bustamante", 806628),
        ("Joan Gonzalez", 802993),
        ("Ryan Garcia", 674114),
        ("Ted Stuka", 682247),
        ("Brendan O'Donnell", 812371),
        ("Nelson Molina", 641891),
        ("Diego Castillo", 660636),
        ("Fernando Abad", 472551),
        ("Keury Mella", 622492),
    ):
        if name == "Alex Sanabria":
            blanks.append({"name": name, "blank": "all pages; unmatched ID"})
            continue
        if name in ("Diego Castillo", "Nelson Molina"):
            h = find_rec(docs["advh"]["hitters"], name, pid)
            missing = []
            if not h or not (h.get("overall") or {}).get("pa"):
                missing.append("slash")
            if not (h or {}).get("by_pitch_type"):
                missing.append("strategy/scouting mix")
            key = heat_key_for_hitter(h or {}) or (f"mlb:{pid}" if pid else None)
            hm = (docs["heat"].get("hitters") or {}).get(key or "")
            if not hm or not hm.get("located"):
                missing.append("heat maps")
            if missing:
                blanks.append({"name": name, "blank": missing})
            continue
        rec = find_rec(docs["advp"]["pitchers"], name, pid)
        missing = []
        if not rec or not ((rec.get("summer_line") or rec.get("lbprc_line") or rec.get("source"))):
            missing.append("slash")
        if not (rec or {}).get("arsenal"):
            missing.append("pitch mix/movement")
        hm = None
        for k in heat_keys_for_pitcher(rec or {"mlb_id": pid, "player_id": pid}):
            hm = docs["heat"]["pitchers"].get(k) or hm
        if not hm or not hm.get("located"):
            missing.append("heat maps")
        if missing:
            blanks.append({"name": name, "blank": missing, "source": (rec or {}).get("source")})
    report["still_blank"] = blanks

    docs["advh"]["updated"] = ts
    docs["advp"]["updated"] = ts
    docs["heat"]["updated"] = ts
    docs["card"]["generated"] = ts
    docs["onepage"]["updated"] = ts
    docs["official"]["updated"] = ts
    docs["alert"]["updated"] = ts

    dump_json(DATA / "advance_opposing_hitters.json", docs["advh"], compact=True)
    dump_json(DATA / "advance_opposing_pitchers.json", docs["advp"], compact=False)
    dump_json(DATA / "advance_heatmaps.json", docs["heat"], compact=True)
    dump_json(DATA / "pregame_pitcher_arsenals.json", docs["arsenals"], compact=True)
    dump_json(DATA / "pregame_card_stats.json", docs["card"], compact=False)
    dump_json(DATA / "pitcher_one_page.json", docs["onepage"], compact=False)
    dump_json(DATA / "official_active_pitchers.json", docs["official"], compact=False)
    dump_json(DATA / "lbprc_2025_rosters.json", docs["rosters"], compact=False)
    dump_json(DATA / "roster_change_alert.json", docs["alert"], compact=False)
    dump_json(DATA / "pregame_tth_pop.json", docs["tth"], compact=False)

    html = (ROOT / "pregame.html").read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", html)
    if not m:
        raise SystemExit("ASSET_V not found")
    old_v, num = m.group(1), int(m.group(2))
    new_v = f"san{num + 1}"
    (ROOT / "pregame.html").write_text(
        html.replace(f"const ASSET_V = '{old_v}'", f"const ASSET_V = '{new_v}'", 1)
    )

    report["spray_sha_after"] = file_sha(DATA / "pregame_spray_charts.json")
    report["positioning_sha_after"] = file_sha(DATA / "positioning_v2.json")
    report["spray_untouched"] = report["spray_sha_after"] == spray_hash
    report["positioning_untouched"] = report["positioning_sha_after"] == pos_hash
    report["ASSET_V"] = f"{old_v} -> {new_v}"
    report["pitcher_ip_policy"] = {
        "pure_trackman_ip": 30,
        "blend_target_ip": 50,
        "pure_trackman_outs": PURE_TRACKMAN_OUTS,
        "blend_target_outs": BLEND_TARGET_OUTS,
    }
    report["counts"] = {
        "hitters_updated": len(report["hitters_updated"]),
        "hitters_left": len(report["hitters_left"]),
        "pitchers_updated": len(report["pitchers_updated"]),
        "pitchers_left": len(report["pitchers_left"]),
    }
    REPORT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report["counts"], indent=2))
    print("sanabria", report["identity"]["sanabria"]["result"])
    print("bustamante", report["identity"]["bustamante"]["statsapi"], report["identity"]["bustamante"]["fill"]["savant_pitches"])
    print("spray untouched", report["spray_untouched"], "pos", report["positioning_untouched"])
    print("ASSET_V", report["ASSET_V"])


if __name__ == "__main__":
    main()
