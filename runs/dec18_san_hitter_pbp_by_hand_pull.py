#!/usr/bin/env python3
"""Pull Trackman batterSingleSession PBP for Santurce active hitters, split by pitcher hand.

Each session is generated twice (playerHandedness Left / Right) so pitcher hand comes from
Trackman's own filter. Plate locations are joined from the PitchLocation chart by pitchOfGame.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs"))
import nov23_trackman_reports_pull as T  # noqa: E402

TEAM_NAME = "Cangrejeros de Santurce"
DR = [{"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}]
OUT = ROOT / "data" / "trackman" / "san_hitter_pbp_by_hand"
DATA = ROOT / "data"

NAMES = (
    "GameStats ContactPoint BattingStat_1 BattingStat_2 BattingStat_3 BattingStat_4 "
    "BattingStat_5 BattingStat_6 PitchLocation PitchByPitchStats"
).split()
SCFG: dict = {}
for i, n in enumerate(NAMES):
    bn, _, suf = n.partition("_")
    sx = f"_{suf}" if suf else ""
    SCFG[f"batterSingleSession{bn}ChartConfig{sx}"] = {
        "chartId": f"BatterSingleSession{bn}Chart{sx}",
        "chartDrawingInfo": {"width": 3, "height": 3, "position": {"x": 0, "y": i * 3}},
        "isHidden": False,
    }


def token() -> str:
    for line in (ROOT / ".env.trackman").read_text().splitlines():
        if line.startswith("TRACKMAN_REPORTS_TOKEN="):
            return line.split("=", 1)[1].strip()
    tok = os.environ.get("TRACKMAN_REPORTS_TOKEN", "").strip()
    if not tok:
        raise SystemExit("TRACKMAN_REPORTS_TOKEN missing")
    return tok


def norm(s: str) -> str:
    return re.sub(r"[^a-z]", "", (s or "").lower())


def active_hitters() -> list[dict]:
    gds = json.loads((DATA / "game_day_state.json").read_text())
    st = gds["strategy"]["teams"]["SAN"]
    card = json.loads((DATA / "pregame_card_stats.json").read_text())
    by_id = {int(p["id"]): p for p in card.get("players") or [] if p.get("id") is not None}
    out = []
    for slot in (st.get("lineup") or []) + (st.get("bench") or []):
        pid = int(slot["id"] if isinstance(slot, dict) else slot)
        p = by_id.get(pid) or {}
        out.append({"id": pid, "name": p.get("name") or str(pid), "bats": p.get("bats"),
                    "pos": slot.get("pos") if isinstance(slot, dict) else "",
                    "jersey": p.get("jersey") or p.get("number")})
    return out


def match_tm(name: str, tm_batters: list[dict]) -> dict | None:
    parts = name.split()
    if not parts:
        return None
    first, last = norm(parts[0]), norm(parts[-1])
    full = norm(name)
    for b in tm_batters:
        nm = b.get("name") or ""
        if "," in nm:
            l, f = [x.strip() for x in nm.split(",", 1)]
            if norm(l) == last and (norm(f).startswith(first[:3]) or first.startswith(norm(f)[:3])):
                return b
        elif norm(nm) == full:
            return b
    for b in tm_batters:
        nm = b.get("name") or ""
        l = nm.split(",", 1)[0] if "," in nm else nm.split()[-1]
        if norm(l) == last:
            return b
    return None


def loc_by_pog(merged: dict) -> dict[int, dict]:
    out: dict[int, dict] = {}
    for ds in (merged.get("batterSingleSessionPitchLocationChartData") or {}).get("datasets") or []:
        for pt in ds.get("points") or []:
            pog = pt.get("pitchOfGame")
            if pog is not None:
                out[int(pog)] = {"x_in": pt.get("x"), "y_in": pt.get("y"), "chart_type": ds.get("label")}
    return out


def gen_session(tok: str, team: dict, player: dict, sess: dict, hand: str) -> dict:
    payload = {
        "gameType": T.GAME_TYPE,
        "dateRanges": DR,
        "seasonNames": ["2026"],
        "level": T.LEVEL,
        "team": team,
        "players": [player],
        "sessions": [{"id": sess["id"], "name": sess["game"], "gameDate": sess["gameDate"]}],
        "reportContentConfig": {
            "pitchTagging": "Auto",
            "playerHandedness": hand,
            "pitchGrouping": "Types",
            "pitchTypes": T.PITCHER_CONTENT["pitchTypes"],
            "pitchTypeGroups": T.PITCHER_CONTENT["pitchTypeGroups"],
        },
        "configData": SCFG,
    }
    for attempt in range(3):
        g = T.api_post(tok, "/api/v1/Report/sessionReviewReport/batterSingleSession/generate", payload)
        if g["status"] == 200 or g["status"] in (400, 401, 403, 404):
            return g
        time.sleep(1.5 * (attempt + 1))
    return g


def main() -> None:
    tok = token()
    OUT.mkdir(parents=True, exist_ok=True)
    bt = T.api_post(tok, "/api/v1/Lookup/batter/teams", {"dateRanges": DR, "levelId": T.LEVEL["id"], "gameType": "All"})
    if bt["status"] != 200:
        raise SystemExit(f"batter teams status {bt['status']}: {str(bt['body'])[:300]}")
    team = next(t for t in bt["body"] if t["name"] == TEAM_NAME)
    br = T.api_post(tok, "/api/v1/Lookup/batters", {"dateRanges": DR, "levelId": T.LEVEL["id"], "teamId": team["id"]})
    tm_batters = br["body"] if br["status"] == 200 and isinstance(br["body"], list) else []
    print(f"trackman SAN batters: {len(tm_batters)}", flush=True)

    index = []
    for h in active_hitters():
        tb = match_tm(h["name"], tm_batters)
        if not tb:
            print(f"NO TRACKMAN MATCH: {h['name']}", flush=True)
            index.append({**h, "trackman": None, "rows": 0})
            continue
        player = {"id": tb["id"], "name": tb["name"]}
        ss = T.api_post(tok, "/api/v1/Lookup/batter/sessions", {
            "dateRanges": DR, "levelId": T.LEVEL["id"], "teamId": team["id"],
            "playerIds": [player["id"]], "gameType": "All",
        })
        sessions = ss["body"] if ss["status"] == 200 and isinstance(ss["body"], list) else []
        rows: list[dict] = []
        for sess in sessions:
            for hand, tag in (("Right", "R"), ("Left", "L")):
                g = gen_session(tok, team, player, sess, hand)
                if g["status"] != 200:
                    print(f"  FAIL {h['name']} {sess['gameDate'][:10]} {hand}: {g['status']}", flush=True)
                    continue
                merged = T.merge_charts(g["body"])
                locs = loc_by_pog(merged)
                pbp = (merged.get("batterSingleSessionPitchByPitchStatsChartData") or {}).get("pitchByPitchStats") or []
                for r in pbp:
                    loc = locs.get(int(r["pitchOfGame"])) if r.get("pitchOfGame") is not None else None
                    rows.append({
                        **r,
                        "p_throws": tag,
                        "x_in": (loc or {}).get("x_in"),
                        "y_in": (loc or {}).get("y_in"),
                        "session_id": sess["id"],
                        "game_date": sess["gameDate"],
                        "game": sess["game"],
                    })
                time.sleep(0.1)
        n_xy = sum(1 for r in rows if r.get("x_in") is not None)
        n_r = sum(1 for r in rows if r["p_throws"] == "R")
        print(f"{h['name']:<24} tm={tb['name']:<24} sessions={len(sessions):>2} pitches={len(rows):>4} "
              f"vsR={n_r} vsL={len(rows) - n_r} xy={n_xy}", flush=True)
        doc = {"hitter": h, "trackman": player, "date_ranges": DR,
               "source": "trackman batterSingleSession PBP, playerHandedness Right/Left, loc joined by pitchOfGame",
               "rows": rows}
        (OUT / f"{T.slug(h['name'])}.json").write_text(json.dumps(doc, indent=1) + "\n")
        index.append({**h, "trackman": player, "rows": len(rows), "xy": n_xy, "vs_r": n_r, "vs_l": len(rows) - n_r})

    (OUT / "INDEX.json").write_text(json.dumps({
        "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "hitters": index}, indent=2) + "\n")


if __name__ == "__main__":
    main()
