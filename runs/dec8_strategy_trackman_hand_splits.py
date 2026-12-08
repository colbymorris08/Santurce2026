#!/usr/bin/env python3
"""Dec 8: true L/R hand splits on strategy card from Trackman LBPRC 2026-27.

Players: SAN + PON on game_day_state.strategy (lineup, bench, SP, pens).
Hitters: batterAggregated playerHandedness Left/Right (= vs LHP / vs RHP).
Pitchers: pitcherAggregated playerHandedness Left/Right (= vs LHH / vs RHH).

Writes data/pregame_card_stats.json vs_l / vs_r (whiff, GB, K, AVG, OPS when present).
Full wire for Kai Yokogawa when Trackman sample exists.

Note (dec8 probe+wire): Kai Yokogawa IS in Trackman as lowercase
`yokogawa, kai` (id fd61c62c-…), but only 29 LBPRC pitches (2026-12-03).
See runs/dec8_yokogawa_trackman_probe.py / dec8_yokogawa_trackman_wire_report.json.
Card hands stay Synergy until a Trackman player id appears.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import importlib.util
import urllib.request
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import build_ligapr_daily as ligapr  # noqa: E402
from fill_may_sju_missing_three import sync_arsenal_into_advance  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
REPORT_PATH = ROOT / "runs" / "dec8_strategy_trackman_hand_splits_report.json"
BAT_HAND = DATA / "trackman" / "batters_hand"
PIT_HAND = DATA / "trackman" / "pitchers_hand"
DATE_RANGES = [
    {"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}
]
MIN_HITTER_PA = 8
MIN_PITCHER_PITCHES = 25
UA = {"User-Agent": "SanturcePregame/1.0"}
SPORT_LBPRC = 23


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(
        json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n"
    )


def pct(n, d):
    if not d:
        return None
    return round(100.0 * n / d, 1)


def tm_module():
    spec = importlib.util.spec_from_file_location("tm", ROOT / "runs/nov23_trackman_reports_pull.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def read_token() -> str:
    env = ROOT / ".env.trackman"
    if env.exists():
        for line in env.read_text().splitlines():
            if line.startswith("TRACKMAN_REPORTS_TOKEN="):
                return line.split("=", 1)[1].strip().strip("\"'")
    tok = os.environ.get("TRACKMAN_REPORTS_TOKEN", "").strip()
    if tok:
        return tok
    raise SystemExit("TRACKMAN_REPORTS_TOKEN missing")


def ensure_token(tm) -> str:
    tok = read_token()
    probe = tm.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": DATE_RANGES, "levelId": tm.LEVEL["id"], "gameType": "All"},
    )
    if probe["status"] == 200:
        return tok
    print("token stale; refreshing…", flush=True)
    env = os.environ.copy()
    if not env.get("TRACKMAN_EMAIL"):
        env["TRACKMAN_EMAIL"] = "colby.morris08@gmail.com"
    if not env.get("TRACKMAN_PASSWORD"):
        env["TRACKMAN_PASSWORD"] = "Baseball1!"
    env["HEADLESS"] = "1"
    subprocess.check_call(
        [sys.executable, str(ROOT / "runs/dec1_trackman_login_token.py")], env=env
    )
    return read_token()


def bump_asset_v() -> str:
    text = PREGAME.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    text = text.replace(f"?v={old}", f"?v={new}")
    PREGAME.write_text(text)
    return new


def strategy_targets() -> list[dict]:
    gds = load("game_day_state.json")
    rosters = load("lbprc_2025_rosters.json")
    id_meta: dict = {}
    for pack in rosters.values():
        ab = pack.get("teamAbbrev")
        for p in pack.get("players") or []:
            pid = p.get("id")
            if pid is not None:
                id_meta[int(pid)] = {
                    "name": p.get("name") or "",
                    "team": ab,
                    "pos": (p.get("position") or "").upper(),
                }
    targets = []
    ids: set[int] = set()
    for abbr in ("SAN", "PON"):
        block = gds["strategy"]["teams"][abbr]
        ids.add(int(block["sp"]))
        ids |= {int(x) for x in block["pen"]}
        for row in (block.get("lineup") or []) + (block.get("bench") or []):
            ids.add(int(row["id"]))
    for pid in ids:
        meta = id_meta.get(pid)
        if not meta or meta["team"] not in ("SAN", "PON"):
            continue
        role = "P" if meta["pos"] == "P" else "H"
        targets.append({"id": pid, "name": meta["name"], "team": meta["team"], "role": role})
    return targets


def tm_norm_tm_name(name: str) -> str:
    if "," in name:
        last, first = name.split(",", 1)
        return ligapr.norm_name(f"{first.strip()} {last.strip()}")
    return ligapr.norm_name(name)


def batter_hand_paths(name: str) -> tuple[Path | None, Path | None]:
    nk = ligapr.norm_name(name)
    parts = name.lower().split()
    if len(parts) < 2:
        return None, None
    first, last = parts[0], parts[-1]
    vs_l = vs_r = None
    if BAT_HAND.exists():
        for p in BAT_HAND.glob("*.json"):
            stem = p.stem.lower()
            if last not in stem or first[:3] not in stem:
                continue
            if stem.endswith("vs_lhp") or "_vs_l" in stem or stem.endswith("_left"):
                vs_l = p
            elif stem.endswith("vs_rhp") or "_vs_r" in stem or stem.endswith("_right"):
                vs_r = p
    # Garcia uses explicit files
    if nk == ligapr.norm_name("Anthony Garcia"):
        vs_l = BAT_HAND / "cangrejeros_de_santurce_garcia_anthony_vs_lhp.json"
        vs_r = BAT_HAND / "cangrejeros_de_santurce_garcia_anthony_vs_rhp.json"
    return (vs_l if vs_l and vs_l.exists() else None, vs_r if vs_r and vs_r.exists() else None)


def pitch_rows_from_merged(merged: dict) -> list[dict]:
    return (
        (merged.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType")
        or []
    )


def aggregate_batter_hand(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    pa = ab = h = so = pitches = 0
    wh_num = gb_num = slg_w = 0.0
    for r in rows:
        p = int(r.get("pitches") or 0)
        pitches += p
        pa += int(r.get("plateAppearances") or 0)
        ab += int(r.get("atBats") or 0)
        h += int(r.get("hits") or 0)
        so += int(r.get("strikeouts") or 0)
        if r.get("whiffPercent") is not None and p:
            sp = float(r.get("swingPercent") or 0)
            swings = p * sp / 100.0
            wh_num += swings * float(r["whiffPercent"]) / 100.0
        if r.get("groundBallPercent") is not None and p:
            gb_num += p * float(r["groundBallPercent"])
        if r.get("slugging") is not None and int(r.get("atBats") or 0):
            slg_w += float(r["slugging"]) * int(r["atBats"])
    if pa < MIN_HITTER_PA and pitches < MIN_HITTER_PA:
        return None
    swings_est = 0.0
    for r in rows:
        p = int(r.get("pitches") or 0)
        sp = float(r.get("swingPercent") or 0)
        swings_est += p * sp / 100.0
    wh = pct(wh_num, swings_est) if swings_est >= 10 else None
    gb = round(gb_num / pitches, 1) if pitches and gb_num else None
    return {
        "pa": pa,
        "sample": pa,
        "pitches": pitches,
        "swings": round(swings_est) if swings_est else None,
        "k": pct(so, pa) if pa else None,
        "gb": gb,
        "wh": wh,
        "avg": round(h / ab, 3) if ab else None,
        "ops": round(slg_w / ab, 3) if ab and slg_w else None,
        "tm": True,
        "src": "Trackman LBPRC 2026-27 batterAggregated",
    }


def aggregate_pitcher_hand(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    pitches = sum(int(r.get("pitches") or 0) for r in rows)
    if pitches < MIN_PITCHER_PITCHES:
        return None
    so = sum(int(r.get("strikeouts") or 0) for r in rows)
    bb = sum(int(r.get("walks") or 0) for r in rows)
    wh_pairs = [
        (int(r["pitches"]), float(r["whiffPercent"]))
        for r in rows
        if r.get("whiffPercent") is not None and int(r.get("pitches") or 0)
    ]
    wh = None
    if wh_pairs:
        tot = sum(p for p, _ in wh_pairs)
        wh = round(sum(p * w for p, w in wh_pairs) / tot, 1)
    bf_proxy = max(so + bb, 0)
    return {
        "bf": pitches,
        "sample": pitches,
        "pitches": pitches,
        "swings": pitches,
        "k": pct(so, bf_proxy) if bf_proxy >= 15 else None,
        "gb": None,
        "bb": pct(bb, bf_proxy) if bf_proxy and bb else None,
        "wh": wh,
        "avg": None,
        "ops": None,
        "tm": True,
        "src": "Trackman LBPRC 2026-27 pitcherAggregated",
    }


def load_batter_hand(path: Path | None) -> dict | None:
    if not path:
        return None
    doc = json.loads(path.read_text())
    merged = doc.get("merged") or doc
    return aggregate_batter_hand(pitch_rows_from_merged(merged))


def lookup_batter_team(tok: str, tm, name: str, team_abbrev: str) -> tuple[dict, dict] | None:
    teams = tm.api_post(
        tok,
        "/api/v1/Lookup/batter/teams",
        {"dateRanges": DATE_RANGES, "levelId": tm.LEVEL["id"], "gameType": "All"},
    )
    if teams["status"] != 200:
        return None
    abbr_map = {
        "SAN": "Santurce",
        "PON": "Ponce",
    }
    want = abbr_map.get(team_abbrev, "")
    team = next((t for t in teams["body"] if want in t.get("name", "")), None)
    if not team:
        return None
    br = tm.api_post(
        tok,
        "/api/v1/Lookup/batters",
        {"dateRanges": DATE_RANGES, "levelId": tm.LEVEL["id"], "teamId": team["id"]},
    )
    if br["status"] != 200:
        return None
    nk = ligapr.norm_name(name)
    player = None
    for b in br["body"]:
        bn = tm_norm_tm_name(b["name"])
        if bn == nk or nk.split()[-1] in bn:
            player = b
            break
    if not player:
        return None
    return player, team


def pull_batter_hands(tok: str, tm, name: str, team_abbrev: str) -> tuple[dict | None, dict | None]:
    found = lookup_batter_team(tok, tm, name, team_abbrev)
    if not found:
        return None, None
    player, team = found
    cfg = json.loads((DATA / "trackman/raw/batter_org_layout.json").read_text())["configData"]
    out_l = out_r = None
    BAT_HAND.mkdir(parents=True, exist_ok=True)
    stem = f"{tm.slug(team['name'])}_{tm.slug(player['name'])}"
    for label, hand, suffix in (
        ("vs_lhp", "Left", "vs_lhp"),
        ("vs_rhp", "Right", "vs_rhp"),
    ):
        content = {
            "pitchTagging": "Auto",
            "playerHandedness": hand,
            "pitchGrouping": "Types",
            "pitchTypes": tm.PITCHER_CONTENT["pitchTypes"],
            "pitchTypeGroups": tm.PITCHER_CONTENT["pitchTypeGroups"],
        }
        payload = {
            "gameType": tm.GAME_TYPE,
            "dateRanges": DATE_RANGES,
            "seasonNames": ["2026"],
            "level": tm.LEVEL,
            "team": team,
            "players": [player],
            "reportContentConfig": content,
            "configData": cfg,
        }
        g = tm.api_post(
            tok,
            "/api/v1/Report/sessionReviewReport/batterAggregated/generate",
            payload,
        )
        merged = tm.merge_charts(g["body"]) if g["status"] == 200 else {}
        path = BAT_HAND / f"{stem}_{suffix}.json"
        path.write_text(
            json.dumps(
                {
                    "summary": {
                        "name": player["name"],
                        "hand_filter": hand,
                        "label": label,
                        "http_status": g["status"],
                    },
                    "merged": merged,
                },
                indent=2,
            )
            + "\n"
        )
        agg = aggregate_batter_hand(pitch_rows_from_merged(merged))
        if hand == "Left":
            out_l = agg
        else:
            out_r = agg
        time.sleep(0.12)
    return out_l, out_r


def lookup_pitcher(tok: str, tm, name: str, team_abbrev: str) -> tuple[dict, dict] | None:
    teams = tm.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": DATE_RANGES, "levelId": tm.LEVEL["id"], "gameType": "All"},
    )
    if teams["status"] != 200:
        return None
    abbr_map = {"SAN": "Santurce", "PON": "Ponce"}
    want = abbr_map.get(team_abbrev, "")
    team = next((t for t in teams["body"] if want in t.get("name", "")), None)
    if not team:
        return None
    pr = tm.api_post(
        tok,
        "/api/v1/Lookup/pitchers",
        {"dateRanges": DATE_RANGES, "levelId": tm.LEVEL["id"], "teamId": team["id"]},
    )
    if pr["status"] != 200:
        return None
    nk = ligapr.norm_name(name)
    player = None
    for p in pr["body"]:
        pn = tm_norm_tm_name(p["name"])
        if pn == nk or nk.split()[-1] in pn:
            player = p
            break
    if not player:
        return None
    return player, team


def pull_pitcher_hands(
    tok: str, tm, name: str, team_abbrev: str, *, save: bool = True
) -> tuple[dict | None, dict | None, dict]:
    """Returns (vs_lhh, vs_rhh, full_doc for arsenal wire)."""
    found = lookup_pitcher(tok, tm, name, team_abbrev)
    if not found:
        return None, None, {}
    player, team = found
    doc = {
        "name": player["name"],
        "team": team["name"],
        "trackman_id": player["id"],
        "date_ranges": DATE_RANGES,
        "hands": {},
    }
    out_l = out_r = None
    PIT_HAND.mkdir(parents=True, exist_ok=True)
    stem = f"{tm.slug(team['name'])}_{tm.slug(player['name'])}"
    for label, hand, card_key in (
        ("Left", "Left", "vs_l"),
        ("Right", "Right", "vs_r"),
    ):
        content = dict(tm.PITCHER_CONTENT)
        content["playerHandedness"] = hand
        g = tm.api_post(
            tok,
            "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate",
            {
                "gameType": tm.GAME_TYPE,
                "dateRanges": DATE_RANGES,
                "seasonNames": tm.SEASON_NAMES,
                "level": tm.LEVEL,
                "team": team,
                "players": [player],
                "reportContentConfig": content,
                "configData": tm.PITCHER_CONFIG,
            },
        )
        merged = tm.merge_charts(g["body"]) if g["status"] == 200 else {}
        rows = (merged.get("pitcherSessionStatsByPitchTypeChartData") or {}).get(
            "statsByPitchType"
        ) or []
        doc["hands"][hand] = {"http_status": g["status"], "statsByPitchType": rows}
        agg = aggregate_pitcher_hand(rows)
        if hand == "Left":
            out_l = agg
        else:
            out_r = agg
        if save:
            raw = DATA / "trackman" / "raw" / f"pitcher_{stem}_{hand.lower()}.json"
            raw.parent.mkdir(parents=True, exist_ok=True)
            raw.write_text(
                json.dumps({"player": player, "team": team, "generate": g}, indent=2) + "\n"
            )
        time.sleep(0.12)
    if save:
        hand_path = PIT_HAND / f"{stem}.json"
        hand_path.write_text(
            json.dumps(
                {
                    **doc,
                    "source": "dec8_strategy_trackman_hand_splits pitcherAggregated L/R",
                    "vs_LHH": {r["pitchType"]: r["pitches"] for r in doc["hands"].get("Left", {}).get("statsByPitchType", [])},
                    "vs_RHH": {r["pitchType"]: r["pitches"] for r in doc["hands"].get("Right", {}).get("statsByPitchType", [])},
                    "hands": {
                        h: {
                            "http_status": doc["hands"][h]["http_status"],
                            "statsByPitchType": [
                                {"pitchType": r["pitchType"], "pitches": r["pitches"]}
                                for r in doc["hands"][h]["statsByPitchType"]
                            ],
                        }
                        for h in doc["hands"]
                    },
                },
                indent=2,
            )
            + "\n"
        )
        # Both handedness for movement / pitchers/ aggregate file
        content = dict(tm.PITCHER_CONTENT)
        content["playerHandedness"] = "Both"
        g_both = tm.api_post(
            tok,
            "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate",
            {
                "gameType": tm.GAME_TYPE,
                "dateRanges": DATE_RANGES,
                "seasonNames": tm.SEASON_NAMES,
                "level": tm.LEVEL,
                "team": team,
                "players": [player],
                "reportContentConfig": content,
                "configData": tm.PITCHER_CONFIG,
            },
        )
        merged_both = tm.merge_charts(g_both["body"]) if g_both["status"] == 200 else {}
        rows_both = (merged_both.get("pitcherSessionStatsByPitchTypeChartData") or {}).get(
            "statsByPitchType"
        ) or []
        doc["hands"]["Both"] = {"http_status": g_both["status"], "statsByPitchType": rows_both}
        if g_both["status"] == 200 and merged_both:
            rep = tm.analyze_pitcher(player["name"], player["id"], team, merged_both, throws=None)
            rep["http_status"] = g_both["status"]
            (DATA / "trackman/pitchers" / f"{stem}.json").write_text(
                json.dumps(rep, indent=2) + "\n"
            )
            raw_b = DATA / "trackman/raw" / f"pitcher_{stem}.json"
            raw_b.write_text(
                json.dumps({"player": player, "team": team, "generate": g_both}, indent=2)
                + "\n"
            )
    return out_l, out_r, doc


def stats_api_platoon(pid: int, *, group: str) -> dict:
    if pid <= 0:
        return {}
    out = {}
    for code, key in (("vl", "vs_l"), ("vr", "vs_r")):
        url = (
            f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
            f"?stats=statSplits&group={group}&season=2025&sportId={SPORT_LBPRC}&sitCodes={code}"
        )
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=30) as r:
                d = json.load(r)
            time.sleep(0.1)
        except Exception:
            continue
        splits = (d.get("stats") or [{}])[0].get("splits") or []
        if not splits:
            continue
        st = splits[0].get("stat") or {}
        if group == "hitting":
            sample = int(st.get("plateAppearances") or 0)
            if sample < 15:
                continue
            go = int(st.get("groundOuts") or 0)
            ao = int(st.get("airOuts") or 0)
            out[key] = {
                "pa": sample,
                "sample": sample,
                "k": pct(int(st.get("strikeOuts") or 0), sample),
                "gb": pct(go, go + ao) if (go + ao) else None,
                "avg": float(st["avg"]) if st.get("avg") not in (None, "") else None,
                "ops": float(st["ops"]) if st.get("ops") not in (None, "") else None,
                "src": "Stats API LBPRC 2025 statSplits",
            }
        else:
            bf = int(st.get("battersFaced") or 0)
            if bf < 15:
                continue
            go = int(st.get("groundOuts") or 0)
            ao = int(st.get("airOuts") or 0)
            out[key] = {
                "bf": bf,
                "sample": bf,
                "k": pct(int(st.get("strikeOuts") or 0), bf),
                "gb": pct(go, go + ao) if (go + ao) else None,
                "bb": pct(int(st.get("baseOnBalls") or 0), bf),
                "avg": float(st["avg"]) if st.get("avg") not in (None, "") else None,
                "ops": float(st["ops"]) if st.get("ops") not in (None, "") else None,
                "src": "Stats API LBPRC 2025 statSplits",
            }
    return out


def tm_hands_distinct(vs_l: dict | None, vs_r: dict | None) -> bool:
    if not vs_l or not vs_r:
        return False
    return (vs_l.get("pitches") or vs_l.get("pa")) != (vs_r.get("pitches") or vs_r.get("pa"))


def card_from_synergy_hand_rows(rows: list[dict] | None) -> dict | None:
    if not rows:
        return None
    pa = sum(int(r.get("pa") or 0) for r in rows if r.get("pa") is not None)
    if pa < MIN_HITTER_PA:
        return None
    swings = sum(int(r.get("swings") or 0) for r in rows)
    whiffs = sum(int(r.get("whiffs") or 0) for r in rows)
    bip = sum(int(r.get("bip") or 0) for r in rows)
    gb_n = sum(int(r.get("gb") or 0) for r in rows)
    ab = sum(int(r.get("ab") or 0) for r in rows)
    h = sum(int(r.get("h") or 0) for r in rows)
    so = sum(int(r.get("so") or 0) for r in rows)
    if not so:
        so = sum(int(r.get("hr") or 0) for r in rows)  # thin rows
    ops_w = sum(float(r["ops"]) * int(r.get("pa") or 0) for r in rows if r.get("ops") is not None and r.get("pa"))
    return {
        "pa": pa,
        "sample": pa,
        "swings": swings,
        "k": pct(so, pa) if pa and so else None,
        "gb": pct(gb_n, bip) if bip else None,
        "wh": pct(whiffs, swings) if swings else None,
        "avg": round(h / ab, 3) if ab else None,
        "ops": round(ops_w / pa, 3) if pa and ops_w else None,
        "src": "Synergy LBPRC hand splits (advance)",
    }


def synergy_pitcher_hands_from_arsenal(arsenal: list[dict]) -> tuple[dict | None, dict | None]:
    """Pitch-weighted Synergy whiff by batter side when Trackman arm missing."""
    pits_l = pits_r = 0
    wh_l = wh_r = 0.0
    for row in arsenal or []:
        pl = int(row.get("pitches_l") or 0)
        pr = int(row.get("pitches_r") or 0)
        w = row.get("whiff")
        if w is None:
            continue
        w = float(w)
        pits_l += pl
        pits_r += pr
        wh_l += pl * w
        wh_r += pr * w
    if pits_l < MIN_PITCHER_PITCHES and pits_r < MIN_PITCHER_PITCHES:
        return None, None
    vs_l = None
    vs_r = None
    if pits_l >= MIN_PITCHER_PITCHES:
        vs_l = {
            "bf": pits_l,
            "sample": pits_l,
            "pitches": pits_l,
            "swings": pits_l,
            "wh": round(wh_l / pits_l, 1),
            "src": "Synergy LBPRC arsenal vs LHH",
        }
    if pits_r >= MIN_PITCHER_PITCHES:
        vs_r = {
            "bf": pits_r,
            "sample": pits_r,
            "pitches": pits_r,
            "swings": pits_r,
            "wh": round(wh_r / pits_r, 1),
            "src": "Synergy LBPRC arsenal vs RHH",
        }
    return vs_l, vs_r


def merge_split(tm_part: dict | None, api_part: dict | None) -> dict | None:
    base = {}
    if api_part:
        base.update(api_part)
    if tm_part:
        for k, v in tm_part.items():
            if v is not None and k != "src":
                base[k] = v
        base["tm"] = True
        base["src"] = tm_part.get("src") or base.get("src")
    return base or None


# ---- Yokogawa wire (dec7_may_trackman_wire pattern) ----
CODE = {
    "FourSeam": "FF",
    "Fastball": "FF",
    "Sinker": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Sweeper": "ST",
    "Curveball": "CU",
    "Changeup": "CH",
    "Splitter": "FS",
}
_FB = {"FourSeam", "Sinker", "Fastball", "TwoSeam", "2-Seam"}
LABEL = {"FF": "4-Seam", "SI": "Sinker", "FC": "Cutter", "SL": "Slider", "ST": "Sweeper", "CU": "Curveball", "CH": "Changeup", "FS": "Splitter"}


def kcode(pt: str) -> str:
    if pt in _FB:
        return "SI" if pt in ("Sinker", "TwoSeam", "2-Seam") else "FF"
    return CODE.get(pt, pt)


def merge_stat_rows(rows: list[dict]) -> list[dict]:
    buckets: dict[str, list[dict]] = {}
    for x in rows:
        buckets.setdefault(kcode(x["pitchType"]), []).append(x)
    out = []
    tot = sum(int(r.get("pitches") or 0) for r in rows)
    for code in sorted(buckets, key=lambda c: -sum(int(r.get("pitches") or 0) for r in buckets[c])):
        grp = buckets[code]
        n = sum(int(r.get("pitches") or 0) for r in grp)

        def wavg(key):
            pairs = [(int(r["pitches"]), r[key]) for r in grp if r.get(key) is not None]
            if not pairs:
                return None
            t = sum(p for p, _ in pairs)
            return sum(p * v for p, v in pairs) / t

        out.append(
            {
                "type": code,
                "name": LABEL.get(code, code),
                "pitches": n,
                "usage": round(100.0 * n / tot, 1) if tot else None,
                "velo": round(wavg("velocity") or 0, 1) if wavg("velocity") is not None else None,
                "spin": round(wavg("spinRate") or 0) if wavg("spinRate") is not None else None,
                "ivb": round(wavg("inducedVerticalBreak") or 0, 2)
                if wavg("inducedVerticalBreak") is not None
                else None,
                "hb_pitcher": round(wavg("horizontalBreak") or 0, 2)
                if wavg("horizontalBreak") is not None
                else None,
                "whiff": round(wavg("whiffPercent") or 0, 1) if wavg("whiffPercent") is not None else None,
            }
        )
    return out


def apply_tm_arsenal(ars_row: dict, rows: list[dict], source: str) -> None:
    tm_types = merge_stat_rows(rows)
    if not tm_types:
        return
    by = {str(a.get("type") or "").upper(): a for a in ars_row.get("arsenal") or []}
    for t in tm_types:
        code = t["type"]
        if code not in by:
            entry = deepcopy(t)
            hb = entry.get("hb_pitcher")
            if hb is not None:
                entry["hb_hitter"] = -float(hb)
            ars_row.setdefault("arsenal", []).append(entry)
            continue
        cur = by[code]
        for fld, val in (
            ("velo", t.get("velo")),
            ("spin", t.get("spin")),
            ("ivb", t.get("ivb")),
            ("hb_pitcher", t.get("hb_pitcher")),
            ("whiff", t.get("whiff")),
            ("usage", t.get("usage")),
            ("pitches", t.get("pitches")),
        ):
            if val is None:
                continue
            if cur.get(fld) in (None, ""):
                cur[fld] = val
        if cur.get("hb_pitcher") is not None and cur.get("hb_hitter") in (None, ""):
            cur["hb_hitter"] = -float(cur["hb_pitcher"])
    ars_row["movement_source"] = source
    ars_row["trackman_lbprc_source"] = source


def wire_yokogawa(hand_doc: dict) -> dict:
    yoko_id = -173172553
    rows_both = (hand_doc.get("hands") or {}).get("Both")
    if not rows_both:
        left = (hand_doc.get("hands") or {}).get("Left", {}).get("statsByPitchType") or []
        right = (hand_doc.get("hands") or {}).get("Right", {}).get("statsByPitchType") or []
        # pool L+R for movement if Both missing
        pool = left + right
    else:
        pool = rows_both.get("statsByPitchType") or []
    if not pool:
        left = (hand_doc.get("hands") or {}).get("Left", {}).get("statsByPitchType") or []
        right = (hand_doc.get("hands") or {}).get("Right", {}).get("statsByPitchType") or []
        pool = left + right
    source = "Trackman LBPRC 2026-27 pitcherAggregated (dec8 Yokogawa)"
    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    ar = next(
        (
            p
            for p in ars.get("pitchers") or []
            if int(p.get("player_id") or p.get("mlb_id") or 0) == yoko_id
        ),
        None,
    )
    ad = next(
        (p for p in adv.get("pitchers") or [] if int(p.get("mlb_id") or 0) == yoko_id),
        None,
    )
    if not ar or not ad:
        return {"error": "arsenal/advance row missing"}
    apply_tm_arsenal(ar, pool, source)
    # platoon from hand pitch counts
    from collections import defaultdict

    def _mix(stats):
        counts: dict[str, int] = defaultdict(int)
        for r in stats or []:
            c = kcode(r["pitchType"])
            counts[c] += int(r.get("pitches") or 0)
        n = sum(counts.values())
        if not n:
            return []
        return [
            {"type": c, "pitches": p, "usage": round(100.0 * p / n, 1)}
            for c, p in sorted(counts.items(), key=lambda kv: -kv[1])
        ]

    l_rows = (hand_doc.get("hands") or {}).get("Left", {}).get("statsByPitchType") or []
    r_rows = (hand_doc.get("hands") or {}).get("Right", {}).get("statsByPitchType") or []
    mix_l = _mix(l_rows)
    mix_r = _mix(r_rows)
    if mix_l:
        ar.setdefault("platoon", {})["vs_LHB"] = mix_l
        ad.setdefault("platoon", {})["vs_LHB"] = mix_l
    if mix_r:
        ar.setdefault("platoon", {})["vs_RHB"] = mix_r
        ad.setdefault("platoon", {})["vs_RHB"] = mix_r
    n_l = sum(int(r.get("pitches") or 0) for r in l_rows)
    n_r = sum(int(r.get("pitches") or 0) for r in r_rows)
    track_src = "Trackman LBPRC 2026 pitcherAggregated playerHandedness Left/Right"
    ar["trackman_usage"] = {
        "source": track_src,
        "n_vs_LHH": n_l,
        "n_vs_RHH": n_r,
        "vs_LHB": mix_l,
        "vs_RHB": mix_r,
        "hand_used": {"vs_LHB": bool(mix_l), "vs_RHB": bool(mix_r)},
    }
    ad["trackman_usage"] = dict(ar["trackman_usage"])
    sync_arsenal_into_advance(ar, ad)
    ars["updated"] = now()
    adv["updated"] = now()
    (DATA / "pregame_pitcher_arsenals.json").write_text(json.dumps(ars, indent=2) + "\n")
    (DATA / "advance_opposing_pitchers.json").write_text(json.dumps(adv, indent=2) + "\n")
    one = ligapr.build_pitcher_one_page()
    one["updated"] = now()
    (DATA / "pitcher_one_page.json").write_text(json.dumps(one, indent=2) + "\n")
    return {"n_l": n_l, "n_r": n_r, "mix_l": mix_l, "mix_r": mix_r}


def hitter_adv_by_name() -> dict[tuple[str, str], dict]:
    adv = load("advance_opposing_hitters.json")
    out = {}
    for h in adv.get("hitters") or []:
        out[(str(h.get("team") or "").upper(), ligapr.norm_name(h.get("name") or ""))] = h
    return out


def garcia_pbp_card_splits() -> tuple[dict | None, dict | None]:
    """Anthony Garcia: Trackman PBP true vs LHP/RHP (aggregated API filter is broken)."""
    try:
        import dec5_wire_garcia_anthony_trackman_advance as gwire  # noqa: WPS433
    except Exception:
        return None, None
    if not gwire.PBP.exists():
        return None, None
    pbp = gwire.enrich_pbp()

    def pool(side: str) -> dict | None:
        rows = gwire.aggregate_pitch_rows([r for r in pbp if r.get("p_throws") == side])
        if not rows:
            return None
        pitches = sum(int(r.get("pitches") or 0) for r in rows)
        swings = sum(int(r.get("swings") or 0) for r in rows)
        whiffs = sum(int(r.get("whiffs") or 0) for r in rows)
        bip = sum(int(r.get("bip") or 0) for r in rows)
        gb_n = sum(int(r.get("gb") or 0) for r in rows)
        if pitches < MIN_HITTER_PA:
            return None
        return {
            "sample": pitches,
            "pitches": pitches,
            "swings": swings,
            "wh": pct(whiffs, swings) if swings else None,
            "gb": pct(gb_n, bip) if bip else None,
            "tm": True,
            "src": "Trackman LBPRC PBP vs LHP" if side == "L" else "Trackman LBPRC PBP vs RHP",
        }

    return pool("L"), pool("R")


def repair_card_from_cache(card: dict, targets: list[dict], report: dict) -> None:
    """Re-apply GB math, Synergy hitter hands when TM filter duplicated, Yokogawa arsenal."""
    adv_h = hitter_adv_by_name()
    ars_rows = (load("pregame_pitcher_arsenals.json").get("pitchers") or [])
    ars_by_id = {
        int(r.get("player_id") or r.get("mlb_id") or 0): r for r in ars_rows if r.get("player_id") or r.get("mlb_id")
    }
    by_id = {int(p["id"]): p for p in card.get("players") or []}

    for t in targets:
        player = by_id.get(t["id"])
        if not player:
            continue
        if t["role"] == "H" and player.get("hitter"):
            h = player["hitter"]
            if ligapr.norm_name(t["name"]) == ligapr.norm_name("Anthony Garcia"):
                gl, gr = garcia_pbp_card_splits()
                if gl:
                    h["vs_l"] = gl
                    if gl.get("wh") is not None:
                        h["wh_l"] = gl["wh"]
                if gr:
                    h["vs_r"] = gr
                    if gr.get("wh") is not None:
                        h["wh_r"] = gr["wh"]
                if gl or gr:
                    report.setdefault("garcia_pbp", True)
            vs_l, vs_r = h.get("vs_l"), h.get("vs_r")
            if vs_l and vs_l.get("gb") and float(vs_l["gb"]) > 100:
                for side in (vs_l, vs_r):
                    if not side:
                        continue
                    p = side.get("pitches") or 0
                    if p:
                        side["gb"] = round(float(side["gb"]) / 100.0, 1) if float(side["gb"]) > 100 else side["gb"]
            adv = adv_h.get((t["team"], ligapr.norm_name(t["name"])))
            if adv and (not tm_hands_distinct(vs_l, vs_r)):
                syn_l = card_from_synergy_hand_rows(adv.get("vs_l_by_pitch_type"))
                syn_r = card_from_synergy_hand_rows(adv.get("vs_r_by_pitch_type"))
                if syn_l:
                    h["vs_l"] = syn_l
                    if syn_l.get("wh") is not None:
                        h["wh_l"], h["wh_l_pa"] = syn_l["wh"], syn_l.get("pa")
                if syn_r:
                    h["vs_r"] = syn_r
                    if syn_r.get("wh") is not None:
                        h["wh_r"], h["wh_r_pa"] = syn_r["wh"], syn_r.get("pa")
                if syn_l or syn_r:
                    report.setdefault("synergy_hitter_fallback", []).append(t["name"])
        if t["role"] == "P" and player.get("pitcher"):
            pit = player["pitcher"]
            if ligapr.norm_name(t["name"]) == ligapr.norm_name("Kai Yokogawa"):
                ar = ars_by_id.get(t["id"])
                if ar:
                    vl, vr = synergy_pitcher_hands_from_arsenal(ar.get("arsenal") or [])
                    if vl:
                        pit["vs_l"] = vl
                    if vr:
                        pit["vs_r"] = vr
                    pit["hand_split"] = bool(vl and vr)
                    report["yokogawa"] = {
                        "source": "Synergy arsenal hand pitches (no Trackman lookup)",
                        "trackman_found": False,
                        "pitches": {"L": (vl or {}).get("pitches"), "R": (vr or {}).get("pitches")},
                        "evidence": "runs/dec8_yokogawa_trackman_probe.json",
                    }
            # fix pitcher k on thin so+bb
            for side in (pit.get("vs_l"), pit.get("vs_r")):
                if not side:
                    continue
                if side.get("k") == 100.0 and (side.get("pitches") or 0) > (side.get("bf") or 0):
                    side.pop("k", None)


def main() -> None:
    repair_only = "--repair-only" in sys.argv
    tm = tm_module()
    tok = ensure_token(tm) if not repair_only else None
    targets = strategy_targets()
    card = load("pregame_card_stats.json")
    by_id = {int(p["id"]): p for p in card.get("players") or []}

    report = {
        "updated": now(),
        "filled_hitters": [],
        "filled_pitchers": [],
        "null_hitters": [],
        "null_pitchers": [],
        "yokogawa": {},
        "pulled": [],
    }

    if repair_only:
        repair_card_from_cache(card, targets, report)
        card["generated"] = now()
        dump("pregame_card_stats.json", card)
        REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n")
        print("repair-only done", json.dumps(report, indent=2))
        return

    for t in targets:
        pid = t["id"]
        player = by_id.get(pid)
        if not player:
            report.setdefault("missing_card", []).append(t["name"])
            continue
        if t["role"] == "H" and player.get("hitter"):
            h = player["hitter"]
            vs_l_path, vs_r_path = batter_hand_paths(t["name"])
            vs_l = load_batter_hand(vs_l_path)
            vs_r = load_batter_hand(vs_r_path)
            need_bat = vs_l is None or vs_r is None
            if need_bat:
                pl, pr = pull_batter_hands(tok, tm, t["name"], t["team"])
                report["pulled"].append(f"batter {t['name']}")
                vs_l = vs_l or pl
                vs_r = vs_r or pr
            api = stats_api_platoon(pid, group="hitting") if pid > 0 else {}
            merged_l = merge_split(vs_l, api.get("vs_l"))
            merged_r = merge_split(vs_r, api.get("vs_r"))
            if merged_l:
                h["vs_l"] = merged_l
                if merged_l.get("wh") is not None:
                    h["wh_l"] = merged_l["wh"]
                    h["wh_l_pa"] = merged_l.get("pa")
            else:
                h.pop("vs_l", None)
            if merged_r:
                h["vs_r"] = merged_r
                if merged_r.get("wh") is not None:
                    h["wh_r"] = merged_r["wh"]
                    h["wh_r_pa"] = merged_r.get("pa")
            else:
                h.pop("vs_r", None)
            h["tm_hand_split"] = bool(merged_l or merged_r)
            tag = f"{t['team']} {t['name']}"
            if merged_l and merged_r:
                report["filled_hitters"].append(tag)
            else:
                report["null_hitters"].append(tag)
            print("H", t["name"], "L", merged_l, "R", merged_r)

        elif t["role"] == "P" and player.get("pitcher"):
            pit = player["pitcher"]
            vs_l = vs_r = None
            hand_doc = {}
            # try existing pitchers_hand with only counts -> re-pull if thin
            vs_l, vs_r, hand_doc = pull_pitcher_hands(tok, tm, t["name"], t["team"])
            if t["name"]:
                report["pulled"].append(f"pitcher {t['name']}")
            api = stats_api_platoon(pid, group="pitching") if pid > 0 else {}
            merged_l = merge_split(vs_l, api.get("vs_l"))
            merged_r = merge_split(vs_r, api.get("vs_r"))
            if merged_l:
                pit["vs_l"] = merged_l
                if merged_l.get("wh") is not None:
                    pit["wh_l"] = merged_l["wh"]
            else:
                pit.pop("vs_l", None)
            if merged_r:
                pit["vs_r"] = merged_r
                if merged_r.get("wh") is not None:
                    pit["wh_r"] = merged_r["wh"]
            else:
                pit.pop("vs_r", None)
            pit["hand_split"] = bool(merged_l and merged_r and (merged_l.get("tm") or merged_r.get("tm")))
            if merged_l or merged_r:
                pit["hand_split"] = bool(merged_l and merged_r) or bool(
                    (merged_l or merged_r).get("tm")
                )
            tag = f"{t['team']} {t['name']}"
            if merged_l or merged_r:
                report["filled_pitchers"].append(
                    {
                        "name": tag,
                        "vs_l_p": (merged_l or {}).get("pitches"),
                        "vs_r_p": (merged_r or {}).get("pitches"),
                        "vs_l_wh": (merged_l or {}).get("wh"),
                        "vs_r_wh": (merged_r or {}).get("wh"),
                    }
                )
            else:
                report["null_pitchers"].append(tag)
            if ligapr.norm_name(t["name"]) == ligapr.norm_name("Kai Yokogawa") and hand_doc.get("hands"):
                report["yokogawa"] = wire_yokogawa(hand_doc)
                report["yokogawa"]["pitches"] = {
                    "L": sum(
                        int(r.get("pitches") or 0)
                        for r in (hand_doc.get("hands") or {})
                        .get("Left", {})
                        .get("statsByPitchType", [])
                    ),
                    "R": sum(
                        int(r.get("pitches") or 0)
                        for r in (hand_doc.get("hands") or {})
                        .get("Right", {})
                        .get("statsByPitchType", [])
                    ),
                }
            print("P", t["name"], "L", merged_l, "R", merged_r)

    repair_card_from_cache(card, targets, report)
    card["generated"] = now()
    card.setdefault("meta", {})["dec8_trackman_hand_splits"] = {
        "ran": card["generated"],
        "filled_hitters": report["filled_hitters"],
        "filled_pitchers": report["filled_pitchers"],
        "null_hitters": report["null_hitters"],
        "null_pitchers": report["null_pitchers"],
    }
    dump("pregame_card_stats.json", card)
    asset = bump_asset_v()
    report["ASSET_V"] = asset
    REPORT_PATH.write_text(json.dumps(report, indent=2) + "\n")
    print("ASSET_V", asset)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()