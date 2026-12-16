#!/usr/bin/env python3
"""Fill pitcher one-page RISP via Trackman derivation + StatsAPI join + summer restore.

Priority for each pitcher:
  1) Trackman PBP sequential base-state derivation (pitchCall + batter hitResult join)
     — occupancy fields are absent from Reports PBP; derive from prior PA results.
  2) Trackman PBP joined to StatsAPI runners[].movement.start (validate / fill gaps).
  3) Existing page / arsenal / advance count_hand_mix.risp.
  4) Restored Synergy RISP from git @ SYNERGY_RISP_REV (wiped by Dec-14 last-30 refresh).
  5) Summer Savant on_2b/on_3b, then StatsAPI feed runner state (collect_games).

Never invents RISP. Does not touch pitcher_one_page_notes.json.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import re
import subprocess
import sys
import time
import unicodedata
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
# Last arsenal revision with non-empty Synergy RISP before Dec-14 wipe
SYNERGY_RISP_REV = "eeee66f4db6b2bc9115325641d3ea8fd4a93c112"
REPORT = RUNS / "dec16_risp_derive_restore_report.json"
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
    req = urllib.request.Request(url, headers={"User-Agent": "Santurce2026-RISPDerive/1.0"})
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
            str(p.get("synergy_id") or ""),
            nk(p.get("name") or ""),
            norm(p.get("name") or ""),
        ):
            if key and key not in ("0", "-1", "None"):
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


def name_keys(name: str | None) -> set[str]:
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
            flipped = f"{parts[-1]}, {' '.join(parts[:-1])}"
            keys.add(norm(flipped))
            keys.add(nk(flipped))
    keys.discard("")
    return keys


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


def load_hitresult_index() -> dict[tuple[str, int], str]:
    idx: dict[tuple[str, int], str] = {}
    for f in (TM / "raw" / "batter_single_session").glob("*.json"):
        try:
            d = json.loads(f.read_text())
        except Exception:
            continue
        sid = (d.get("session") or {}).get("id") or (d.get("session") or {}).get("sessionId")
        rows = (
            ((d.get("merged") or {}).get("batterSingleSessionPitchByPitchStatsChartData") or {}).get(
                "pitchByPitchStats"
            )
            or []
        )
        for r in rows:
            pog = r.get("pitchOfGame")
            hr = r.get("hitResult")
            if sid is not None and pog is not None and hr and hr != "Undefined":
                idx[(str(sid), int(pog))] = hr
    path = TM / "stadium_csv" / "santurce_facing_batter_pbp_hitresult.csv"
    if path.exists():
        with path.open() as f:
            for r in csv.DictReader(f):
                sid = r.get("sessionId")
                pog = r.get("pitchOfGame")
                hr = r.get("hitResult")
                if sid and pog and hr and hr != "Undefined":
                    idx[(str(sid), int(pog))] = hr
    bi = TM / "san_pen_dec10_cache" / "batter_inplay.json"
    if bi.exists():
        d = json.loads(bi.read_text())
        if isinstance(d, dict):
            for k, v in d.items():
                if "|" in k and isinstance(v, dict):
                    sid, pog = k.split("|", 1)
                    hr = v.get("hitResult")
                    if hr and hr != "Undefined":
                        try:
                            idx[(str(sid), int(pog))] = hr
                        except ValueError:
                            pass
    for fname in ("santurce_opponent_batter_single_session_pbp.json",):
        p = TM / "stadium_csv" / fname
        if not p.exists():
            continue
        doc = json.loads(p.read_text())
        block = doc if isinstance(doc, list) else (doc.get("rows") or [])
        for r in block:
            sid = r.get("sessionId") or r.get("session_id")
            pog = r.get("pitchOfGame")
            hr = r.get("hitResult")
            if sid and pog is not None and hr and hr != "Undefined":
                idx[(str(sid), int(pog))] = hr
    return idx


def load_trackman_pbp_rows(hr_idx: dict[tuple[str, int], str]) -> list[dict]:
    rows: list[dict] = []
    seen: set[tuple] = set()

    def add(row: dict, pitcher: str | None = None) -> None:
        pt = row.get("pitchType") or row.get("pitch_type")
        if not pt or pt in ("Undefined", "Other", "Auto", "Unknown"):
            return
        p = pitcher or row.get("pitcher") or row.get("reportPlayerName") or row.get("pitcher_display")
        if not p:
            return
        batter = row.get("batter")
        if row.get("pitcher") and row.get("reportPlayerName") and not row.get("batter"):
            batter = row.get("reportPlayerName")
        gdate = str(row.get("game_date") or row.get("gameDate") or row.get("date") or "")[:10]
        if "T" in str(row.get("game_date") or ""):
            gdate = str(row.get("game_date"))[:10]
        inn = row.get("inning")
        pa = row.get("paOfInning")
        pog = row.get("pitchOfGame")
        sid = row.get("session_id") or row.get("sessionId")
        key = (norm(p), gdate, inn, pa, pog, pt, str(row.get("count") or ""), norm(batter or ""))
        if key in seen:
            return
        seen.add(key)
        balls, strikes = parse_count(row.get("count"))
        bh = str(row.get("batter_hand") or row.get("batSide") or "").upper()[:1]
        hr = row.get("hitResult")
        if (not hr or hr == "Undefined") and sid is not None and pog is not None:
            hr = hr_idx.get((str(sid), int(pog)))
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
                "pitchCall": row.get("pitchCall"),
                "pitchType": pt,
                "hitResult": hr if hr and hr != "Undefined" else None,
                "session_id": str(sid) if sid else None,
            }
        )

    for f in sorted((TM / "pbp").glob("pitcher_*.json")):
        doc = json.loads(f.read_text())
        pitcher = (
            (doc.get("pitcher") or {}).get("name")
            if isinstance(doc.get("pitcher"), dict)
            else doc.get("pitcher")
        )
        for r in doc.get("rows") or []:
            add(r, pitcher=r.get("pitcher") or pitcher)
    for f in sorted((TM / "san_pen_dec10_cache").glob("pbp_*.json")):
        doc = json.loads(f.read_text())
        name = doc.get("name")
        for r in doc.get("rows") or []:
            add(r, pitcher=r.get("pitcher_display") or r.get("pitcher") or name)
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
    for folder in ("raw/pbp_moran", "raw/pbp_dereck", "raw/pbp_single_session"):
        d = TM / folder
        if not d.exists():
            continue
        for f in d.rglob("*.json"):
            if f.name == "schema_cols.json":
                continue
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


def pa_end_result(pitches: list[dict]) -> str | None:
    if not pitches:
        return None
    last = pitches[-1]
    call = last.get("pitchCall") or ""
    balls, strikes = last.get("balls"), last.get("strikes")
    if balls is None:
        balls, strikes = parse_count(last.get("count"))
    if call == "HitByPitch":
        return "HBP"
    if call in ("BallCalled", "BallinDirt") and balls == 3:
        return "BB"
    if call in ("StrikeCalled", "StrikeSwinging") and strikes == 2:
        return "K"
    if call == "InPlay":
        hr = last.get("hitResult") or ""
        return {
            "Single": "1B",
            "Double": "2B",
            "Triple": "3B",
            "HomeRun": "HR",
            "Out": "OUT",
            "Sacrifice": "SAC",
            "FieldersChoice": "FC",
            "Error": "E",
        }.get(hr)
    return None


def advance_bases(bases: set[str], result: str) -> set[str]:
    b = set(bases)
    if result in ("K", "OUT"):
        return b
    if result == "SAC":
        nb: set[str] = set()
        if "1B" in b:
            nb.add("2B")
        if "2B" in b:
            nb.add("3B")
        return nb
    if result == "FC":
        if "1B" in b:
            b.discard("1B")
        b.add("1B")
        return b
    if result == "E":
        nb = set()
        if "1B" in b:
            nb.add("2B")
        if "2B" in b:
            nb.add("3B")
        nb.add("1B")
        return nb
    if result in ("BB", "HBP"):
        if "1B" in b and "2B" in b and "3B" in b:
            return {"1B", "2B", "3B"}
        if "1B" in b and "2B" in b:
            return {"1B", "2B", "3B"}
        if "1B" in b:
            nb = {"1B", "2B"}
            if "3B" in b:
                nb.add("3B")
            return nb
        return set(b) | {"1B"}
    if result == "1B":
        nb = set()
        if "1B" in b:
            nb.add("2B")
        if "2B" in b:
            nb.add("3B")
        nb.add("1B")
        return nb
    if result == "2B":
        nb = set()
        if "1B" in b:
            nb.add("3B")
        nb.add("2B")
        return nb
    if result == "3B":
        return {"3B"}
    if result == "HR":
        return set()
    return b


def derive_risp_events(tm_rows: list[dict], bats: dict[str, str]) -> tuple[dict[str, list], Counter]:
    """Sequential base-state derivation within session/inning from prior PA results."""
    by_sess: dict[str, list] = defaultdict(list)
    for r in tm_rows:
        key = (
            r["session_id"]
            if r.get("session_id") and r.get("pitchOfGame") is not None
            else f"solo|{r['pitcher_key']}|{r.get('game_date')}"
        )
        by_sess[key].append(r)

    by_pitcher: dict[str, list] = defaultdict(list)
    stats: Counter = Counter()

    for _sid, srows in by_sess.items():
        srows = sorted(
            srows,
            key=lambda r: (
                int(r.get("inning") or 0),
                int(r.get("pitchOfGame") or 0),
                int(r.get("paOfInning") or 0),
                int(r.get("pitchOfPa") or 0),
            ),
        )
        st = {
            "bases": set(),
            "outs": 0,
            "prev_inn": None,
            "prev_pa": None,
            "pa_pitches": [],
            "pa_start_bases": set(),
        }

        def flush() -> None:
            pitches = st["pa_pitches"]
            if not pitches:
                return
            res = pa_end_result(pitches)
            if res is None:
                stats["unknown_pa"] += 1
            else:
                stats["known_pa"] += 1
                st["bases"] = advance_bases(st["pa_start_bases"], res)
                if res in ("K", "OUT", "SAC", "FC"):
                    st["outs"] = int(st["outs"]) + 1
                    stats["out_pa"] += 1
                    if st["outs"] >= 3:
                        st["bases"] = set()
                        st["outs"] = 0
            st["pa_pitches"] = []

        for r in srows:
            inn = r.get("inning")
            pa = r.get("paOfInning")
            if st["prev_inn"] is not None and inn != st["prev_inn"]:
                flush()
                st["bases"] = set()
                st["outs"] = 0
                st["prev_pa"] = None
            if st["prev_pa"] is not None and pa is not None and pa != st["prev_pa"]:
                flush()
                if pa == 1:
                    st["bases"] = set()
                    st["outs"] = 0
            if not st["pa_pitches"]:
                st["pa_start_bases"] = set(st["bases"])
            is_risp = bool(st["pa_start_bases"] & {"2B", "3B"})
            stats["pitches"] += 1
            if is_risp:
                stats["risp_pitches"] += 1
                side = (
                    r.get("batter_hand")
                    or bats.get(r.get("batter_key") or "")
                    or bats.get(r.get("batter_last") or "")
                )
                if side not in ("L", "R"):
                    stats["risp_no_hand"] += 1
                else:
                    code = bas._pitch_code(r.get("pitchType"))
                    if not code or code in bas._CHART_SKIP_CODES:
                        stats["risp_bad_pitch"] += 1
                    else:
                        balls, strikes = r.get("balls"), r.get("strikes")
                        if balls is None:
                            balls, strikes = parse_count(r.get("count"))
                        ev = {
                            "eventType": "Pitch",
                            "count": {"balls": balls, "strikes": strikes},
                            "batterInfo": {"battingSide": side},
                            "runners": {
                                "runnerConfigurationStart": {
                                    "runnerOn2b": "2B" in st["pa_start_bases"],
                                    "runnerOn3b": "3B" in st["pa_start_bases"],
                                }
                            },
                            "pitch": {"pitchKind": code, "pitchType": code},
                            "pitcher": {"name": r.get("pitcher")},
                            "_src": {
                                "game_date": r.get("game_date"),
                                "method": "trackman_derived_base_state",
                                "bases": sorted(st["pa_start_bases"]),
                            },
                        }
                        for k in name_keys(r.get("pitcher_raw") or r.get("pitcher")):
                            by_pitcher[k].append(ev)
            st["pa_pitches"].append(r)
            st["prev_inn"] = inn
            st["prev_pa"] = pa
        flush()

    return dict(by_pitcher), stats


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
    start_bases = set()
    for rn in play.get("runners") or []:
        start = ((rn.get("movement") or {}) if isinstance(rn, dict) else {}).get("start")
        if start in ("1B", "2B", "3B"):
            start_bases.add(start)
    return bool(start_bases & {"2B", "3B"})


def build_statsapi_pa_index(games: list[dict]) -> dict[str, list[dict]]:
    by_key: dict[str, list[dict]] = defaultdict(list)
    n_feeds = n_pas = n_risp = 0
    for g in games:
        feed = load_feed(int(g["game_pk"]))
        if not feed:
            continue
        n_feeds += 1
        date = g.get("date") or ((feed.get("gameData") or {}).get("datetime") or {}).get("officialDate")
        plays = ((feed.get("liveData") or {}).get("plays") or {}).get("allPlays") or []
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
                "pitcher_last": last_name(pitcher),
                "batter_last": last_name(batter),
                "bat_side": bat_side if bat_side in ("L", "R") else None,
                "is_risp": is_risp,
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


def events_from_statsapi_join(
    tm_rows: list[dict], pa_index: dict[str, list[dict]], bats: dict[str, str]
) -> tuple[dict[str, list], dict]:
    by_pitcher: dict[str, list] = defaultdict(list)
    stats: Counter = Counter()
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
                "runnerConfigurationStart": {"runnerOn2b": True, "runnerOn3b": False}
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


def risp_for_events(events: list[dict]) -> dict | None:
    if not events:
        return None
    mix = bas.hand_situation_mix(events)
    risp = mix.get("risp") or {}
    return risp if has_risp_mix(risp) else None


def resolve_events(p: dict, by_pitcher: dict[str, list]) -> list[dict]:
    for k in name_keys(p.get("name")):
        if k and by_pitcher.get(k):
            return by_pitcher[k]
    return []


def load_last30():
    path = RUNS / "dec14_last30_innings_fill.py"
    spec = importlib.util.spec_from_file_location("last30_fill", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def hist_risp_index() -> dict[str, tuple[dict, str]]:
    """Best non-empty RISP mix from SYNERGY_RISP_REV arsenals/advance, keyed by id/name."""
    out: dict[str, tuple[dict, str]] = {}
    score: dict[str, int] = {}
    for rel in (
        f"{SYNERGY_RISP_REV}:data/pregame_pitcher_arsenals.json",
        f"{SYNERGY_RISP_REV}:data/advance_opposing_pitchers.json",
    ):
        try:
            text = subprocess.check_output(["git", "show", rel], cwd=str(ROOT), text=True)
        except Exception:
            continue
        doc = json.loads(text)
        for p in doc.get("pitchers") or []:
            risp = ((p.get("count_hand_mix") or {}).get("risp")) or {}
            n = sum(risp_n(risp))
            if n <= 0:
                continue
            payload = (deepcopy(risp), f"restored_synergy_risp@{SYNERGY_RISP_REV[:7]} n={n}")
            for key in (
                str(p.get("mlb_id") or ""),
                str(p.get("player_id") or ""),
                str(p.get("synergy_id") or ""),
                nk(p.get("name") or ""),
                norm(p.get("name") or ""),
            ):
                if not key or key in ("0", "-1", "None"):
                    continue
                if n > score.get(key, -1):
                    out[key] = payload
                    score[key] = n
    return out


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


def load_savant_fresh(l30, pid: int) -> list[dict]:
    path = CACHE / "savant" / f"{pid}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    need = True
    if path.exists():
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        rows = list(csv.DictReader(io.StringIO(text))) if text.count("\n") >= 2 else []
        typed = [
            r
            for r in rows
            if (r.get("pitch_type") or "").strip() not in ("", "PO", "IN", "EP", "AB")
        ]
        risp_n_rows = sum(
            1
            for r in typed
            if str(r.get("on_2b") or "").strip() or str(r.get("on_3b") or "").strip()
        )
        if typed and risp_n_rows > 0:
            return typed
        # empty or no RISP — refresh
        try:
            path.unlink()
        except OSError:
            pass
        if hasattr(l30, "SAVANT_CACHE"):
            l30.SAVANT_CACHE.pop(pid, None)
    url = (
        "https://baseballsavant.mlb.com/statcast_search/csv?all=true"
        f"&player_type=pitcher&pitchers_lookup%5B%5D={pid}"
        "&game_date_gt=2015-01-01&game_date_lt=2026-12-31&type=details"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            text = resp.read().decode("utf-8-sig")
        path.write_text(text)
        time.sleep(0.15)
        rows = list(csv.DictReader(io.StringIO(text)))
        return [
            r
            for r in rows
            if (r.get("pitch_type") or "").strip() not in ("", "PO", "IN", "EP", "AB")
        ]
    except Exception:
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


def main() -> None:
    print("=== hitResult index + Trackman PBP ===", flush=True)
    hr_idx = load_hitresult_index()
    print(f"hitResult join keys={len(hr_idx)}", flush=True)
    tm_rows = load_trackman_pbp_rows(hr_idx)
    print(
        f"trackman pbp rows={len(tm_rows)} pitchers={len({r['pitcher_key'] for r in tm_rows})}",
        flush=True,
    )
    bats = bats_lookup()

    print("=== derive RISP from Trackman prior-result base state ===", flush=True)
    derived_by, derive_stats = derive_risp_events(tm_rows, bats)
    print("derive_stats", dict(derive_stats), flush=True)
    print(f"pitchers with derived RISP keys={len(derived_by)}", flush=True)

    print("=== StatsAPI PA index for join validation ===", flush=True)
    try:
        games = pr_schedule()
    except Exception as e:
        print(f"schedule fail: {e}", flush=True)
        games = []
    print(f"PR games={len(games)}", flush=True)
    pa_index = build_statsapi_pa_index(games) if games else {}
    join_by, join_stats = events_from_statsapi_join(tm_rows, pa_index, bats)
    print("join_stats", join_stats, flush=True)

    hist = hist_risp_index()
    print(f"hist Synergy RISP keys={len(hist)} @{SYNERGY_RISP_REV[:7]}", flush=True)

    l30 = None
    try:
        l30 = load_last30()
    except Exception as e:
        print(f"last30 load warn: {e}", flush=True)

    one = load("pitcher_one_page.json")
    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    ars_i = index_pitchers(ars.get("pitchers") or [])
    adv_i = index_pitchers(adv.get("pitchers") or [])
    off = official_keys()

    filled = []
    still = []
    by_source: Counter = Counter()
    ars_updated = adv_updated = 0

    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            name = p.get("name") or ""
            try:
                pid = int(p.get("mlb_id") or 0)
            except (TypeError, ValueError):
                pid = 0
            is_off = (team, nk(name)) in off or (team, str(pid)) in off
            ar = ars_i.get(str(pid)) or ars_i.get(nk(name)) or ars_i.get(norm(name))
            ad = adv_i.get(str(pid)) or adv_i.get(nk(name)) or adv_i.get(norm(name))
            if ar and ar.get("synergy_id"):
                ars_i.setdefault(str(ar["synergy_id"]), ar)

            risp = None
            source = None

            # 1) Trackman derived base state
            der_evs = resolve_events(p, derived_by)
            cand = risp_for_events(der_evs)
            if has_risp_mix(cand):
                risp, source = cand, f"trackman_derived_base_state n={sum(risp_n(cand))}"

            # 2) StatsAPI join (prefer if richer, or fill when derive empty)
            join_evs = resolve_events(p, join_by)
            cand = risp_for_events(join_evs)
            if has_risp_mix(cand):
                if not has_risp_mix(risp) or sum(risp_n(cand)) > sum(risp_n(risp)):
                    risp, source = (
                        cand,
                        f"trackman_pbp+statsapi_runners.movement.start n={sum(risp_n(cand))}",
                    )

            # 3) Keep existing page RISP if still blank from Trackman paths
            if not has_risp_mix(risp) and page_has_risp(p):
                by_source["kept_existing"] += 1
                filled.append(
                    {
                        "team": team,
                        "name": name,
                        "mlb_id": p.get("mlb_id"),
                        "official": is_off,
                        "source": "kept_existing_page_risp",
                    }
                )
                continue

            if not has_risp_mix(risp):
                for bag in (ar, ad):
                    cand = ((bag or {}).get("count_hand_mix") or {}).get("risp")
                    if has_risp_mix(cand):
                        risp, source = deepcopy(cand), "existing_count_hand_mix.risp"
                        break

            # 4) Restored Synergy RISP from pre-wipe git
            if not has_risp_mix(risp):
                for key in (
                    str(pid),
                    nk(name),
                    norm(name),
                    str((ar or {}).get("synergy_id") or ""),
                    str((ar or {}).get("player_id") or ""),
                ):
                    if key and key in hist:
                        risp, source = hist[key]
                        break

            # 5) Summer Savant / StatsAPI feeds
            throws = str(p.get("throws") or (ar or {}).get("throws") or "R")[:1] or "R"
            if not has_risp_mix(risp) and l30 and pid > 0:
                rows = load_savant_fresh(l30, pid)
                cand = risp_from_savant_rows(rows)
                if has_risp_mix(cand):
                    risp, source = cand, f"summer_savant n={sum(risp_n(cand))}"
                if not has_risp_mix(risp):
                    try:
                        games_log = l30.collect_games(pid)
                    except Exception:
                        games_log = []
                    summer = select_summer_games(games_log or [])
                    try:
                        _u, _lb, other = l30.select_window(games_log or [])
                        if other:
                            summer = other
                    except Exception:
                        pass
                    cand, n_ev = risp_from_feed_games(l30, pid, name, throws, summer)
                    if has_risp_mix(cand):
                        risp, source = cand, f"summer_statsapi_feed n={n_ev}"

            if has_risp_mix(risp):
                apply_one_page_risp(p, risp)
                if set_row_risp(ar, risp, overwrite=True):
                    ars_updated += 1
                if set_row_risp(ad, risp, overwrite=True):
                    adv_updated += 1
                src_key = (source or "unknown").split()[0]
                by_source[src_key] += 1
                n_r, n_l = risp_n(risp)
                filled.append(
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
            else:
                why = "no reconstructable Trackman RISP and no summer/Synergy RISP"
                if pid <= 0:
                    why = "no MLB id; " + why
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

    # Coverage
    tot = off_tot = with_r = off_with = blank = off_blank = 0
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
                    why = next(
                        (
                            s["why"]
                            for s in still
                            if s["team"] == team and nk(s["name"]) == nk(p.get("name") or "")
                        ),
                        "blank after derive/join/restore/summer",
                    )
                    official_blanks.append(
                        {
                            "team": team,
                            "name": p.get("name"),
                            "mlb_id": p.get("mlb_id"),
                            "official": True,
                            "has_mix": bool(p.get("freq_r") or p.get("freq_l")),
                            "why": why,
                        }
                    )

    one["updated"] = now()
    ars["updated"] = now()
    adv["updated"] = now()
    dump("pitcher_one_page.json", one)
    dump("pregame_pitcher_arsenals.json", ars)
    dump("advance_opposing_pitchers.json", adv)
    asset = bump_asset_v()

    # Source mix buckets for report
    tm_derived = sum(1 for r in filled if str(r.get("source") or "").startswith("trackman_derived"))
    tm_join = sum(
        1 for r in filled if "statsapi_runners" in str(r.get("source") or "")
    )
    summerish = sum(
        1
        for r in filled
        if str(r.get("source") or "").startswith(
            ("restored_synergy", "summer_", "existing_", "kept_existing")
        )
    )

    report = {
        "updated": now(),
        "ASSET_V": asset,
        "policy": (
            "Trackman: derive base state from prior PA results (pitchCall + batter hitResult); "
            "validate/fill via StatsAPI runners[].movement.start join. "
            "Non-Trackman: restore Synergy RISP from git pre-wipe, else Savant/StatsAPI summer. "
            "Never invent. Notes untouched."
        ),
        "trackman_fields": {
            "pitch_types": "pitcherSingleSessionPitchByPitchStats / pitchType",
            "runner_occupancy_native": "NOT in Reports PBP visibleStats",
            "derivation": (
                "Join batterSingleSession/stadium hitResult onto pitcher pitches by "
                "sessionId+pitchOfGame; walk session by pitchOfGame; on PA end "
                "(BB/HBP/K/InPlay+hitResult) advance bases; flag RISP if 2B/3B occupied "
                "at PA start for subsequent pitches"
            ),
            "statsapi_join": "game_date + pitcher last + inning + paOfInning/batter last → runners[].movement.start",
            "hitResult_index_size": len(hr_idx),
        },
        "derive_stats": dict(derive_stats),
        "join_stats": join_stats,
        "pr_games": len(games),
        "tm_pbp_rows": len(tm_rows),
        "synergy_restore_rev": SYNERGY_RISP_REV,
        "filled_rows": len(filled),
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
            "trackman_derived": tm_derived,
            "trackman_statsapi_join": tm_join,
            "summer_or_restored_synergy": summerish,
            "still_blank": blank,
            "by_source_detail": dict(by_source),
        },
        "arsenal_rows_updated": ars_updated,
        "advance_rows_updated": adv_updated,
        "filled": filled,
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
        if k not in {"filled", "still_blank_rows", "official_blanks"}
    }
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"wrote {REPORT}")
    print(f"wrote {COVERAGE}")


if __name__ == "__main__":
    main()
