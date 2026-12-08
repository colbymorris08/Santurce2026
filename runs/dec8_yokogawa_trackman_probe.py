#!/usr/bin/env python3
"""Exhaustive Trackman LBPRC search for Kai Yokogawa (any team / spelling / date window)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import importlib.util
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

OUT = ROOT / "runs" / "dec8_yokogawa_trackman_probe.json"
DATA = ROOT / "data"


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
        {
            "dateRanges": [{"utcDateFrom": "2025-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}],
            "levelId": tm.LEVEL["id"],
            "gameType": "All",
        },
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
    subprocess.check_call([sys.executable, str(ROOT / "runs/dec1_trackman_login_token.py")], env=env, cwd=str(ROOT))
    return read_token()


DATE_WINDOWS = {
    "winter_2026_27": [{"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}],
    "calendar_2026": [{"utcDateFrom": "2026-01-01T00:00:00", "utcDateTo": "2026-12-31T00:00:00"}],
    "winter_2025_26": [{"utcDateFrom": "2025-10-01T00:00:00", "utcDateTo": "2026-03-31T00:00:00"}],
    "broad_2025_27": [{"utcDateFrom": "2025-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}],
}

NEEDLES = re.compile(
    r"yoko|yokog|yokag|yokogawa|yokagawa|yokogawa|kai\b|横川|横河",
    re.I,
)


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def is_yoko_candidate(name: str) -> bool:
    n = name or ""
    if NEEDLES.search(n):
        return True
    nn = norm(n)
    if "yoko" in nn or "yokag" in nn or nn in {"kai", "kaikai"}:
        return True
    # last-name-ish fragments
    parts = re.split(r"[\s,]+", n)
    for p in parts:
        if norm(p) in {"yoko", "yokogawa", "yokagawa", "yokogawa", "yokogawa"}:
            return True
    return False


def main() -> None:
    tm = tm_module()
    tok = ensure_token(tm)
    report: dict = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "windows": {},
        "local_index_ponce": [],
        "candidates": [],
        "pulled": None,
    }

    # local INDEX evidence
    idx = json.loads((DATA / "trackman" / "INDEX.json").read_text())
    for r in idx.get("pitchers") or []:
        team = (r.get("team") or "")
        if "ponce" in team.lower() or "leones" in team.lower():
            report["local_index_ponce"].append(
                {"name": r.get("name"), "id": r.get("id"), "located": r.get("located")}
            )
        if is_yoko_candidate(r.get("name") or ""):
            report["candidates"].append({"where": "INDEX", **r})

    for wname, dates in DATE_WINDOWS.items():
        print(f"=== window {wname} ===", flush=True)
        wrep: dict = {"teams": [], "pitchers": [], "matches": []}
        teams = tm.api_post(
            tok,
            "/api/v1/Lookup/pitcher/teams",
            {"dateRanges": dates, "levelId": tm.LEVEL["id"], "gameType": "All"},
        )
        wrep["teams_http"] = teams["status"]
        if teams["status"] != 200:
            wrep["teams_body"] = str(teams.get("body"))[:500]
            report["windows"][wname] = wrep
            continue
        for team in teams["body"]:
            wrep["teams"].append({"id": team.get("id"), "name": team.get("name")})
            pr = tm.api_post(
                tok,
                "/api/v1/Lookup/pitchers",
                {"dateRanges": dates, "levelId": tm.LEVEL["id"], "teamId": team["id"]},
            )
            time.sleep(0.08)
            if pr["status"] != 200:
                wrep["pitchers"].append({"team": team.get("name"), "http": pr["status"]})
                continue
            for p in pr["body"]:
                entry = {
                    "team": team.get("name"),
                    "name": p.get("name"),
                    "id": p.get("id"),
                    "throws": p.get("throws") or p.get("pitchHand") or p.get("handedness"),
                }
                wrep["pitchers"].append(entry)
                if is_yoko_candidate(p.get("name") or ""):
                    wrep["matches"].append(entry)
                    print("MATCH", entry, flush=True)
        # also dump every Ponce name for this window
        wrep["ponce_names"] = sorted(
            e["name"] for e in wrep["pitchers"] if "ponce" in (e.get("team") or "").lower()
        )
        # fuzzy: last-name edit distance-ish for yokogawa
        target = "yokogawa"
        for e in wrep["pitchers"]:
            last = norm((e["name"] or "").split(",")[0] if "," in (e["name"] or "") else (e["name"] or "").split()[-1])
            # share prefix / contains
            if last and (target[:4] in last or last[:4] in target or "kai" == norm(e["name"].split(",")[-1] if "," in e["name"] else "")):
                if e not in wrep["matches"]:
                    # only keep Japanese-looking / close
                    if any(x in last for x in ("yoko", "kawa", "gawa", "matsu", "yama", "uchi", "kei", "kyo")) or "kai" in norm(e["name"]):
                        wrep.setdefault("near", []).append(e)
        report["windows"][wname] = {
            "teams_http": wrep["teams_http"],
            "n_teams": len(wrep["teams"]),
            "n_pitchers": len(wrep["pitchers"]),
            "matches": wrep["matches"],
            "near": wrep.get("near", []),
            "ponce_names": wrep["ponce_names"],
            "all_names": sorted({e["name"] for e in wrep["pitchers"]}),
        }

    # If any match, pull Both/Left/Right aggregated
    match = None
    for wname, w in report["windows"].items():
        if w.get("matches"):
            match = (wname, w["matches"][0])
            break
    if match:
        wname, player_meta = match
        dates = DATE_WINDOWS[wname]
        # re-fetch team object
        teams = tm.api_post(
            tok,
            "/api/v1/Lookup/pitcher/teams",
            {"dateRanges": dates, "levelId": tm.LEVEL["id"], "gameType": "All"},
        )
        team = next(t for t in teams["body"] if t["name"] == player_meta["team"])
        pr = tm.api_post(
            tok,
            "/api/v1/Lookup/pitchers",
            {"dateRanges": dates, "levelId": tm.LEVEL["id"], "teamId": team["id"]},
        )
        player = next(p for p in pr["body"] if p["id"] == player_meta["id"])
        hands = {}
        for hand in ("Both", "Left", "Right"):
            content = dict(tm.PITCHER_CONTENT)
            content["playerHandedness"] = hand
            g = tm.api_post(
                tok,
                "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate",
                {
                    "gameType": tm.GAME_TYPE,
                    "dateRanges": dates,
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
            hands[hand] = {
                "http": g["status"],
                "n_pitches": sum(int(r.get("pitches") or 0) for r in rows),
                "types": [
                    {
                        "pitchType": r.get("pitchType"),
                        "pitches": r.get("pitches"),
                        "whiffPercent": r.get("whiffPercent"),
                        "groundBallPercent": r.get("groundBallPercent"),
                        "velocity": r.get("velocity"),
                        "spinRate": r.get("spinRate"),
                        "inducedVerticalBreak": r.get("inducedVerticalBreak"),
                        "horizontalBreak": r.get("horizontalBreak"),
                    }
                    for r in rows
                ],
            }
            time.sleep(0.12)
        report["pulled"] = {
            "window": wname,
            "player": player,
            "team": team,
            "hands": hands,
        }
        # persist raw for wiring
        raw_dir = DATA / "trackman" / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "pitcher_yokogawa_probe.json").write_text(json.dumps(report["pulled"], indent=2) + "\n")

    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print("wrote", OUT)
    print("matches by window:")
    for wname, w in report["windows"].items():
        print(wname, "matches", w.get("matches"), "near", w.get("near"), "n_pitchers", w.get("n_pitchers"))


if __name__ == "__main__":
    main()
