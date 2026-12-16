#!/usr/bin/env python3
"""Fill pitcher one-page RISP for everyone from real summer sources.

Policy:
  - Prefer existing Trackman/arsenal/advance count_hand_mix.risp when present.
  - Trackman LBPRC PBP has no runner occupancy → fall back to summer RISP.
  - Summer sources (never invent): Savant on_2b/on_3b, StatsAPI live feeds for
    the most-recent non-2026-LBPRC window (same blend "other" family), then
    prior Synergy RISP bucket @ d899278.
  - Incomplete RHH/LHH RISP: fill only the missing hand side from summer.
"""
from __future__ import annotations

import csv
import importlib.util
import io
import json
import re
import subprocess
import sys
from collections import defaultdict
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_advance_synergy as bas  # noqa: E402
import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
RUNS = ROOT / "runs"
CACHE = RUNS / "dec14_last30_cache"
HIST_REV = "d899278"
REPORT = RUNS / "dec16_summer_risp_fill_all_report.json"
TARGET_OUTS = 150  # ≤50 IP summer window


def nk(value: str) -> str:
    return "".join(c for c in str(value).lower() if c.isalnum())


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def load_last30():
    path = RUNS / "dec14_last30_innings_fill.py"
    spec = importlib.util.spec_from_file_location("last30_fill", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def index_pitchers(rows: list[dict], prefer_risp: bool = True) -> dict[str, dict]:
    """Index by id/name. When prefer_risp, keep the row with the richest RISP mix."""
    out: dict[str, dict] = {}
    score: dict[str, int] = {}

    def risp_score(p: dict) -> int:
        risp = ((p.get("count_hand_mix") or {}).get("risp")) or {}
        return sum(
            int(x.get("pitches") or 0)
            for side in ("vs_RHB", "vs_LHB")
            for x in (risp.get(side) or [])
        )

    for p in rows or []:
        sc = risp_score(p) if prefer_risp else 0
        for key in (
            str(p.get("mlb_id") or ""),
            str(p.get("player_id") or ""),
            str(p.get("id") or ""),
            nk(p.get("name") or ""),
        ):
            if not key:
                continue
            if key not in out or (prefer_risp and sc > score.get(key, -1)):
                out[key] = p
                score[key] = sc
    return out


def risp_n(risp: dict | None) -> tuple[int, int]:
    if not risp:
        return 0, 0
    n_r = sum(int(r.get("pitches") or 0) for r in (risp.get("vs_RHB") or []))
    n_l = sum(int(r.get("pitches") or 0) for r in (risp.get("vs_LHB") or []))
    return n_r, n_l


def has_risp_mix(risp: dict | None) -> bool:
    n_r, n_l = risp_n(risp)
    return (n_r + n_l) > 0


def page_has_risp(p: dict) -> bool:
    return bool(
        p.get("freq_risp_r")
        or p.get("freq_risp_l")
        or ("RISP" in (p.get("freq_html") or ""))
    )


def page_incomplete(p: dict) -> bool:
    """Has some RISP but missing a hand side that the base mix has."""
    if not page_has_risp(p):
        return False
    has_r = bool(p.get("freq_r"))
    has_l = bool(p.get("freq_l"))
    # overall-only pages use freq_r for ALL and leave freq_l empty — treat as ok
    html = str(p.get("freq_html") or "")
    overall_only = 'class="freq-r">ALL:' in html and not p.get("freq_l")
    if overall_only:
        return False
    return (has_r and not p.get("freq_risp_r")) or (has_l and not p.get("freq_risp_l"))


def needs_more_risp(risp: dict | None, p: dict, kind: str) -> bool:
    """True when we should keep searching summer sources."""
    if not has_risp_mix(risp):
        return True
    if kind != "incomplete":
        return False
    n_r, n_l = risp_n(risp)
    html = str(p.get("freq_html") or "")
    overall_only = 'class="freq-r">ALL:' in html and not p.get("freq_l")
    if overall_only:
        return False
    if p.get("freq_r") and n_r == 0:
        return True
    if p.get("freq_l") and n_l == 0:
        return True
    return False


def apply_one_page_risp(row: dict, risp: dict) -> None:
    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
    vs_r = row.get("freq_r") or ""
    vs_l = row.get("freq_l") or ""
    html = row.get("freq_html") or ""
    if 'class="freq-r">ALL:' in html and not vs_l:
        freq_html = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
    else:
        freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    row["freq_risp_r"] = risp_r
    row["freq_risp_l"] = risp_l
    row["freq_html"] = freq_html


def merge_risp_sides(existing: dict | None, new: dict | None) -> dict | None:
    """Keep existing hand sides; fill empty sides from new. Prefer existing pitches."""
    if not has_risp_mix(new) and not has_risp_mix(existing):
        return None
    out = {
        "vs_RHB": deepcopy((existing or {}).get("vs_RHB") or []),
        "vs_LHB": deepcopy((existing or {}).get("vs_LHB") or []),
    }
    for side in ("vs_RHB", "vs_LHB"):
        cur_n = sum(int(r.get("pitches") or 0) for r in out[side])
        if cur_n > 0:
            continue
        cand = (new or {}).get(side) or []
        if sum(int(r.get("pitches") or 0) for r in cand) > 0:
            out[side] = deepcopy(cand)
    return out if has_risp_mix(out) else None


def set_row_risp(row: dict | None, risp: dict, overwrite: bool = False) -> bool:
    if row is None or not has_risp_mix(risp):
        return False
    chm = dict(row.get("count_hand_mix") or {})
    cur = chm.get("risp")
    if overwrite or not has_risp_mix(cur):
        chm["risp"] = deepcopy(risp)
        row["count_hand_mix"] = chm
        return True
    merged = merge_risp_sides(cur, risp)
    if merged and risp_n(merged) != risp_n(cur):
        chm["risp"] = merged
        row["count_hand_mix"] = chm
        return True
    return False


def risp_from_savant_rows(rows: list[dict]) -> dict | None:
    events = []
    for r in rows:
        code = (r.get("pitch_type") or "").strip()
        if not code or code in {"PO", "IN", "EP", "AB"}:
            continue
        on2 = str(r.get("on_2b") or "").strip()
        on3 = str(r.get("on_3b") or "").strip()
        if not (on2 or on3):
            continue
        events.append(
            {
                "eventType": "Pitch",
                "count": {"balls": r.get("balls"), "strikes": r.get("strikes")},
                "batterInfo": {"battingSide": r.get("stand")},
                "runners": {
                    "runnerConfigurationStart": {
                        "runnerOn2b": bool(on2),
                        "runnerOn3b": bool(on3),
                    }
                },
                "pitch": {"pitchKind": code, "pitchType": code},
            }
        )
    if not events:
        return None
    mix = bas.hand_situation_mix(events)
    risp = mix.get("risp") or {}
    return risp if has_risp_mix(risp) else None


def load_savant_rows_fresh(l30, pid: int) -> list[dict]:
    """Load Savant rows; refresh tiny/empty caches with a career window."""
    path = CACHE / "savant" / f"{pid}.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    need_refresh = True
    if path.exists():
        try:
            text = path.read_text(encoding="utf-8-sig")
            rows = list(csv.DictReader(io.StringIO(text))) if text.strip() else []
            # Header-only (~1.8KB) or zero pitch_type rows → refresh.
            n_typed = sum(1 for r in rows if (r.get("pitch_type") or "").strip())
            if n_typed > 0 and path.stat().st_size > 3000:
                need_refresh = False
                # Prefer cached if it already has RISP pitch types.
                n_risp = sum(
                    1
                    for r in rows
                    if (r.get("pitch_type") or "").strip()
                    and (
                        str(r.get("on_2b") or "").strip()
                        or str(r.get("on_3b") or "").strip()
                    )
                )
                if n_risp > 0:
                    return rows
                # Has pitches but no RISP — still try career refresh once.
                need_refresh = True
        except Exception:
            need_refresh = True
    if need_refresh:
        import time
        import urllib.request

        url = (
            "https://baseballsavant.mlb.com/statcast_search/csv?all=true"
            f"&player_type=pitcher&pitchers_lookup%5B%5D={pid}"
            "&game_date_gt=2015-01-01&game_date_lt=2026-12-31&type=details"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as resp:
                text = resp.read().decode("utf-8-sig")
            path.write_text(text)
            time.sleep(0.2)
            rows = list(csv.DictReader(io.StringIO(text)))
        except Exception:
            try:
                return l30.savant_rows(pid)
            except Exception:
                return []
    else:
        rows = list(csv.DictReader(path.open(encoding="utf-8-sig")))
    return [
        r
        for r in rows
        if (r.get("pitch_type") or "").strip() not in ("", "PO", "IN", "EP", "AB")
    ]


def load_savant_rows(l30, pid: int) -> list[dict]:
    """Load Savant rows; delete header-only caches so last30 re-downloads."""
    path = CACHE / "savant" / f"{pid}.csv"
    if path.exists():
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        if text.count("\n") < 2 or (
            len(text) < 3000 and "pitch_type" in text[:80]
        ):
            try:
                path.unlink()
            except OSError:
                pass
            # Clear module memo so re-fetch is visible.
            if hasattr(l30, "SAVANT_CACHE"):
                l30.SAVANT_CACHE.pop(pid, None)
    try:
        return l30.savant_rows(pid)
    except Exception:
        return []


def select_summer_games(games: list[dict], target_outs: int = TARGET_OUTS) -> list[dict]:
    """Most recent non-2026-LBPRC games — same family as blend 'other' window."""
    rest = [
        g
        for g in games
        if not (g.get("family") == "lbprc" and int(g.get("season") or 0) == 2026)
    ]
    rest.sort(key=lambda g: (g.get("date") or "", g.get("game_pk") or 0), reverse=True)
    used: list[dict] = []
    outs = 0
    for g in rest:
        if outs >= target_outs:
            break
        used.append(g)
        outs += int(g.get("outs") or 0)
    return used


def risp_from_feed_games(l30, pid: int, name: str, throws: str, games: list[dict]) -> tuple[dict | None, int]:
    events: list[dict] = []
    for g in games:
        pk = g.get("game_pk")
        if not pk:
            continue
        try:
            ev, _raw, _tracked = l30.pitches_from_feed(
                pid, name or str(pid), throws or "R", int(pk), g.get("date") or ""
            )
        except Exception:
            continue
        # Keep only RISP pitches (runner on 2b/3b) — feeds include all pitches.
        for e in ev or []:
            start = ((e.get("runners") or {}).get("runnerConfigurationStart") or {})
            if start.get("runnerOn2b") or start.get("runnerOn3b"):
                events.append(e)
    if not events:
        return None, 0
    mix = bas.hand_situation_mix(events)
    risp = mix.get("risp") or {}
    return (risp if has_risp_mix(risp) else None), len(events)


def hist_ars_index() -> dict[str, dict]:
    rows: list[dict] = []
    for rel in (
        f"{HIST_REV}:data/pregame_pitcher_arsenals.json",
        f"{HIST_REV}:data/advance_opposing_pitchers.json",
    ):
        try:
            raw = subprocess.check_output(["git", "show", rel], text=True)
            rows.extend(json.loads(raw).get("pitchers") or [])
        except Exception:
            continue
    return index_pitchers(rows, prefer_risp=True)


def bump_asset_v() -> str:
    path = ROOT / "pregame.html"
    text = path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, num = m.group(1), int(m.group(2))
    new = f"san{num + 1}"
    path.write_text(text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1))
    return new


def mlb_id(p: dict, ar: dict | None = None) -> int:
    for src in (p, ar or {}):
        try:
            v = int(src.get("mlb_id") or src.get("player_id") or 0)
        except (TypeError, ValueError):
            v = 0
        if v > 0:
            return v
    return 0


def main() -> None:
    l30 = load_last30()
    one = load("pitcher_one_page.json")
    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    off = load("official_active_pitchers.json")

    ars_i = index_pitchers(ars.get("pitchers") or [], prefer_risp=True)
    adv_i = index_pitchers(adv.get("pitchers") or [], prefer_risp=True)
    hist_i = hist_ars_index()

    official_keys: set[tuple[str, str]] = set()
    for team, lst in (off.get("teams") or {}).items():
        for p in lst or []:
            official_keys.add((team, nk(p.get("name") or "")))
            if p.get("id") is not None:
                official_keys.add((team, str(p["id"])))

    need: list[tuple[str, dict, bool, str]] = []
    already: list[tuple[str, dict, bool]] = []
    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            is_off = (team, nk(p.get("name") or "")) in official_keys or (
                team,
                str(p.get("mlb_id")),
            ) in official_keys
            if page_incomplete(p):
                need.append((team, p, is_off, "incomplete"))
            elif not page_has_risp(p):
                # Only chase RISP when there is some usable pitch mix to hang it on.
                if p.get("freq_r") or p.get("freq_l") or p.get("freq_html"):
                    need.append((team, p, is_off, "missing"))
                else:
                    need.append((team, p, is_off, "no_mix"))
            else:
                already.append((team, p, is_off))

    print(
        f"already RISP={len(already)} need={len(need)} "
        f"(missing/incomplete/no_mix)",
        flush=True,
    )

    filled = []
    still = []
    ars_updated = 0
    adv_updated = 0
    by_source: dict[str, int] = defaultdict(int)

    for team, p, is_off, kind in need:
        name = p.get("name") or ""
        keys = [str(p.get("mlb_id") or ""), nk(name)]
        ar = next((ars_i[k] for k in keys if k in ars_i), None)
        ad = next((adv_i[k] for k in keys if k in adv_i), None)
        hist = next((hist_i[k] for k in keys if k in hist_i), None)
        throws = (
            (p.get("throws") or (ar or {}).get("throws") or (ar or {}).get("pitch_hand") or "R")
        )
        throws = "L" if str(throws).upper().startswith("L") else "R"
        pid = mlb_id(p, ar)

        existing = None
        for bag in (ar, ad):
            cand = ((bag or {}).get("count_hand_mix") or {}).get("risp")
            if has_risp_mix(cand):
                existing = deepcopy(cand)
                break
        # Also accept partial page sides already applied
        page_partial = None
        if page_has_risp(p) and (ar or ad):
            page_partial = ((ar or ad or {}).get("count_hand_mix") or {}).get("risp")

        risp = existing or (deepcopy(page_partial) if has_risp_mix(page_partial) else None)
        source = "existing_count_hand_mix.risp" if has_risp_mix(risp) and kind != "incomplete" else None

        # If incomplete, keep what we have and try to fill missing sides.
        if kind == "incomplete" and has_risp_mix(risp):
            source = "partial_existing+summer"

        # 1) Savant / Statcast with on_2b / on_3b (career cache; refresh empties)
        if needs_more_risp(risp, p, kind) and pid > 0:
            rows = load_savant_rows_fresh(l30, pid)
            cand = risp_from_savant_rows(rows)
            if has_risp_mix(cand):
                if has_risp_mix(risp):
                    merged = merge_risp_sides(risp, cand)
                    if merged and risp_n(merged) != risp_n(risp):
                        risp, source = merged, f"summer_savant_fill_side n={sum(risp_n(cand))}"
                else:
                    risp, source = cand, f"summer_savant n={sum(risp_n(cand))}"

        # 2) StatsAPI feeds for most-recent summer (non-2026-LBPRC) window
        if needs_more_risp(risp, p, kind) and pid > 0:
            try:
                games = l30.collect_games(pid)
            except Exception:
                games = []
            summer = select_summer_games(games)
            # Prefer blend other_used when present (same window as ≤50 IP policy).
            try:
                _used, _lb, other = l30.select_window(games)
                if other:
                    summer = other
            except Exception:
                pass
            cand, n_ev = risp_from_feed_games(l30, pid, name, throws, summer)
            if has_risp_mix(cand):
                if has_risp_mix(risp):
                    merged = merge_risp_sides(risp, cand)
                    if merged and risp_n(merged) != risp_n(risp):
                        risp, source = merged, f"summer_statsapi_fill_side n={n_ev}"
                else:
                    risp, source = cand, f"summer_statsapi_feed n={n_ev} games={len(summer)}"

        # 3) Prior Synergy RISP (wiped by Trackman/last-30 refreshes)
        if risp is None and hist is not None:
            cand = (hist.get("count_hand_mix") or {}).get("risp")
            if has_risp_mix(cand):
                risp, source = deepcopy(cand), f"restored_synergy_risp@{HIST_REV}"

        if risp is None or not has_risp_mix(risp):
            src = (ar or {}).get("source") or (ar or {}).get("movement_source") or ""
            why = (
                "no usable pitch mix on one-pager"
                if kind == "no_mix"
                else (
                    "Trackman/LBPRC has no runner occupancy; no Savant/StatsAPI/Synergy "
                    "summer RISP sample found"
                    if pid > 0
                    else "no MLB id for summer lookup; Trackman sample has no runner occupancy"
                )
            )
            still.append(
                {
                    "team": team,
                    "name": name,
                    "mlb_id": p.get("mlb_id"),
                    "official": is_off,
                    "kind": kind,
                    "why": why,
                    "source": (src or "")[:140],
                }
            )
            continue

        apply_one_page_risp(p, risp)
        if set_row_risp(ar, risp, overwrite=(kind == "incomplete")):
            ars_updated += 1
        if set_row_risp(ad, risp, overwrite=(kind == "incomplete")):
            adv_updated += 1
        n_r, n_l = risp_n(risp)
        src_key = (source or "unknown").split()[0]
        by_source[src_key] += 1
        filled.append(
            {
                "team": team,
                "name": name,
                "mlb_id": p.get("mlb_id"),
                "official": is_off,
                "kind": kind,
                "source": source,
                "risp_pitches_r": n_r,
                "risp_pitches_l": n_l,
                "freq_risp_r": p.get("freq_risp_r"),
                "freq_risp_l": p.get("freq_risp_l"),
            }
        )
        print(
            f"  filled {team} {name} [{kind}] ← {source} R={n_r} L={n_l}",
            flush=True,
        )

    # Final coverage snapshot
    tot = off_tot = with_r = off_with = blank = off_blank = 0
    blank_rows = []
    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            tot += 1
            is_off = (team, nk(p.get("name") or "")) in official_keys or (
                team,
                str(p.get("mlb_id")),
            ) in official_keys
            if is_off:
                off_tot += 1
            if page_has_risp(p):
                with_r += 1
                if is_off:
                    off_with += 1
            else:
                blank += 1
                if is_off:
                    off_blank += 1
                blank_rows.append(
                    {
                        "team": team,
                        "name": p.get("name"),
                        "mlb_id": p.get("mlb_id"),
                        "official": is_off,
                        "has_mix": bool(p.get("freq_r") or p.get("freq_l")),
                    }
                )

    one["updated"] = now()
    ars["updated"] = now()
    adv["updated"] = now()
    dump("pitcher_one_page.json", one)
    dump("pregame_pitcher_arsenals.json", ars)
    dump("advance_opposing_pitchers.json", adv)
    asset = bump_asset_v()

    report = {
        "updated": now(),
        "ASSET_V": asset,
        "policy": (
            "Prefer existing RISP; Trackman has no runner occupancy so fall back to "
            "summer Savant / StatsAPI (most-recent non-2026-LBPRC ≤50 IP) / Synergy hist. "
            "Never invent."
        ),
        "before": {
            "already_had_risp": len(already),
            "needed": len(need),
            "needed_official": sum(1 for _t, _p, o, _k in need if o),
        },
        "filled_this_run": len(filled),
        "filled_official": sum(1 for r in filled if r["official"]),
        "still_blank_after_attempt": len(still),
        "still_blank_official_after_attempt": sum(1 for r in still if r["official"]),
        "coverage_after": {
            "overall_with_risp": with_r,
            "overall_total": tot,
            "overall_blank": blank,
            "official_with_risp": off_with,
            "official_total": off_tot,
            "official_blank": off_blank,
        },
        "source_mix": {
            "trackman_risp": 0,  # LBPRC Trackman PBP has no runner occupancy
            "already_present_before_run": len(already),
            "summer_fallback_filled_this_run": len(filled),
            "by_source_detail": dict(by_source),
        },
        "arsenal_rows_updated": ars_updated,
        "advance_rows_updated": adv_updated,
        "filled_rows": filled,
        "still_blank_rows": still,
        "blank_snapshot": blank_rows,
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    summary = {k: report[k] for k in report if k not in {"filled_rows", "still_blank_rows", "blank_snapshot"}}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
