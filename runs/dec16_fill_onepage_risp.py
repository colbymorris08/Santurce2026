#!/usr/bin/env python3
"""Fill missing RISP usage on pitcher_one_page from real sources only.

Priority per pitcher (never invent):
  1. Existing arsenal/advance count_hand_mix.risp
  2. StatsAPI live-feed pitches with base state (last-30 / MiLB caches)
  3. Baseball Savant / Statcast rows with on_2b / on_3b
  4. Prior Synergy RISP bucket wiped by last-30/Trackman refresh (git d899278)

Trackman LBPRC PBP/aggregates in this repo have no runner occupancy, so pure
Trackman arms stay blank unless another real source above applies.
"""
from __future__ import annotations

import csv
import importlib.util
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
REPORT = RUNS / "dec16_fill_onepage_risp_report.json"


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


def index_pitchers(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in rows or []:
        for key in (
            str(p.get("mlb_id") or ""),
            str(p.get("player_id") or ""),
            str(p.get("id") or ""),
            nk(p.get("name") or ""),
        ):
            if key:
                out[key] = p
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


def apply_one_page_risp(row: dict, risp: dict) -> None:
    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
    vs_r = row.get("freq_r") or ""
    vs_l = row.get("freq_l") or ""
    overall_only = bool(vs_r) and not vs_l and str(row.get("freq_html") or "").startswith(
        '<span class="freq-r">ALL:'
    )
    if overall_only:
        freq_html = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
    else:
        # Preserve ALL vs RHH label already in freq_html when present.
        html = row.get("freq_html") or ""
        if 'class="freq-r">ALL:' in html and not vs_l:
            freq_html = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
        else:
            freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    row["freq_risp_r"] = risp_r
    row["freq_risp_l"] = risp_l
    row["freq_html"] = freq_html


def merge_risp_into_row(row: dict | None, risp: dict) -> bool:
    if row is None or not has_risp_mix(risp):
        return False
    chm = dict(row.get("count_hand_mix") or {})
    if has_risp_mix(chm.get("risp")):
        return False
    chm["risp"] = deepcopy(risp)
    row["count_hand_mix"] = chm
    return True


def risp_from_savant_csv(path: Path) -> dict | None:
    if not path.exists():
        return None
    events = []
    with path.open(newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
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


def build_feed_events_by_pid(l30, pids: set[int]) -> dict[int, list[dict]]:
    """Scan cached StatsAPI feeds once; keep pitch events with runner state."""
    out: dict[int, list[dict]] = defaultdict(list)
    feed_dirs = [
        CACHE / "feeds",
        RUNS / "dec14_extra_fill_feeds",
        RUNS / "inf_positioning_feeds",
    ]
    seen: set[Path] = set()
    files = []
    for folder in feed_dirs:
        if folder.exists():
            files.extend(sorted(folder.glob("feed_*.json")))
    for path in files:
        if path in seen:
            continue
        seen.add(path)
        try:
            feed = json.loads(path.read_text())
        except Exception:
            continue
        # Discover which target pitchers appear in this feed.
        present: set[int] = set()
        for play in ((feed.get("liveData") or {}).get("plays") or {}).get("allPlays") or []:
            pid = ((play.get("matchup") or {}).get("pitcher") or {}).get("id")
            if pid in pids:
                present.add(int(pid))
        if not present:
            continue
        # Reuse last30 parser per pitcher (cached file read is cheap after first).
        game_pk = int(path.stem.split("_")[1])
        game_date = (
            (((feed.get("gameData") or {}).get("datetime") or {}).get("officialDate"))
            or (((feed.get("gameData") or {}).get("game") or {}).get("officialDate"))
            or ""
        )
        for pid in present:
            # throws/name unused for RISP occupancy
            try:
                events, _raw, _tracked = l30.pitches_from_feed(pid, str(pid), "R", game_pk, game_date)
            except Exception:
                continue
            if events:
                out[pid].extend(events)
    return out


def hist_ars_index() -> dict[str, dict]:
    raw = subprocess.check_output(
        ["git", "show", f"{HIST_REV}:data/pregame_pitcher_arsenals.json"],
        text=True,
    )
    return index_pitchers(json.loads(raw).get("pitchers") or [])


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


def main() -> None:
    l30 = load_last30()
    one = load("pitcher_one_page.json")
    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    off = load("official_active_pitchers.json")

    ars_i = index_pitchers(ars.get("pitchers") or [])
    adv_i = index_pitchers(adv.get("pitchers") or [])
    hist_i = hist_ars_index()

    official_keys = set()
    official_ids = set()
    for team, lst in (off.get("teams") or {}).items():
        for p in lst or []:
            official_keys.add((team, nk(p.get("name") or "")))
            if p.get("id") is not None:
                official_ids.add((team, str(p["id"])))

    missing_rows = []
    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            if page_has_risp(p):
                continue
            is_off = (team, nk(p.get("name") or "")) in official_keys or (
                team,
                str(p.get("mlb_id")),
            ) in official_ids
            missing_rows.append((team, p, is_off))

    need_pids: set[int] = set()
    for _team, p, _ in missing_rows:
        try:
            pid = int(p.get("mlb_id") or 0)
        except (TypeError, ValueError):
            pid = 0
        if pid > 0:
            need_pids.add(pid)

    print(f"missing one-page RISP: {len(missing_rows)} (scanning {len(need_pids)} ids in feeds)…", flush=True)
    feed_events = build_feed_events_by_pid(l30, need_pids)
    print(
        f"feed pitchers with tracked events: {sum(1 for v in feed_events.values() if v)}",
        flush=True,
    )

    filled = []
    still = []
    ars_updated = 0
    adv_updated = 0

    for team, p, is_off in missing_rows:
        name = p.get("name") or ""
        keys = [str(p.get("mlb_id") or ""), nk(name)]
        ar = next((ars_i[k] for k in keys if k in ars_i), None)
        ad = next((adv_i[k] for k in keys if k in adv_i), None)
        hist = next((hist_i[k] for k in keys if k in hist_i), None)

        risp = None
        source = None

        for bag, label in ((ar, "arsenal"), (ad, "advance")):
            cand = ((bag or {}).get("count_hand_mix") or {}).get("risp")
            if has_risp_mix(cand):
                risp, source = cand, f"existing_{label}_count_hand_mix.risp"
                break

        pid = 0
        try:
            pid = int(p.get("mlb_id") or (ar or {}).get("mlb_id") or (ar or {}).get("player_id") or 0)
        except (TypeError, ValueError):
            pid = 0

        if risp is None and pid and feed_events.get(pid):
            mix = bas.hand_situation_mix(feed_events[pid])
            cand = mix.get("risp") or {}
            if has_risp_mix(cand):
                risp, source = cand, f"statsapi_feed_risp n={len(feed_events[pid])}"

        if risp is None and pid:
            sav_path = CACHE / "savant" / f"{pid}.csv"
            cand = risp_from_savant_csv(sav_path)
            if cand is not None:
                risp, source = cand, f"savant_cache {sav_path.name}"

        if risp is None and hist is not None:
            cand = ((hist.get("count_hand_mix") or {}).get("risp"))
            if has_risp_mix(cand):
                risp, source = cand, f"restored_synergy_risp@{HIST_REV}"

        if risp is None or not has_risp_mix(risp):
            src = (ar or {}).get("source") or (ar or {}).get("movement_source") or ""
            still.append(
                {
                    "team": team,
                    "name": name,
                    "mlb_id": p.get("mlb_id"),
                    "official": is_off,
                    "why": (
                        "Trackman/LBPRC sample has pitch types but no runner occupancy; "
                        "no StatsAPI/Savant RISP sample and no prior Synergy RISP bucket"
                        if src
                        else "no pitch sample / no arsenal row"
                    ),
                    "source": src[:120],
                }
            )
            continue

        apply_one_page_risp(p, risp)
        if merge_risp_into_row(ar, risp):
            ars_updated += 1
        if merge_risp_into_row(ad, risp):
            adv_updated += 1
        n_r, n_l = risp_n(risp)
        filled.append(
            {
                "team": team,
                "name": name,
                "mlb_id": p.get("mlb_id"),
                "official": is_off,
                "source": source,
                "risp_pitches_r": n_r,
                "risp_pitches_l": n_l,
                "freq_risp_r": p.get("freq_risp_r"),
                "freq_risp_l": p.get("freq_risp_l"),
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
        "missing_before": len(missing_rows),
        "filled": len(filled),
        "still_blank": len(still),
        "official_missing_before": sum(1 for _t, _p, o in missing_rows if o),
        "official_filled": sum(1 for r in filled if r["official"]),
        "official_still_blank": sum(1 for r in still if r["official"]),
        "arsenal_rows_updated": ars_updated,
        "advance_rows_updated": adv_updated,
        "by_source": {},
        "filled_rows": filled,
        "still_blank_rows": still,
    }
    for r in filled:
        report["by_source"][r["source"].split()[0]] = report["by_source"].get(r["source"].split()[0], 0) + 1

    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in report if k not in {"filled_rows", "still_blank_rows"}}, indent=2))
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
