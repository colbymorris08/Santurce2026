#!/usr/bin/env python3
"""Dec 2: refresh overall pitch USAGE from LBPRC 2026 Trackman for pitchers with >10 IP (2026-27 LBPRC).

Rules
  * Gate: strictly > 10.0 IP in data/lbprc_2026_27_pitching.json (outs-based, 10.1 = 10 1/3 IP).
  * Source: data/trackman/pitchers/*.json -> stats_by_pitch_type (pitcher-aggregated, LBPRC 2026).
    Files for the same pitcher on multiple teams (mid-season moves) are pooled by pitch count.
    "Undefined" pitches are dropped from the denominator.
  * Writes (advance_opposing_pitchers.json + pregame_pitcher_arsenals.json, when the pitcher exists):
      - count_mix.overall           <- Trackman overall mix
      - trackman_usage              <- {source, n, overall, prior_count_mix_overall}
  * Writes (pitcher_one_page.json): freq_r / freq_l / freq_html non-RISP usage -> "ALL" Trackman line.
  * NEVER touches: count_hand_mix (incl. risp), freq_risp_r, freq_risp_l, platoon, arsenal.
  * Pitchers with >10 IP and no Trackman sample are left alone and reported.
  * Trackman pitcher-aggregated reports carry no batter-hand split, so vs LHH / vs RHH
    non-RISP lines cannot be refreshed from Trackman; they are kept in platoon and only the
    one-page display switches to the Trackman ALL line (same pattern as no-hand-split arms).

Usage: python3 runs/dec2_trackman_pitcher_usage.py [--dry-run]
"""
from __future__ import annotations

import glob
import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
IP_MIN = 10.0  # strictly greater
CODE = {
    "FourSeam": "FF",
    "Fastball": "FF",
    "Sinker": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Sweeper": "ST",
    "Curveball": "CU",
    "Changeup": "CH",
    "Splitter": "FS",
    "Knuckleball": "KN",
}
SMALL_N = 60
SOURCE = "Trackman LBPRC 2026 pitcherAggregated (data/trackman/pitchers)"


def ip_float(s) -> float | None:
    if s in (None, ""):
        return None
    x = float(s)
    whole = int(x)
    return whole + round((x - whole) * 10) / 3


def tm_key(name: str) -> str:
    if "," in name:
        last, first = name.split(",", 1)
        name = f"{first.strip()} {last.strip()}"
    return ligapr.norm_name(name)


def load_tm() -> dict[str, dict]:
    pooled: dict[str, dict] = {}
    for f in sorted(glob.glob(str(DATA / "trackman" / "pitchers" / "*.json"))):
        d = json.loads(Path(f).read_text())
        rows = (d.get("stats_by_pitch_type") or {}).get("statsByPitchType") or []
        if not rows:
            continue
        slot = pooled.setdefault(tm_key(d["name"]), {"counts": defaultdict(int), "files": [], "teams": []})
        for r in rows:
            code = CODE.get(r.get("pitchType"))
            if not code:
                continue
            slot["counts"][code] += int(r.get("pitches") or 0)
        slot["files"].append(Path(f).name)
        slot["teams"].append(d.get("team"))
    out = {}
    for k, v in pooled.items():
        n = sum(v["counts"].values())
        if n <= 0:
            continue
        mix = [
            {"type": c, "pitches": p, "usage": round(100.0 * p / n, 1)}
            for c, p in sorted(v["counts"].items(), key=lambda kv: -kv[1])
            if p > 0
        ]
        out[k] = {"n": n, "mix": mix, "teams": v["teams"], "files": v["files"]}
    return out


def main() -> None:
    dry = "--dry-run" in sys.argv
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pitching = json.loads((DATA / "lbprc_2026_27_pitching.json").read_text())
    tm = load_tm()

    qualified: list[tuple[str, str, str]] = []  # (team, name, ip)
    for team, rows in (pitching.get("teams") or {}).items():
        for r in rows or []:
            v = ip_float(r.get("ip"))
            if v is not None and v > IP_MIN:
                qualified.append((team, r["name"], r["ip"]))

    adv_path = DATA / "advance_opposing_pitchers.json"
    ars_path = DATA / "pregame_pitcher_arsenals.json"
    one_path = DATA / "pitcher_one_page.json"
    adv = json.loads(adv_path.read_text())
    ars = json.loads(ars_path.read_text())
    one = json.loads(one_path.read_text())

    adv_by = {ligapr.norm_name(p["name"]): p for p in adv["pitchers"]}
    ars_by = {ligapr.norm_name(p["name"]): p for p in ars["pitchers"]}

    updated, skipped_no_tm, report = [], [], []
    for team, name, ip in qualified:
        key = ligapr.norm_name(name)
        t = tm.get(key)
        if not t:
            skipped_no_tm.append({"team": team, "name": name, "ip": ip})
            continue
        mix = t["mix"]
        tm_block = {
            "source": SOURCE,
            "updated": now,
            "n": t["n"],
            "ip_lbprc_2026_27": ip,
            "overall": mix,
        }
        touched = []
        for label, store in (("advance", adv_by), ("arsenals", ars_by)):
            p = store.get(key)
            if not p:
                continue
            cm = p.setdefault("count_mix", {})
            # Idempotent: keep the original (pre-Trackman) mix as the prior on reruns.
            prior = (p.get("trackman_usage") or {}).get("prior_count_mix_overall", cm.get("overall"))
            cm["overall"] = [dict(r) for r in mix]
            p["trackman_usage"] = {**tm_block, "prior_count_mix_overall": prior}
            touched.append(label)
        # one-page row: only the pitcher's current LBPRC team row
        one_hit = False
        for abbr, pack in (one.get("teams") or {}).items():
            if abbr != team:
                continue
            for row in pack.get("pitchers") or []:
                if ligapr.norm_name(row.get("name") or "") != key:
                    continue
                if key in ligapr.KEEP_HAND_SPLIT_ONE_PAGE:
                    continue  # keep separate RHH / LHH overall lines (Synergy platoon)
                all_line = ligapr.freq_line(mix)
                row["freq_r"] = all_line
                row["freq_l"] = ""
                # RISP strings are preserved exactly as-is.
                row["freq_html"] = ligapr._freq_html_overall(
                    all_line, row.get("freq_risp_r") or "", row.get("freq_risp_l") or ""
                )
                row["usage_source"] = f"Trackman LBPRC 2026 (n={t['n']})"
                row["needs_data"] = False
                one_hit = True
        if one_hit:
            touched.append("one_page")
        updated.append(name)
        report.append(
            {
                "team": team,
                "name": name,
                "ip": ip,
                "tm_n": t["n"],
                "tm_teams": t["teams"],
                "small_sample": t["n"] < SMALL_N,
                "touched": touched,
                "mix": ligapr.freq_line(mix, 6),
            }
        )

    for r in report:
        flag = " SMALL" if r["small_sample"] else ""
        print(f"{r['team']} {r['name']:<22} ip={r['ip']:<5} n={r['tm_n']:<4}{flag} {r['touched']} {r['mix']}")
    print(f"\nupdated {len(updated)}; skipped no-TM {len(skipped_no_tm)}")
    for s in skipped_no_tm:
        print("  no TM:", s)

    summary = {
        "updated": now,
        "gate": "IP > 10.0 in 2026-27 LBPRC (lbprc_2026_27_pitching.json)",
        "n_qualified": len(qualified),
        "n_updated": len(updated),
        "updated_pitchers": report,
        "skipped_no_trackman": skipped_no_tm,
        "fields_changed": {
            "advance_opposing_pitchers.json": ["count_mix.overall", "trackman_usage (new)"],
            "pregame_pitcher_arsenals.json": ["count_mix.overall", "trackman_usage (new)"],
            "pitcher_one_page.json": ["freq_r", "freq_l", "freq_html", "usage_source (new)", "needs_data"],
        },
        "untouched": ["count_hand_mix (incl. risp)", "freq_risp_r", "freq_risp_l", "platoon", "arsenal"],
    }
    if dry:
        print("dry-run: no files written")
        return
    for path, doc in ((adv_path, adv), (ars_path, ars), (one_path, one)):
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    (ROOT / "runs" / "dec2_trackman_pitcher_usage_report.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    )


if __name__ == "__main__":
    main()
