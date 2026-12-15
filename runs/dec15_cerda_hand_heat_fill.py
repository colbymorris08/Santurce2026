#!/usr/bin/env python3
"""Fill Junior Cerda hand-split usages + whiff heatmaps from Trackman PBP.

Uses data/trackman/pbp/pitcher_cerda_junior.json (pitchCall + xy) and
runs/dec15_cerda_hand_locations.json to assign batter hand via location
membership (47 LHH / 50 RHH). Never invents SLG — pitcher PBP has no hitResult.
"""
from __future__ import annotations

import json
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec15_cerda_hand_heat_report.json"

CODE = {
    "FourSeam": "FF",
    "Fastball": "FF",
    "Sinker": "SI",
    "TwoSeam": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Sweeper": "ST",
    "Curveball": "CU",
    "KnuckleCurve": "CU",
    "Changeup": "CH",
    "Splitter": "FS",
}
ONEPAGE = {
    "FF": "FB",
    "SI": "SNK",
    "FC": "CUT",
    "SL": "SL",
    "ST": "SL",
    "CU": "CB",
    "CH": "CH",
    "FS": "SPL",
}
PITCHER_LABEL = {
    "FF": "4-Seam",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "ST": "Sweeper",
    "CU": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
}
SWING_TM = {"StrikeSwinging", "FoulBallNotFieldable", "FoulBallFieldable", "InPlay"}
WHIFF_TM = {"StrikeSwinging"}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_BOT_FT = 1.5
SZ_TOP_FT = 3.5

MLB_ID = 693702
OFFICIAL_ID = -886598351
NAME = "Junior Cerda"


def dump(path: Path, doc, *, compact: bool = False) -> None:
    if compact:
        path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    else:
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def xy_key(x, y):
    return (round(float(x), 6), round(float(y), 6))


def assign_hands(rows: list[dict], hand_locs: dict) -> list[dict]:
    L = {
        xy_key(p["x"], p["y"])
        for p in hand_locs["Left"]["points"]
        if p.get("x") is not None and p.get("y") is not None
    }
    R = {
        xy_key(p["x"], p["y"])
        for p in hand_locs["Right"]["points"]
        if p.get("x") is not None and p.get("y") is not None
    }
    out = []
    for r in rows:
        hand = None
        if r.get("x_in") is not None and r.get("y_in") is not None:
            k = xy_key(r["x_in"], r["y_in"])
            if k in L and k not in R:
                hand = "L"
            elif k in R and k not in L:
                hand = "R"
        rr = dict(r)
        rr["batter_hand"] = hand
        out.append(rr)
    return out


def code_of(pt: str | None) -> str | None:
    if not pt:
        return None
    return CODE.get(pt)


def usage_rows(rows: list[dict]) -> list[dict]:
    c = Counter(code_of(r.get("pitchType")) for r in rows)
    c.pop(None, None)
    n = sum(c.values()) or 1
    out = []
    for typ, pitches in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])):
        out.append(
            {
                "type": typ,
                "pitches": pitches,
                "usage": round(100.0 * pitches / n, 1),
            }
        )
    return out


def freq_line(rows: list[dict]) -> str:
    """One-page style: SNK/FB/SL/… with hand-local usage %."""
    c = Counter()
    for r in rows:
        code = code_of(r.get("pitchType"))
        if not code:
            continue
        label = ONEPAGE.get(code, code)
        c[label] += 1
    n = sum(c.values()) or 1
    parts = []
    for lab, pitches in sorted(c.items(), key=lambda kv: (-kv[1], kv[0])):
        parts.append(f"{lab} {round(100.0 * pitches / n)}%")
    return ", ".join(parts)


def mean(vals):
    vals = [v for v in vals if v is not None]
    return round(sum(vals) / len(vals), 1) if vals else None


def heat_from_rows(rows: list[dict]) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        x_in, y_in = r.get("x_in"), r.get("y_in")
        if x_in is None or y_in is None:
            continue
        # Trackman x_in is pitcher-view inches (+ = 3B). Heat maps are catcher view.
        px = -(float(x_in) / 12.0)
        pz = float(y_in) / 12.0
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        idx = row * 5 + col
        located += 1
        call = r.get("pitchCall") or ""
        if call in SWING_TM:
            g["swings"][idx] += 1
        if call in WHIFF_TM:
            g["whiffs"][idx] += 1
        # No hitResult on pitcher PBP — leave tb/ab at 0 (do not invent SLG).
    g["located"] = located
    return g


def density_from_rows(rows: list[dict]) -> dict:
    pitches = [0] * 25
    located = 0
    for r in rows:
        x_in, y_in = r.get("x_in"), r.get("y_in")
        if x_in is None or y_in is None:
            continue
        px = -(float(x_in) / 12.0)
        pz = float(y_in) / 12.0
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        idx = row * 5 + col
        pitches[idx] += 1
        located += 1
    return {"pitches": pitches, "located": located}


def is_two_strike(count: str | None) -> bool:
    if not count or "-" not in count:
        return False
    try:
        _b, s = count.split("-", 1)
        return int(s) >= 2
    except Exception:
        return False


def arsenal_with_hands(all_rows: list[dict], l_rows: list[dict], r_rows: list[dict], old: list[dict]) -> list[dict]:
    by_code = {a.get("type"): dict(a) for a in (old or []) if a.get("type")}
    # Ensure all seen codes present
    for rows in (all_rows, l_rows, r_rows):
        for r in rows:
            c = code_of(r.get("pitchType"))
            if c and c not in by_code:
                by_code[c] = {
                    "type": c,
                    "name": PITCHER_LABEL.get(c, c),
                    "pitches": 0,
                    "usage": 0.0,
                }
    n_all = len(all_rows) or 1
    n_l = len(l_rows) or 1
    n_r = len(r_rows) or 1
    cl = Counter(code_of(r.get("pitchType")) for r in l_rows)
    cr = Counter(code_of(r.get("pitchType")) for r in r_rows)
    ca = Counter(code_of(r.get("pitchType")) for r in all_rows)
    out = []
    for code, pitches in sorted(ca.items(), key=lambda kv: (-(kv[1] or 0), kv[0] or "")):
        if not code:
            continue
        a = by_code.get(code, {"type": code, "name": PITCHER_LABEL.get(code, code)})
        a["type"] = code
        a["name"] = a.get("name") or PITCHER_LABEL.get(code, code)
        a["pitches"] = pitches
        a["usage"] = round(100.0 * pitches / n_all, 1)
        a["pitches_l"] = cl.get(code, 0)
        a["pitches_r"] = cr.get(code, 0)
        a["usage_l"] = round(100.0 * cl.get(code, 0) / n_l, 1) if l_rows else None
        a["usage_r"] = round(100.0 * cr.get(code, 0) / n_r, 1) if r_rows else None
        # movement / velo from PBP if missing
        sub = [r for r in all_rows if code_of(r.get("pitchType")) == code]
        if a.get("velo") is None:
            a["velo"] = mean([r.get("velocity") for r in sub])
        if a.get("spin") is None:
            a["spin"] = mean([r.get("spinRate") for r in sub])
        if a.get("ivb") is None:
            a["ivb"] = mean([r.get("inducedVerticalBreak") for r in sub])
        if a.get("hb_pitcher") is None:
            hb = mean([r.get("horizontalBreak") for r in sub])
            a["hb_pitcher"] = hb
            a["hb_hitter"] = round(-hb, 1) if hb is not None else None
        swings = [r for r in sub if (r.get("pitchCall") or "") in SWING_TM]
        whiffs = [r for r in sub if (r.get("pitchCall") or "") in WHIFF_TM]
        a["whiff"] = round(100.0 * len(whiffs) / len(swings), 1) if swings else a.get("whiff")
        out.append(a)
    return out


def main() -> None:
    pbp_doc = json.loads((DATA / "trackman/pbp/pitcher_cerda_junior.json").read_text())
    hand_locs = json.loads((ROOT / "runs/dec15_cerda_hand_locations.json").read_text())
    rows = assign_hands(pbp_doc.get("rows") or [], hand_locs)
    assert all(r.get("batter_hand") in ("L", "R") for r in rows), "hand assignment incomplete"
    l_rows = [r for r in rows if r["batter_hand"] == "L"]
    r_rows = [r for r in rows if r["batter_hand"] == "R"]

    # Annotate + rewrite PBP cache with batter_hand
    pbp_doc["rows"] = rows
    pbp_doc["n_vs_LHH"] = len(l_rows)
    pbp_doc["n_vs_RHH"] = len(r_rows)
    pbp_doc["hand_source"] = "aggregated location Left/Right membership (exact xy match)"
    dump(DATA / "trackman/pbp/pitcher_cerda_junior.json", pbp_doc)

    freq_r = freq_line(r_rows)
    freq_l = freq_line(l_rows)
    platoon = {"vs_LHB": usage_rows(l_rows), "vs_RHB": usage_rows(r_rows)}
    overall = usage_rows(rows)

    zero = [r for r in rows if r.get("count") == "0-0"]
    two = [r for r in rows if is_two_strike(r.get("count"))]
    count_mix = {
        "overall": overall,
        "0-0": usage_rows(zero),
        "2_strikes": usage_rows(two),
    }
    count_hand_mix = {
        "overall": {
            "vs_LHB": usage_rows([r for r in l_rows]),
            "vs_RHB": usage_rows([r for r in r_rows]),
        },
        "0-0": {
            "vs_LHB": usage_rows([r for r in l_rows if r.get("count") == "0-0"]),
            "vs_RHB": usage_rows([r for r in r_rows if r.get("count") == "0-0"]),
        },
        "2_strikes": {
            "vs_LHB": usage_rows([r for r in l_rows if is_two_strike(r.get("count"))]),
            "vs_RHB": usage_rows([r for r in r_rows if is_two_strike(r.get("count"))]),
        },
    }

    vs_r = heat_from_rows(r_rows)
    vs_l = heat_from_rows(l_rows)
    dens_r = density_from_rows(r_rows)
    dens_l = density_from_rows(l_rows)
    swings_n = sum(vs_r["swings"]) + sum(vs_l["swings"])
    whiffs_n = sum(vs_r["whiffs"]) + sum(vs_l["whiffs"])

    heat_rec = {
        "located": vs_r["located"] + vs_l["located"],
        "vs_r": {**vs_r, "pitches": dens_r["pitches"]},
        "vs_l": {**vs_l, "pitches": dens_l["pitches"]},
        "name": NAME,
        "team": "PON",
        "mlb_id": MLB_ID,
        "player_id": OFFICIAL_ID,
        "metric": "whiff",
        "method_note": (
            "Whiff zones from Trackman pitcherSingleSession PBP pitchCall "
            f"(n={len(rows)}, swings={swings_n}, whiffs={whiffs_n}). "
            "SLG omitted: pitcher PBP has no hitResult. "
            "Batter hand via aggregated Left/Right location xy membership. "
            "Also stores pitches[] location density (non-invented)."
        ),
        "window": "LBPRC Trackman PBP Dec 2026 (Cerda outings)",
        "window_used": (
            f"Puerto Rico winter Trackman PBP ({len(rows)} located pitches w/ pitchCall); "
            f"vs RHH {len(r_rows)} / vs LHH {len(l_rows)}"
        ),
        "raw": len(rows),
        "kept": vs_r["located"] + vs_l["located"],
        "sources": {"LBPRC 2026-27 Trackman PBP": len(rows)},
    }

    note = (
        f"Hand splits + count mix + whiff heatmaps from live Trackman PBP "
        f"({len(rows)} pitches, trackman_id a92984a7-dbc1-4d2c-a7a0-eb5e8557f6dc). "
        f"vs RHH {len(r_rows)} / vs LHH {len(l_rows)}. "
        f"SLG heatmap omitted (no hitResult on pitcher PBP); whiff zones from pitchCall."
    )

    # --- advance_opposing_pitchers ---
    adv = json.loads((DATA / "advance_opposing_pitchers.json").read_text())
    for p in adv.get("pitchers") or []:
        if p.get("mlb_id") == MLB_ID or "Cerda" in str(p.get("name") or ""):
            p["platoon"] = platoon
            p["count_mix"] = count_mix
            p["count_hand_mix"] = count_hand_mix
            p["arsenal"] = arsenal_with_hands(rows, l_rows, r_rows, p.get("arsenal") or [])
            p["pitches"] = len(rows)
            p["_has_hand_split"] = True
            p["note"] = note
            p["trackman_usage"] = {
                "source": "Trackman pitcherSingleSession PBP + hand location membership",
                "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "n": len(rows),
                "vs_LHB": platoon["vs_LHB"],
                "vs_RHB": platoon["vs_RHB"],
            }
            p["statcast_source"] = "trackman_lbprc_2026_pbp"
            break
    else:
        raise SystemExit("Cerda missing from advance_opposing_pitchers")
    dump(DATA / "advance_opposing_pitchers.json", adv, compact=True)

    # --- pregame_pitcher_arsenals ---
    pa = json.loads((DATA / "pregame_pitcher_arsenals.json").read_text())
    for p in pa.get("pitchers") or []:
        if p.get("mlb_id") == MLB_ID or "Cerda" in str(p.get("name") or ""):
            p["arsenal"] = arsenal_with_hands(rows, l_rows, r_rows, p.get("arsenal") or [])
            p["pitches"] = len(rows)
            p["platoon"] = platoon
            p["count_mix"] = count_mix
            p["count_hand_mix"] = count_hand_mix
            p["usage_by_count"] = {
                "0-0": {r["type"]: r["usage"] for r in count_mix["0-0"]},
                "2_strikes": {r["type"]: r["usage"] for r in count_mix["2_strikes"]},
            }
            p["note"] = note
            break
    dump(DATA / "pregame_pitcher_arsenals.json", pa, compact=True)

    # --- pitcher_one_page ---
    op = json.loads((DATA / "pitcher_one_page.json").read_text())
    found = False
    teams = op.get("teams") or {}
    team_iter = teams.values() if isinstance(teams, dict) else teams
    for team in team_iter:
        if not isinstance(team, dict):
            continue
        for p in team.get("pitchers") or []:
            if p.get("mlb_id") == MLB_ID or "Cerda" in str(p.get("name") or ""):
                p["freq_r"] = freq_r
                p["freq_l"] = freq_l
                p["freq_html"] = (
                    f'<span class="freq-r">RHH: {freq_r}</span><br>'
                    f'<span class="freq-l">LHH: {freq_l}</span>'
                )
                p["notes"] = note
                p["trackman_pitches"] = len(rows)
                p["needs_data"] = False
                found = True
                break
        if found:
            break
    if not found:
        raise SystemExit("Cerda missing from pitcher_one_page")
    dump(DATA / "pitcher_one_page.json", op, compact=True)

    # --- heatmaps ---
    hm = json.loads((DATA / "advance_heatmaps.json").read_text())
    pitchers = hm.setdefault("pitchers", {})
    for key in (str(MLB_ID), str(OFFICIAL_ID)):
        pitchers[key] = dict(heat_rec)
    cov = hm.setdefault("coverage", {})
    cov["pitchers_with_maps"] = sum(
        1 for v in pitchers.values() if isinstance(v, dict) and int(v.get("located") or 0) > 0
    )
    hm["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    dump(DATA / "advance_heatmaps.json", hm, compact=True)

    report = {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "cerda": {
            "mlb_id": MLB_ID,
            "official_id": OFFICIAL_ID,
            "n_pbp": len(rows),
            "n_with_xy": sum(1 for r in rows if r.get("x_in") is not None),
            "pitch_calls": dict(Counter(r.get("pitchCall") for r in rows)),
            "vs_RHH": {"n": len(r_rows), "usage": platoon["vs_RHB"], "freq": freq_r},
            "vs_LHH": {"n": len(l_rows), "usage": platoon["vs_LHB"], "freq": freq_l},
            "count_mix": {
                "0-0_n": len(zero),
                "2_strikes_n": len(two),
                "0-0": count_mix["0-0"],
                "2_strikes": count_mix["2_strikes"],
            },
            "heatmap": {
                "metric": "whiff",
                "located": heat_rec["located"],
                "swings": swings_n,
                "whiffs": whiffs_n,
                "slg": "omitted_no_hitResult",
                "density_pitches_stored": True,
            },
            "filled": [
                "pitcher_one_page freq_r/freq_l",
                "advance_opposing_pitchers arsenal usage_l/r + platoon + count_hand_mix",
                "pregame_pitcher_arsenals",
                "advance_heatmaps whiff (+ density pitches[])",
                "pbp batter_hand annotation",
            ],
        },
    }
    dump(REPORT, report)
    print(json.dumps(report["cerda"], indent=2))


if __name__ == "__main__":
    main()
