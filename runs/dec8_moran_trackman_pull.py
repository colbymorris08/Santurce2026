#!/usr/bin/env python3
"""Pull Brian Moran (Cangrejeros de Santurce) LBPRC 2026-27 Trackman game-by-game.

Season window: 2026-10-01 → 2027-03-31 (current winter only; excludes prior winter
Jan–Mar 2026 spill). Casing-aware ID lookup (Moran/moran variants).

Writes:
  data/trackman/moran/brian_moran_outings.json   — pitch-level + per-game aggregates
  data/trackman/moran/brian_moran_hands.json     — Both / LHH / RHH season aggregates
  data/trackman/raw/pbp_moran/*.json             — raw single-session generates
  data/trackman/raw/pitcher_*_moran_brian.json   — raw aggregated generate
  data/trackman/pitchers/cangrejeros_de_santurce_moran_brian.json (+ .md)
  data/trackman/pitchers_hand/cangrejeros_de_santurce_moran_brian.json
  runs/dec8_moran_trackman_report.json           — game-by-game summary (no invented stats)
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

DATA = ROOT / "data" / "trackman"
MORAN_DIR = DATA / "moran"
RAW_PBP = DATA / "raw" / "pbp_moran"
RAW_DIR = DATA / "raw"
PITCHERS_DIR = DATA / "pitchers"
HAND_DIR = DATA / "pitchers_hand"
REPORT_OUT = ROOT / "runs" / "dec8_moran_trackman_report.json"

# Current LBPRC winter only (do not include prior winter calendar-2026 Q1).
DATE_RANGES = [
    {"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}
]
SEASON_NAMES = ["2026"]

NAME_VARIANTS = (
    "moran, brian",
    "brian moran",
    "moran,brian",
    "moran brian",
)


def load_mod(path: Path, name: str):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


tm_agg = load_mod(ROOT / "runs" / "nov23_trackman_reports_pull.py", "tm_agg")
tm_pbp = load_mod(ROOT / "runs" / "nov23_trackman_pbp_pull.py", "tm_pbp")

LEVEL = tm_agg.LEVEL
GAME_TYPE = tm_agg.GAME_TYPE
SAN_TEAM = tm_pbp.TEAM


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


def ensure_token() -> str:
    tok = read_token()
    probe = tm_agg.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": DATE_RANGES, "levelId": LEVEL["id"], "gameType": "All"},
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
        [sys.executable, str(ROOT / "runs/dec1_trackman_login_token.py")], env=env, cwd=str(ROOT)
    )
    return read_token()


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def is_brian_moran(name: str) -> bool:
    n = (name or "").strip().lower()
    nn = norm_name(n)
    if nn in {"brianmoran", "moranbrian"}:
        return True
    if "moran" not in n:
        return False
    # exclude Jovani Moran
    if "jovani" in n or "jovanny" in n:
        return False
    if "brian" in n:
        return True
    # "Moran, B" / trailing first initial
    if re.search(r",\s*b\.?\s*$", n) or re.search(r"^b\.?\s+moran", n):
        return True
    return False


def find_moran(tok: str) -> tuple[dict, dict, list[dict]]:
    """Return (player, team, all_candidate_hits). Prefer Santurce."""
    teams = tm_agg.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": DATE_RANGES, "levelId": LEVEL["id"], "gameType": "All"},
    )
    if teams["status"] != 200:
        raise SystemExit(f"teams lookup failed: {teams['status']} {str(teams.get('body'))[:300]}")
    hits: list[dict] = []
    for team in teams["body"] or []:
        pr = tm_agg.api_post(
            tok,
            "/api/v1/Lookup/pitchers",
            {"dateRanges": DATE_RANGES, "levelId": LEVEL["id"], "teamId": team["id"]},
        )
        time.sleep(0.06)
        if pr["status"] != 200:
            continue
        for p in pr["body"] or []:
            name = p.get("name") or ""
            entry = {
                "team": team.get("name"),
                "team_id": team.get("id"),
                "name": name,
                "id": p.get("id"),
                "throws": p.get("throws") or p.get("pitchHand") or p.get("handedness"),
                "raw": p,
                "team_obj": team,
            }
            # casing / variant scan: any Moran + brian-like, plus exact variant list
            nl = name.lower().replace(" ", "")
            if is_brian_moran(name) or any(v.replace(" ", "") in nl or nl in v.replace(" ", "") for v in NAME_VARIANTS):
                hits.append(entry)
            elif "moran" in name.lower():
                hits.append({**entry, "near_miss": True})
    exact = [h for h in hits if not h.get("near_miss") and is_brian_moran(h["name"])]
    if not exact:
        # also try lowercase-only scan of all near names
        exact = [h for h in hits if norm_name(h["name"]) in {"brianmoran", "moranbrian"}]
    if not exact:
        raise SystemExit(
            "Brian Moran not found in Trackman pitcher lookup. "
            f"Moran-like: {[{k: h[k] for k in ('name','id','team') if k in h} for h in hits]}"
        )
    # Prefer Santurce
    exact.sort(key=lambda h: (0 if "santurce" in (h.get("team") or "").lower() else 1, h["name"]))
    best = exact[0]
    return best["raw"], best["team_obj"], hits


def opponent_from_game(game: str, team_name: str = "Cangrejeros de Santurce") -> str | None:
    g = game or ""
    parts = re.split(r"\s+vs\.?\s+", g, flags=re.I)
    if len(parts) != 2:
        return g or None
    a, b = parts[0].strip(), parts[1].strip()
    tn = (team_name or "").lower()
    if tn in a.lower():
        return b
    if tn in b.lower():
        return a
    # either side mentions Santurce short
    if "santurce" in a.lower():
        return b
    if "santurce" in b.lower():
        return a
    return g


def summarize_types(rows: list[dict]) -> list[dict]:
    c = Counter(r.get("pitchType") or "Undefined" for r in rows)
    n = sum(c.values()) or 1
    return [
        {"pitchType": t, "n": c[t], "usage_pct": round(100 * c[t] / n, 1)}
        for t in sorted(c, key=lambda x: -c[x])
    ]


def avg_by_type(rows: list[dict], key: str) -> dict[str, float]:
    buckets: dict[str, list[float]] = defaultdict(list)
    for r in rows:
        v = r.get(key)
        if v is None:
            continue
        try:
            buckets[r.get("pitchType") or "Undefined"].append(float(v))
        except (TypeError, ValueError):
            continue
    return {k: round(sum(vs) / len(vs), 1) for k, vs in buckets.items()}


def whiff_rate(rows: list[dict]) -> dict:
    swings = [
        r
        for r in rows
        if str(r.get("pitchCall") or "")
        in {
            "StrikeSwinging",
            "FoulBall",
            "Foul",
            "InPlay",
            "Whiff",
            "SwingMiss",
            "FoulTip",
        }
        or "Foul" in str(r.get("pitchCall") or "")
        or "Swing" in str(r.get("pitchCall") or "")
        or "InPlay" in str(r.get("pitchCall") or "")
    ]
    # Prefer explicit swinging-miss calls only for numerator
    whiffs = [
        r
        for r in rows
        if str(r.get("pitchCall") or "") in {"StrikeSwinging", "Whiff", "SwingMiss"}
    ]
    # Trackman whiff% usually = swinging misses / swings. Use pitchCall taxonomy present.
    swing_calls = {
        "StrikeSwinging",
        "FoulBall",
        "Foul",
        "FoulTip",
        "InPlay",
        "Whiff",
        "SwingMiss",
    }
    swings2 = [r for r in rows if str(r.get("pitchCall") or "") in swing_calls or str(r.get("pitchCall") or "").startswith("Foul")]
    n_whiff = len(whiffs)
    n_swing = len(swings2)
    return {
        "whiffs": n_whiff,
        "swings": n_swing,
        "whiff_pct": round(100.0 * n_whiff / n_swing, 1) if n_swing else None,
        "whiff_pitch_calls": dict(Counter(str(r.get("pitchCall")) for r in whiffs)),
    }


def gb_from_stats(stats_by_type: list[dict]) -> dict | None:
    """Use Trackman groundBallPercent when present on pitch-type rows; never invent."""
    rows = [r for r in (stats_by_type or []) if r.get("groundBallPercent") is not None]
    if not rows:
        return None
    # Weighted by pitches if available
    weighted = []
    for r in rows:
        n = int(r.get("pitches") or 0)
        if n <= 0:
            continue
        weighted.append((n, float(r["groundBallPercent"])))
    if not weighted:
        return {"by_type": {r.get("pitchType"): r.get("groundBallPercent") for r in rows}}
    tot_n = sum(n for n, _ in weighted)
    overall = round(sum(n * g for n, g in weighted) / tot_n, 1) if tot_n else None
    return {
        "overall_gb_pct_weighted": overall,
        "by_type": {r.get("pitchType"): r.get("groundBallPercent") for r in rows},
        "note": "from Trackman statsByPitchType.groundBallPercent weighted by pitches",
    }


def slim_stats_row(r: dict) -> dict:
    keys = (
        "pitchType",
        "pitches",
        "usage",
        "velocity",
        "spinRate",
        "inducedVerticalBreak",
        "horizontalBreak",
        "extension",
        "releaseHeight",
        "releaseSide",
        "inZonePercent",
        "whiffPercent",
        "chasePercent",
        "groundBallPercent",
        "strikeouts",
        "walks",
        "tilt",
    )
    return {k: r.get(k) for k in keys if k in r}


def pull_sessions(tok: str, player: dict, team: dict) -> dict:
    RAW_PBP.mkdir(parents=True, exist_ok=True)
    MORAN_DIR.mkdir(parents=True, exist_ok=True)

    layout = tm_pbp.api_get(tok, "/api/v1/Report/sessionReviewReport/pitcherSingleSession/org-layout")
    config_data = tm_pbp.enable_all_pbp_cols(layout.get("configData") or {})

    sessions = tm_pbp.api_post(
        tok,
        "/api/v1/Lookup/pitcher/sessions",
        {
            "dateRanges": DATE_RANGES,
            "levelId": LEVEL["id"],
            "teamId": team["id"],
            "pitcherId": player["id"],
        },
    )
    sess_list = sessions["body"] if sessions["status"] == 200 else []
    if not isinstance(sess_list, list):
        sess_list = []
    print(f"sessions http={sessions['status']} n={len(sess_list)}", flush=True)

    outings = []
    for raw_s in sorted(sess_list, key=lambda s: s.get("gameDate") or ""):
        session = {
            "id": raw_s["id"],
            "name": raw_s.get("game") or raw_s.get("name") or raw_s["id"],
            "gameDate": raw_s.get("gameDate"),
            "game": raw_s.get("game"),
        }
        payload = {
            "gameType": GAME_TYPE,
            "dateRanges": DATE_RANGES,
            "seasonNames": SEASON_NAMES,
            "level": LEVEL,
            "team": team,
            "players": [player],
            "sessions": [session],
            "reportContentConfig": tm_pbp.CONTENT,
            "configData": config_data,
        }
        g = tm_pbp.api_post(
            tok, "/api/v1/Report/sessionReviewReport/pitcherSingleSession/generate", payload
        )
        stem = (
            f"{tm_pbp.slug(player['name'])}_{str(session['gameDate'])[:10]}_"
            f"{tm_pbp.slug(session['name'])[:50]}"
        )
        (RAW_PBP / f"{stem}.json").write_text(
            json.dumps(
                {
                    "player": player,
                    "team": team,
                    "session": session,
                    "generate": {"status": g["status"], "body": g["body"]},
                },
                indent=2,
            )
            + "\n"
        )
        if g["status"] != 200:
            print(f"  FAIL {session.get('gameDate')} {session['name']}: {g['status']}", flush=True)
            outings.append(
                {
                    "date": str(session.get("gameDate") or "")[:10],
                    "game": session["name"],
                    "opponent": opponent_from_game(session["name"], team.get("name")),
                    "session_id": session["id"],
                    "n": 0,
                    "http_status": g["status"],
                    "rows": [],
                    "stats_by_type": [],
                    "velo_ranges": [],
                }
            )
            time.sleep(0.12)
            continue
        merged = tm_pbp.merge_charts(g.get("body"))
        rows_raw = (
            (merged.get("pitcherSingleSessionPitchByPitchStatsChartData") or {}).get(
                "pitchByPitchStats"
            )
            or []
        )
        by_pog = tm_pbp.location_by_pog(merged)
        joined = []
        for r in rows_raw:
            pog = r.get("pitchOfGame")
            loc = by_pog.get(int(pog)) if pog is not None else None
            joined.append(
                {
                    "pitcher": player["name"],
                    "session_id": session["id"],
                    "session_name": session["name"],
                    "game_date": session["gameDate"],
                    **r,
                    "x_in": (loc or {}).get("x_in"),
                    "y_in": (loc or {}).get("y_in"),
                }
            )
        stats_by_type = (
            (merged.get("pitcherSingleSessionStatsByPitchTypeChartData") or {}).get(
                "statsByPitchType"
            )
            or []
        )
        velo_ranges = (
            (merged.get("pitcherSingleSessionPitchTypeRangesChartData") or {}).get(
                "pitchTypeRanges"
            )
            or []
        )
        outing = {
            "date": str(session.get("gameDate") or "")[:10],
            "game": session["name"],
            "opponent": opponent_from_game(session["name"], team.get("name")),
            "session_id": session["id"],
            "n": len(joined),
            "http_status": 200,
            "pitch_types": summarize_types(joined),
            "calls": dict(Counter(r.get("pitchCall") for r in joined if r.get("pitchCall"))),
            "avg_velo_by_type": avg_by_type(joined, "velocity"),
            "avg_ivb_by_type": avg_by_type(joined, "inducedVerticalBreak"),
            "avg_hb_by_type": avg_by_type(joined, "horizontalBreak"),
            "avg_spin_by_type": avg_by_type(joined, "spinRate"),
            "whiff": whiff_rate(joined),
            "gb": gb_from_stats(stats_by_type),
            "stats_by_type": [slim_stats_row(r) for r in stats_by_type],
            "velo_ranges": velo_ranges,
            "rows": joined,
        }
        outings.append(outing)
        print(
            f"  {outing['date']} | {outing['opponent'] or outing['game'][:40]} | n={outing['n']}",
            flush=True,
        )
        time.sleep(0.15)

    pack = {
        "pitcher": player,
        "team": team,
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "date_ranges": DATE_RANGES,
        "season": "LBPRC 2026-27",
        "source": "trackman_reports pitcherSingleSession",
        "outings": outings,
    }
    (MORAN_DIR / "brian_moran_outings.json").write_text(json.dumps(pack, indent=2) + "\n")
    return pack


def pull_aggregated(tok: str, player: dict, team: dict) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    PITCHERS_DIR.mkdir(parents=True, exist_ok=True)
    HAND_DIR.mkdir(parents=True, exist_ok=True)
    MORAN_DIR.mkdir(parents=True, exist_ok=True)

    hands: dict = {}
    for hand in ("Both", "Left", "Right"):
        content = dict(tm_agg.PITCHER_CONTENT)
        content["playerHandedness"] = hand
        g = tm_agg.api_post(
            tok,
            "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate",
            {
                "gameType": GAME_TYPE,
                "dateRanges": DATE_RANGES,
                "seasonNames": SEASON_NAMES,
                "level": LEVEL,
                "team": team,
                "players": [player],
                "reportContentConfig": content,
                "configData": tm_agg.PITCHER_CONFIG,
            },
        )
        merged = tm_agg.merge_charts(g["body"]) if g["status"] == 200 else {}
        rows = (merged.get("pitcherSessionStatsByPitchTypeChartData") or {}).get(
            "statsByPitchType"
        ) or []
        ranges = (merged.get("pitcherSessionPitchTypeRangesChartData") or {}).get(
            "pitchTypeRanges"
        ) or []
        hands[hand] = {
            "http_status": g["status"],
            "statsByPitchType": rows,
            "velo_ranges": ranges,
            "n_pitches": sum(int(r.get("pitches") or 0) for r in rows),
        }
        if hand == "Both":
            (RAW_DIR / f"pitcher_{tm_agg.slug(team['name'])}_{tm_agg.slug(player['name'])}.json").write_text(
                json.dumps({"player": player, "team": team, "generate": g}, indent=2) + "\n"
            )
            report = tm_agg.analyze_pitcher(
                player["name"], player["id"], team, merged, throws="L"
            )
            report["http_status"] = g["status"]
            report["date_ranges"] = DATE_RANGES
            stem = f"{tm_agg.slug(team['name'])}_{tm_agg.slug(player['name'])}"
            (PITCHERS_DIR / f"{stem}.json").write_text(json.dumps(report, indent=2) + "\n")
            (PITCHERS_DIR / f"{stem}.md").write_text(tm_agg.md_for(report))
            hands["_both_report"] = {
                "located_pitches": report.get("located_pitches"),
                "headline": report.get("headline"),
                "path": f"data/trackman/pitchers/{stem}.json",
            }
        print(
            f"agg {hand}: http={g['status']} pitches={hands[hand]['n_pitches']} "
            f"types={[(r.get('pitchType'), r.get('pitches')) for r in rows]}",
            flush=True,
        )
        time.sleep(0.15)

    both_report_meta = hands.pop("_both_report", {})
    hands_doc = {
        "name": player["name"],
        "team": team["name"],
        "trackman_id": player["id"],
        "throws": "L",
        "season": "LBPRC 2026-27",
        "date_ranges": DATE_RANGES,
        "source": "trackman_reports_pitcherAggregated playerHandedness=Both/Left/Right",
        "hands": {k: hands[k] for k in ("Both", "Left", "Right")},
        "vs_LHH": {
            r["pitchType"]: int(r.get("pitches") or 0)
            for r in hands["Left"]["statsByPitchType"]
            if r.get("pitchType")
        },
        "vs_RHH": {
            r["pitchType"]: int(r.get("pitches") or 0)
            for r in hands["Right"]["statsByPitchType"]
            if r.get("pitchType")
        },
    }
    (MORAN_DIR / "brian_moran_hands.json").write_text(json.dumps(hands_doc, indent=2) + "\n")
    stem = f"{tm_agg.slug(team['name'])}_{tm_agg.slug(player['name'])}"
    hand_slim = {
        "name": player["name"],
        "team": team["name"],
        "trackman_id": player["id"],
        "date_ranges": DATE_RANGES,
        "hands": {
            "Left": {
                "http_status": hands["Left"]["http_status"],
                "statsByPitchType": [
                    slim_stats_row(r) for r in hands["Left"]["statsByPitchType"]
                ],
            },
            "Right": {
                "http_status": hands["Right"]["http_status"],
                "statsByPitchType": [
                    slim_stats_row(r) for r in hands["Right"]["statsByPitchType"]
                ],
            },
        },
        "source": "dec8_moran_trackman_pull pitcherAggregated L/R",
        "vs_LHH": hands_doc["vs_LHH"],
        "vs_RHH": hands_doc["vs_RHH"],
    }
    (HAND_DIR / f"{stem}.json").write_text(json.dumps(hand_slim, indent=2) + "\n")
    return {"hands": hands_doc, "both_meta": both_report_meta, "stem": stem}


def update_index(player: dict, team: dict, located: int, headline: str, stem: str) -> None:
    idx_path = DATA / "INDEX.json"
    idx = json.loads(idx_path.read_text()) if idx_path.exists() else {"pitchers": []}
    pitchers = idx.get("pitchers") or []
    entry = {
        "name": player["name"],
        "id": player["id"],
        "team": team["name"],
        "located": located,
        "headline": headline,
        "path": f"data/trackman/pitchers/{stem}.json",
    }
    replaced = False
    for i, p in enumerate(pitchers):
        if p.get("id") == player["id"] or (
            "moran" in (p.get("name") or "").lower()
            and "brian" in (p.get("name") or "").lower()
            and "santurce" in (p.get("team") or "").lower()
        ):
            pitchers[i] = entry
            replaced = True
            break
    if not replaced:
        pitchers.append(entry)
    idx["pitchers"] = pitchers
    idx["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    idx_path.write_text(json.dumps(idx, indent=2) + "\n")


def build_report(player: dict, team: dict, hits: list, pack: dict, agg: dict) -> dict:
    games = []
    for o in pack.get("outings") or []:
        games.append(
            {
                "date": o.get("date"),
                "opponent": o.get("opponent"),
                "game": o.get("game"),
                "session_id": o.get("session_id"),
                "pitches": o.get("n"),
                "http_status": o.get("http_status"),
                "pitch_types": o.get("pitch_types"),
                "whiff": o.get("whiff"),
                "gb": o.get("gb"),
                "avg_velo_by_type": o.get("avg_velo_by_type"),
                "avg_ivb_by_type": o.get("avg_ivb_by_type"),
                "avg_hb_by_type": o.get("avg_hb_by_type"),
                "avg_spin_by_type": o.get("avg_spin_by_type"),
                "stats_by_type": o.get("stats_by_type"),
                "calls": o.get("calls"),
            }
        )
    with_pitches = [g for g in games if (g.get("pitches") or 0) > 0]
    hands = agg["hands"]
    both_rows = hands["hands"]["Both"]["statsByPitchType"]
    report = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "player": {
            "name": player.get("name"),
            "trackman_id": player.get("id"),
            "team": team.get("name"),
            "team_id": team.get("id"),
            "throws": "L",
            "mlb_id": 572383,
        },
        "lookup_hits": [
            {k: h.get(k) for k in ("name", "id", "team", "throws", "near_miss")} for h in hits
        ],
        "date_ranges": DATE_RANGES,
        "season": "LBPRC 2026-27 (winter current; excludes prior-year Q1 2026)",
        "sessions_total": len(games),
        "sessions_with_pitches": len(with_pitches),
        "total_pitches": sum(g.get("pitches") or 0 for g in games),
        "games": games,
        "season_aggregate_both": {
            "n_pitches": hands["hands"]["Both"]["n_pitches"],
            "http_status": hands["hands"]["Both"]["http_status"],
            "by_type": [slim_stats_row(r) for r in both_rows],
        },
        "season_vs_LHH_n": sum(hands["vs_LHH"].values()),
        "season_vs_RHH_n": sum(hands["vs_RHH"].values()),
        "vs_LHH": hands["vs_LHH"],
        "vs_RHH": hands["vs_RHH"],
        "files": {
            "outings": "data/trackman/moran/brian_moran_outings.json",
            "hands": "data/trackman/moran/brian_moran_hands.json",
            "pitcher": agg["both_meta"].get("path"),
            "pitchers_hand": f"data/trackman/pitchers_hand/{agg['stem']}.json",
            "raw_pbp_dir": "data/trackman/raw/pbp_moran/",
            "report": "runs/dec8_moran_trackman_report.json",
        },
        "card_wiring": "skipped — dedicated report/export only (existing card uses Summer 2026 CAM; no ASSET_V bump)",
        "gaps": [],
    }
    if not with_pitches:
        report["gaps"].append("No Trackman sessions with pitch rows in window")
    zero = [g for g in games if (g.get("pitches") or 0) == 0]
    if zero:
        report["gaps"].append(
            f"{len(zero)} session lookup rows with n=0 pitches (often non-Santurce league sessions attached to pitcher id)"
        )
    missing_gb = [g["date"] for g in with_pitches if not g.get("gb")]
    if missing_gb:
        report["gaps"].append(
            f"groundBallPercent absent from single-session stats on dates: {missing_gb}"
        )
    return report


def main() -> None:
    tok = ensure_token()
    print("=== find Brian Moran ===", flush=True)
    player, team, hits = find_moran(tok)
    print(f"FOUND name={player.get('name')!r} id={player.get('id')} team={team.get('name')}", flush=True)
    for h in hits:
        print(
            f"  hit: {h.get('name')!r} id={h.get('id')} team={h.get('team')} near={h.get('near_miss')}",
            flush=True,
        )

    print("=== game-by-game sessions ===", flush=True)
    pack = pull_sessions(tok, player, team)

    print("=== season aggregates Both/L/R ===", flush=True)
    agg = pull_aggregated(tok, player, team)
    update_index(
        player,
        team,
        located=int((agg["both_meta"] or {}).get("located_pitches") or 0),
        headline=(agg["both_meta"] or {}).get("headline") or "",
        stem=agg["stem"],
    )

    report = build_report(player, team, hits, pack, agg)
    REPORT_OUT.write_text(json.dumps(report, indent=2) + "\n")
    print("wrote", REPORT_OUT, flush=True)
    print(
        json.dumps(
            {
                "trackman_id": player.get("id"),
                "name": player.get("name"),
                "total_pitches": report["total_pitches"],
                "games_with_pitches": [
                    (g["date"], g["opponent"], g["pitches"]) for g in report["games"] if g["pitches"]
                ],
                "gaps": report["gaps"],
            },
            indent=2,
        ),
        flush=True,
    )


if __name__ == "__main__":
    main()
