#!/usr/bin/env python3
"""Fill blank Santurce hitter heat maps from public pitch-level sources.

- Edwin Arroyo (695490): Baseball Savant MLB 2026 + Savant minors (AAA Louisville) 2026.
- Yamvier Carrero (829166): StatsAPI game feeds 2026 (FCL feeds carry pX/pZ; Single-A feeds do not).

Same 5x5 catcher-view grid as data/advance_heatmaps.json. Only writes a record when it is denser
than what is already there. Trackman-only hitters (Juan Cruz, Jorhan Castro) need a fresh LBPRC
Trackman token and are reported, not filled.
"""
from __future__ import annotations

import csv
import io
import json
import time
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = ROOT / "data" / "_san_heat_cache"
REPORT = ROOT / "runs" / "dec18_san_hitter_heat_fill_report.json"
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
UA = {"User-Agent": "Mozilla/5.0"}

SAVANT_MLB = ("https://baseballsavant.mlb.com/statcast_search/csv?all=true&type=details&player_type=batter"
              "&hfSea=2026%7C&hfGT=R%7C&batters_lookup%5B%5D={pid}")
SAVANT_MILB = ("https://baseballsavant.mlb.com/statcast-search-minors/csv?all=true&type=details"
               "&player_type=batter&hfSea=2026%7C&batters_lookup%5B%5D={pid}&minors=true")

SWING_DESC = {"swinging_strike", "swinging_strike_blocked", "foul", "foul_tip", "hit_into_play",
              "missed_bunt", "foul_bunt", "bunt_foul_tip"}
WHIFF_DESC = {"swinging_strike", "swinging_strike_blocked", "foul_tip", "missed_bunt"}
NON_AB = {"walk", "intent_walk", "hit_by_pitch", "sac_fly", "sac_bunt", "catcher_interf",
          "sac_fly_double_play", "sac_bunt_double_play", "truncated_pa"}
TB = {"single": 1, "double": 2, "triple": 3, "home_run": 4}

# StatsAPI call codes
API_SWING = {"S", "W", "F", "T", "X", "D", "E", "M", "L", "O", "Q", "R"}
API_WHIFF = {"S", "W", "T", "M", "Q"}
API_NON_AB = {"Walk", "Intent Walk", "Hit By Pitch", "Sac Fly", "Sac Bunt", "Catcher Interference",
              "Sac Fly Double Play", "Sac Bunt Double Play"}
API_TB = {"Single": 1, "Double": 2, "Triple": 3, "Home Run": 4}


def load(name: str):
    return json.loads((DATA / name).read_text())


def get(url: str, *, as_json: bool = True, timeout: int = 240):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            raw = urllib.request.urlopen(req, timeout=timeout).read()
            return json.loads(raw) if as_json else raw.decode("utf-8-sig")
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 * (attempt + 1))


def cached(name: str, fetch):
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if p.exists():
        return p.read_text()
    txt = fetch()
    p.write_text(txt)
    return txt


def empty_grid() -> dict:
    return {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")} | {"located": 0}


def binof(v: float, edges: list[float]) -> int:
    for i in range(len(edges) - 1):
        if v < edges[i + 1]:
            return i
    return len(edges) - 2


def cell(px: float, pz: float, top: float | None, bot: float | None, x_edges, z_edges) -> int:
    top = top if top and top > 0 else 3.5
    bot = bot if bot and bot > 0 else 1.5
    zn = (pz - bot) / (top - bot)
    col = binof(max(px, x_edges[0]), x_edges)
    row = 4 - binof(max(zn, z_edges[0]), z_edges)
    return row * 5 + col


def savant_rows(pid: int) -> tuple[list[dict], Counter]:
    rows, src = [], Counter()
    for tag, url, fname in (("MLB 2026", SAVANT_MLB, f"savant_mlb_{pid}_2026.csv"),
                            ("MILB 2026", SAVANT_MILB, f"savant_milb_{pid}_2026.csv")):
        txt = cached(fname, lambda u=url: get(u.format(pid=pid), as_json=False))
        for r in csv.DictReader(io.StringIO(txt)):
            if str(r.get("batter")) != str(pid):
                continue
            r["_src"] = tag
            rows.append(r)
            src[tag] += 1
    return rows, src


def grids_from_savant(rows: list[dict], x_edges, z_edges) -> tuple[dict, dict, Counter]:
    g = {"R": empty_grid(), "L": empty_grid()}
    kept = Counter()
    for r in rows:
        try:
            px, pz = float(r["plate_x"]), float(r["plate_z"])
        except (TypeError, ValueError):
            continue
        hand = (r.get("p_throws") or "").upper()[:1]
        if hand not in g:
            continue
        try:
            top, bot = float(r.get("sz_top") or 0), float(r.get("sz_bot") or 0)
        except ValueError:
            top = bot = 0
        i = cell(px, pz, top, bot, x_edges, z_edges)
        gg = g[hand]
        gg["located"] += 1
        kept[r["_src"]] += 1
        desc = r.get("description") or ""
        if desc in SWING_DESC:
            gg["swings"][i] += 1
        if desc in WHIFF_DESC:
            gg["whiffs"][i] += 1
        ev = (r.get("events") or "").strip()
        if ev and ev not in NON_AB:
            gg["ab"][i] += 1
            gg["tb"][i] += TB.get(ev, 0)
    return g["R"], g["L"], kept


def statsapi_rows(pid: int) -> tuple[list[dict], Counter, dict]:
    rows, src, probe = [], Counter(), {}
    for sport, tag in ((16, "FCL 2026"), (14, "A 2026"), (13, "A+ 2026")):
        log = get(f"https://statsapi.mlb.com/api/v1/people/{pid}/stats?stats=gameLog&group=hitting&season=2026&sportId={sport}")
        games = [s["game"]["gamePk"] for st in log.get("stats") or [] for s in st.get("splits") or []]
        with_xy = 0
        for pk in games:
            feed = json.loads(cached(f"feed_{pk}.json", lambda pk=pk: json.dumps(get(f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live"))))
            got = 0
            for play in feed["liveData"]["plays"]["allPlays"]:
                if (play.get("matchup") or {}).get("batter", {}).get("id") != pid:
                    continue
                pitches = [e for e in play.get("playEvents") or [] if e.get("isPitch")]
                event = (play.get("result") or {}).get("event") or ""
                hand = ((play.get("matchup") or {}).get("pitchHand") or {}).get("code")
                for j, e in enumerate(pitches):
                    pd = e.get("pitchData") or {}
                    c = pd.get("coordinates") or {}
                    rows.append({
                        "px": c.get("pX"), "pz": c.get("pZ"), "top": pd.get("strikeZoneTop"),
                        "bot": pd.get("strikeZoneBottom"), "code": (e.get("details") or {}).get("code"),
                        "hand": hand, "terminal": j == len(pitches) - 1 and play.get("about", {}).get("isComplete", True),
                        "event": event, "src": tag, "game": pk,
                    })
                    if c.get("pX") is not None:
                        got += 1
            if got:
                with_xy += 1
                src[tag] += got
        probe[tag] = {"games": len(games), "games_with_xy": with_xy}
    return rows, src, probe


def grids_from_statsapi(rows: list[dict], x_edges, z_edges) -> tuple[dict, dict, Counter]:
    g = {"R": empty_grid(), "L": empty_grid()}
    kept = Counter()
    for r in rows:
        if r["px"] is None or r["pz"] is None or r["hand"] not in g:
            continue
        i = cell(float(r["px"]), float(r["pz"]), r["top"], r["bot"], x_edges, z_edges)
        gg = g[r["hand"]]
        gg["located"] += 1
        kept[r["src"]] += 1
        code = r.get("code") or ""
        if code in API_SWING:
            gg["swings"][i] += 1
        if code in API_WHIFF:
            gg["whiffs"][i] += 1
        if r["terminal"] and r["event"] and r["event"] not in API_NON_AB:
            gg["ab"][i] += 1
            gg["tb"][i] += API_TB.get(r["event"], 0)
    return g["R"], g["L"], kept


def located(rec: dict | None) -> int:
    return int((rec or {}).get("located") or 0)


def main() -> None:
    hm = load("advance_heatmaps.json")
    x_edges, z_edges = hm["x_edges_ft"], hm["z_norm_edges"]
    hitters = hm["hitters"]
    report: dict = {"updated": NOW, "filled": [], "skipped": [], "not_fillable": []}

    targets = [
        ("Edwin Arroyo", 695490, "savant"),
        ("Yamvier Carrero", 829166, "statsapi"),
    ]
    for name, pid, how in targets:
        key = f"mlb:{pid}"
        before = located(hitters.get(key))
        if how == "savant":
            rows, raw_src = savant_rows(pid)
            gr, gl, kept = grids_from_savant(rows, x_edges, z_edges)
            window = "Savant MLB 2026 + MiLB (AAA) 2026"
            probe = {}
        else:
            rows, raw_src, probe = statsapi_rows(pid)
            gr, gl, kept = grids_from_statsapi(rows, x_edges, z_edges)
            window = "StatsAPI 2026 FCL Hawk-Eye feeds"
        loc = gr["located"] + gl["located"]
        entry = {"name": name, "key": key, "located_before": before, "located_after": loc,
                 "vs_r": gr["located"], "vs_l": gl["located"], "sources": dict(kept), "probe": probe}
        if loc <= before:
            report["skipped"].append(entry | {"why": "not denser than current"})
            continue
        hitters[key] = {
            "located": loc, "vs_r": gr, "vs_l": gl, "name": name, "team": "SAN", "mlb_id": pid,
            "window": window, "raw": len(rows), "kept": loc, "sources": dict(kept),
            "window_used": window,
        }
        report["filled"].append(entry)

    for name, why in (
        ("Juan Cruz", "No MLB/Synergy id and no MiLB pitch data; only LBPRC Trackman (79 pitches 2026-27) — plate locations need a fresh Puerto Rico Trackman token (current saved token 401; browser session is on the Bravos de Leon org)."),
        ("Jorhan Castro", "No MLB/Synergy id and no MiLB pitch data; only LBPRC Trackman — same Trackman token blocker."),
        ("Jonathan Matos", "No 2026 MiLB pitch-level data on Savant/StatsAPI; keeps existing 155-pitch Synergy pool."),
        ("Jatniel McCloud", "No 2026 MiLB pitch-level data on Savant/StatsAPI; keeps existing 345-pitch Synergy pool."),
        ("Sebastian Rolon", "No MLB id; keeps existing 213-pitch Synergy pool."),
    ):
        report["not_fillable"].append({"name": name, "why": why})

    hm["hitters"] = hitters
    hm["updated"] = NOW
    cov = dict(hm.get("coverage") or {})
    cov["hitters_with_maps"] = sum(1 for v in hitters.values() if located(v) > 0)
    cov["hitters"] = len({v.get("name") for v in hitters.values() if v.get("name")})
    hm["coverage"] = cov
    (DATA / "advance_heatmaps.json").write_text(json.dumps(hm, ensure_ascii=False, separators=(",", ":")) + "\n")
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
