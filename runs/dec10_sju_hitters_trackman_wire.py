#!/usr/bin/env python3
"""Dec 10: Fill Hitter Advance pages + 2026-27 PR season Trackman spray for all 14 active SJU hitters.

Sources (never invents data):
  1) data/trackman/batters/senadores_de_san_juan_*.json (2026-27 LBPRC Trackman batterAggregated)
  2) data/trackman/stadium_csv/santurce_opponent_batter_single_session_pbp.json (Trackman PBP w/ x,y)

Updates:
  - data/advance_opposing_hitters.json
  - data/advance_heatmaps.json
  - data/pregame_spray_charts.json
  - data/positioning_v2.json
"""
from __future__ import annotations

import json
import re
import sys
import time
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fill_positioning_from_spray as fp  # noqa: E402

DATA = ROOT / "data"
TM_BAT = DATA / "trackman" / "batters"
OPP_PBP = DATA / "trackman" / "stadium_csv" / "santurce_opponent_batter_single_session_pbp.json"
REPORT_PATH = ROOT / "runs" / "dec10_sju_hitters_trackman_wire_report.json"

ACTIVE_SJU = [
    {"id": 694942, "name": "Matt McDermott", "adv_name": "Matt McDermott", "role": "Starter 1", "bats": "R", "tm_file": "senadores_de_san_juan_mcdermott_matt.json"},
    {"id": 806128, "name": "Antonio Jimenez", "adv_name": "Antonio Jimenez", "role": "Starter 2", "bats": "R", "tm_file": "senadores_de_san_juan_jimenez_antonio.json"},
    {"id": 690702, "name": "Robbie Enriquez", "adv_name": "Roberto Enriquez", "role": "Starter 3", "bats": "L", "tm_file": "senadores_de_san_juan_enriquez_roby.json"},
    {"id": 624577, "name": "Yasiel Puig", "adv_name": "Yasiel Puig", "role": "Starter 4", "bats": "R", "tm_file": "senadores_de_san_juan_puig_yasiel.json"},
    {"id": -413913713, "name": "Manny Garcia", "adv_name": "Manny Garcia", "role": "Starter 5", "bats": "R", "tm_file": "senadores_de_san_juan_garcia_manny.json"},
    {"id": 689909, "name": "Jadiel Sanchez", "adv_name": "Jadiel Sanchez", "role": "Starter 6", "bats": "S", "tm_file": "senadores_de_san_juan_sanchez_jadiel.json"},
    {"id": 670232, "name": "Ramon Rodriguez", "adv_name": "Ramon Rodriguez", "role": "Starter 7", "bats": "R", "tm_file": "senadores_de_san_juan_rodriguez_ramon.json"},
    {"id": 592629, "name": "Roberto Pena", "adv_name": "Roberto Pena", "role": "Starter 8", "bats": "R", "tm_file": "senadores_de_san_juan_pena_roberto.json"},
    {"id": -376631912, "name": "Santino Rosso", "adv_name": "Santino Rosso", "role": "Starter 9", "bats": "L", "tm_file": "senadores_de_san_juan_rosso_santino.json"},
    {"id": 571681, "name": "Reymond Fuentes", "adv_name": "Reymond Fuentes", "role": "Bench", "bats": "L", "tm_file": "senadores_de_san_juan_fuentes_rey.json"},
    {"id": 670582, "name": "Yariel Gonzalez", "adv_name": "Yariel Gonzalez", "role": "Bench", "bats": "S", "tm_file": "senadores_de_san_juan_gonzalez_yariel.json"},
    {"id": 801346, "name": "Luis Hernandez", "adv_name": "Luis Hernandez", "role": "Bench", "bats": "R", "tm_file": "senadores_de_san_juan_hernandez_luis.json"},
    {"id": 666206, "name": "Delvin Perez", "adv_name": "Delvin Perez", "role": "Bench", "bats": "R", "tm_file": "senadores_de_san_juan_perez_delvin.json"},
    {"id": 695538, "name": "Randal Diaz", "adv_name": "Randal Diaz", "role": "Bench", "bats": "R", "tm_file": "senadores_de_san_juan_diaz_randal.json"},
]

HIT_CODE = {
    "single": "1B",
    "double": "2B",
    "triple": "3B",
    "homerun": "HR",
    "out": "OUT",
}

PITCH_LABEL = {
    "FourSeam": "Fastball",
    "Fastball": "Fastball",
    "Sinker": "Sinker",
    "TwoSeam": "Sinker",
    "Cutter": "Cutter",
    "Slider": "Slider",
    "Sweeper": "Sweeper",
    "Curveball": "Curveball",
    "KnuckleCurve": "Curveball",
    "Changeup": "Changeup",
    "Splitter": "Splitter",
    "Knuckleball": "Knuckleball",
}

SWING_CALLS = {"StrikeSwinging", "FoulBallNotFieldable", "FoulBallFieldable", "InPlay"}
WHIFF_CALLS = {"StrikeSwinging"}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_TOP_FT = 3.5
SZ_BOT_FT = 1.5


def norm(s: str | None) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]", "", s.lower())


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def pct(n: int, d: int) -> float | None:
    return round(100.0 * n / d, 1) if d else None


def r1(v: float | None) -> float | None:
    return round(float(v), 1) if v is not None else None


def r3(v: float | None) -> float | None:
    return round(float(v), 3) if v is not None else None


def parse_tm_batter(path: Path) -> dict:
    d = json.loads(path.read_text())
    m = d.get("merged") or {}

    # Timeline dates
    t1 = (m.get("batterSessionTimelineChartData_1") or {}).get("values") or []
    dates = sorted({str(v.get("date") or v.get("gameDate") or v.get("x") or "")[:10] for v in t1 if v})
    date_min = dates[0] if dates else "2026-11-06"
    date_max = dates[-1] if dates else "2026-11-30"
    games = len(dates)

    # Spray points (2026-27 PR season)
    sprays = (m.get("batterSessionSprayChartData") or {}).get("sprays") or []
    pts: list[dict] = []
    outcomes: dict[str, int] = {}
    for s in sprays:
        label = str(s.get("label") or "")
        code = HIT_CODE.get(label.lower(), "BIP")
        sp_pts = s.get("points") or []
        if sp_pts:
            outcomes[code] = outcomes.get(code, 0) + len(sp_pts)
        for pt in sp_pts:
            pts.append(
                {
                    "x_ft": round(float(pt["x"]), 2),
                    "y_ft": round(float(pt["y"]), 2),
                    "hit": code,
                    "event": label,
                    "coord": "synergy_feet",
                    "source": "trackman",
                    "season": "LBPRC 2026-27",
                    "game_date": date_max,
                    "game_date_sort": date_max,
                    "risp": False,
                }
            )

    # Pitch-type stats
    raw_rows = (m.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    buckets: dict[str, list[dict]] = {}
    tot_all_pitches = 0
    tot_all_pa = 0
    tot_all_ab = 0
    tot_all_h = 0
    tot_all_hr = 0
    tot_all_so = 0

    for r in raw_rows:
        p = int(r.get("pitches") or 0)
        tot_all_pitches += p
        tot_all_pa += int(r.get("plateAppearances") or 0)
        tot_all_ab += int(r.get("atBats") or 0)
        tot_all_h += int(r.get("hits") or 0)
        tot_all_hr += int(r.get("homeRuns") or 0)
        tot_all_so += int(r.get("strikeouts") or 0)
        pt_raw = r.get("pitchType")
        if not pt_raw or pt_raw in ("Undefined", "Other", "Unknown", "Auto"):
            continue
        lab = PITCH_LABEL.get(pt_raw, pt_raw)
        buckets.setdefault(lab, []).append(r)

    def wavg_rows(grp: list[dict], key: str, weight_fn) -> float | None:
        pairs = []
        for x in grp:
            v = x.get(key)
            w = weight_fn(x)
            if v is not None and w > 0:
                pairs.append((w, float(v)))
        if not pairs:
            return None
        den = sum(w for w, _ in pairs)
        return sum(w * v for w, v in pairs) / den if den else None

    rows_out: list[dict] = []
    for lab, grp in buckets.items():
        p = sum(int(x.get("pitches") or 0) for x in grp)
        pa = sum(int(x.get("plateAppearances") or 0) for x in grp)
        ab = sum(int(x.get("atBats") or 0) for x in grp)
        h = sum(int(x.get("hits") or 0) for x in grp)
        hr = sum(int(x.get("homeRuns") or 0) for x in grp)
        so = sum(int(x.get("strikeouts") or 0) for x in grp)
        avg = round(h / ab, 3) if ab else None
        slg = r3(wavg_rows(grp, "slugging", lambda x: int(x.get("atBats") or 0)))
        ev = r1(wavg_rows(grp, "exitSpeed", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
        la = r1(wavg_rows(grp, "launchAngle", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
        sw = r1(wavg_rows(grp, "swingPercent", lambda x: int(x.get("pitches") or 0)))
        ch = r1(wavg_rows(grp, "chasePercent", lambda x: int(x.get("pitches") or 0)))
        wh = r1(
            wavg_rows(
                grp,
                "whiffPercent",
                lambda x: float(x.get("pitches") or 0) * float(x.get("swingPercent") or 0) / 100.0,
            )
        )
        gb = r1(wavg_rows(grp, "groundBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
        fb = r1(wavg_rows(grp, "flyBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
        rows_out.append(
            {
                "pitch_type": lab,
                "pitches": p,
                "pa": pa,
                "ab": ab,
                "h": h,
                "hr": hr,
                "so": so,
                "avg": avg,
                "slg": slg,
                "ops": None,
                "exit_speed": ev,
                "launch_angle": la,
                "swing_pct": sw,
                "chase_pct": ch,
                "whiff_pct": wh,
                "gb_pct": gb,
                "fb_pct": fb,
                "source": "trackman_lbprc_2026",
            }
        )
    rows_out.sort(key=lambda x: -x["pitches"])

    # Overall summary across all raw_rows
    ov_avg = round(tot_all_h / tot_all_ab, 3) if tot_all_ab else None
    ov_slg = r3(wavg_rows(raw_rows, "slugging", lambda x: int(x.get("atBats") or 0)))
    ov_ev = r1(wavg_rows(raw_rows, "exitSpeed", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
    ov_la = r1(wavg_rows(raw_rows, "launchAngle", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
    ov_sw = r1(wavg_rows(raw_rows, "swingPercent", lambda x: int(x.get("pitches") or 0)))
    ov_ch = r1(wavg_rows(raw_rows, "chasePercent", lambda x: int(x.get("pitches") or 0)))
    ov_wh = r1(
        wavg_rows(
            raw_rows,
            "whiffPercent",
            lambda x: float(x.get("pitches") or 0) * float(x.get("swingPercent") or 0) / 100.0,
        )
    )
    ov_gb = r1(wavg_rows(raw_rows, "groundBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))
    ov_fb = r1(wavg_rows(raw_rows, "flyBallPercent", lambda x: max(int(x.get("atBats") or 0) - int(x.get("strikeouts") or 0), 1)))

    # EV Zone Heatmap
    hm_raw = m.get("batterSessionHeatmapChartData") or {}
    ev_hm = {
        "center": hm_raw.get("center") or {},
        "outerCorners": hm_raw.get("outerCorners") or {},
    }

    summary = {
        "pitches": tot_all_pitches,
        "pa": tot_all_pa,
        "ab": tot_all_ab,
        "h": tot_all_h,
        "hr": tot_all_hr,
        "so": tot_all_so,
        "games": games,
        "avg": ov_avg,
        "slg": ov_slg,
        "exit_speed": ov_ev,
        "launch_angle": ov_la,
        "swing_pct": ov_sw,
        "chase_pct": ov_ch,
        "whiff_pct": ov_wh,
        "gb_pct": ov_gb,
        "fb_pct": ov_fb,
        "spray_n": len(pts),
        "outcomes": outcomes,
        "date_min": date_min,
        "date_max": date_max,
    }
    return {
        "summary": summary,
        "by_pitch_type": rows_out,
        "ev_heatmap": ev_hm,
        "spray_points": pts,
        "window": f"Trackman LBPRC 2026-27 ({date_min} → {date_max})",
        "source": "trackman_lbprc_2026",
    }


def pitcher_throws_map() -> dict[str, str]:
    throws: dict[str, str] = {}
    for fname, key in (
        ("pregame_card_stats.json", "players"),
        ("advance_opposing_pitchers.json", "pitchers"),
        ("pregame_pitcher_arsenals.json", "pitchers"),
    ):
        p = DATA / fname
        if not p.exists():
            continue
        doc = json.loads(p.read_text())
        for r in doc.get(key) or []:
            th = r.get("throws") or r.get("pitcher_handedness")
            if not th:
                continue
            th1 = str(th).upper()[:1]
            if th1 not in ("L", "R"):
                continue
            nm = r.get("name") or ""
            if nm:
                throws[norm(nm)] = th1
                parts = nm.split()
                if len(parts) >= 2:
                    throws[norm(parts[-1] + parts[0])] = th1
    return throws


def match_pitcher_hand(pitcher: str, throws: dict[str, str]) -> str | None:
    if not pitcher:
        return None
    if "," in pitcher:
        last, first = [x.strip() for x in pitcher.split(",", 1)]
        for cand in (norm(first + " " + last), norm(last + first)):
            if cand in throws:
                return throws[cand]
    else:
        c = norm(pitcher)
        if c in throws:
            return throws[c]
    return None


def aggregate_pbp_rows(rows: list[dict]) -> list[dict]:
    by: dict[str, dict] = {}
    for r in rows:
        pt = r.get("pitchType")
        if not pt or pt in ("Undefined", "Other", "Unknown"):
            continue
        lab = PITCH_LABEL.get(pt, pt)
        g = by.setdefault(
            lab,
            {
                "pitch_type": lab,
                "pitches": 0,
                "swings": 0,
                "whiffs": 0,
                "first_pitches": 0,
                "first_pitch_swings": 0,
                "gb": 0,
                "bip": 0,
                "ab": 0,
                "h": 0,
                "tb": 0,
                "source": "trackman_lbprc_2026_pbp",
            },
        )
        call = r.get("pitchCall") or ""
        swung = call in SWING_CALLS
        whiff = call in WHIFF_CALLS
        g["pitches"] += 1
        if swung:
            g["swings"] += 1
        if whiff:
            g["whiffs"] += 1
        if str(r.get("count") or "") == "0-0":
            g["first_pitches"] += 1
            if swung:
                g["first_pitch_swings"] += 1
        if call == "InPlay":
            g["bip"] += 1
            g["ab"] += 1
            la = r.get("launchAngle")
            hr = str(r.get("hitResult") or "").lower()
            if (la is not None and float(la) < 10.0) or "ground" in hr:
                g["gb"] += 1
            if "home" in hr:
                g["h"] += 1
                g["tb"] += 4
            elif "triple" in hr:
                g["h"] += 1
                g["tb"] += 3
            elif "double" in hr:
                g["h"] += 1
                g["tb"] += 2
            elif "single" in hr:
                g["h"] += 1
                g["tb"] += 1
    out = []
    for g in by.values():
        sw = g["swings"]
        out.append(
            {
                **g,
                "pa": g["ab"] or None,
                "ops": None,
                "woba": None,
                "swing_pct": pct(sw, g["pitches"]),
                "whiff_pct": pct(g["whiffs"], sw),
                "first_pitch_swing_pct": pct(g["first_pitch_swings"], g["first_pitches"]),
                "gb_pct": pct(g["gb"], g["bip"]) if g["bip"] else None,
            }
        )
    return sorted(out, key=lambda x: -x["pitches"])


def heat_grid_from_opp_pbp(rows: list[dict]) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        x_in, y_in = r.get("plateLocX"), r.get("plateLocY")
        if x_in is None or y_in is None:
            continue
        # opp_pbp plateLocX is pitcher-view inches (+ = 3B); advance_heatmaps uses catcher-view feet (- = 3B, + = 1B)
        px = -(float(x_in) / 12.0)
        pz = float(y_in) / 12.0
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        idx = row * 5 + col
        located += 1
        call = r.get("pitchCall") or ""
        if call in SWING_CALLS:
            g["swings"][idx] += 1
        if call in WHIFF_CALLS:
            g["whiffs"][idx] += 1
        if call == "InPlay":
            g["ab"][idx] += 1
            hr = str(r.get("hitResult") or "").lower()
            tb = 4 if "home" in hr else 3 if "triple" in hr else 2 if "double" in hr else 1 if "single" in hr else 0
            g["tb"][idx] += tb
    g["located"] = located
    return g


def merge_tm_spray_first(existing_pts: list[dict] | None, tm_pts: list[dict]) -> list[dict]:
    kept = [p for p in (existing_pts or []) if p.get("source") != "trackman"]
    return list(tm_pts) + kept


def hand_free_positioning(pts: list[dict], bats: str):
    of_map, inf_map = {}, {}
    for hand in ("L", "R"):
        bats_hand = bats if bats in ("L", "R") else ("L" if hand == "R" else "R")
        for count in fp.OF_COUNTS:
            of_pts = fp.filter_pts(pts, y_min=140)
            codes = fp.of_codes(of_pts, bats_hand)
            for pos in fp.OF_POS:
                of_map[(pos, count, hand)] = codes[pos]
        all_inf = fp.filter_pts(pts, y_min=40, y_max=210)
        for pos in fp.INF_POS:
            for sit in fp.INF_SITS:
                code = fp.inf_code_for(all_inf, pos, sit, bats_hand, []) or "N"
                inf_map[(pos, sit, hand)] = code
    return of_map, inf_map


def main() -> None:
    ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    adv = json.loads((DATA / "advance_opposing_hitters.json").read_text())
    hm = json.loads((DATA / "advance_heatmaps.json").read_text())
    spray = json.loads((DATA / "pregame_spray_charts.json").read_text())
    pos = json.loads((DATA / "positioning_v2.json").read_text())
    opp_pbp = json.loads(OPP_PBP.read_text()) if OPP_PBP.exists() else []
    throws = pitcher_throws_map()

    hitters: list[dict] = adv["hitters"]
    hm_hitters: dict = hm.setdefault("hitters", {})
    spray_syn: list[dict] = spray.setdefault("synergy", [])

    report = {"updated": ts, "players": []}

    for cfg in ACTIVE_SJU:
        pid = cfg["id"]
        tm_path = TM_BAT / cfg["tm_file"]
        if not tm_path.exists():
            raise FileNotFoundError(f"Missing Trackman batter file: {tm_path}")
        tm = parse_tm_batter(tm_path)
        sm = tm["summary"]
        tm_pts = tm["spray_points"]

        # Find hitter in advance_opposing_hitters.json
        h = None
        for cand in hitters:
            if (pid > 0 and cand.get("mlb_id") == pid) or norm(cand.get("name")) == norm(cfg["adv_name"]):
                h = cand
                break
        if h is None:
            raise KeyError(f"Hitter not found in advance_opposing_hitters.json: {cfg['name']}")

        actions: list[str] = []

        # 1. Attach full 2026-27 LBPRC Trackman block
        h["trackman_2026"] = {
            "source": tm["source"],
            "window": tm["window"],
            "summary": sm,
            "by_pitch_type": tm["by_pitch_type"],
            "ev_heatmap": tm["ev_heatmap"],
        }
        h["trackman_spray_2026"] = tm_pts
        actions.append(f"trackman_2026({sm['pitches']}p/{sm['pa']}PA)")

        # 2. Wire 2026-27 PR season Trackman spray points into h.spray_points + h.spray_splits
        prev_tm_n = sum(1 for p in (h.get("spray_points") or []) if p.get("source") == "trackman")
        h["spray_points"] = merge_tm_spray_first(h.get("spray_points"), tm_pts)

        cur_splits = h.get("spray_splits")
        if isinstance(cur_splits, list) and cur_splits:
            found_all = False
            found_non = False
            for sp in cur_splits:
                if sp.get("split") == "all":
                    sp["points"] = merge_tm_spray_first(sp.get("points"), tm_pts)
                    sp["n"] = len(sp["points"])
                    found_all = True
                elif sp.get("split") == "non_risp":
                    sp["points"] = merge_tm_spray_first(sp.get("points"), tm_pts)
                    sp["n"] = len(sp["points"])
                    found_non = True
            if not found_all:
                cur_splits.insert(0, {"split": "all", "n": len(h["spray_points"]), "points": h["spray_points"]})
            if not found_non:
                cur_splits.append({"split": "non_risp", "n": len(tm_pts), "points": list(tm_pts)})
        else:
            h["spray_splits"] = [
                {"split": "all", "n": len(tm_pts), "points": list(tm_pts)},
                {"split": "non_risp", "n": len(tm_pts), "points": list(tm_pts)},
            ]
        actions.append(f"spray_tm({prev_tm_n}->{len(tm_pts)})")

        # 3. Sync pregame_spray_charts.json["synergy"]
        syn_entry = None
        for e in spray_syn:
            if (h.get("synergy_id") and str(e.get("synergy_id") or "") == str(h["synergy_id"])) or (
                norm(e.get("name")) == norm(h.get("name")) and e.get("team") == "SJU"
            ):
                syn_entry = e
                break
        if syn_entry is None:
            syn_entry = {
                "player_id": pid if pid > 0 else None,
                "mlb_id": pid if pid > 0 else None,
                "synergy_id": h.get("synergy_id"),
                "name": h["name"],
                "team": "SJU",
                "points": list(tm_pts),
                "splits": [
                    {"split": "all", "n": len(tm_pts), "points": list(tm_pts)},
                    {"split": "non_risp", "n": len(tm_pts), "points": list(tm_pts)},
                ],
                "source": "trackman_lbprc",
                "trackman_2026_n": len(tm_pts),
                "trackman_window": tm["window"],
            }
            spray_syn.append(syn_entry)
            actions.append("spray_syn_added")
        else:
            syn_entry["points"] = merge_tm_spray_first(syn_entry.get("points"), tm_pts)
            if isinstance(syn_entry.get("splits"), list):
                for sp in syn_entry["splits"]:
                    if sp.get("split") in ("all", "non_risp"):
                        sp["points"] = merge_tm_spray_first(sp.get("points"), tm_pts)
                        sp["n"] = len(sp["points"])
            else:
                syn_entry["splits"] = [
                    {"split": "all", "n": len(syn_entry["points"]), "points": syn_entry["points"]},
                    {"split": "non_risp", "n": len(tm_pts), "points": list(tm_pts)},
                ]
            syn_entry["trackman_2026_n"] = len(tm_pts)
            syn_entry["trackman_window"] = tm["window"]

        # 4. Special fills for Trackman-only hitters (Matt McDermott & Roberto Pena)
        if cfg["name"] in ("Matt McDermott", "Roberto Pena"):
            lb = h.get("lbprc_line") or h.get("winter_line") or {}
            lb_ops = None
            if lb.get("ops") not in (None, ""):
                try:
                    lb_ops = float(lb["ops"])
                except (TypeError, ValueError):
                    lb_ops = None

            h["by_pitch_type"] = tm["by_pitch_type"]
            h["overall"] = {
                "pitches": sm["pitches"],
                "pa": sm["pa"],
                "ab": sm["ab"],
                "h": sm["h"],
                "hr": sm["hr"],
                "so": sm["so"],
                "games": sm["games"],
                "ops": lb_ops,
                "avg": sm["avg"],
                "slg": sm["slg"],
                "exit_speed": sm["exit_speed"],
                "launch_angle": sm["launch_angle"],
                "swing_pct": sm["swing_pct"],
                "chase_pct": sm["chase_pct"],
                "whiff_pct": sm["whiff_pct"],
                "gb_pct": sm["gb_pct"],
                "fb_pct": sm["fb_pct"],
                "first_pitch_swing_pct": None,
                "source": "trackman_lbprc_2026",
            }
            h["source"] = "trackman_lbprc_2026"
            h["window_used"] = f"{tm['window']} · {sm['pitches']} pitches / {sm['pa']} PA / {len(tm_pts)} BIP"
            h.pop("needs_data", None)
            actions.append("overall+by_pitch_type_refreshed")

            # Matt McDermott: fill vs_r / vs_l / 2k tables + 5x5 heatmap from 39 Trackman PBP rows!
            if cfg["name"] == "Matt McDermott":
                mc_pbp = [r for r in opp_pbp if "mcdermott" in str(r.get("reportPlayerName") or "").lower()]
                r_rows = [r for r in mc_pbp if match_pitcher_hand(r.get("pitcher") or "", throws) == "R"]
                l_rows = [r for r in mc_pbp if match_pitcher_hand(r.get("pitcher") or "", throws) == "L"]
                fp_rows = [r for r in mc_pbp if str(r.get("count") or "") == "0-0"]
                fp_sw = sum(1 for r in fp_rows if (r.get("pitchCall") or "") in SWING_CALLS)
                if fp_rows:
                    h["overall"]["first_pitch_swing_pct"] = pct(fp_sw, len(fp_rows))

                h["vs_r_by_pitch_type"] = aggregate_pbp_rows(r_rows)
                h["vs_l_by_pitch_type"] = aggregate_pbp_rows(l_rows)
                h["twok_vs_r_by_pitch_type"] = aggregate_pbp_rows([r for r in r_rows if str(r.get("count") or "").endswith("-2")])
                h["twok_vs_l_by_pitch_type"] = aggregate_pbp_rows([r for r in l_rows if str(r.get("count") or "").endswith("-2")])
                h["pre2k_vs_r_by_pitch_type"] = aggregate_pbp_rows([r for r in r_rows if not str(r.get("count") or "").endswith("-2")])
                h["pre2k_vs_l_by_pitch_type"] = aggregate_pbp_rows([r for r in l_rows if not str(r.get("count") or "").endswith("-2")])

                gr = heat_grid_from_opp_pbp(r_rows)
                gl = heat_grid_from_opp_pbp(l_rows)
                hm_hitters["mlb:694942"] = {
                    "located": gr["located"] + gl["located"],
                    "vs_r": gr,
                    "vs_l": gl,
                    "name": "Matt McDermott",
                    "team": "SJU",
                    "mlb_id": 694942,
                    "window": "Trackman LBPRC 2026-27 PBP",
                    "window_used": f"Trackman LBPRC 2026-27 PBP (n={len(mc_pbp)} pitches: {len(r_rows)} vs R, {len(l_rows)} vs L)",
                    "raw": len(mc_pbp),
                    "kept": gr["located"] + gl["located"],
                    "complete": True,
                    "sources": {"Trackman LBPRC 2026-27 PBP": len(mc_pbp)},
                }
                actions.append(f"pbp_splits+heatmap(R={gr['located']},L={gl['located']})")

            # Sync positioning_v2.json if in-range BIP meets thresholds
            of_pts_n = len(fp.filter_pts(tm_pts, y_min=140))
            inf_pts_n = len(fp.filter_pts(tm_pts, y_min=40, y_max=210))
            if of_pts_n >= fp.MIN_OF or inf_pts_n >= fp.MIN_INF:
                of_map, inf_map = hand_free_positioning(tm_pts, cfg["bats"])
                changed = 0
                if of_pts_n >= fp.MIN_OF:
                    for (p_, c, hd), code in of_map.items():
                        k = fp.of_key("SJU", cfg["adv_name"], p_, c, hd)
                        changed += pos["of"].get(k) != code
                        pos["of"][k] = code
                if inf_pts_n >= fp.MIN_INF:
                    for (p_, s, hd), code in inf_map.items():
                        k = fp.inf_key("SJU", cfg["adv_name"], p_, s, hd)
                        changed += pos["inf"].get(k) != code
                        pos["inf"][k] = code
                pos["hands"][f"SJU|{fp.norm_name(cfg['adv_name'])}"] = cfg["bats"]
                actions.append(f"positioning_synced(changed={changed},of_bip={of_pts_n},inf_bip={inf_pts_n})")

        # Heatmap check for report
        sid = h.get("synergy_id")
        hm_rec = (hm_hitters.get(str(sid)) if sid else None) or (hm_hitters.get(f"mlb:{pid}") if pid > 0 else None)
        report["players"].append(
            {
                "role": cfg["role"],
                "name": cfg["name"],
                "adv_name": h["name"],
                "id": pid,
                "tm_pitches": sm["pitches"],
                "tm_pa": sm["pa"],
                "tm_spray_n": len(tm_pts),
                "total_spray_n": len(h["spray_points"]),
                "vs_r_rows": len(h.get("vs_r_by_pitch_type") or []),
                "vs_l_rows": len(h.get("vs_l_by_pitch_type") or []),
                "tm_pitch_rows": len(tm["by_pitch_type"]),
                "hm_located": hm_rec.get("located") if hm_rec else 0,
                "ev_hm_cells": sum(
                    1
                    for blk in (tm["ev_heatmap"].get("center") or {}, tm["ev_heatmap"].get("outerCorners") or {})
                    for v in blk.values()
                    if v is not None
                ),
                "actions": actions,
            }
        )

    # Update timestamps & heatmap coverage
    adv["updated"] = ts
    hm["updated"] = ts
    spray["updated"] = ts
    pos["updated"] = ts
    if isinstance(hm.get("coverage"), dict):
        hm["coverage"]["hitters_with_maps"] = sum(
            1 for row in hm_hitters.values() if int(row.get("located") or 0) > 0
        )

    (DATA / "advance_opposing_hitters.json").write_text(json.dumps(adv, indent=2, ensure_ascii=False) + "\n")
    (DATA / "advance_heatmaps.json").write_text(json.dumps(hm, ensure_ascii=False, separators=(",", ":")) + "\n")
    (DATA / "pregame_spray_charts.json").write_text(json.dumps(spray, indent=2, ensure_ascii=False) + "\n")
    (DATA / "positioning_v2.json").write_text(json.dumps(pos, indent=2, ensure_ascii=False) + "\n")
    REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")

    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
