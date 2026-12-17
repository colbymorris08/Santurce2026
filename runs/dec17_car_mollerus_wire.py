#!/usr/bin/env python3
"""Wire Josh Mollerus (CAR) LBPRC Trackman into arsenal / advance / one-page.

34-pitch PR sample: FF / SL / CH. Refreshes velo + mix from Trackman and
clears the stale blend note that claimed no pitch-level sample.
"""
from __future__ import annotations

import json
import re
import sys
import time
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import dec16_car_marrero_ramon_wire as w  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
REPORT = ROOT / "runs" / "dec17_car_mollerus_wire_report.json"

TARGET = {
    "name": "Josh Mollerus",
    "team": "CAR",
    "throws": "R",
    "player_id": -173128057,  # official_active_pitchers CAR
    "mlb_id": 802979,
    "stem": "gigantes_de_carolina_mollerus_josh",
    "hand_stem": "gigantes_de_carolina_mollerus_josh",
}

ONE_PAGE_NOTE = (
    "PR TM 34p: FF 92-94 (56%), SL 84-87 (38%), CH ~86 (6%). "
    "RHH leans SL (55%) / FB (45%). LHH FB-heavy (71%) with CH/SL. "
    "FF has ride (~19 IVB); SL short gyro mid-80s, high whiff in small sample."
)

NOTE = (
    "PR TrackMan LBPRC 2026-27 (34 located pitches): FF avg 93.0 (91.8–94.2), "
    "SL 85.7 (84.1–87.2), CH 86.0 (85.9–86.1). Mix/velo/movement from pitcherAggregated; "
    "slash still PR+summer blend (2.0 LBPRC + 48.0 summer IP). No RISP invented."
)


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


def main() -> None:
    hand_path = DATA / "trackman" / "pitchers_hand" / f"{TARGET['hand_stem']}.json"
    pitch_path = DATA / "trackman" / "pitchers" / f"{TARGET['stem']}.json"
    hands = json.loads(hand_path.read_text())
    both = (hands.get("hands") or {}).get("Both") or {}
    left = (hands.get("hands") or {}).get("Left") or {}
    right = (hands.get("hands") or {}).get("Right") or {}
    ranges = both.get("velo_ranges") or []
    if not ranges and pitch_path.exists():
        ranges = (json.loads(pitch_path.read_text()).get("velo_ranges") or {}).get(
            "pitchTypeRanges"
        ) or []

    tm_both = w.merge_tm_stats(both.get("statsByPitchType") or [], ranges)
    tm_l = w.merge_tm_stats(left.get("statsByPitchType") or [])
    tm_r = w.merge_tm_stats(right.get("statsByPitchType") or [])
    n = sum(x["pitches"] for x in tm_both)
    src = f"Trackman LBPRC 2026-27 pitcherAggregated ({n} pitches; {TARGET['stem']})"

    ars_doc = load("pregame_pitcher_arsenals.json")
    adv_doc = load("advance_opposing_pitchers.json")
    one_doc = load("pitcher_one_page.json")
    ars_list = ars_doc.setdefault("pitchers", [])
    adv_list = adv_doc.setdefault("pitchers", [])

    ar = w.ensure_row(ars_list, TARGET)
    ar["mlb_id"] = TARGET["mlb_id"]
    ar["team"] = "CAR"
    stats = w.apply_arsenal(ar, tm_both, tm_l, tm_r, src, TARGET["throws"])
    ar["note"] = NOTE
    ar["window_used"] = {
        "kind": "trackman_lbprc",
        "pitches": n,
        "source": src,
        "slash_blend_note": "Slash still PR+summer ≤50 IP blend; pitch-level from PR TM.",
    }

    av = w.ensure_row(adv_list, TARGET)
    av["mlb_id"] = TARGET["mlb_id"]
    av["team"] = "CAR"
    av["throws"] = TARGET["throws"]
    av["pitches"] = ar["pitches"]
    av["arsenal"] = deepcopy(ar["arsenal"])
    av["note"] = NOTE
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
        "window_used",
    ):
        if ar.get(k) is not None:
            av[k] = deepcopy(ar[k])

    one_patch = w.patch_one_page(one_doc, TARGET, ar)
    team = (one_doc.get("teams") or {}).get("CAR") or {}
    for p in team.get("pitchers") or []:
        if w.ligapr.norm_name(p.get("name") or "") == w.ligapr.norm_name(TARGET["name"]):
            p["mlb_id"] = TARGET["mlb_id"]
            velo = p.get("velo") or {}
            # collapse identical bands (e.g. CH 86-86 → 86)
            for col, band in list(velo.items()):
                if isinstance(band, str) and "-" in band:
                    a, b = band.split("-", 1)
                    if a == b:
                        velo[col] = a
            p["velo"] = velo
            one_patch["velo"] = velo
            break

    stamp = now()
    ars_doc["updated"] = stamp
    adv_doc["updated"] = stamp
    one_doc["updated"] = stamp
    if isinstance(team, dict):
        team["updated"] = stamp

    dump("pregame_pitcher_arsenals.json", ars_doc)
    dump("advance_opposing_pitchers.json", adv_doc)
    dump("pitcher_one_page.json", one_doc)
    asset = bump_asset_v()

    report = {
        "updated": stamp,
        "asset_v": asset,
        "player": {
            "status": "wired",
            "stem": TARGET["stem"],
            "source": src,
            **stats,
            "one_page": one_patch,
            "note": NOTE,
        },
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print(
        f"{TARGET['name']}: {n} pitches L={stats['L']} R={stats['R']} "
        f"types={stats['types']} one={one_patch.get('status')}",
        flush=True,
    )
    print("ASSET_V", asset)
    print("report", REPORT)


if __name__ == "__main__":
    main()
