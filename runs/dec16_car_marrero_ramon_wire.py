#!/usr/bin/env python3
"""Wire Bryan Marrero + Ramon Rodriguez (CAR) LBPRC Trackman into arsenal / advance / one-page.

Ramon: use the 118-pitch Trackman id (…_rodriguez_ramon_alt); the other id is only 4 pitches.
Bryan: full 169-pitch sample (Trackman spelling Marrrero normalized to Marrero).

Never invents RISP. Patches only these two one-page rows (no full rebuild / roster gate).
"""
from __future__ import annotations

import json
import re
import sys
import time
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
REPORT = ROOT / "runs" / "dec16_car_marrero_ramon_wire_report.json"
MIN_HAND_N = 8

CODE = {
    "FourSeam": "FF",
    "Fastball": "FF",
    "Sinker": "SI",
    "TwoSeam": "SI",
    "2-Seam": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Sweeper": "ST",
    "Curveball": "CU",
    "KnuckleCurve": "KC",
    "Changeup": "CH",
    "Splitter": "FS",
    "Knuckleball": "KN",
}
LABEL = {
    "FF": "4-Seam",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "ST": "Sweeper",
    "CU": "Curveball",
    "KC": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
    "KN": "Knuckleball",
}
ONE_PAGE_COL = {
    "FF": "FB",
    "SI": "FB",
    "FT": "FB",
    "FA": "FB",
    "CU": "CB",
    "KC": "CB",
    "SL": "SL",
    "ST": "SL",
    "CH": "CH",
    "FC": "CT",
    "FS": "SPL",
}

TARGETS = [
    {
        "name": "Bryan Marrero",
        "team": "CAR",
        "throws": "R",
        "player_id": -176877749,
        "mlb_id": None,
        "stem": "gigantes_de_carolina_marrero_bryan",
        "hand_stem": "gigantes_de_carolina_marrero_bryan",
    },
    {
        "name": "Ramon Rodriguez",
        "team": "CAR",
        "throws": "L",
        "player_id": -129371721,
        "mlb_id": 845252,  # StatsAPI / summer id used on existing arsenal row
        "stem": "gigantes_de_carolina_rodriguez_ramon_alt",  # 118 pitches (primary id is 4)
        "hand_stem": "gigantes_de_carolina_rodriguez_ramon_alt",
        "promote_to": "gigantes_de_carolina_rodriguez_ramon",
    },
]


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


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


def kcode(pt: str | None) -> str | None:
    if not pt or pt in ("Undefined", "Other", "Auto", "Unknown"):
        return None
    return CODE.get(pt, pt)


def merge_tm_stats(rows: list[dict], ranges: list[dict] | None = None) -> list[dict]:
    buckets: dict[str, list[dict]] = defaultdict(list)
    for x in rows or []:
        c = kcode(x.get("pitchType"))
        if not c:
            continue
        buckets[c].append(x)
    range_by = {}
    for r in ranges or []:
        c = kcode(r.get("pitchType"))
        if c:
            range_by[c] = r
    tot = sum(int(r.get("pitches") or 0) for grp in buckets.values() for r in grp)
    out = []
    for code in sorted(buckets, key=lambda c: -sum(int(r.get("pitches") or 0) for r in buckets[c])):
        grp = buckets[code]
        n = sum(int(r.get("pitches") or 0) for r in grp)
        if n <= 0:
            continue

        def wavg(key: str):
            pairs = [(int(r.get("pitches") or 0), r[key]) for r in grp if r.get(key) is not None]
            if not pairs:
                return None
            den = sum(p for p, _ in pairs)
            return sum(p * float(v) for p, v in pairs) / den if den else None

        velo = wavg("velocity")
        spin = wavg("spinRate")
        ivb = wavg("inducedVerticalBreak")
        hb = wavg("horizontalBreak")
        whiff = wavg("whiffPercent")
        entry = {
            "type": code,
            "name": LABEL.get(code, code),
            "pitches": n,
            "usage": round(100.0 * n / tot, 1) if tot else None,
            "velo": round(velo, 1) if velo is not None else None,
            "spin": round(spin) if spin is not None else None,
            "ivb": round(ivb, 2) if ivb is not None else None,
            "hb_pitcher": round(hb, 2) if hb is not None else None,
            "hb_hitter": round(-hb, 2) if hb is not None else None,
            "whiff": round(whiff, 1) if whiff is not None else None,
            "raw_types": sorted({r["pitchType"] for r in grp if r.get("pitchType")}),
        }
        rng = range_by.get(code) or {}
        if rng.get("minValue") is not None:
            entry["velo_p25"] = round(float(rng["minValue"]), 1)
        if rng.get("maxValue") is not None:
            entry["velo_p75"] = round(float(rng["maxValue"]), 1)
        if rng.get("avgValue") is not None and entry.get("velo") is None:
            entry["velo"] = round(float(rng["avgValue"]), 1)
        out.append(entry)
    return out


def hand_mix(rows: list[dict]) -> list[dict]:
    buckets: dict[str, int] = defaultdict(int)
    for x in rows or []:
        c = kcode(x.get("pitchType"))
        if c:
            buckets[c] += int(x.get("pitches") or 0)
    n = sum(buckets.values())
    if n <= 0:
        return []
    return [
        {"type": c, "pitches": p, "usage": round(100.0 * p / n, 1)}
        for c, p in sorted(buckets.items(), key=lambda kv: -kv[1])
        if p > 0
    ]


def find_row(rows: list[dict], name: str, team: str, player_id=None, mlb_id=None) -> dict | None:
    nk = ligapr.norm_name(name)
    best = None
    for r in rows:
        if r.get("team") != team:
            continue
        if ligapr.norm_name(r.get("name") or "") == nk:
            return r
        try:
            rid = int(r.get("player_id") or 0)
            mid = int(r.get("mlb_id") or 0)
        except (TypeError, ValueError):
            rid = mid = 0
        if player_id is not None and rid == int(player_id):
            best = r
        if mlb_id is not None and mid == int(mlb_id):
            best = r
    return best


def ensure_row(rows: list[dict], tgt: dict) -> dict:
    r = find_row(rows, tgt["name"], tgt["team"], tgt.get("player_id"), tgt.get("mlb_id"))
    if r is None:
        r = {
            "name": tgt["name"],
            "team": tgt["team"],
            "player_id": tgt["player_id"],
            "mlb_id": tgt.get("mlb_id"),
            "throws": tgt["throws"],
            "arsenal": [],
            "platoon": {},
            "view": "pitcher",
        }
        rows.append(r)
    return r


def apply_arsenal(ar: dict, tm_both: list[dict], tm_l: list[dict], tm_r: list[dict], src: str, throws: str) -> dict:
    by_l = {x["type"]: x for x in tm_l}
    by_r = {x["type"]: x for x in tm_r}
    n_both = sum(x["pitches"] for x in tm_both)
    n_l = sum(x["pitches"] for x in tm_l)
    n_r = sum(x["pitches"] for x in tm_r)

    arsenal = []
    for t in tm_both:
        c = t["type"]
        entry = deepcopy(t)
        entry["usage_l"] = by_l[c]["usage"] if c in by_l else 0.0
        entry["pitches_l"] = by_l[c]["pitches"] if c in by_l else 0
        entry["usage_r"] = by_r[c]["usage"] if c in by_r else 0.0
        entry["pitches_r"] = by_r[c]["pitches"] if c in by_r else 0
        arsenal.append(entry)

    use_l = n_l >= MIN_HAND_N
    use_r = n_r >= MIN_HAND_N
    platoon = {
        "vs_LHB": [{"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_l] if use_l else [],
        "vs_RHB": [{"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_r] if use_r else [],
    }
    prior_platoon = ar.get("platoon")

    ar["throws"] = throws or ar.get("throws") or ""
    ar["pitches"] = n_both
    ar["arsenal"] = arsenal
    ar["platoon"] = platoon
    ar["movement_source"] = src
    ar["trackman_lbprc_source"] = src
    ar["statcast_source"] = src
    ar["synergy_hand_n"] = {"vs_LHH": n_l, "vs_RHH": n_r}
    ar["synergy_hand_source"] = src
    ar["trackman_usage"] = {
        "source": src,
        "pitches": n_both,
        "vs_LHH": n_l,
        "vs_RHH": n_r,
        "n_vs_LHH": n_l,
        "n_vs_RHH": n_r,
        "overall": [{"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_both],
        "vs_LHB": [{"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_l],
        "vs_RHB": [{"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_r],
        "hand_used": {"vs_LHB": use_l, "vs_RHB": use_r},
        "prior_platoon": prior_platoon,
    }
    # overall pie only — do not invent RISP buckets
    ar["count_mix"] = {
        "overall": [{"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_both]
    }
    chm = ar.get("count_hand_mix") or {}
    chm["overall"] = {
        "vs_LHB": platoon["vs_LHB"],
        "vs_RHB": platoon["vs_RHB"],
    }
    # preserve existing risp if present
    ar["count_hand_mix"] = chm
    return {
        "pitches": n_both,
        "L": n_l,
        "R": n_r,
        "types": [x["type"] for x in tm_both],
        "hand_used": {"vs_LHB": use_l, "vs_RHB": use_r},
    }


def patch_one_page(one: dict, tgt: dict, ar: dict) -> dict:
    team = (one.get("teams") or {}).get(tgt["team"]) or {}
    rows = team.get("pitchers") or []
    nk = ligapr.norm_name(tgt["name"])
    row = next((p for p in rows if ligapr.norm_name(p.get("name") or "") == nk), None)
    if row is None:
        return {"status": "missing_one_page_row"}

    arsenal = ar.get("arsenal") or []
    throws = ar.get("throws") or tgt["throws"] or row.get("throws") or ""
    velo = {c: "" for c in ("FB", "CB", "SL", "CH", "CT", "SPL")}
    # FB: prefer FF, annotate SI when meaningful
    ff = next((a for a in arsenal if a["type"] == "FF"), None)
    si = next((a for a in arsenal if a["type"] == "SI"), None)
    if ff or si:
        def band(a):
            if not a:
                return ""
            lo, hi = a.get("velo_p25"), a.get("velo_p75")
            if lo is not None and hi is not None:
                return f"{int(round(lo))}-{int(round(hi))}"
            if a.get("velo") is not None:
                iv = int(round(float(a["velo"])))
                return f"{iv}-{iv}"
            return ""

        fb_b, si_b = band(ff), band(si)
        if si and (not ff or float(si.get("pitches") or 0) >= float(ff.get("pitches") or 0) * 0.6):
            if fb_b and si_b and fb_b != si_b:
                velo["FB"] = f"{fb_b}\nSNK {si_b}" if fb_b else f"SNK {si_b}"
            elif si_b:
                velo["FB"] = f"{si_b}\nSNK" if not fb_b else fb_b
            else:
                velo["FB"] = fb_b
        else:
            velo["FB"] = fb_b
            if si_b and si_b != fb_b:
                velo["FB"] = f"{fb_b}\nSNK {si_b}" if fb_b else f"SNK {si_b}"

    for col, codes in (("CB", ("CU", "KC")), ("SL", ("SL", "ST")), ("CH", ("CH",)), ("CT", ("FC",)), ("SPL", ("FS",))):
        best = None
        for a in arsenal:
            if a["type"] in codes and (best is None or a["pitches"] > best["pitches"]):
                best = a
        if best:
            lo, hi = best.get("velo_p25"), best.get("velo_p75")
            if lo is not None and hi is not None:
                velo[col] = f"{int(round(lo))}-{int(round(hi))}"
            elif best.get("velo") is not None:
                iv = int(round(float(best["velo"])))
                velo[col] = f"{iv}-{iv}"

    tu = ar.get("trackman_usage") or {}
    used = tu.get("hand_used") or {}
    vs_r = ligapr.freq_line(tu["vs_RHB"]) if used.get("vs_RHB") and tu.get("vs_RHB") else ""
    vs_l = ligapr.freq_line(tu["vs_LHB"]) if used.get("vs_LHB") and tu.get("vs_LHB") else ""
    overall_freq = ""
    if not vs_r and not vs_l and arsenal:
        overall = [{"type": p.get("type"), "usage": p.get("usage")} for p in arsenal if p.get("usage") is not None]
        overall.sort(key=lambda p: -float(p.get("usage") or 0))
        overall_freq = ligapr.freq_line(overall)

    # keep existing RISP
    risp_r = row.get("freq_risp_r") or ""
    risp_l = row.get("freq_risp_l") or ""
    if overall_freq and not vs_r and not vs_l:
        freq_html = ligapr._freq_html_overall(overall_freq, risp_r, risp_l)
    else:
        freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)

    row["throws"] = throws
    row["velo"] = velo
    row["freq_r"] = vs_r or overall_freq
    row["freq_l"] = vs_l
    row["freq_risp_r"] = risp_r
    row["freq_risp_l"] = risp_l
    row["freq_html"] = freq_html
    row["needs_data"] = not bool(arsenal)
    l_mark = " (l)" if str(throws).upper().startswith("L") else ""
    row["name_display"] = f"{ligapr._last_first(tgt['name'])}{l_mark}"
    return {
        "status": "patched",
        "freq_r": row["freq_r"],
        "freq_l": row["freq_l"],
        "velo": velo,
        "needs_data": row["needs_data"],
    }


def promote_ramon_primary() -> None:
    """Copy the 118-pitch alt report onto the primary stem so INDEX / future tools see it."""
    alt = DATA / "trackman" / "pitchers" / "gigantes_de_carolina_rodriguez_ramon_alt.json"
    primary = DATA / "trackman" / "pitchers" / "gigantes_de_carolina_rodriguez_ramon.json"
    if not alt.exists():
        return
    doc = json.loads(alt.read_text())
    doc["note"] = (
        "Primary CAR Ramon Rodriguez LBPRC sample is Trackman id "
        f"{doc.get('trackman_id')} (alt file). Sparse 4-pitch id kept under "
        "gigantes_de_carolina_rodriguez_ramon was overwritten for tooling."
    )
    primary.write_text(json.dumps(doc, indent=2) + "\n")
    # hand file too
    halt = DATA / "trackman" / "pitchers_hand" / "gigantes_de_carolina_rodriguez_ramon_alt.json"
    hpri = DATA / "trackman" / "pitchers_hand" / "gigantes_de_carolina_rodriguez_ramon.json"
    if halt.exists():
        hpri.write_text(halt.read_text())


def main() -> None:
    report: dict = {"updated": now(), "players": {}}
    promote_ramon_primary()

    ars_doc = load("pregame_pitcher_arsenals.json")
    adv_doc = load("advance_opposing_pitchers.json")
    one_doc = load("pitcher_one_page.json")
    ars_list = ars_doc.setdefault("pitchers", [])
    adv_list = adv_doc.setdefault("pitchers", [])

    for tgt in TARGETS:
        hand_path = DATA / "trackman" / "pitchers_hand" / f"{tgt['hand_stem']}.json"
        pitch_path = DATA / "trackman" / "pitchers" / f"{tgt['stem']}.json"
        if not hand_path.exists():
            report["players"][tgt["name"]] = {"status": "missing_hand_file", "path": str(hand_path)}
            continue
        hands = json.loads(hand_path.read_text())
        both = (hands.get("hands") or {}).get("Both") or {}
        left = (hands.get("hands") or {}).get("Left") or {}
        right = (hands.get("hands") or {}).get("Right") or {}
        ranges = both.get("velo_ranges") or []
        if not ranges and pitch_path.exists():
            ranges = (json.loads(pitch_path.read_text()).get("velo_ranges") or {}).get("pitchTypeRanges") or []

        tm_both = merge_tm_stats(both.get("statsByPitchType") or [], ranges)
        tm_l = merge_tm_stats(left.get("statsByPitchType") or [])
        tm_r = merge_tm_stats(right.get("statsByPitchType") or [])
        n = sum(x["pitches"] for x in tm_both)
        src = f"Trackman LBPRC 2026-27 pitcherAggregated ({n} pitches; {tgt['stem']})"

        ar = ensure_row(ars_list, tgt)
        if tgt.get("mlb_id"):
            ar["mlb_id"] = tgt["mlb_id"]
        ar["player_id"] = tgt["player_id"]
        ar["team"] = "CAR"
        stats = apply_arsenal(ar, tm_both, tm_l, tm_r, src, tgt["throws"])

        av = ensure_row(adv_list, tgt)
        if tgt.get("mlb_id"):
            av["mlb_id"] = tgt["mlb_id"]
        av["player_id"] = tgt["player_id"]
        av["team"] = "CAR"
        av["throws"] = tgt["throws"]
        av["pitches"] = ar["pitches"]
        av["arsenal"] = deepcopy(ar["arsenal"])
        for k in (
            "platoon",
            "count_mix",
            "count_hand_mix",
            "trackman_usage",
            "movement_source",
            "synergy_hand_n",
            "synergy_hand_source",
            "trackman_lbprc_source",
            "statcast_source",
        ):
            if ar.get(k) is not None:
                av[k] = deepcopy(ar[k])

        one_patch = patch_one_page(one_doc, tgt, ar)
        report["players"][tgt["name"]] = {
            "status": "wired",
            "stem": tgt["stem"],
            "source": src,
            **stats,
            "one_page": one_patch,
        }
        print(
            f"{tgt['name']}: {n} pitches L={stats['L']} R={stats['R']} "
            f"types={stats['types']} one={one_patch.get('status')}",
            flush=True,
        )

    ars_doc["updated"] = now()
    adv_doc["updated"] = now()
    one_doc["updated"] = now()
    # keep CAR team stamp fresh
    car = (one_doc.get("teams") or {}).get("CAR")
    if isinstance(car, dict):
        car["updated"] = now()

    dump("pregame_pitcher_arsenals.json", ars_doc)
    dump("advance_opposing_pitchers.json", adv_doc)
    dump("pitcher_one_page.json", one_doc)
    asset = bump_asset_v()
    report["asset_v"] = asset
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print("ASSET_V", asset)
    print("report", REPORT)


if __name__ == "__main__":
    main()
