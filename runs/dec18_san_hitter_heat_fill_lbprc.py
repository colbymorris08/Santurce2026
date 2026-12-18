#!/usr/bin/env python3
"""Second pass on blank/sparse Santurce hitter heat maps.

- LBPRC 2026-27 StatsAPI feeds (sportId 17) carry Gameday pixel x/y + per-pitch strikeZoneTop/Bottom
  but no pX/pZ. x/y -> pX/pZ is a linear fit calibrated on the FCL Hawk-Eye feeds cached in
  data/_san_heat_cache (both fields present); ~88% same-cell agreement with true pX/pZ.
- Diosbel Arias (677690): Baseball Savant MLB + MiLB 2026 (2025 added if 2026 is thin).

Blank hitters get a new record; sparse hitters get LBPRC 2026-27 counts added to their existing
grid (that season is not in any existing source pool). Hitters with no id in
advance_opposing_hitters.json get their StatsAPI person id so the "mlb:<id>" lookup resolves.
"""
from __future__ import annotations

import glob
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dec18_san_hitter_heat_fill as base  # noqa: E402

ROOT = base.ROOT
DATA = base.DATA
CACHE = base.CACHE
REPORT = ROOT / "runs" / "dec18_san_hitter_heat_fill_lbprc_report.json"
NOW = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
SRC_TAG = "LBPRC 2026-27 (Gameday x/y)"
SPARSE_LOCATED = 600

SAVANT_MLB_Y = base.SAVANT_MLB.replace("2026%7C", "{yr}%7C")
SAVANT_MILB_Y = base.SAVANT_MILB.replace("2026%7C", "{yr}%7C")


def calibrate() -> tuple[np.ndarray, np.ndarray, int]:
    xy, pxz = [], []
    for f in glob.glob(str(CACHE / "feed_*.json")):
        d = json.loads(Path(f).read_text())
        if d["gameData"]["teams"]["home"].get("sport", {}).get("id") == 17:
            continue
        for p in d["liveData"]["plays"]["allPlays"]:
            for e in p.get("playEvents") or []:
                c = (e.get("pitchData") or {}).get("coordinates") or {}
                if all(k in c for k in ("x", "y", "pX", "pZ")):
                    xy.append((c["x"], c["y"], 1.0))
                    pxz.append((c["pX"], c["pZ"]))
    A, Y = np.array(xy), np.array(pxz)
    cx = np.linalg.lstsq(A, Y[:, 0], rcond=None)[0]
    cz = np.linalg.lstsq(A, Y[:, 1], rcond=None)[0]
    return cx, cz, len(A)


def san_games() -> list[int]:
    s = base.get("https://statsapi.mlb.com/api/v1/schedule?sportId=17&startDate=2026-10-25&endDate="
                 + datetime.now().strftime("%Y-%m-%d"))
    out = []
    for d in s["dates"]:
        for g in d["games"]:
            names = g["teams"]["away"]["team"]["name"] + g["teams"]["home"]["team"]["name"]
            if "Santurce" in names and g["status"]["abstractGameState"] == "Final":
                out.append(g["gamePk"])
    return out


def lbprc_rows(cx, cz) -> tuple[dict, dict, int]:
    rows: dict[int, list[dict]] = defaultdict(list)
    names: dict[int, str] = {}
    games = san_games()
    for pk in games:
        feed = json.loads(base.cached(f"lbprc_feed_{pk}.json",
                                      lambda pk=pk: json.dumps(base.get(f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live"))))
        teams = feed["gameData"]["teams"]
        san_side = "away" if "Santurce" in teams["away"]["name"] else "home"
        for play in feed["liveData"]["plays"]["allPlays"]:
            half = (play.get("about") or {}).get("halfInning")
            if (half == "top") != (san_side == "away"):
                continue
            m = play.get("matchup") or {}
            bid = (m.get("batter") or {}).get("id")
            if not bid:
                continue
            names[bid] = (m.get("batter") or {}).get("fullName") or ""
            hand = (m.get("pitchHand") or {}).get("code")
            event = (play.get("result") or {}).get("event") or ""
            pitches = [e for e in play.get("playEvents") or [] if e.get("isPitch")]
            for j, e in enumerate(pitches):
                pd = e.get("pitchData") or {}
                c = pd.get("coordinates") or {}
                px = pz = None
                if c.get("pX") is not None and c.get("pZ") is not None:
                    px, pz = c["pX"], c["pZ"]
                elif c.get("x") is not None and c.get("y") is not None:
                    v = np.array([c["x"], c["y"], 1.0])
                    px, pz = float(v @ cx), float(v @ cz)
                rows[bid].append({
                    "px": px, "pz": pz, "top": pd.get("strikeZoneTop"), "bot": pd.get("strikeZoneBottom"),
                    "code": (e.get("details") or {}).get("code"), "hand": hand,
                    "terminal": j == len(pitches) - 1 and (play.get("about") or {}).get("isComplete", True),
                    "event": event, "src": SRC_TAG, "game": pk,
                })
    return rows, names, games


SPORT_TAG = {11: "AAA", 12: "AA", 13: "A+", 14: "A", 16: "ROK", 23: "LMB", 17: "WIN"}


def gamelog_rows(pid: int, cx, cz, skip_games: set[int], skip_tags: set[str], season: int = 2026) -> tuple[list[dict], Counter]:
    rows, src = [], Counter()
    for sport, abbr in SPORT_TAG.items():
        try:
            log = base.get(f"https://statsapi.mlb.com/api/v1/people/{pid}/stats?stats=gameLog&group=hitting"
                           f"&season={season}&sportId={sport}")
        except Exception:
            continue
        for st in log.get("stats") or []:
            for s in st.get("splits") or []:
                pk = s["game"]["gamePk"]
                if pk in skip_games:
                    continue
                tag = f"{abbr} {season}" if sport != 17 else f"{(s.get('league') or {}).get('abbreviation') or 'WIN'} {season}"
                if sport == 16 and any(t.startswith("FCL") for t in skip_tags):
                    continue
                feed = json.loads(base.cached(f"feed_{pk}.json",
                                              lambda pk=pk: json.dumps(base.get(f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live"))))
                for play in feed["liveData"]["plays"]["allPlays"]:
                    m = play.get("matchup") or {}
                    if (m.get("batter") or {}).get("id") != pid:
                        continue
                    hand = (m.get("pitchHand") or {}).get("code")
                    event = (play.get("result") or {}).get("event") or ""
                    pitches = [e for e in play.get("playEvents") or [] if e.get("isPitch")]
                    for j, e in enumerate(pitches):
                        pd = e.get("pitchData") or {}
                        c = pd.get("coordinates") or {}
                        if c.get("pX") is not None and c.get("pZ") is not None:
                            px, pz, t = c["pX"], c["pZ"], tag
                        elif c.get("x") is not None and c.get("y") is not None:
                            v = np.array([c["x"], c["y"], 1.0])
                            px, pz, t = float(v @ cx), float(v @ cz), f"{tag} (Gameday x/y)"
                        else:
                            continue
                        if t in skip_tags or tag in skip_tags:
                            continue
                        rows.append({
                            "px": px, "pz": pz, "top": pd.get("strikeZoneTop"), "bot": pd.get("strikeZoneBottom"),
                            "code": (e.get("details") or {}).get("code"), "hand": hand,
                            "terminal": j == len(pitches) - 1 and (play.get("about") or {}).get("isComplete", True),
                            "event": event, "src": t, "game": pk,
                        })
                        src[t] += 1
    return rows, src


def savant_rows_years(pid: int, years=(2026, 2025)) -> tuple[list[dict], Counter]:
    rows, src = [], Counter()
    for yr in years:
        for tag, url, fname in ((f"MLB {yr}", SAVANT_MLB_Y, f"savant_mlb_{pid}_{yr}.csv"),
                                (f"MILB {yr}", SAVANT_MILB_Y, f"savant_milb_{pid}_{yr}.csv")):
            txt = base.cached(fname, lambda u=url, y=yr: base.get(u.format(pid=pid, yr=y), as_json=False))
            for r in base.csv.DictReader(base.io.StringIO(txt)):
                if str(r.get("batter")) != str(pid):
                    continue
                r["_src"] = tag
                rows.append(r)
                src[tag] += 1
        if sum(src.values()) >= SPARSE_LOCATED:
            break
    return rows, src


def add_grid(a: dict, b: dict) -> dict:
    out = {k: [x + y for x, y in zip(a.get(k) or [0] * 25, b.get(k) or [0] * 25)] for k in ("tb", "ab", "whiffs", "swings")}
    out["located"] = int(a.get("located") or 0) + int(b.get("located") or 0)
    return out


def norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalpha())


def main() -> None:
    hm = base.load("advance_heatmaps.json")
    adv = base.load("advance_opposing_hitters.json")
    x_edges, z_edges = hm["x_edges_ft"], hm["z_norm_edges"]
    hitters = hm["hitters"]
    report: dict = {"updated": NOW, "method": "", "filled": [], "augmented": [], "skipped": [], "ids_added": []}

    cx, cz, ncal = calibrate()
    rows_by_id, names, lbprc_games = lbprc_rows(cx, cz)
    report["method"] = (f"{len(lbprc_games)} SAN LBPRC 2026-27 StatsAPI feeds + each sparse hitter's 2026 MiLB/LMB/winter "
                        f"game-log feeds; pX/pZ where present, else Gameday x/y -> pX/pZ via linear fit on "
                        f"{ncal} FCL Hawk-Eye pitches (pX={cx.round(5).tolist()}, pZ={cz.round(5).tolist()}).")
    by_name = {norm(n): bid for bid, n in names.items()}

    def rec_for(h):
        if h.get("synergy_id") and str(h["synergy_id"]) in hitters:
            return str(h["synergy_id"])
        if h.get("mlb_id"):
            return f"mlb:{h['mlb_id']}"
        return None

    for h in adv["hitters"]:
        if (h.get("team") or "").upper() != "SAN":
            continue
        name = h.get("name") or ""
        key = rec_for(h)
        cur = hitters.get(key) if key else None
        before = base.located(cur)

        if name == "Diosbel Arias" and before == 0:
            pid = int(h["mlb_id"])
            srows, _ = savant_rows_years(pid)
            gr, gl, kept = base.grids_from_savant(srows, x_edges, z_edges)
            if gr["located"] + gl["located"] > 0:
                cur = {"located": gr["located"] + gl["located"], "vs_r": gr, "vs_l": gl, "name": name, "team": "SAN",
                       "mlb_id": pid, "window": "Savant MLB/MiLB " + "+".join(sorted({k.split()[-1] for k in kept})),
                       "raw": len(srows), "kept": gr["located"] + gl["located"], "sources": dict(kept)}
                cur["window_used"] = cur["window"]
                hitters[key] = cur
                report["filled"].append({"name": name, "key": key, "located_before": 0,
                                         "located_after": cur["located"], "sources": dict(kept)})
                before_aug = cur["located"]
            else:
                before_aug = 0
        else:
            before_aug = before

        if before_aug >= SPARSE_LOCATED:
            continue
        if SRC_TAG in ((cur or {}).get("sources") or {}):
            report["skipped"].append({"name": name, "why": "LBPRC 2026-27 already merged"})
            continue
        bid = int(h["mlb_id"]) if h.get("mlb_id") else by_name.get(norm(name))
        lrows = list(rows_by_id.get(bid or -1) or [])
        if bid:
            have = set(((cur or {}).get("sources") or {}).keys())
            grows, _ = gamelog_rows(bid, cx, cz, set(lbprc_games), have)
            lrows += grows
        gr, gl, kept = base.grids_from_statsapi(lrows, x_edges, z_edges)
        add = gr["located"] + gl["located"]
        if not add:
            report["skipped"].append({"name": name, "why": f"no located 2026 StatsAPI pitches (statsapi id {bid})"})
            continue
        if not h.get("mlb_id") and not h.get("synergy_id"):
            h["mlb_id"] = bid
            key = f"mlb:{bid}"
            report["ids_added"].append({"name": name, "mlb_id": bid, "statsapi_name": names.get(bid)})
        if cur:
            cur["vs_r"] = add_grid(cur.get("vs_r") or {}, gr)
            cur["vs_l"] = add_grid(cur.get("vs_l") or {}, gl)
            cur["located"] = cur["vs_r"]["located"] + cur["vs_l"]["located"]
            cur["kept"] = cur["located"]
            cur["sources"] = dict(cur.get("sources") or {}) | dict(kept)
            report["augmented"].append({"name": name, "key": key, "located_before": before_aug,
                                        "located_after": cur["located"], "added": dict(kept)})
        else:
            window = "StatsAPI " + " + ".join(sorted(kept))
            hitters[key] = {"located": add, "vs_r": gr, "vs_l": gl, "name": name, "team": "SAN", "mlb_id": bid,
                            "window": window, "window_used": window, "raw": len(lrows), "kept": add,
                            "sources": dict(kept)}
            report["filled"].append({"name": name, "key": key, "located_before": 0, "located_after": add,
                                     "vs_r": gr["located"], "vs_l": gl["located"], "sources": dict(kept)})

    hm["hitters"] = hitters
    hm["updated"] = NOW
    cov = dict(hm.get("coverage") or {})
    cov["hitters_with_maps"] = sum(1 for v in hitters.values() if base.located(v) > 0)
    cov["hitters"] = len({v.get("name") for v in hitters.values() if v.get("name")})
    hm["coverage"] = cov
    (DATA / "advance_heatmaps.json").write_text(json.dumps(hm, ensure_ascii=False, separators=(",", ":")) + "\n")
    if report["ids_added"]:
        (DATA / "advance_opposing_hitters.json").write_text(json.dumps(adv, ensure_ascii=False, separators=(",", ":")))
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
