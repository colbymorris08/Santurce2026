#!/usr/bin/env python3
"""Dec 2: refresh pitch USAGE from LBPRC 2026 Trackman (vs LHH / vs RHH) for pitchers with ≥30 IP.

Rules
  * Gate: ≥ 30.0 IP in data/lbprc_2026_27_pitching.json (outs-based). Under 30 → PR+summer blend.
  * Source: data/trackman/pitchers_hand/*.json (runs/dec2_trackman_pitcher_hand_pull.py) —
    pitcherAggregated/generate with playerHandedness = Left / Right (= batter side; L + R == Both).
    Files for the same pitcher on multiple teams are pooled by pitch count.
    "Undefined" pitches are dropped from the denominator.
  * NEVER writes a Trackman "ALL" line on the one-pager. Per hand:
      - Trackman hand sample n >= MIN_HAND_N  -> Trackman mix for that hand
      - else prior Synergy platoon for that hand (kept, reported)
      - else prior Synergy one-pager line from git (695eda5^) (kept, reported)
      - only if nothing exists for that hand is the field left empty (reported)
  * Writes (advance_opposing_pitchers.json + pregame_pitcher_arsenals.json, when the pitcher exists):
      - platoon.vs_LHB / vs_RHB                  <- Trackman hand mix (Synergy kept in trackman_usage.prior_platoon)
      - count_hand_mix.overall.vs_LHB / vs_RHB   <- same (if count_hand_mix exists)
      - count_mix.overall                        <- Trackman L+R pooled (the single overall pie only)
      - trackman_usage                           <- {source, n, n_vs_LHH, n_vs_RHH, overall, vs_LHB, vs_RHB, prior_*}
  * Writes (pitcher_one_page.json): freq_r (RHH) / freq_l (LHH) / freq_html with RHH + LHH lines.
  * NEVER touches: count_hand_mix.risp and every other count bucket, freq_risp_r, freq_risp_l, arsenal.

Usage: python3 runs/dec2_trackman_pitcher_usage.py [--dry-run]
"""
from __future__ import annotations

import glob
import json
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
# Pure Trackman usage gate raised to ≥30 IP (Dec 16 policy). Under 30 → PR+summer blend.
IP_MIN = 30.0  # inclusive (≥30.0 IP)
MIN_HAND_N = 8  # Trackman pitches vs a batter side needed to use that side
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
SOURCE = "Trackman LBPRC 2026 pitcherAggregated playerHandedness Left/Right (data/trackman/pitchers_hand)"
PRIOR_ONE_PAGE_REV = "695eda5^"  # last commit with Synergy L/R one-pager lines before the ALL collapse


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


def _mix(counts: dict[str, int]) -> list[dict]:
    n = sum(counts.values())
    if n <= 0:
        return []
    return [
        {"type": c, "pitches": p, "usage": round(100.0 * p / n, 1)}
        for c, p in sorted(counts.items(), key=lambda kv: -kv[1])
        if p > 0
    ]


def load_tm() -> dict[str, dict]:
    """Pool hand-split Trackman pitch counts per normalized pitcher name."""
    pooled: dict[str, dict] = {}
    for f in sorted(glob.glob(str(DATA / "trackman" / "pitchers_hand" / "*.json"))):
        d = json.loads(Path(f).read_text())
        slot = pooled.setdefault(
            tm_key(d["name"]),
            {"L": defaultdict(int), "R": defaultdict(int), "files": [], "teams": []},
        )
        for hand, key in (("Left", "L"), ("Right", "R")):
            rows = ((d.get("hands") or {}).get(hand) or {}).get("statsByPitchType") or []
            for r in rows:
                code = CODE.get(r.get("pitchType"))
                if code:
                    slot[key][code] += int(r.get("pitches") or 0)
        slot["files"].append(Path(f).name)
        slot["teams"].append(d.get("team"))
    out = {}
    for k, v in pooled.items():
        both: dict[str, int] = defaultdict(int)
        for h in ("L", "R"):
            for c, p in v[h].items():
                both[c] += p
        n = sum(both.values())
        if n <= 0:
            continue
        out[k] = {
            "n": n,
            "n_L": sum(v["L"].values()),
            "n_R": sum(v["R"].values()),
            "mix": _mix(both),
            "mix_L": _mix(v["L"]),
            "mix_R": _mix(v["R"]),
            "teams": v["teams"],
            "files": v["files"],
        }
    return out


def prior_one_page_lines() -> dict[str, dict]:
    """Synergy L/R one-pager lines from before the Trackman-ALL collapse (fallback only)."""
    try:
        raw = subprocess.run(
            ["git", "show", f"{PRIOR_ONE_PAGE_REV}:data/pitcher_one_page.json"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
        doc = json.loads(raw)
    except Exception:
        return {}
    out = {}
    for abbr, pack in (doc.get("teams") or {}).items():
        for row in pack.get("pitchers") or []:
            out[(abbr, ligapr.norm_name(row.get("name") or ""))] = {
                "freq_r": row.get("freq_r") or "",
                "freq_l": row.get("freq_l") or "",
            }
    return out


def apply_hand_to_pitcher(p: dict, t: dict, now: str, ip: str, use_l: bool, use_r: bool) -> None:
    """Write Trackman hand mixes into a pitcher record (advance / arsenals). RISP untouched."""
    cm = p.setdefault("count_mix", {})
    tu = p.get("trackman_usage") or {}
    prior_overall = tu.get("prior_count_mix_overall", cm.get("overall"))
    if "prior_platoon" in tu:
        prior_platoon = tu["prior_platoon"]
    else:
        pl0 = p.get("platoon") or {}
        prior_platoon = {k: pl0.get(k) for k in ("vs_LHB", "vs_RHB") if pl0.get(k)}
    # Drop Goudeau stopgap artifacts (non-list keys inside count_mix).
    cm.pop("overall_restored_from", None)
    cm.pop("trackman_overall_preserved", None)
    # NEVER store a Trackman ALL mix here. count_mix.overall is restored to the pre-Trackman
    # (Synergy) mix purely as a legacy fallback; pregame.html draws the Overall pies from
    # trackman_usage.vs_LHB / vs_RHB (two pies: v. LHH and v. RHH) when present.
    if prior_overall:
        cm["overall"] = [dict(r) for r in prior_overall]
    else:
        cm.pop("overall", None)
    pl = p.setdefault("platoon", {})
    chm = p.get("count_hand_mix")
    if use_l:
        pl["vs_LHB"] = [dict(r) for r in t["mix_L"]]
        if isinstance(chm, dict) and isinstance(chm.get("overall"), dict):
            chm["overall"]["vs_LHB"] = [dict(r) for r in t["mix_L"]]
    if use_r:
        pl["vs_RHB"] = [dict(r) for r in t["mix_R"]]
        if isinstance(chm, dict) and isinstance(chm.get("overall"), dict):
            chm["overall"]["vs_RHB"] = [dict(r) for r in t["mix_R"]]
    p["trackman_usage"] = {
        "source": SOURCE,
        "updated": now,
        "n": t["n"],
        "n_vs_LHH": t["n_L"],
        "n_vs_RHH": t["n_R"],
        "ip_lbprc_2026_27": ip,
        "vs_LHB": t["mix_L"],
        "vs_RHB": t["mix_R"],
        "hand_used": {"vs_LHB": use_l, "vs_RHB": use_r},
        "prior_count_mix_overall": prior_overall,
        "prior_platoon": prior_platoon,
    }


def main() -> None:
    dry = "--dry-run" in sys.argv
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    pitching = json.loads((DATA / "lbprc_2026_27_pitching.json").read_text())
    tm = load_tm()
    prior_one = prior_one_page_lines()

    qualified: list[tuple[str, str, str]] = []  # (team, name, ip)
    for team, rows in (pitching.get("teams") or {}).items():
        for r in rows or []:
            v = ip_float(r.get("ip"))
            if v is not None and v >= IP_MIN:
                qualified.append((team, r["name"], r["ip"]))

    adv_path = DATA / "advance_opposing_pitchers.json"
    ars_path = DATA / "pregame_pitcher_arsenals.json"
    one_path = DATA / "pitcher_one_page.json"
    adv = json.loads(adv_path.read_text())
    ars = json.loads(ars_path.read_text())
    one = json.loads(one_path.read_text())

    adv_by = {ligapr.norm_name(p["name"]): p for p in adv["pitchers"]}
    ars_by = {ligapr.norm_name(p["name"]): p for p in ars["pitchers"]}

    updated, synergy_fallback, no_lines, report = [], [], [], []
    for team, name, ip in qualified:
        key = ligapr.norm_name(name)
        t = tm.get(key)
        use_l = bool(t and t["n_L"] >= MIN_HAND_N and t["mix_L"])
        use_r = bool(t and t["n_R"] >= MIN_HAND_N and t["mix_R"])
        touched = []
        if t:
            for label, store in (("advance", adv_by), ("arsenals", ars_by)):
                p = store.get(key)
                if not p:
                    continue
                apply_hand_to_pitcher(p, t, now, ip, use_l, use_r)
                touched.append(label)
        # one-page row: only the pitcher's current LBPRC team row
        src = {"vs_RHH": None, "vs_LHH": None}
        for abbr, pack in (one.get("teams") or {}).items():
            if abbr != team:
                continue
            for row in pack.get("pitchers") or []:
                if ligapr.norm_name(row.get("name") or "") != key:
                    continue
                if t is None:
                    # No Trackman sample at all: leave the row exactly as it is (Synergy L/R where
                    # it exists; arsenal-overall fallback otherwise). Reported as a skip.
                    src = {"vs_RHH": "no_trackman_untouched", "vs_LHH": "no_trackman_untouched"}
                    continue
                syn = adv_by.get(key) or ars_by.get(key) or {}
                tu = syn.get("trackman_usage") or {}
                pp = tu.get("prior_platoon") or {}
                pri = prior_one.get((abbr, key), {})
                lines = {}
                for side, hkey, use, mix in (
                    ("vs_RHH", "vs_RHB", use_r, t["mix_R"] if t else []),
                    ("vs_LHH", "vs_LHB", use_l, t["mix_L"] if t else []),
                ):
                    if use:
                        lines[side] = ligapr.freq_line(mix)
                        src[side] = "trackman"
                    elif pp.get(hkey):
                        lines[side] = ligapr.freq_line(pp[hkey])
                        src[side] = "synergy_platoon"
                    elif pri.get("freq_r" if side == "vs_RHH" else "freq_l"):
                        lines[side] = pri["freq_r" if side == "vs_RHH" else "freq_l"]
                        src[side] = "synergy_prior_one_page"
                    else:
                        lines[side] = ""
                        src[side] = "none"
                row["freq_r"] = lines["vs_RHH"]
                row["freq_l"] = lines["vs_LHH"]
                # RISP strings are preserved exactly as-is.
                row["freq_html"] = ligapr._freq_html(
                    row["freq_r"], row["freq_l"], row.get("freq_risp_r") or "", row.get("freq_risp_l") or ""
                )
                if src["vs_RHH"] == "trackman" and src["vs_LHH"] == "trackman":
                    row["usage_source"] = f"Trackman LBPRC 2026 vs RHH/LHH (n={t['n_R']}/{t['n_L']})"
                else:
                    row["usage_source"] = "Trackman L/R where n>=%d else Synergy platoon (RHH %s, LHH %s)" % (
                        MIN_HAND_N, src["vs_RHH"], src["vs_LHH"])
                row["needs_data"] = False
                touched.append("one_page")
        if "one_page" in touched or touched:
            updated.append(name)
        if src["vs_RHH"] in ("synergy_platoon", "synergy_prior_one_page", "no_trackman_untouched") or src["vs_LHH"] in (
            "synergy_platoon", "synergy_prior_one_page", "no_trackman_untouched"
        ):
            synergy_fallback.append({"team": team, "name": name, "ip": ip, "src": dict(src),
                                     "tm_n_L": t["n_L"] if t else 0, "tm_n_R": t["n_R"] if t else 0})
        if "none" in src.values():
            no_lines.append({"team": team, "name": name, "ip": ip, "src": dict(src)})
        report.append(
            {
                "team": team,
                "name": name,
                "ip": ip,
                "tm_n": t["n"] if t else 0,
                "tm_n_vs_LHH": t["n_L"] if t else 0,
                "tm_n_vs_RHH": t["n_R"] if t else 0,
                "line_source": src,
                "touched": touched,
                "vs_RHH": ligapr.freq_line(t["mix_R"], 6) if t else "",
                "vs_LHH": ligapr.freq_line(t["mix_L"], 6) if t else "",
            }
        )

    for r in report:
        flag = " SYN-FALLBACK" if "synergy" in " ".join(str(v) for v in r["line_source"].values()) else ""
        print(f"{r['team']} {r['name']:<22} ip={r['ip']:<5} L={r['tm_n_vs_LHH']:<4} R={r['tm_n_vs_RHH']:<4}{flag} {r['touched']}")
    print(f"\nqualified {len(qualified)}; updated {len(updated)}; synergy fallback {len(synergy_fallback)}; no lines {len(no_lines)}")
    for s in synergy_fallback:
        print("  synergy fallback:", s)
    for s in no_lines:
        print("  NO LINE:", s)

    summary = {
        "updated": now,
        "gate": "IP ≥ 30.0 in 2026-27 LBPRC (lbprc_2026_27_pitching.json); under 30 → PR+summer blend",
        "min_hand_n": MIN_HAND_N,
        "n_qualified": len(qualified),
        "n_updated": len(updated),
        "n_full_trackman_lr": sum(1 for r in report if r["line_source"] == {"vs_RHH": "trackman", "vs_LHH": "trackman"}),
        "updated_pitchers": report,
        "synergy_fallback": synergy_fallback,
        "no_lines": no_lines,
        "fields_changed": {
            "advance_opposing_pitchers.json": ["platoon.vs_LHB/vs_RHB", "count_hand_mix.overall.vs_*", "count_mix.overall (pie)", "trackman_usage"],
            "pregame_pitcher_arsenals.json": ["platoon.vs_LHB/vs_RHB", "count_hand_mix.overall.vs_*", "count_mix.overall (pie)", "trackman_usage"],
            "pitcher_one_page.json": ["freq_r", "freq_l", "freq_html", "usage_source", "needs_data"],
        },
        "untouched": ["count_hand_mix.risp + other count buckets", "freq_risp_r", "freq_risp_l", "arsenal"],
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
