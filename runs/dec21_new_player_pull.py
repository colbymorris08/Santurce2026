#!/usr/bin/env python3
"""Pull pitch-level data for Dec 21 2026 signings that have no site coverage.

- Yoan López (661255, CAR RHP): arsenal from MLB StatsAPI Mexican League feeds (sportId 23,
  2025 Laguna; 2024 added if thin). Heat map adds 2026 LMP Los Mochis Gameday x/y
  (pixel → pX/pZ via the dec18 calibration on cached Hawk-Eye feeds).
- Shawon Dunston Jr. (595937, CAG OF): hitter profile / heat / spray from 2023 Atlantic League
  StatsAPI feeds (Trackman pX/pZ + pitch types). No 2024-2026 pro sample exists on StatsAPI.

Writes runs/dec21_new_player_data.json; consumed by runs/dec21_apply_roster.py.
"""
from __future__ import annotations

import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import dec18_san_hitter_heat_fill as base  # noqa: E402
from dec18_san_hitter_heat_fill_lbprc import calibrate  # noqa: E402
from build_advance_synergy import FG_WOBA_W  # noqa: E402

CACHE = ROOT / "data" / "_dec21_cache"
OUT = ROOT / "runs" / "dec21_new_player_data.json"
HM = json.loads((ROOT / "data" / "advance_heatmaps.json").read_text())
X_EDGES, Z_EDGES = HM["x_edges_ft"], HM["z_norm_edges"]

PITCH_NAME = {
    "FF": "Fastball", "FA": "Fastball", "SI": "Sinker", "FT": "Sinker", "SL": "Slider", "ST": "Sweeper",
    "CU": "Curveball", "KC": "Curveball", "CS": "Curveball", "CH": "Changeup", "FC": "Cutter",
    "FS": "Splitter", "SV": "Slurve", "KN": "Knuckleball", "EP": "Eephus", "FO": "Forkball", "SC": "Screwball",
}
SKIP_TYPES = {"PO", "IN", "AB", "UN", "XX", None, ""}
HIT_CODE = {"Single": "1B", "Double": "2B", "Triple": "3B", "Home Run": "HR"}


def cached_json(name: str, url: str) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    p = CACHE / name
    if p.exists():
        return json.loads(p.read_text())
    doc = base.get(url)
    p.write_text(json.dumps(doc))
    return doc


def game_log(pid: int, group: str, sport: int, season: int) -> list[dict]:
    doc = cached_json(
        f"log_{pid}_{group}_{sport}_{season}.json",
        f"https://statsapi.mlb.com/api/v1/people/{pid}/stats?stats=gameLog&group={group}&season={season}&sportId={sport}",
    )
    return [s for st in doc.get("stats") or [] for s in st.get("splits") or []]


def feed(pk: int) -> dict:
    return cached_json(f"feed_{pk}.json", f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live")


def pitch_rows(pid: int, role: str, sport: int, season: int, tag: str, cal=None) -> list[dict]:
    """One row per pitch for pitcher (role=pitcher) or batter (role=batter) `pid`."""
    rows = []
    group = "pitching" if role == "pitcher" else "hitting"
    for s in game_log(pid, group, sport, season):
        pk = s["game"]["gamePk"]
        f = feed(pk)
        date = (f.get("gameData") or {}).get("datetime", {}).get("officialDate") or s.get("date")
        for play in f["liveData"]["plays"]["allPlays"]:
            m = play.get("matchup") or {}
            if (m.get(role) or {}).get("id") != pid:
                continue
            event = (play.get("result") or {}).get("event") or ""
            complete = (play.get("about") or {}).get("isComplete", True)
            evs = [e for e in play.get("playEvents") or [] if e.get("isPitch")]
            balls = strikes = 0
            runners = {r.get("movement", {}).get("originBase") for r in play.get("runners") or []}
            risp = bool(runners & {"2B", "3B"})
            for j, e in enumerate(evs):
                pd = e.get("pitchData") or {}
                c = pd.get("coordinates") or {}
                br = pd.get("breaks") or {}
                det = e.get("details") or {}
                px = pz = None
                xy = False
                if c.get("pX") is not None and c.get("pZ") is not None:
                    px, pz = float(c["pX"]), float(c["pZ"])
                elif cal is not None and c.get("x") is not None and c.get("y") is not None:
                    v = np.array([c["x"], c["y"], 1.0])
                    px, pz, xy = float(v @ cal[0]), float(v @ cal[1]), True
                hd = e.get("hitData") or {}
                rows.append({
                    "game": pk, "date": date, "src": f"{tag} (Gameday x/y)" if xy else tag,
                    "type": (det.get("type") or {}).get("code"),
                    "speed": pd.get("startSpeed"), "spin": br.get("spinRate"),
                    "ivb": br.get("breakVerticalInduced", c.get("pfxZ")), "pfx_x": c.get("pfxX"),
                    "ext": pd.get("extension"),
                    "px": px, "pz": pz, "top": pd.get("strikeZoneTop"), "bot": pd.get("strikeZoneBottom"),
                    "code": det.get("code"), "inplay": bool(det.get("isInPlay")),
                    "bat_side": (m.get("batSide") or {}).get("code"),
                    "p_hand": (m.get("pitchHand") or {}).get("code"),
                    "balls": balls, "strikes": strikes, "first": j == 0,
                    "terminal": j == len(evs) - 1 and complete, "event": event, "risp": risp,
                    "traj": hd.get("trajectory"), "hc": (hd.get("coordinates") or {}),
                    "inning": (play.get("about") or {}).get("inning"),
                })
                cnt = e.get("count") or {}
                balls, strikes = int(cnt.get("balls", balls)), int(cnt.get("strikes", strikes))
    return rows


def pct(n, d, nd=1):
    return round(100.0 * n / d, nd) if d else None


def mix(rows: list[dict]) -> list[dict]:
    c = Counter(r["type"] for r in rows if r["type"] not in SKIP_TYPES)
    n = sum(c.values())
    return [{"type": t, "pitches": k, "usage": pct(k, n)} for t, k in c.most_common()] if n else []


def build_arsenal(rows: list[dict], throws: str, src: str) -> dict:
    tracked = [r for r in rows if r["type"] not in SKIP_TYPES]
    n = len(tracked)
    by_t = defaultdict(list)
    for r in tracked:
        by_t[r["type"]].append(r)
    vs_l = [r for r in tracked if r["bat_side"] == "L"]
    vs_r = [r for r in tracked if r["bat_side"] == "R"]
    cl, cr = Counter(r["type"] for r in vs_l), Counter(r["type"] for r in vs_r)
    sign = -1.0 if throws == "R" else 1.0
    arsenal = []
    for t, grp in sorted(by_t.items(), key=lambda kv: -len(kv[1])):
        sp = sorted(float(r["speed"]) for r in grp if r["speed"])
        spins = [float(r["spin"]) for r in grp if r["spin"]]
        ivb = [float(r["ivb"]) for r in grp if r["ivb"] is not None]
        hb = [sign * float(r["pfx_x"]) for r in grp if r["pfx_x"] is not None]
        ext = [float(r["ext"]) for r in grp if r["ext"]]
        sw = sum(1 for r in grp if r["code"] in base.API_SWING)
        wh = sum(1 for r in grp if r["code"] in base.API_WHIFF)
        q = (lambda p: round(float(np.percentile(sp, p)), 1)) if sp else (lambda p: None)
        hb_p = round(statistics.mean(hb), 1) if hb else None
        arsenal.append({
            "type": t, "name": t, "usage": pct(len(grp), n), "pitches": len(grp),
            "velo": round(statistics.mean(sp), 1) if sp else None,
            "velo_p25": q(25), "velo_p75": q(75), "velo_p90": q(90), "velo_n": len(sp),
            "max_velo": round(max(sp), 1) if sp else None,
            "spin": round(statistics.mean(spins)) if spins else None,
            "ivb": round(statistics.mean(ivb), 1) if ivb else None,
            "hb_pitcher": hb_p, "hb_hitter": -hb_p if hb_p is not None else None,
            "extension": round(statistics.mean(ext), 1) if ext else None,
            "whiff": pct(wh, sw), "ps_stuff": None, "xwoba": None,
            "usage_l": pct(cl[t], len(vs_l)), "pitches_l": cl[t],
            "usage_r": pct(cr[t], len(vs_r)), "pitches_r": cr[t],
            "source": src,
        })
    two_k = [r for r in tracked if r["strikes"] == 2]
    first = [r for r in tracked if r["balls"] == 0 and r["strikes"] == 0]
    ahead = [r for r in tracked if r["balls"] > r["strikes"]]
    risp = [r for r in tracked if r["risp"]]
    platoon = {"vs_LHB": mix(vs_l) if len(vs_l) >= 8 else [], "vs_RHB": mix(vs_r) if len(vs_r) >= 8 else []}
    count_mix = {"overall": mix(tracked), "0-0": mix(first), "2_strikes": mix(two_k)}
    chm = {}
    for key, grp in (("overall", tracked), ("0-0", first), ("hitter_ahead", ahead), ("2_strikes", two_k), ("risp", risp)):
        chm[key] = {
            "vs_LHB": mix([r for r in grp if r["bat_side"] == "L"]),
            "vs_RHB": mix([r for r in grp if r["bat_side"] == "R"]),
        }
    return {
        "pitches": n, "arsenal": arsenal, "platoon": platoon, "count_mix": count_mix,
        "usage_by_count": {"0-0": count_mix["0-0"], "2_strikes": count_mix["2_strikes"], "hitter_ahead": mix(ahead)},
        "count_hand_mix": chm, "hand_n": {"vs_LHH": len(vs_l), "vs_RHH": len(vs_r)},
        "games": len({r["game"] for r in rows}),
    }


def heat(rows: list[dict], split_key: str) -> dict:
    g = {"R": base.empty_grid(), "L": base.empty_grid()}
    kept, raw = Counter(), 0
    for r in rows:
        raw += 1
        hand = r[split_key]
        if r["px"] is None or r["pz"] is None or hand not in g:
            continue
        i = base.cell(r["px"], r["pz"], r["top"], r["bot"], X_EDGES, Z_EDGES)
        gg = g[hand]
        gg["located"] += 1
        kept[r["src"]] += 1
        if r["code"] in base.API_SWING:
            gg["swings"][i] += 1
        if r["code"] in base.API_WHIFF:
            gg["whiffs"][i] += 1
        if r["terminal"] and r["event"] and r["event"] not in base.API_NON_AB:
            gg["ab"][i] += 1
            gg["tb"][i] += base.API_TB.get(r["event"], 0)
    return {"located": g["R"]["located"] + g["L"]["located"], "vs_r": g["R"], "vs_l": g["L"],
            "raw": raw, "kept": sum(kept.values()), "sources": dict(kept)}


def bucket(rows: list[dict]) -> dict:
    term = [r for r in rows if r["terminal"]]
    ev = Counter(r["event"] for r in term)
    singles, doubles, triples, hr = ev["Single"], ev["Double"], ev["Triple"], ev["Home Run"]
    bb = ev["Walk"] + ev["Intent Walk"]
    ibb, hbp = ev["Intent Walk"], ev["Hit By Pitch"]
    sf = ev["Sac Fly"] + ev["Sac Fly Double Play"]
    pa = len(term)
    ab = sum(1 for r in term if r["event"] not in base.API_NON_AB)
    h = singles + doubles + triples + hr
    tb = singles + 2 * doubles + 3 * triples + 4 * hr
    obp_den = ab + bb + hbp + sf
    obp = (h + bb + hbp) / obp_den if obp_den else None
    slg = tb / ab if ab else None
    w = FG_WOBA_W
    den = ab + bb - ibb + hbp + sf
    woba = round((w["bb"] * (bb - ibb) + w["hbp"] * hbp + w["single"] * singles + w["double"] * doubles
                  + w["triple"] * triples + w["hr"] * hr) / den, 3) if den else None
    sw = sum(1 for r in rows if r["code"] in base.API_SWING)
    wh = sum(1 for r in rows if r["code"] in base.API_WHIFF)
    fp = [r for r in rows if r["first"]]
    fps = sum(1 for r in fp if r["code"] in base.API_SWING)
    bip = sum(1 for r in rows if r["inplay"])
    gb = sum(1 for r in rows if r["inplay"] and r["traj"] == "ground_ball")
    return {
        "pitches": len(rows), "pa": pa, "ab": ab, "h": h,
        "ops": round(obp + slg, 3) if obp is not None and slg is not None else None, "woba": woba,
        "first_pitch_swing_pct": pct(fps, len(fp)), "whiff_pct": pct(wh, sw), "swing_pct": pct(sw, len(rows)),
        "gb": gb, "bip": bip, "gb_pct": pct(gb, bip), "tb": tb, "bb": bb, "ibb": ibb, "hbp": hbp, "sf": sf,
        "singles": singles, "doubles": doubles, "triples": triples, "hr": hr, "swings": sw, "whiffs": wh,
        "first_pitches": len(fp), "first_pitch_swings": fps, "bunts": 0,
        "sb_from_1b": 0, "sb_from_2b": 0, "sb_from_3b": 0, "games": len({r["game"] for r in rows}),
        "bunts_per_162": 0.0, "sb_1b_per_162": 0.0, "sb_2b_per_162": 0.0, "sb_3b_per_162": 0.0,
    }


def by_type(rows: list[dict]) -> list[dict]:
    groups = defaultdict(list)
    for r in rows:
        name = PITCH_NAME.get(r["type"])
        if name:
            groups[name].append(r)
    out = []
    for name, grp in sorted(groups.items(), key=lambda kv: -len(kv[1])):
        out.append({"pitch_type": name, **bucket(grp)})
    return out


def spray(rows: list[dict], season_tag: str) -> list[dict]:
    pts = []
    for r in rows:
        if not (r["terminal"] and r["inplay"]):
            continue
        hc = r["hc"]
        if hc.get("coordX") is None or hc.get("coordY") is None:
            continue
        x, y = base_gameday_ft(hc["coordX"], hc["coordY"])
        pts.append({
            "x_ft": x, "y_ft": y, "hit": HIT_CODE.get(r["event"], "OUT"), "event": r["event"],
            "coord": "mlb_gameday_feet", "source": "statsapi_" + season_tag.lower().replace(" ", "_"),
            "season": season_tag, "risp": r["risp"], "two_strikes": r["strikes"] == 2,
            "empty_bases": False, "strikes": r["strikes"], "game_date": r["date"],
            "game_date_sort": r["date"], "inning": r["inning"], "pitcher_hand": r["p_hand"],
            "trajectory": r["traj"],
        })
    pts.sort(key=lambda p: p["game_date_sort"] or "", reverse=True)
    return pts


def base_gameday_ft(cx, cy):
    return round(2.5 * (float(cx) - 125.42), 2), round(2.5 * (198.27 - float(cy)), 2)


def yoan() -> dict:
    """LMB 2025 / LMP 2026 feeds carry Gameday x/y only (no pitch type or velo), so the
    arsenal comes from the latest tracked season (2022 MLB Mets + AAA Syracuse)."""
    cal = calibrate()
    xy = (cal[0], cal[1])
    lmb = pitch_rows(661255, "pitcher", 23, 2025, "LMB 2025", cal=xy)
    lmp = pitch_rows(661255, "pitcher", 17, 2026, "LMP 2026", cal=xy)
    mlb22 = pitch_rows(661255, "pitcher", 1, 2022, "MLB 2022")
    aaa22 = pitch_rows(661255, "pitcher", 11, 2022, "AAA 2022")
    tracked = [r for r in mlb22 + aaa22 if r["type"] not in SKIP_TYPES]
    src = "MLB StatsAPI pitch tracking 2022: MLB New York Mets + AAA Syracuse (latest tracked pitch types)"
    ars = build_arsenal(tracked, "R", src)
    hm = heat(lmb + lmp, "bat_side")
    return {
        "arsenal": ars, "heat": hm, "arsenal_source": src,
        "heat_window": "LMB 2025 Laguna + LMP 2026 Los Mochis (Gameday x/y calibrated to pX/pZ)",
        "n": {"lmb_2025": len(lmb), "lmp_2026": len(lmp), "mlb_2022": len(mlb22), "aaa_2022": len(aaa22),
              "tracked_types": len(tracked)},
        "calibration_n": cal[2],
    }


def dunston() -> dict:
    rows = pitch_rows(595937, "batter", 23, 2023, "ALPB 2023")
    tracked = [r for r in rows if r["px"] is not None]
    vs_r = [r for r in rows if r["p_hand"] == "R"]
    vs_l = [r for r in rows if r["p_hand"] == "L"]
    pts = spray(rows, "ALPB 2023")
    risp_pts = [p for p in pts if p["risp"]]
    two_pts = [p for p in pts if p["two_strikes"]]
    return {
        "overall": bucket(rows),
        "by_pitch_type": by_type(rows),
        "vs_r_by_pitch_type": by_type(vs_r),
        "vs_l_by_pitch_type": by_type(vs_l),
        "risp_by_pitch_type": by_type([r for r in rows if r["risp"]]),
        "risp_vs_r_by_pitch_type": by_type([r for r in vs_r if r["risp"]]),
        "risp_vs_l_by_pitch_type": by_type([r for r in vs_l if r["risp"]]),
        "non_risp_vs_r_by_pitch_type": by_type([r for r in vs_r if not r["risp"]]),
        "non_risp_vs_l_by_pitch_type": by_type([r for r in vs_l if not r["risp"]]),
        "pre2k_vs_r_by_pitch_type": by_type([r for r in vs_r if r["strikes"] < 2]),
        "pre2k_vs_l_by_pitch_type": by_type([r for r in vs_l if r["strikes"] < 2]),
        "twok_vs_r_by_pitch_type": by_type([r for r in vs_r if r["strikes"] == 2]),
        "twok_vs_l_by_pitch_type": by_type([r for r in vs_l if r["strikes"] == 2]),
        "spray_points": pts,
        "spray_splits": [
            {"split": "all", "n": len(pts), "points": pts},
            {"split": "risp", "n": len(risp_pts), "points": risp_pts},
            {"split": "two_strikes", "n": len(two_pts), "points": two_pts},
        ],
        "heat": heat(rows, "p_hand"),
        "n": {"pitches": len(rows), "located": len(tracked), "vs_r": len(vs_r), "vs_l": len(vs_l)},
    }


def main() -> None:
    out = {"yoan_lopez": yoan(), "dunston": dunston()}
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    y, d = out["yoan_lopez"], out["dunston"]
    print("yoan", y["n"], "pitches", y["arsenal"]["pitches"], "heat", y["heat"]["located"], y["heat"]["sources"])
    for a in y["arsenal"]["arsenal"]:
        print("  ", {k: a[k] for k in ("type", "usage", "pitches", "velo", "velo_p25", "velo_p75", "spin", "ivb", "hb_pitcher", "whiff")})
    print("dunston", d["n"], "overall", {k: d["overall"][k] for k in ("pa", "ab", "h", "ops", "woba", "whiff_pct", "gb_pct")},
          "spray", len(d["spray_points"]), "heat", d["heat"]["located"])
    print("  types", [(b["pitch_type"], b["pitches"]) for b in d["by_pitch_type"]])


if __name__ == "__main__":
    main()
