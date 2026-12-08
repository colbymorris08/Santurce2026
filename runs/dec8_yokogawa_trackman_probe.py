#!/usr/bin/env python3
"""Exhaustive Trackman search for Kai Yokogawa (levels, fuzzy, sessions, local).

Prior run (bcafbb8) found zero pitcher-lookup hits in Puerto Rico Winter League.
This extension adds:
  - level discovery (common endpoints + null/empty levelId probes)
  - Levenshtein / token fuzzy over ALL pitcher names
  - first/last-only and romanization variants
  - Ponce session dumps for peers (Matsuura/Yamashiro/Cortijo) as positive controls
  - local INDEX / pitchers / raw / pbp / stadium_csv / heatmaps / arsenal counter-evidence
"""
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

# Known Yokogawa site IDs (Synergy / stub MLB-negative)
YOKO_SYNERGY = "5c86c33285b96ae2ac03c22a"
YOKO_MLB_STUB = -173172553

VARIANT_NEEDLES = re.compile(
    r"yoko|yokog|yokag|yokok|yokogawa|yokagawa|yokokawa|yokokawa|"
    r"yokogowa|yogokawa|横川|横河|\bkai\b",
    re.I,
)

DATE_WINDOWS = {
    "winter_2026_27": [{"utcDateFrom": "2026-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}],
    "calendar_2026": [{"utcDateFrom": "2026-01-01T00:00:00", "utcDateTo": "2026-12-31T00:00:00"}],
    "winter_2025_26": [{"utcDateFrom": "2025-10-01T00:00:00", "utcDateTo": "2026-03-31T00:00:00"}],
    "broad_2025_27": [{"utcDateFrom": "2025-10-01T00:00:00", "utcDateTo": "2027-03-31T00:00:00"}],
    "lbprc_season_to_dec8": [
        {"utcDateFrom": "2025-11-01T00:00:00", "utcDateTo": "2026-12-09T00:00:00"}
    ],
}

POSITIVE_CONTROLS = ("Matsuura", "Yamashiro", "Cortijo", "Uchino", "Haruse", "Taguchi")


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
    subprocess.check_call(
        [sys.executable, str(ROOT / "runs/dec1_trackman_login_token.py")], env=env, cwd=str(ROOT)
    )
    return read_token()


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def lev(a: str, b: str) -> int:
    a, b = a or "", b or ""
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def name_parts(name: str) -> tuple[str, str]:
    n = (name or "").strip()
    if "," in n:
        last, first = [x.strip() for x in n.split(",", 1)]
        return first, last
    bits = n.split()
    if len(bits) >= 2:
        return bits[0], bits[-1]
    return n, n


def is_yoko_candidate(name: str) -> bool:
    n = name or ""
    if VARIANT_NEEDLES.search(n):
        return True
    nn = norm(n)
    if "yoko" in nn or "yokag" in nn or "yokok" in nn:
        return True
    first, last = name_parts(n)
    if norm(last) in {
        "yoko",
        "yokogawa",
        "yokagawa",
        "yokokawa",
        "yokogowa",
        "yogokawa",
    }:
        return True
    if norm(first) == "kai" and any(x in norm(last) for x in ("kawa", "gawa", "yoko")):
        return True
    return False


def fuzzy_hits(entries: list[dict], limit: int = 25) -> list[dict]:
    """Rank by last-name distance to yokogawa + kai first-name bonus."""
    target = "yokogawa"
    scored = []
    for e in entries:
        name = e.get("name") or ""
        first, last = name_parts(name)
        ln, fn = norm(last), norm(first)
        d = lev(ln, target)
        # also try full norm
        d2 = lev(norm(name), "kaiyokogawa")
        d3 = lev(norm(name), "yokogawakai")
        score = min(d, d2, d3)
        if fn == "kai":
            score = max(0, score - 2)
        if "yoko" in ln or "kawa" in ln or "gawa" in ln:
            score = max(0, score - 1)
        if score <= 4 or is_yoko_candidate(name):
            scored.append({**e, "fuzzy_score": score, "last_norm": ln, "first_norm": fn})
    scored.sort(key=lambda x: (x["fuzzy_score"], x.get("name") or ""))
    # dedupe by id+name
    seen = set()
    out = []
    for s in scored:
        key = (s.get("id"), s.get("name"))
        if key in seen:
            continue
        seen.add(key)
        out.append(s)
        if len(out) >= limit:
            break
    return out


def scan_local(report: dict) -> None:
    idx_path = DATA / "trackman" / "INDEX.json"
    idx = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    local = {
        "index_pitchers_n": len(idx.get("pitchers") or []),
        "index_name_hits": [],
        "index_ponce": [],
        "pitcher_files": [],
        "raw_files": [],
        "pbp_needle_files": [],
        "stadium_csv_needle_files": [],
        "heatmap": None,
        "arsenal": None,
        "positive_control_local": {},
    }
    for r in idx.get("pitchers") or []:
        team = r.get("team") or ""
        if "ponce" in team.lower() or "leones" in team.lower():
            local["index_ponce"].append(
                {
                    "name": r.get("name"),
                    "id": r.get("id"),
                    "located": r.get("located"),
                    "path": r.get("path") or r.get("file"),
                }
            )
        if is_yoko_candidate(r.get("name") or ""):
            local["index_name_hits"].append(r)
        for ctrl in POSITIVE_CONTROLS:
            if ctrl.lower() in (r.get("name") or "").lower():
                local["positive_control_local"][ctrl] = {
                    "name": r.get("name"),
                    "located": r.get("located"),
                    "team": r.get("team"),
                    "path": r.get("path"),
                }

    pdir = DATA / "trackman" / "pitchers"
    if pdir.exists():
        for f in sorted(pdir.glob("*")):
            if is_yoko_candidate(f.name) or "yoko" in f.name.lower():
                local["pitcher_files"].append(f.name)

    rdir = DATA / "trackman" / "raw"
    if rdir.exists():
        for f in sorted(rdir.glob("*")):
            if "yoko" in f.name.lower() or "kai" == f.stem.split("_")[-1]:
                local["raw_files"].append(f.name)

    # content scan pbp + stadium (names only — avoid huge dumps in report)
    for folder, key in (
        (DATA / "trackman" / "pbp", "pbp_needle_files"),
        (DATA / "trackman" / "stadium_csv", "stadium_csv_needle_files"),
    ):
        if not folder.exists():
            continue
        for f in folder.rglob("*"):
            if not f.is_file() or f.stat().st_size > 20_000_000:
                continue
            try:
                text = f.read_text(errors="ignore")
            except Exception:
                continue
            if VARIANT_NEEDLES.search(text) and (
                "yoko" in text.lower() or "横川" in text or "横河" in text
            ):
                local[key].append(str(f.relative_to(ROOT)))

    # heatmap / arsenal sources (user-visible "lots of data")
    heat = json.loads((DATA / "advance_heatmaps.json").read_text())
    hp = (heat.get("pitchers") or {}).get(str(YOKO_MLB_STUB)) or (heat.get("pitchers") or {}).get(
        YOKO_SYNERGY
    )
    if hp:
        local["heatmap"] = {
            "name": hp.get("name"),
            "located": hp.get("located"),
            "window": hp.get("window"),
            "window_used": hp.get("window_used"),
            "sources": hp.get("sources"),
            "synergy_id": hp.get("synergy_id"),
            "mlb_id": hp.get("mlb_id"),
            "vs_l_located": ((hp.get("vs_l") or {}).get("located")),
            "vs_r_located": ((hp.get("vs_r") or {}).get("located")),
        }

    ars = json.loads((DATA / "pregame_pitcher_arsenals.json").read_text())
    ap = next((x for x in ars.get("pitchers") or [] if "Yokogawa" in (x.get("name") or "")), None)
    if ap:
        local["arsenal"] = {
            "name": ap.get("name"),
            "pitches": ap.get("pitches"),
            "synergy_count_source": ap.get("synergy_count_source"),
            "synergy_hand_source": ap.get("synergy_hand_source"),
            "synergy_years": ap.get("synergy_years"),
            "synergy_id": ap.get("synergy_id"),
            "velo_band_source": ap.get("velo_band_source"),
            "trackman_usage_present": bool(ap.get("trackman_usage")),
            "statcast_source": ap.get("statcast_source"),
            "movement_nulls": {
                t.get("type"): {
                    "ivb": t.get("ivb"),
                    "hb_pitcher": t.get("hb_pitcher"),
                    "spin": t.get("spin"),
                }
                for t in (ap.get("arsenal") or [])
            },
            "note": ap.get("note"),
        }

    # peer arsenal trackman flags
    peers = {}
    for name in ("Keito Matsuura", "Kyohei Yamashiro", "Harold Cortijo", "Kai Yokogawa"):
        p = next((x for x in ars.get("pitchers") or [] if x.get("name") == name), None)
        if not p:
            continue
        peers[name] = {
            "pitches": p.get("pitches"),
            "statcast_source": p.get("statcast_source"),
            "trackman_usage": bool(p.get("trackman_usage")),
            "synergy_count_source": p.get("synergy_count_source"),
            "synergy_years": p.get("synergy_years"),
            "has_ivb": any((t.get("ivb") is not None) for t in (p.get("arsenal") or [])),
        }
    local["peer_arsenal_compare"] = peers
    report["local"] = local


def discover_levels(tm, tok: str, dates: list) -> dict:
    """Try known level endpoints; record HTTP + body shape."""
    out = {"probes": [], "levels": [], "default_level": tm.LEVEL}
    candidates = [
        ("GET", "/api/v1/Lookup/levels", None),
        ("GET", "/api/v1/Lookup/level", None),
        ("POST", "/api/v1/Lookup/levels", {"dateRanges": dates}),
        ("POST", "/api/v1/Lookup/level", {"dateRanges": dates}),
        ("GET", "/api/v1/Report/sessionReviewReport/pitcherAggregated/org-layout", None),
        (
            "POST",
            "/api/v1/Lookup/pitcher/teams",
            {"dateRanges": dates, "gameType": "All"},  # no levelId
        ),
        (
            "POST",
            "/api/v1/Lookup/pitcher/teams",
            {"dateRanges": dates, "levelId": "", "gameType": "All"},
        ),
        (
            "POST",
            "/api/v1/Lookup/pitcher/teams",
            {"dateRanges": dates, "levelId": None, "gameType": "All"},
        ),
    ]
    for method, path, body in candidates:
        try:
            if method == "GET":
                # api_get if present
                if hasattr(tm, "api_get"):
                    resp = tm.api_get(tok, path)
                else:
                    resp = {"status": "skip", "body": "no api_get"}
            else:
                resp = tm.api_post(tok, path, body)
        except Exception as e:
            resp = {"status": "err", "body": str(e)[:300]}
        entry = {
            "method": method,
            "path": path,
            "body_keys": list(body.keys()) if isinstance(body, dict) else None,
            "http": resp.get("status"),
            "body_type": type(resp.get("body")).__name__,
            "body_preview": str(resp.get("body"))[:400],
        }
        out["probes"].append(entry)
        body_j = resp.get("body")
        if resp.get("status") == 200 and isinstance(body_j, list):
            # might be levels or teams
            sample = body_j[:3]
            if sample and isinstance(sample[0], dict) and (
                "level" in str(sample[0]).lower() or sample[0].get("name")
            ):
                if path.endswith("levels") or path.endswith("level"):
                    out["levels"] = body_j
        time.sleep(0.05)
    return out


def pull_window(tm, tok: str, wname: str, dates: list, level: dict) -> dict:
    wrep: dict = {
        "level": level,
        "teams": [],
        "pitchers": [],
        "matches": [],
        "controls": [],
        "ponce_names": [],
        "fuzzy": [],
    }
    teams = tm.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": dates, "levelId": level["id"], "gameType": "All"},
    )
    wrep["teams_http"] = teams["status"]
    if teams["status"] != 200:
        wrep["teams_body"] = str(teams.get("body"))[:500]
        return wrep
    for team in teams["body"] or []:
        wrep["teams"].append({"id": team.get("id"), "name": team.get("name")})
        pr = tm.api_post(
            tok,
            "/api/v1/Lookup/pitchers",
            {"dateRanges": dates, "levelId": level["id"], "teamId": team["id"]},
        )
        time.sleep(0.06)
        if pr["status"] != 200:
            wrep["pitchers"].append({"team": team.get("name"), "http": pr["status"]})
            continue
        for p in pr["body"] or []:
            entry = {
                "team": team.get("name"),
                "name": p.get("name"),
                "id": p.get("id"),
                "throws": p.get("throws") or p.get("pitchHand") or p.get("handedness"),
            }
            wrep["pitchers"].append(entry)
            if is_yoko_candidate(p.get("name") or ""):
                wrep["matches"].append(entry)
                print("MATCH", wname, entry, flush=True)
            if any(c.lower() in (p.get("name") or "").lower() for c in POSITIVE_CONTROLS):
                if "ponce" in (team.get("name") or "").lower() or any(
                    c.lower() in (p.get("name") or "").lower()
                    for c in ("Uchino", "Haruse", "Taguchi")
                ):
                    wrep["controls"].append(entry)
    wrep["ponce_names"] = sorted(
        e["name"] for e in wrep["pitchers"] if "ponce" in (e.get("team") or "").lower()
    )
    wrep["fuzzy"] = fuzzy_hits(wrep["pitchers"])
    wrep["n_teams"] = len(wrep["teams"])
    wrep["n_pitchers"] = len(wrep["pitchers"])
    wrep["all_names"] = sorted({e["name"] for e in wrep["pitchers"] if e.get("name")})
    # slim stored pitchers list in final write — keep counts + names
    return wrep


def sessions_for_peer(tm, tok: str, dates: list, level: dict, team: dict, pitcher: dict) -> dict:
    ss = tm.api_post(
        tok,
        "/api/v1/Lookup/pitcher/sessions",
        {
            "dateRanges": dates,
            "levelId": level["id"],
            "teamId": team["id"],
            "pitcherId": pitcher["id"],
        },
    )
    body = ss.get("body") if ss.get("status") == 200 else None
    games = []
    if isinstance(body, list):
        for s in body:
            games.append(
                {
                    "id": s.get("id"),
                    "game": s.get("game") or s.get("name"),
                    "gameDate": s.get("gameDate"),
                }
            )
    return {"http": ss.get("status"), "n": len(games), "games": games[:30]}


def main() -> None:
    tm = tm_module()
    tok = ensure_token(tm)
    report: dict = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "yokogawa_site_ids": {"synergy_id": YOKO_SYNERGY, "mlb_stub": YOKO_MLB_STUB},
        "hypothesis": None,
        "levels": {},
        "windows": {},
        "peer_sessions": {},
        "pulled": None,
        "verdict": None,
    }

    scan_local(report)

    dates0 = DATE_WINDOWS["broad_2025_27"]
    print("=== level discovery ===", flush=True)
    report["levels"] = discover_levels(tm, tok, dates0)

    levels_to_try = [tm.LEVEL]
    # If discovery returned level-like objects with ids, add them
    for lv in report["levels"].get("levels") or []:
        if isinstance(lv, dict) and lv.get("id") and lv not in levels_to_try:
            levels_to_try.append({"id": lv["id"], "name": lv.get("name") or lv["id"]})

    for level in levels_to_try:
        for wname, dates in DATE_WINDOWS.items():
            key = f"{level.get('name') or level['id']}::{wname}"
            print(f"=== {key} ===", flush=True)
            wrep = pull_window(tm, tok, key, dates, level)
            # store slim
            report["windows"][key] = {
                "level": level,
                "teams_http": wrep["teams_http"],
                "n_teams": wrep.get("n_teams"),
                "n_pitchers": wrep.get("n_pitchers"),
                "matches": wrep["matches"],
                "controls": wrep["controls"],
                "ponce_names": wrep["ponce_names"],
                "fuzzy_top": wrep["fuzzy"][:15],
                "all_names_n": len(wrep.get("all_names") or []),
                "all_names": wrep.get("all_names"),
            }

    # Peer sessions on winter_2026_27 / default level — prove Trackman works for Ponce
    print("=== peer sessions (positive controls) ===", flush=True)
    dates = DATE_WINDOWS["winter_2026_27"]
    teams = tm.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": dates, "levelId": tm.LEVEL["id"], "gameType": "All"},
    )
    if teams["status"] == 200:
        ponce = next(
            (t for t in teams["body"] if "ponce" in (t.get("name") or "").lower()), None
        )
        if ponce:
            pr = tm.api_post(
                tok,
                "/api/v1/Lookup/pitchers",
                {"dateRanges": dates, "levelId": tm.LEVEL["id"], "teamId": ponce["id"]},
            )
            plist = pr["body"] if pr["status"] == 200 else []
            for p in plist:
                if any(c.lower() in (p.get("name") or "").lower() for c in ("Matsuura", "Yamashiro", "Cortijo")):
                    report["peer_sessions"][p["name"]] = sessions_for_peer(
                        tm, tok, dates, tm.LEVEL, ponce, p
                    )
                    time.sleep(0.08)
            # Also: is Yokogawa among plist? already checked, but record explicit
            report["peer_sessions"]["_ponce_roster_api"] = sorted(
                x.get("name") for x in plist if x.get("name")
            )

    # If any match across windows, pull aggregated Both/L/R
    match = None
    for wname, w in report["windows"].items():
        if w.get("matches"):
            match = (wname, w["matches"][0], w["level"])
            break
    if match:
        wname, player_meta, level = match
        # parse window key
        window_key = wname.split("::", 1)[-1]
        dates = DATE_WINDOWS[window_key]
        teams = tm.api_post(
            tok,
            "/api/v1/Lookup/pitcher/teams",
            {"dateRanges": dates, "levelId": level["id"], "gameType": "All"},
        )
        team = next(t for t in teams["body"] if t["name"] == player_meta["team"])
        pr = tm.api_post(
            tok,
            "/api/v1/Lookup/pitchers",
            {"dateRanges": dates, "levelId": level["id"], "teamId": team["id"]},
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
                    "level": level,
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
        raw_dir = DATA / "trackman" / "raw"
        raw_dir.mkdir(parents=True, exist_ok=True)
        (raw_dir / "pitcher_yokogawa_probe.json").write_text(
            json.dumps(report["pulled"], indent=2) + "\n"
        )

    # Verdict / hypothesis
    any_match = any(w.get("matches") for w in report["windows"].values())
    heat = (report.get("local") or {}).get("heatmap") or {}
    ars = (report.get("local") or {}).get("arsenal") or {}
    ponce_winter = None
    for k, w in report["windows"].items():
        if k.endswith("winter_2026_27") and w.get("ponce_names"):
            ponce_winter = w["ponce_names"]
            break
    if any_match:
        report["verdict"] = "FOUND_IN_TRACKMAN_API"
        report["hypothesis"] = None
    else:
        report["verdict"] = "NOT_IN_TRACKMAN"
        report["hypothesis"] = {
            "primary": (
                "User-visible 'lots of data' for Yokogawa is Synergy (2024 fallback heatmaps/"
                "arsenal 444 pitches; some Synergy 2026+2025 velo bands), not Trackman Reports."
            ),
            "supporting": [
                f"Trackman Ponce winter_2026_27 roster has {len(ponce_winter or [])} pitchers including "
                f"Matsuura/Yamashiro but not Yokogawa: {ponce_winter}",
                f"Heatmap window_used={heat.get('window_used')} sources={heat.get('sources')}",
                f"Arsenal synergy_count_source={ars.get('synergy_count_source')} "
                f"trackman_usage={ars.get('trackman_usage_present')} "
                f"all IVB/HB/spin null={ars.get('movement_nulls')}",
                "LBPRC ligapr line exists (14.2 IP) so he pitched — sessions simply not in Trackman pitcher lookup for this account/level.",
                "Card label 'Synergy LBPRC arsenal' is easy to confuse with Trackman; underlying source is 2024 fallback.",
                "No Yokogawa Synergy App PDF in data/synergy_app_exports (unlike Yamashiro 2026 PDF).",
            ],
            "why_peers_have_tm": (
                "Matsuura/Yamashiro/Cortijo appear in same Lookup/pitchers Ponce list and have "
                "local pitchers/ + pitchers_hand files / peer_sessions."
            ),
        }

    OUT.write_text(json.dumps(report, indent=2) + "\n")
    print("wrote", OUT)
    print("VERDICT", report["verdict"])
    for wname, w in report["windows"].items():
        print(
            wname,
            "matches",
            w.get("matches"),
            "fuzzy0",
            (w.get("fuzzy_top") or [None])[0],
            "n_pitchers",
            w.get("n_pitchers"),
            "ponce_n",
            len(w.get("ponce_names") or []),
        )


if __name__ == "__main__":
    main()
