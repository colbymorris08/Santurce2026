#!/usr/bin/env python3
"""Wire LBPRC Trackman RISP pitch-type mix by hand via StatsAPI runner occupancy.

Trackman Reports pitcherSingleSession PBP has pitch types but no runner columns
(visibleStats / schema_cols). Winter runner occupancy for the Trackman path comes
from MLB StatsAPI LBPRC live feeds:

  liveData.plays.allPlays[].runners[].movement.start ∈ {"2B","3B"}  → RISP

Same join pattern as runs/dec10_mcdermott_pena_advance_fill.py (Trackman PBP +
StatsAPI is_risp). Prefer this Trackman+StatsAPI RISP over summer Savant/feeds;
summer fallback only when Trackman join yields no RISP for that pitcher.

Never invent RISP. Does not touch pitcher_one_page_notes.json.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_advance_synergy as bas  # noqa: E402
import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
RUNS = ROOT / "runs"
TM = DATA / "trackman"
CACHE = RUNS / "dec14_last30_cache"
FEED_DIR = CACHE / "feeds"
WINTER_FEED_DIR = RUNS / "dec16_lbprc_winter_feeds"
HIST_REV = "d899278"
REPORT = RUNS / "dec16_trackman_risp_wire_report.json"
COVERAGE = RUNS / "dec16_final_risp_coverage.json"
TARGET_OUTS = 150

PR_TEAMS = {
    "Cangrejeros de Santurce",
    "Criollos de Caguas",
    "Gigantes de Carolina",
    "Indios de Mayagüez",
    "Indios de Mayaguez",
    "Leones de Ponce",
    "Senadores de San Juan",
}


def nk(value: str) -> str:
    return "".join(c for c in str(value).lower() if c.isalnum())


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def last_name(s: str | None) -> str:
    s = str(s or "").strip()
    if not s:
        return ""
    if "," in s:
        return norm(s.split(",", 1)[0])
    return norm(s.split()[-1])


def display_name(s: str | None) -> str:
    """Trackman 'Last, First' → 'First Last'."""
    s = str(s or "").strip()
    if "," in s:
        last, first = [x.strip() for x in s.split(",", 1)]
        return f"{first} {last}".strip()
    return s


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def http_json(url: str, timeout: int = 90):
    req = urllib.request.Request(url, headers={"User-Agent": "Santurce2026-TrackmanRISP/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def bump_asset_v() -> str:
    path = ROOT / "pregame.html"
    text = path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, num = m.group(1), int(m.group(2))
    new = f"san{num + 1}"
    path.write_text(text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1))
    return new


def risp_n(risp: dict | None) -> tuple[int, int]:
    if not risp:
        return 0, 0
    n_r = sum(int(r.get("pitches") or 0) for r in (risp.get("vs_RHB") or []))
    n_l = sum(int(r.get("pitches") or 0) for r in (risp.get("vs_LHB") or []))
    return n_r, n_l


def has_risp_mix(risp: dict | None) -> bool:
    return sum(risp_n(risp)) > 0


def page_has_risp(p: dict) -> bool:
    return bool(
        p.get("freq_risp_r")
        or p.get("freq_risp_l")
        or ("RISP" in (p.get("freq_html") or ""))
    )


def apply_one_page_risp(row: dict, risp: dict) -> None:
    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
    vs_r = row.get("freq_r") or ""
    vs_l = row.get("freq_l") or ""
    if vs_r and not vs_l:
        freq_html = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
    else:
        freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    row["freq_risp_r"] = risp_r
    row["freq_risp_l"] = risp_l
    row["freq_html"] = freq_html


def set_row_risp(row: dict | None, risp: dict, *, overwrite: bool = True) -> bool:
    if row is None or not has_risp_mix(risp):
        return False
    chm = dict(row.get("count_hand_mix") or {})
    if overwrite or not has_risp_mix(chm.get("risp")):
        chm["risp"] = deepcopy(risp)
        row["count_hand_mix"] = chm
        return True
    return False


def index_pitchers(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in rows or []:
        for key in (
            str(p.get("mlb_id") or ""),
            str(p.get("player_id") or ""),
            str(p.get("id") or ""),
            nk(p.get("name") or ""),
        ):
            if key and key not in ("0", "-1"):
                out[key] = p
    return out


def parse_count(cnt: str | None) -> tuple[int | None, int | None]:
    s = str(cnt or "").strip()
    if "-" not in s:
        return None, None
    a, b = s.split("-", 1)
    try:
        return int(a), int(b)
    except ValueError:
        return None, None


def bats_lookup() -> dict[str, str]:
    out: dict[str, str] = {}
    for name in (
        "advance_opposing_hitters.json",
        "advance_santurce_hitters.json",
        "lbprc_2025_rosters.json",
    ):
        path = DATA / name
        if not path.exists():
            continue
        doc = json.loads(path.read_text())
        rows = []
        if isinstance(doc, dict):
            if isinstance(doc.get("hitters"), list):
                rows = doc["hitters"]
            elif isinstance(doc.get("teams"), dict):
                for team_doc in doc["teams"].values():
                    if isinstance(team_doc, list):
                        rows.extend(team_doc)
                    elif isinstance(team_doc, dict):
                        for v in team_doc.values():
                            if isinstance(v, list):
                                rows.extend(v)
        for h in rows:
            if not isinstance(h, dict):
                continue
            bats = str(h.get("bats") or h.get("bat_side") or "").upper()[:1]
            if bats not in ("L", "R"):
                continue
            for key in (norm(h.get("name")), last_name(h.get("name"))):
                if key:
                    out[key] = bats
    return out


def load_trackman_pbp_rows() -> list[dict]:
    """Union of on-disk Trackman PBP rows with pitchType."""
    rows: list[dict] = []
    seen: set[tuple] = set()

    def add(row: dict, pitcher: str | None = None) -> None:
        pt = row.get("pitchType") or row.get("pitch_type")
        if not pt or pt in ("Undefined", "Other", "Auto", "Unknown"):
            return
        p = pitcher or row.get("pitcher") or row.get("reportPlayerName") or row.get("pitcher_display")
        if not p:
            return
        batter = row.get("batter") or row.get("reportPlayerName") if pitcher else row.get("batter")
        # When source is batter-facing opponent file, reportPlayerName is batter.
        if row.get("pitcher") and row.get("reportPlayerName") and not row.get("batter"):
            batter = row.get("reportPlayerName")
        gdate = str(
            row.get("game_date")
            or row.get("gameDate")
            or row.get("date")
            or ""
        )[:10]
        if "T" in str(row.get("game_date") or ""):
            gdate = str(row.get("game_date"))[:10]
        inn = row.get("inning")
        pa = row.get("paOfInning")
        pog = row.get("pitchOfGame")
        key = (
            norm(p),
            gdate,
            inn,
            pa,
            pog,
            pt,
            str(row.get("count") or ""),
            norm(batter or ""),
        )
        if key in seen:
            return
        seen.add(key)
        balls, strikes = parse_count(row.get("count"))
        bh = str(row.get("batter_hand") or row.get("batSide") or "").upper()[:1]
        rows.append(
            {
                "pitcher": display_name(p) if "," in str(p) else str(p),
                "pitcher_raw": p,
                "pitcher_key": norm(p),
                "pitcher_last": last_name(p),
                "batter": batter,
                "batter_key": norm(batter or ""),
                "batter_last": last_name(batter),
                "batter_hand": bh if bh in ("L", "R") else None,
                "game_date": gdate,
                "inning": inn,
                "paOfInning": pa,
                "pitchOfGame": pog,
                "pitchOfPa": row.get("pitchOfPa"),
                "count": row.get("count"),
                "balls": balls,
                "strikes": strikes,
                "pitchType": pt,
                "session_id": row.get("session_id") or row.get("sessionId"),
            }
        )

    # League pitcher PBP caches
    for f in sorted((TM / "pbp").glob("pitcher_*.json")):
        doc = json.loads(f.read_text())
        pitcher = (doc.get("pitcher") or {}).get("name") if isinstance(doc.get("pitcher"), dict) else doc.get("pitcher")
        for r in doc.get("rows") or []:
            add(r, pitcher=r.get("pitcher") or pitcher)

    # Santurce bullpen session caches
    for f in sorted((TM / "san_pen_dec10_cache").glob("pbp_*.json")):
        doc = json.loads(f.read_text())
        name = doc.get("name")
        for r in doc.get("rows") or []:
            add(r, pitcher=r.get("pitcher_display") or r.get("pitcher") or name)

    # Stadium CSV JSON dumps (list or {rows:[...]}; often lack game_date — skip undated)
    for fname in (
        "santurce_pitcher_single_session_pbp.json",
        "santurce_opponent_batter_single_session_pbp.json",
    ):
        path = TM / "stadium_csv" / fname
        if not path.exists():
            continue
        doc = json.loads(path.read_text())
        block = doc if isinstance(doc, list) else (doc.get("rows") or [])
        for r in block:
            if not (r.get("game_date") or r.get("gameDate") or r.get("date")):
                continue
            pitcher = r.get("pitcher") or (
                r.get("reportPlayerName") if "pitcher" in fname else None
            )
            add(r, pitcher=pitcher)

    # Raw single-session dumps
    for folder in ("raw/pbp_moran", "raw/pbp_dereck", "raw/pbp_single_session"):
        d = TM / folder
        if not d.exists():
            continue
        for f in d.rglob("*.json"):
            try:
                doc = json.loads(f.read_text())
            except Exception:
                continue
            player = (doc.get("player") or {}).get("name") or (doc.get("pitcher") or {}).get("name")
            rows_block = doc.get("rows")
            if rows_block is None and isinstance(doc.get("generate"), dict):
                body = (doc.get("generate") or {}).get("body") or {}
                merged: dict = {}
                for block in body.get("chartData") or []:
                    if isinstance(block, dict):
                        merged.update(block)
                rows_block = (
                    (merged.get("pitcherSingleSessionPitchByPitchStatsChartData") or {}).get(
                        "pitchByPitchStats"
                    )
                    or []
                )
            for r in rows_block or []:
                if isinstance(r, dict):
                    add(r, pitcher=r.get("pitcher") or player)

    return rows


def pr_schedule() -> list[dict]:
    url = (
        "https://statsapi.mlb.com/api/v1/schedule"
        "?sportId=17&startDate=2026-11-01&endDate=2026-12-31"
    )
    doc = http_json(url)
    games = []
    for day in doc.get("dates") or []:
        for g in day.get("games") or []:
            away = (((g.get("teams") or {}).get("away") or {}).get("team") or {}).get("name") or ""
            home = (((g.get("teams") or {}).get("home") or {}).get("team") or {}).get("name") or ""
            if away not in PR_TEAMS and home not in PR_TEAMS:
                continue
            games.append(
                {
                    "game_pk": int(g["gamePk"]),
                    "date": g.get("officialDate") or day.get("date"),
                    "away": away,
                    "home": home,
                }
            )
    games.sort(key=lambda x: (x["date"] or "", x["game_pk"]))
    return games


def load_feed(pk: int) -> dict | None:
    for folder in (WINTER_FEED_DIR, FEED_DIR):
        path = folder / f"feed_{pk}.json"
        if path.exists():
            try:
                return json.loads(path.read_text())
            except Exception:
                pass
    WINTER_FEED_DIR.mkdir(parents=True, exist_ok=True)
    path = WINTER_FEED_DIR / f"feed_{pk}.json"
    try:
        doc = http_json(f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live")
        path.write_text(json.dumps(doc))
        time.sleep(0.05)
        return doc
    except Exception as e:
        print(f"  feed {pk} fail: {e}", flush=True)
        return None


def pa_is_risp(play: dict) -> bool:
    """RISP from StatsAPI runner occupancy at PA start.

    Field path: liveData.plays.allPlays[].runners[].movement.start
    Values "2B" / "3B" ⇒ runners in scoring position (same as dec13/dec10 joins).
    """
    start_bases = set()
    for rn in play.get("runners") or []:
        start = ((rn.get("movement") or {}) if isinstance(rn, dict) else {}).get("start")
        if start in ("1B", "2B", "3B"):
            start_bases.add(start)
    return bool(start_bases & {"2B", "3B"})


def build_statsapi_pa_index(games: list[dict]) -> dict[str, list[dict]]:
    """Index: pitcher_last|date|inning → list of PA metas (ordered by atBatIndex)."""
    by_key: dict[str, list[dict]] = defaultdict(list)
    n_feeds = n_pas = n_risp = 0
    for g in games:
        feed = load_feed(int(g["game_pk"]))
        if not feed:
            continue
        n_feeds += 1
        date = g.get("date") or ((feed.get("gameData") or {}).get("datetime") or {}).get("officialDate")
        plays = ((feed.get("liveData") or {}).get("plays") or {}).get("allPlays") or []
        # Track PA-of-inning per half-inning for join with Trackman paOfInning
        half_pa: dict[tuple, int] = defaultdict(int)
        for play in plays:
            about = play.get("about") or {}
            mu = play.get("matchup") or {}
            pitcher = (mu.get("pitcher") or {}).get("fullName") or ""
            batter = (mu.get("batter") or {}).get("fullName") or ""
            bat_side = ((mu.get("batSide") or {}).get("code") or "").upper()[:1]
            inn = about.get("inning")
            half = about.get("halfInning") or ("top" if about.get("isTopInning") else "bottom")
            half_key = (inn, half)
            half_pa[half_key] += 1
            pa_i = half_pa[half_key]
            is_risp = pa_is_risp(play)
            n_pas += 1
            if is_risp:
                n_risp += 1
            meta = {
                "game_pk": g["game_pk"],
                "date": date,
                "inning": inn,
                "half": half,
                "pa_of_inning": pa_i,
                "atBatIndex": about.get("atBatIndex"),
                "pitcher": pitcher,
                "pitcher_last": last_name(pitcher),
                "batter": batter,
                "batter_last": last_name(batter),
                "bat_side": bat_side if bat_side in ("L", "R") else None,
                "is_risp": is_risp,
                "eventType": ((play.get("result") or {}).get("eventType")),
                "n_pitches": sum(1 for e in (play.get("playEvents") or []) if e.get("isPitch")),
            }
            key = f"{meta['pitcher_last']}|{date}|{inn}"
            by_key[key].append(meta)
    print(f"StatsAPI feeds={n_feeds} pas={n_pas} risp_pas={n_risp}", flush=True)
    return by_key


def match_pa(tm_row: dict, pa_index: dict[str, list[dict]]) -> dict | None:
    gdate = tm_row.get("game_date") or ""
    inn = tm_row.get("inning")
    if not gdate or inn is None:
        return None
    key = f"{tm_row['pitcher_last']}|{gdate}|{inn}"
    cands = pa_index.get(key) or []
    if not cands:
        return None
    pa_i = tm_row.get("paOfInning")
    batter_last = tm_row.get("batter_last")
    # Prefer exact pa-of-inning + batter last name
    for c in cands:
        if pa_i is not None and c.get("pa_of_inning") == pa_i:
            if not batter_last or c.get("batter_last") == batter_last:
                return c
    for c in cands:
        if batter_last and c.get("batter_last") == batter_last:
            return c
    if pa_i is not None:
        for c in cands:
            if c.get("pa_of_inning") == pa_i:
                return c
    return None


def events_from_trackman_risp(
    tm_rows: list[dict], pa_index: dict[str, list[dict]], bats: dict[str, str]
) -> tuple[dict[str, list[dict]], dict]:
    """Build Synergy-shaped pitch events for RISP-only Trackman pitches, keyed by pitcher_key."""
    by_pitcher: dict[str, list[dict]] = defaultdict(list)
    stats = Counter()
    for r in tm_rows:
        stats["tm_pitches"] += 1
        pa = match_pa(r, pa_index)
        if not pa:
            stats["unmatched_pa"] += 1
            continue
        stats["matched_pa"] += 1
        if not pa.get("is_risp"):
            stats["matched_non_risp"] += 1
            continue
        stats["matched_risp"] += 1
        side = (
            r.get("batter_hand")
            or pa.get("bat_side")
            or bats.get(r.get("batter_key") or "")
            or bats.get(r.get("batter_last") or "")
        )
        if side not in ("L", "R"):
            stats["risp_no_hand"] += 1
            continue
        code = bas._pitch_code(r.get("pitchType"))
        if not code or code in bas._CHART_SKIP_CODES:
            stats["risp_bad_pitch"] += 1
            continue
        balls, strikes = r.get("balls"), r.get("strikes")
        if balls is None:
            balls, strikes = parse_count(r.get("count"))
        ev = {
            "eventType": "Pitch",
            "count": {"balls": balls, "strikes": strikes},
            "batterInfo": {"battingSide": side},
            "runners": {
                "runnerConfigurationStart": {
                    # PA flagged RISP via StatsAPI runners[].movement.start ∈ {2B,3B}
                    "runnerOn2b": True,
                    "runnerOn3b": False,
                }
            },
            "pitch": {"pitchKind": code, "pitchType": code},
            "pitcher": {"name": r.get("pitcher")},
            "_src": {
                "game_date": r.get("game_date"),
                "game_pk": pa.get("game_pk"),
                "field": "runners[].movement.start",
            },
        }
        for k in name_keys(r.get("pitcher_raw") or r.get("pitcher")):
            by_pitcher[k].append(ev)
    return dict(by_pitcher), dict(stats)


def risp_for_pitcher(events: list[dict]) -> dict | None:
    if not events:
        return None
    mix = bas.hand_situation_mix(events)
    risp = mix.get("risp") or {}
    return risp if has_risp_mix(risp) else None


def load_last30():
    path = RUNS / "dec14_last30_innings_fill.py"
    spec = importlib.util.spec_from_file_location("last30_fill", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def risp_from_savant_rows(rows: list[dict]) -> dict | None:
    events = []
    for r in rows:
        code = (r.get("pitch_type") or "").strip()
        if not code or code in {"PO", "IN", "EP", "AB"}:
            continue
        on2 = str(r.get("on_2b") or "").strip()
        on3 = str(r.get("on_3b") or "").strip()
        if not (on2 or on3):
            continue
        events.append(
            {
                "eventType": "Pitch",
                "count": {"balls": r.get("balls"), "strikes": r.get("strikes")},
                "batterInfo": {"battingSide": r.get("stand")},
                "runners": {
                    "runnerConfigurationStart": {
                        "runnerOn2b": bool(on2),
                        "runnerOn3b": bool(on3),
                    }
                },
                "pitch": {"pitchKind": code, "pitchType": code},
            }
        )
    if not events:
        return None
    mix = bas.hand_situation_mix(events)
    risp = mix.get("risp") or {}
    return risp if has_risp_mix(risp) else None


def load_savant_rows(l30, pid: int) -> list[dict]:
    path = CACHE / "savant" / f"{pid}.csv"
    if path.exists():
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if text.count("\n") >= 2:
            rows = list(csv.DictReader(io.StringIO(text)))
            typed = [r for r in rows if (r.get("pitch_type") or "").strip() not in ("", "PO", "IN", "EP", "AB")]
            if typed:
                return typed
    try:
        return l30.savant_rows(pid)
    except Exception:
        return []


def select_summer_games(games: list[dict], target_outs: int = TARGET_OUTS) -> list[dict]:
    rest = [
        g
        for g in games
        if not (g.get("family") == "lbprc" and int(g.get("season") or 0) == 2026)
    ]
    rest.sort(key=lambda g: (g.get("date") or "", g.get("game_pk") or 0), reverse=True)
    used: list[dict] = []
    outs = 0
    for g in rest:
        if outs >= target_outs:
            break
        used.append(g)
        outs += int(g.get("outs") or 0)
    return used


def risp_from_feed_games(l30, pid: int, name: str, throws: str, games: list[dict]):
    events: list[dict] = []
    for g in games:
        pk = g.get("game_pk")
        if not pk:
            continue
        try:
            ev, _raw, _tracked = l30.pitches_from_feed(
                pid, name or str(pid), throws or "R", int(pk), g.get("date") or ""
            )
        except Exception:
            continue
        for e in ev or []:
            start = ((e.get("runners") or {}).get("runnerConfigurationStart") or {})
            if start.get("runnerOn2b") or start.get("runnerOn3b"):
                events.append(e)
    if not events:
        return None, 0
    mix = bas.hand_situation_mix(events)
    risp = mix.get("risp") or {}
    return (risp if has_risp_mix(risp) else None), len(events)


def hist_ars_index() -> dict[str, dict]:
    rows: list[dict] = []
    for rel in (
        f"{HIST_REV}:data/pregame_pitcher_arsenals.json",
        f"{HIST_REV}:data/advance_opposing_pitchers.json",
    ):
        try:
            import subprocess

            text = subprocess.check_output(["git", "show", rel], cwd=str(ROOT), text=True)
            doc = json.loads(text)
            rows.extend(doc.get("pitchers") or [])
        except Exception:
            pass
    return index_pitchers(rows)


def official_keys() -> set[tuple]:
    out: set[tuple] = set()
    path = DATA / "official_active_pitchers.json"
    if not path.exists():
        return out
    doc = json.loads(path.read_text())
    for team, lst in (doc.get("teams") or {}).items():
        for p in lst or []:
            if not isinstance(p, dict):
                continue
            out.add((team, nk(p.get("name") or "")))
            mid = p.get("mlb_id") if p.get("mlb_id") is not None else p.get("id")
            if mid is not None:
                out.add((team, str(mid)))
    return out


def name_keys(name: str | None) -> set[str]:
    """Strict identity keys only — no bare last-name matching (avoids Rodriguez collisions)."""
    raw = str(name or "").strip()
    if not raw:
        return set()
    keys = {nk(raw), norm(raw)}
    if "," in raw:
        keys.add(norm(display_name(raw)))
        keys.add(nk(display_name(raw)))
    else:
        parts = raw.split()
        if len(parts) >= 2:
            # First Last → LastFirst / Last, First
            flipped = f"{parts[-1]}, {' '.join(parts[:-1])}"
            keys.add(norm(flipped))
            keys.add(nk(flipped))
            keys.add(norm(f"{parts[-1]}{''.join(parts[:-1])}"))
    keys.discard("")
    return keys


def resolve_tm_events(p: dict, tm_by_pitcher: dict[str, list[dict]]) -> list[dict]:
    for k in name_keys(p.get("name")):
        if k and tm_by_pitcher.get(k):
            return tm_by_pitcher[k]
    return []


def main() -> None:
    print("=== load Trackman PBP ===", flush=True)
    tm_rows = load_trackman_pbp_rows()
    print(f"trackman pbp rows={len(tm_rows)} pitchers={len({r['pitcher_key'] for r in tm_rows})}", flush=True)

    print("=== PR winter schedule + StatsAPI feeds ===", flush=True)
    games = pr_schedule()
    print(f"PR games={len(games)}", flush=True)
    pa_index = build_statsapi_pa_index(games)
    bats = bats_lookup()

    print("=== join Trackman pitches ↔ StatsAPI RISP ===", flush=True)
    tm_by_pitcher, join_stats = events_from_trackman_risp(tm_rows, pa_index, bats)
    # Collapse duplicate keys that point at same event lists via shared objects
    unique_pitchers = {}
    for k, evs in tm_by_pitcher.items():
        if not evs:
            continue
        # Use first event pitcher name as canonical
        unique_pitchers[k] = evs
    print("join_stats", join_stats, flush=True)
    print(f"pitchers with Trackman RISP events={sum(1 for v in unique_pitchers.values() if v)}", flush=True)

    one = load("pitcher_one_page.json")
    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    ars_i = index_pitchers(ars.get("pitchers") or [])
    adv_i = index_pitchers(adv.get("pitchers") or [])
    hist = hist_ars_index()
    off = official_keys()

    l30 = None
    try:
        l30 = load_last30()
    except Exception as e:
        print(f"last30 load warn: {e}", flush=True)

    filled_tm = []
    filled_summer = []
    kept_existing = []
    still = []
    ars_updated = adv_updated = 0
    by_source: Counter = Counter()

    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            name = p.get("name") or ""
            pid = int(p.get("mlb_id") or 0)
            is_off = (team, nk(name)) in off or (team, str(pid)) in off
            ar = ars_i.get(str(pid)) or ars_i.get(nk(name))
            ad = adv_i.get(str(pid)) or adv_i.get(nk(name))

            # 1) Prefer Trackman+StatsAPI RISP
            tm_evs = resolve_tm_events(p, unique_pitchers)
            # Deduplicate events if key collision doubled them
            if tm_evs:
                # unique by (pitch type, hand, count, game_date) approx via object id already unique
                risp = risp_for_pitcher(tm_evs)
            else:
                risp = None

            source = None
            if has_risp_mix(risp):
                source = f"trackman_pbp+statsapi_runners.movement.start n={sum(risp_n(risp))}"
                apply_one_page_risp(p, risp)
                if set_row_risp(ar, risp, overwrite=True):
                    ars_updated += 1
                if set_row_risp(ad, risp, overwrite=True):
                    adv_updated += 1
                n_r, n_l = risp_n(risp)
                by_source["trackman_statsapi"] += 1
                filled_tm.append(
                    {
                        "team": team,
                        "name": name,
                        "mlb_id": p.get("mlb_id"),
                        "official": is_off,
                        "source": source,
                        "risp_pitches_r": n_r,
                        "risp_pitches_l": n_l,
                        "freq_risp_r": p.get("freq_risp_r"),
                        "freq_risp_l": p.get("freq_risp_l"),
                    }
                )
                continue

            # 2) Keep existing page RISP (prior summer / synergy) if present
            if page_has_risp(p):
                by_source["kept_existing"] += 1
                kept_existing.append({"team": team, "name": name, "mlb_id": p.get("mlb_id"), "official": is_off})
                continue

            existing = None
            for bag in (ar, ad):
                cand = ((bag or {}).get("count_hand_mix") or {}).get("risp")
                if has_risp_mix(cand):
                    existing = deepcopy(cand)
                    break
            if has_risp_mix(existing):
                apply_one_page_risp(p, existing)
                by_source["existing_count_hand_mix"] += 1
                filled_summer.append(
                    {
                        "team": team,
                        "name": name,
                        "mlb_id": p.get("mlb_id"),
                        "official": is_off,
                        "source": "existing_count_hand_mix.risp",
                        "risp_pitches_r": risp_n(existing)[0],
                        "risp_pitches_l": risp_n(existing)[1],
                    }
                )
                continue

            # 3) Summer fallback only when Trackman join lacks RISP
            risp = None
            source = None
            throws = str(p.get("throws") or (ar or {}).get("throws") or "R")[:1] or "R"
            if l30 and pid > 0:
                rows = load_savant_rows(l30, pid)
                cand = risp_from_savant_rows(rows)
                if has_risp_mix(cand):
                    risp, source = cand, f"summer_savant n={sum(risp_n(cand))}"
                if not has_risp_mix(risp):
                    try:
                        games_log = l30.pitcher_game_log(pid)
                    except Exception:
                        games_log = []
                    summer = select_summer_games(games_log or [])
                    cand, n_ev = risp_from_feed_games(l30, pid, name, throws, summer)
                    if has_risp_mix(cand):
                        risp, source = cand, f"summer_statsapi_feed n={n_ev}"
            if not has_risp_mix(risp):
                hist_row = hist.get(str(pid)) or hist.get(nk(name))
                cand = ((hist_row or {}).get("count_hand_mix") or {}).get("risp") if hist_row else None
                if has_risp_mix(cand):
                    risp, source = deepcopy(cand), f"restored_synergy_risp@{HIST_REV}"

            if has_risp_mix(risp):
                apply_one_page_risp(p, risp)
                if set_row_risp(ar, risp, overwrite=False):
                    ars_updated += 1
                if set_row_risp(ad, risp, overwrite=False):
                    adv_updated += 1
                by_source[(source or "summer").split()[0]] += 1
                filled_summer.append(
                    {
                        "team": team,
                        "name": name,
                        "mlb_id": p.get("mlb_id"),
                        "official": is_off,
                        "source": source,
                        "risp_pitches_r": risp_n(risp)[0],
                        "risp_pitches_l": risp_n(risp)[1],
                        "freq_risp_r": p.get("freq_risp_r"),
                        "freq_risp_l": p.get("freq_risp_l"),
                    }
                )
            else:
                why = (
                    "Trackman PBP unmatched/no StatsAPI RISP PA; no summer Savant/StatsAPI/Synergy RISP"
                    if pid > 0
                    else "no MLB id; Trackman PBP unmatched/no StatsAPI RISP; no summer RISP"
                )
                if not (p.get("freq_r") or p.get("freq_l")):
                    why = "no usable pitch mix on one-pager"
                still.append(
                    {
                        "team": team,
                        "name": name,
                        "mlb_id": p.get("mlb_id"),
                        "official": is_off,
                        "why": why,
                        "has_mix": bool(p.get("freq_r") or p.get("freq_l")),
                    }
                )

    # Coverage snapshot
    tot = off_tot = with_r = off_with = blank = off_blank = 0
    blank_rows = []
    official_blanks = []
    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            tot += 1
            is_off = (team, nk(p.get("name") or "")) in off or (team, str(p.get("mlb_id"))) in off
            if is_off:
                off_tot += 1
            if page_has_risp(p):
                with_r += 1
                if is_off:
                    off_with += 1
            else:
                blank += 1
                if is_off:
                    off_blank += 1
                row = {
                    "team": team,
                    "name": p.get("name"),
                    "mlb_id": p.get("mlb_id"),
                    "official": is_off,
                    "has_mix": bool(p.get("freq_r") or p.get("freq_l")),
                }
                blank_rows.append(row)
                if is_off:
                    # attach why from still list if present
                    why = next(
                        (s["why"] for s in still if s["team"] == team and nk(s["name"]) == nk(p.get("name") or "")),
                        "blank after Trackman+StatsAPI join and summer fallback",
                    )
                    official_blanks.append({**row, "why": why})

    one["updated"] = now()
    ars["updated"] = now()
    adv["updated"] = now()
    dump("pitcher_one_page.json", one)
    dump("pregame_pitcher_arsenals.json", ars)
    dump("advance_opposing_pitchers.json", adv)
    asset = bump_asset_v()

    # How many pages now carry Trackman-sourced RISP vs summer-only
    tm_names = {nk(r["name"]) for r in filled_tm}
    # Re-scan: count pages whose arsenal risp was written this run as trackman
    trackman_risp_pages = len(filled_tm)
    # Existing kept + summer fills that are not in tm set
    summer_only = 0
    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            if not page_has_risp(p):
                continue
            if nk(p.get("name") or "") in tm_names:
                continue
            summer_only += 1

    report = {
        "updated": now(),
        "ASSET_V": asset,
        "policy": (
            "Prefer Trackman PBP pitch types joined to StatsAPI LBPRC "
            "runners[].movement.start (2B/3B) for RISP; summer Savant/StatsAPI/Synergy "
            "only when that join yields no RISP. Never invent. Notes untouched."
        ),
        "trackman_fields": {
            "pitch_types": "pitcherSingleSessionPitchByPitchStats / pitchType",
            "runner_occupancy": (
                "NOT in Trackman Reports PBP visibleStats; occupancy from StatsAPI "
                "liveData.plays.allPlays[].runners[].movement.start "
                "(example: feed gamePk 872015 → runners[i].movement.start == '2B'|'3B')"
            ),
            "join": "game_date + pitcher last + inning + paOfInning/batter last",
        },
        "join_stats": join_stats,
        "pr_games": len(games),
        "tm_pbp_rows": len(tm_rows),
        "filled_trackman": len(filled_tm),
        "filled_trackman_official": sum(1 for r in filled_tm if r["official"]),
        "kept_existing_page_risp": len(kept_existing),
        "filled_summer_fallback": len(filled_summer),
        "still_blank": len(still),
        "still_blank_official": sum(1 for r in still if r["official"]),
        "coverage_after": {
            "overall_with_risp": with_r,
            "overall_total": tot,
            "overall_blank": blank,
            "official_with_risp": off_with,
            "official_total": off_tot,
            "official_blank": off_blank,
        },
        "source_mix": {
            "trackman_risp": trackman_risp_pages,
            "summer_or_prior_non_trackman_risp": summer_only,
            "still_blank": blank,
            "by_source_detail": dict(by_source),
        },
        "arsenal_rows_updated": ars_updated,
        "advance_rows_updated": adv_updated,
        "filled_trackman_rows": filled_tm,
        "filled_summer_rows": filled_summer,
        "still_blank_rows": still,
        "official_blanks": official_blanks,
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    COVERAGE.write_text(
        json.dumps(
            {
                "coverage": report["coverage_after"],
                "source_mix": report["source_mix"],
                "official_blanks": official_blanks,
                "ASSET_V": asset,
                "updated": now(),
                "trackman_fields": report["trackman_fields"],
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    )
    summary = {
        k: report[k]
        for k in report
        if k
        not in {
            "filled_trackman_rows",
            "filled_summer_rows",
            "still_blank_rows",
            "official_blanks",
        }
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"wrote {REPORT}")
    print(f"wrote {COVERAGE}")


if __name__ == "__main__":
    main()
