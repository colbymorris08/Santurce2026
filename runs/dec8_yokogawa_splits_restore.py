#!/usr/bin/env python3
"""Restore Yokogawa dual hand splits: keep thin Trackman whiff, restore Synergy platoon.

Trackman re-pull (full 2026 LBPRC window) still yields only 29 pitches (Dec 3).
Synergy arsenal has true hand pitch counts (234 L / 210 R). san408 overwrote
card vs_l/vs_r and arsenal.platoon with TM-only thin samples; empty
count_hand_mix stubs also blocked platoon fallback in the advance UI.

This script:
  - Keeps TM vs_l/vs_r (whiff) as primary on the strategy card
  - Attaches Synergy hand sample + mix-weighted whiff (clearly labeled)
  - Restores Synergy platoon on arsenal/advance; TM stays in trackman_usage
  - Fills count_hand_mix.overall from Synergy hand pitch counts
  - Bumps ASSET_V
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
YOKO_ID = -173172553
REPORT = ROOT / "runs" / "dec8_yokogawa_splits_restore_report.json"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(name: str) -> dict:
    return json.loads((DATA / name).read_text())


def dump(name: str, obj: dict) -> None:
    (DATA / name).write_text(json.dumps(obj, indent=2) + "\n")


def bump_asset_v() -> str:
    path = ROOT / "pregame.html"
    text = path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    text = text.replace(f"?v={old}", f"?v={new}")
    path.write_text(text)
    return new


def synergy_hand_mix(arsenal: list[dict]) -> tuple[list[dict], list[dict], dict, dict]:
    """Build Synergy vs L/R pitch mixes + card hand rows from arsenal pitches_l/r."""
    mix_l: list[dict] = []
    mix_r: list[dict] = []
    pits_l = pits_r = 0
    wh_l = wh_r = 0.0
    for row in arsenal or []:
        code = str(row.get("type") or "").upper()
        if not code:
            continue
        pl = int(row.get("pitches_l") or 0)
        pr = int(row.get("pitches_r") or 0)
        w = row.get("whiff")
        if pl:
            mix_l.append({"type": code, "pitches": pl, "usage": float(row.get("usage_l") or 0)})
            pits_l += pl
            if w is not None:
                wh_l += pl * float(w)
        if pr:
            mix_r.append({"type": code, "pitches": pr, "usage": float(row.get("usage_r") or 0)})
            pits_r += pr
            if w is not None:
                wh_r += pr * float(w)

    def renorm(rows: list[dict]) -> list[dict]:
        n = sum(r["pitches"] for r in rows)
        if not n:
            return []
        out = [
            {"type": r["type"], "pitches": r["pitches"], "usage": round(100.0 * r["pitches"] / n, 1)}
            for r in sorted(rows, key=lambda x: -x["pitches"])
        ]
        return out

    mix_l, mix_r = renorm(mix_l), renorm(mix_r)
    syn_l = {
        "bf": pits_l,
        "sample": pits_l,
        "pitches": pits_l,
        "swings": pits_l,
        "wh": round(wh_l / pits_l, 1) if pits_l else None,
        "src": "Synergy arsenal vs LHH (2024 fallback; mix-weighted whiff)",
    } if pits_l else None
    syn_r = {
        "bf": pits_r,
        "sample": pits_r,
        "pitches": pits_r,
        "swings": pits_r,
        "wh": round(wh_r / pits_r, 1) if pits_r else None,
        "src": "Synergy arsenal vs RHH (2024 fallback; mix-weighted whiff)",
    } if pits_r else None
    return mix_l, mix_r, syn_l, syn_r


def attach_synergy(primary: dict | None, syn: dict | None) -> dict | None:
    if not primary:
        return syn
    out = dict(primary)
    if syn:
        out["synergy"] = {
            "n": syn.get("pitches") or syn.get("sample"),
            "wh": syn.get("wh"),
            "src": syn.get("src"),
        }
    return out


def main() -> None:
    repull = {}
    repull_path = ROOT / "runs" / "dec8_yokogawa_trackman_repull.json"
    if repull_path.exists():
        repull = json.loads(repull_path.read_text())

    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    card = load("pregame_card_stats.json")

    ar = next(
        (
            p
            for p in ars.get("pitchers") or []
            if int(p.get("player_id") or p.get("mlb_id") or 0) == YOKO_ID
            or "yokogawa" in (p.get("name") or "").lower()
        ),
        None,
    )
    ad = next(
        (
            p
            for p in adv.get("pitchers") or []
            if int(p.get("mlb_id") or p.get("player_id") or 0) == YOKO_ID
            or "yokogawa" in (p.get("name") or "").lower()
        ),
        None,
    )
    player = next(
        (p for p in card.get("players") or [] if int(p.get("id") or 0) == YOKO_ID),
        None,
    )
    if not ar or not ad or not player or not player.get("pitcher"):
        raise SystemExit("Yokogawa row missing from arsenal/advance/card")

    mix_l, mix_r, syn_l, syn_r = synergy_hand_mix(ar.get("arsenal") or [])

    # Restore Synergy platoon (large sample); TM stays under trackman_usage.
    ar["platoon"] = {"vs_LHB": mix_l, "vs_RHB": mix_r}
    ad["platoon"] = {"vs_LHB": mix_l, "vs_RHB": mix_r}
    ar["synergy_hand_n"] = {"vs_LHH": syn_l["pitches"] if syn_l else 0, "vs_RHH": syn_r["pitches"] if syn_r else 0}
    ar["synergy_hand_source"] = "2024 fallback"
    ad["synergy_hand_n"] = dict(ar["synergy_hand_n"])
    ad["synergy_hand_source"] = "2024 fallback"

    # Fill overall count_hand_mix so advance UI does not short-circuit on empty stub.
    chm = dict(ar.get("count_hand_mix") or {})
    chm["overall"] = {"vs_LHB": mix_l, "vs_RHB": mix_r}
    ar["count_hand_mix"] = chm
    ad_chm = dict(ad.get("count_hand_mix") or {})
    ad_chm["overall"] = {"vs_LHB": mix_l, "vs_RHB": mix_r}
    ad["count_hand_mix"] = ad_chm

    tm_note = "29 LBPRC pitches (2026-12-03 only); Synergy usage/platoon remain 2024 fallback (234/210)"
    ar["trackman_sample_note"] = tm_note
    ad["trackman_sample_note"] = tm_note
    # Keep existing trackman_usage if present; ensure n fields.
    tu = dict(ar.get("trackman_usage") or {})
    tu.setdefault("n_vs_LHH", 10)
    tu.setdefault("n_vs_RHH", 19)
    tu.setdefault("n_both", 29)
    tu["source"] = tu.get("source") or (
        "Trackman LBPRC 2026-27 pitcherAggregated (yokogawa, kai / Dec 3 sample)"
    )
    ar["trackman_usage"] = tu
    ad["trackman_usage"] = dict(tu)

    ar["note"] = (
        "Synergy platoon / overall count vs LHH·RHH from arsenal pitches_l/r (2024 fallback). "
        "Trackman LBPRC movement + thin Dec 3 hand usage in trackman_usage (n=29)."
    )
    ad["note"] = ar["note"]

    pit = player["pitcher"]
    # Preserve TM primary splits; attach Synergy sample for dual display.
    pit["vs_l"] = attach_synergy(pit.get("vs_l"), syn_l)
    pit["vs_r"] = attach_synergy(pit.get("vs_r"), syn_r)
    if syn_l:
        pit["synergy_vs_l"] = syn_l
    if syn_r:
        pit["synergy_vs_r"] = syn_r
    pit["hand_split"] = True
    pit["src"] = (
        "Trackman LBPRC Dec 3 (n=29) whiff + Synergy arsenal hands (234/210)"
    )
    # Overall whiff: prefer pitch-weighted Synergy when present (larger sample label).
    if syn_l and syn_r and syn_l.get("wh") is not None and syn_r.get("wh") is not None:
        tot = syn_l["pitches"] + syn_r["pitches"]
        if tot:
            pit["wh"] = round(
                (syn_l["wh"] * syn_l["pitches"] + syn_r["wh"] * syn_r["pitches"]) / tot, 1
            )
    pit["wh_l"] = (pit.get("vs_l") or {}).get("wh")
    pit["wh_r"] = (pit.get("vs_r") or {}).get("wh")

    card["generated"] = now()
    ars["updated"] = now()
    adv["updated"] = now()

    dump("pregame_card_stats.json", card)
    dump("pregame_pitcher_arsenals.json", ars)
    dump("advance_opposing_pitchers.json", adv)

    # Patch one-page Yokogawa platoon / hand_n without full rebuild.
    one_ok = True
    one_err = None
    try:
        one = load("pitcher_one_page.json")
        patched = 0
        for bucket in (one.get("pitchers") or [],):
            for p in bucket:
                if "yokogawa" not in (p.get("name") or "").lower():
                    continue
                p["platoon"] = {"vs_LHB": mix_l, "vs_RHB": mix_r}
                p["hand_n"] = {"vs_LHH": syn_l["pitches"] if syn_l else 0, "vs_RHH": syn_r["pitches"] if syn_r else 0}
                p["synergy_hand_n"] = dict(p["hand_n"])
                p["synergy_hand_source"] = "2024 fallback"
                p["count_hand_mix"] = dict(p.get("count_hand_mix") or {})
                p["count_hand_mix"]["overall"] = {"vs_LHB": mix_l, "vs_RHB": mix_r}
                p["trackman_sample_note"] = tm_note
                if tu:
                    p["trackman_usage"] = dict(tu)
                patched += 1
        for team in (one.get("teams") or {}).values():
            for p in team.get("pitchers") or []:
                if "yokogawa" not in (p.get("name") or "").lower():
                    continue
                # Team sheet uses freq text from TM/Synergy elsewhere; leave notes intact.
                patched += 1
        one["updated"] = now()
        dump("pitcher_one_page.json", one)
        one_ok = patched > 0
        if not patched:
            one_err = "Yokogawa not found in pitcher_one_page"
    except Exception as exc:  # noqa: BLE001
        one_ok = False
        one_err = str(exc)

    asset = bump_asset_v()
    report = {
        "updated": now(),
        "ASSET_V": asset,
        "trackman_repull": {
            "n_both": ((repull.get("hands") or {}).get("Both") or {}).get("n"),
            "n_l": ((repull.get("hands") or {}).get("Left") or {}).get("n"),
            "n_r": ((repull.get("hands") or {}).get("Right") or {}).get("n"),
            "evidence": "runs/dec8_yokogawa_trackman_repull.json",
        },
        "card": {
            "vs_l": pit.get("vs_l"),
            "vs_r": pit.get("vs_r"),
            "synergy_vs_l": pit.get("synergy_vs_l"),
            "synergy_vs_r": pit.get("synergy_vs_r"),
            "src": pit.get("src"),
            "wh": pit.get("wh"),
        },
        "arsenal": {
            "synergy_hand_n": ar.get("synergy_hand_n"),
            "platoon_l_n": sum(r["pitches"] for r in mix_l),
            "platoon_r_n": sum(r["pitches"] for r in mix_r),
            "count_hand_mix_overall_filled": True,
            "trackman_usage_n": {
                "L": tu.get("n_vs_LHH"),
                "R": tu.get("n_vs_RHH"),
                "both": tu.get("n_both"),
            },
        },
        "one_page_rebuilt": one_ok,
        "one_page_error": None if one_ok else one_err,
    }
    REPORT.write_text(json.dumps(report, indent=2) + "\n")
    print("ASSET_V", asset)
    print("TM both", report["trackman_repull"]["n_both"], "L/R", report["trackman_repull"]["n_l"], report["trackman_repull"]["n_r"])
    print("Synergy", ar["synergy_hand_n"])
    print("wrote", REPORT)


if __name__ == "__main__":
    main()
