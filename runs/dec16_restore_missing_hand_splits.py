#!/usr/bin/env python3
"""Restore one-page LHH/RHH splits wiped by Dec 14 last-30 / blend refreshes.

Only fills pitchers whose current one-page is missing hand splits (empty
freq_l/freq_r or ALL-only) when a prior git revision still had them.
Does not overwrite pitchers that already have proper RHH+LHH rows.
Preserves current RISP (freq_risp_* / count_hand_mix.risp) and notes.
"""

from __future__ import annotations

import json
import subprocess
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import build_ligapr_daily as ligapr

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RUNS = ROOT / "runs"

# Last good one-page before 5247fe8 last-30 wipe; Synergy-era arsenal backup.
HIST_REVS = ("d899278", "eeee66f", "36da645", "098a895")


def nk(name: str) -> str:
    return ligapr.norm_name(name or "")


def mid_of(row: dict | None) -> int | None:
    if not row:
        return None
    for key in ("mlb_id", "player_id", "id"):
        try:
            val = int(row.get(key) or 0)
        except (TypeError, ValueError):
            continue
        if val != 0:
            return val
    return None


def git_json(rev: str, path: str) -> Any:
    blob = subprocess.check_output(
        ["git", "show", f"{rev}:{path}"],
        cwd=ROOT,
        stderr=subprocess.DEVNULL,
    )
    return json.loads(blob)


def side_n(rows: list | None) -> int:
    return sum(int(r.get("pitches") or 0) for r in (rows or []))


def has_side(platoon: dict | None, side: str) -> bool:
    return side_n((platoon or {}).get(side)) > 0


def has_platoon(platoon: dict | None) -> bool:
    return has_side(platoon, "vs_LHB") or has_side(platoon, "vs_RHB")


def page_has_both_hands(p: dict) -> bool:
    fr = (p.get("freq_r") or "").strip()
    fl = (p.get("freq_l") or "").strip()
    html = p.get("freq_html") or ""
    if not fr or not fl:
        return False
    if 'class="freq-r">ALL:' in html or html.startswith("ALL:"):
        return False
    return True


def page_needs_restore(p: dict) -> bool:
    return not page_has_both_hands(p)


def index_list(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for p in rows or []:
        keys = []
        m = mid_of(p)
        if m is not None:
            keys.append(f"id:{m}")
        name = nk(p.get("name") or "")
        if name:
            keys.append(f"name:{name}")
        sid = str(p.get("synergy_id") or "").strip()
        if sid:
            keys.append(f"sid:{sid}")
        for k in keys:
            out[k] = p
    return out


def index_one_page(doc: dict) -> dict[str, dict]:
    """Index by team+id / team+name and global id/name."""
    out: dict[str, dict] = {}
    for team, bag in (doc.get("teams") or {}).items():
        for p in bag.get("pitchers") or []:
            m = mid_of(p)
            name = nk(p.get("name") or "")
            keys = []
            if m is not None:
                keys += [f"{team}|id:{m}", f"id:{m}"]
            if name:
                keys += [f"{team}|name:{name}", f"name:{name}"]
            for k in keys:
                out[k] = p
    return out


def lookup(index: dict[str, dict], team: str, p: dict) -> dict | None:
    m = mid_of(p)
    name = nk(p.get("name") or "")
    for k in (
        f"{team}|id:{m}" if m is not None else None,
        f"id:{m}" if m is not None else None,
        f"{team}|name:{name}" if name else None,
        f"name:{name}" if name else None,
    ):
        if k and k in index:
            return index[k]
    return None


def lookup_list(index: dict[str, dict], p: dict) -> dict | None:
    m = mid_of(p)
    name = nk(p.get("name") or "")
    sid = str(p.get("synergy_id") or "").strip()
    for k in (
        f"id:{m}" if m is not None else None,
        f"sid:{sid}" if sid else None,
        f"name:{name}" if name else None,
    ):
        if k and k in index:
            return index[k]
    return None


def merge_platoon(cur: dict | None, hist: dict | None) -> tuple[dict, bool]:
    """Fill empty hand sides only; never wipe a populated side."""
    out = {
        "vs_LHB": deepcopy((cur or {}).get("vs_LHB") or []),
        "vs_RHB": deepcopy((cur or {}).get("vs_RHB") or []),
    }
    changed = False
    for side in ("vs_LHB", "vs_RHB"):
        if side_n(out[side]) > 0:
            continue
        cand = (hist or {}).get(side) or []
        if side_n(cand) > 0:
            out[side] = deepcopy(cand)
            changed = True
    return out, changed


def merge_count_hand_non_risp(cur: dict | None, hist: dict | None) -> tuple[dict, bool]:
    """Fill overall / 0-0 / 2_strikes empty sides from hist; keep risp untouched."""
    out = deepcopy(cur or {})
    changed = False
    for bucket in ("overall", "0-0", "2_strikes"):
        cur_b = dict(out.get(bucket) or {})
        hist_b = (hist or {}).get(bucket) or {}
        for side in ("vs_LHB", "vs_RHB"):
            if side_n(cur_b.get(side)) > 0:
                continue
            cand = hist_b.get(side) or []
            if side_n(cand) > 0:
                cur_b[side] = deepcopy(cand)
                changed = True
        if cur_b:
            out[bucket] = cur_b
    # If overall still empty but hist/current platoon exists, leave that to caller.
    return out, changed


def fill_overall_from_platoon(chm: dict, platoon: dict) -> bool:
    """If overall sides empty, copy from platoon (Yokogawa / eeee66f pattern)."""
    ov = dict(chm.get("overall") or {})
    changed = False
    for side in ("vs_LHB", "vs_RHB"):
        if side_n(ov.get(side)) > 0:
            continue
        cand = platoon.get(side) or []
        if side_n(cand) > 0:
            ov[side] = deepcopy(cand)
            changed = True
    if changed:
        chm["overall"] = ov
    return changed


def rebuild_one_page_freqs(row: dict, platoon: dict) -> bool:
    """Set freq_r/freq_l from platoon; rebuild html; preserve RISP + notes."""
    vs_r = ligapr.freq_line(platoon.get("vs_RHB"))
    vs_l = ligapr.freq_line(platoon.get("vs_LHB"))
    if not vs_r and not vs_l:
        return False
    # Prefer historical string restore only when platoon produced lines.
    risp_r = (row.get("freq_risp_r") or "").strip()
    risp_l = (row.get("freq_risp_l") or "").strip()
    row["freq_r"] = vs_r
    row["freq_l"] = vs_l
    if vs_r and vs_l:
        row["freq_html"] = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    elif vs_r and not vs_l:
        row["freq_html"] = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
    else:
        row["freq_html"] = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    return True


def prefer_hist_platoon(cands: list[tuple[str, dict]]) -> tuple[str, dict] | None:
    """Pick the first hist candidate that has any platoon side.

    Each candidate is (label, platoon_dict) — not a full pitcher row.
    """
    for rev, pl in cands:
        if has_platoon(pl):
            return rev, pl
    return None


def prefer_hist_page_freqs(cands: list[tuple[str, dict]]) -> tuple[str, str, str] | None:
    for rev, row in cands:
        fr = (row.get("freq_r") or "").strip()
        fl = (row.get("freq_l") or "").strip()
        html = row.get("freq_html") or ""
        if fr and fl and "ALL:" not in html:
            return rev, fr, fl
        if fl or (fr and "ALL:" not in html):
            return rev, fr, fl
    return None


def load_hist_indexes() -> dict[str, Any]:
    pages = []
    ars = []
    adv = []
    for rev in HIST_REVS:
        try:
            pages.append((rev, index_one_page(git_json(rev, "data/pitcher_one_page.json"))))
        except Exception:
            pass
        try:
            ars.append(
                (
                    rev,
                    index_list(
                        (git_json(rev, "data/pregame_pitcher_arsenals.json").get("pitchers") or [])
                    ),
                )
            )
        except Exception:
            pass
        try:
            adv.append(
                (
                    rev,
                    index_list(
                        (git_json(rev, "data/advance_opposing_pitchers.json").get("pitchers") or [])
                    ),
                )
            )
        except Exception:
            pass
    return {"pages": pages, "ars": ars, "adv": adv}


def hist_rows_for(indexes: dict, kind: str, team: str, p: dict) -> list[tuple[str, dict]]:
    out = []
    for rev, idx in indexes[kind]:
        if kind == "pages":
            row = lookup(idx, team, p)
        else:
            row = lookup_list(idx, p)
        if row:
            out.append((rev, row))
    return out


def main() -> None:
    one_path = DATA / "pitcher_one_page.json"
    ars_path = DATA / "pregame_pitcher_arsenals.json"
    adv_path = DATA / "advance_opposing_pitchers.json"

    one = json.loads(one_path.read_text())
    ars_doc = json.loads(ars_path.read_text())
    adv_doc = json.loads(adv_path.read_text())
    ars_rows = ars_doc.get("pitchers") or []
    adv_rows = adv_doc.get("pitchers") or []
    ars_i = index_list(ars_rows)
    adv_i = index_list(adv_rows)

    indexes = load_hist_indexes()

    restored: list[dict] = []
    untouched_good = 0
    skipped_no_hist = []
    seen_good_keys: set[str] = set()

    # Prior pass may have fixed one-page while leaving arsenals empty — allow cache
    # fill only for those names (never rewrite already-good pitchers' caches).
    prior_report = RUNS / "dec16_restore_missing_hand_splits_report.json"
    prior_cache_fill: set[str] = set()
    if prior_report.exists():
        try:
            prev = json.loads(prior_report.read_text())
            for r in prev.get("restored") or []:
                prior_cache_fill.add(f"{r.get('team')}|{nk(r.get('name') or '')}")
                if r.get("mlb_id") is not None:
                    prior_cache_fill.add(f"id:{r.get('mlb_id')}")
        except Exception:
            pass

    for team, bag in (one.get("teams") or {}).items():
        for p in bag.get("pitchers") or []:
            page_ok = page_has_both_hands(p)
            cur_ar = lookup_list(ars_i, p)
            cur_ad = lookup_list(adv_i, p)
            ar_empty = cur_ar is None or not has_platoon(cur_ar.get("platoon"))
            ad_empty = cur_ad is None or not has_platoon(cur_ad.get("platoon"))
            allow_cache = (
                f"{team}|{nk(p.get('name') or '')}" in prior_cache_fill
                or (f"id:{mid_of(p)}" in prior_cache_fill if mid_of(p) is not None else False)
            )

            if page_ok:
                key = f"{team}|{mid_of(p)}|{nk(p.get('name') or '')}"
                if key not in seen_good_keys:
                    untouched_good += 1
                    seen_good_keys.add(key)
                if not allow_cache or not (ar_empty or ad_empty):
                    continue

            page_cands = hist_rows_for(indexes, "pages", team, p)
            ars_cands = hist_rows_for(indexes, "ars", team, p)
            adv_cands = hist_rows_for(indexes, "adv", team, p)

            platoon_sources: list[tuple[str, dict]] = []
            for rev, row in ars_cands:
                platoon_sources.append((f"arsenal@{rev}", row))
            for rev, row in adv_cands:
                platoon_sources.append((f"advance@{rev}", row))

            best = prefer_hist_platoon(
                [(lab, r.get("platoon") or {}) for lab, r in platoon_sources]
            )
            hist_platoon = best[1] if best else None
            platoon_src = best[0] if best else None
            page_freq = prefer_hist_page_freqs(page_cands)

            if page_ok and not hist_platoon:
                continue

            if not page_ok and not hist_platoon and not page_freq:
                skipped_no_hist.append(f"{team} {p.get('name')}")
                continue

            if page_ok and not (ar_empty or ad_empty):
                continue

            ar_changed = ad_changed = False
            final_platoon = None
            if hist_platoon:
                if cur_ar is not None:
                    merged, _ch = merge_platoon(cur_ar.get("platoon"), hist_platoon)
                    before = deepcopy(cur_ar.get("platoon") or {})
                    if before != merged:
                        cur_ar["platoon"] = merged
                        ar_changed = True
                    hist_chm = None
                    for lab, row in platoon_sources:
                        if lab == platoon_src:
                            hist_chm = row.get("count_hand_mix")
                            break
                    prev_risp = deepcopy((cur_ar.get("count_hand_mix") or {}).get("risp"))
                    chm, ch2 = merge_count_hand_non_risp(
                        cur_ar.get("count_hand_mix"), hist_chm
                    )
                    if fill_overall_from_platoon(chm, merged):
                        ch2 = True
                    if ch2:
                        if prev_risp and not chm.get("risp"):
                            chm["risp"] = prev_risp
                        elif prev_risp:
                            chm["risp"] = prev_risp  # always keep current risp
                        cur_ar["count_hand_mix"] = chm
                        ar_changed = True
                    hist_n = None
                    for lab, row in platoon_sources:
                        if lab == platoon_src:
                            hist_n = row.get("synergy_hand_n")
                            break
                    cur_n = cur_ar.get("synergy_hand_n") or {}
                    if hist_n and (not cur_n.get("vs_LHH") or not cur_n.get("vs_RHH")):
                        nn = dict(cur_n)
                        for k in ("vs_LHH", "vs_RHH"):
                            if not nn.get(k) and hist_n.get(k):
                                nn[k] = hist_n[k]
                        cur_ar["synergy_hand_n"] = nn
                        ar_changed = True
                    final_platoon = merged
                if cur_ad is not None:
                    merged_ad, _ch = merge_platoon(cur_ad.get("platoon"), hist_platoon)
                    before = deepcopy(cur_ad.get("platoon") or {})
                    if before != merged_ad:
                        cur_ad["platoon"] = merged_ad
                        ad_changed = True
                    hist_chm = None
                    for lab, row in platoon_sources:
                        if has_platoon(row.get("platoon")):
                            hist_chm = row.get("count_hand_mix")
                            break
                    prev_risp = deepcopy((cur_ad.get("count_hand_mix") or {}).get("risp"))
                    chm, ch2 = merge_count_hand_non_risp(
                        cur_ad.get("count_hand_mix"), hist_chm
                    )
                    if fill_overall_from_platoon(chm, merged_ad):
                        ch2 = True
                    if ch2:
                        if prev_risp:
                            chm["risp"] = prev_risp
                        cur_ad["count_hand_mix"] = chm
                        ad_changed = True
                    if final_platoon is None:
                        final_platoon = merged_ad

            # One-page: only when currently missing / ALL-only.
            page_changed = False
            used_src = platoon_src or (f"one_page@{page_freq[0]}" if page_freq else None)
            if not page_ok:
                if final_platoon and has_platoon(final_platoon):
                    before = (p.get("freq_r"), p.get("freq_l"), p.get("freq_html"))
                    if rebuild_one_page_freqs(p, final_platoon):
                        page_changed = before != (
                            p.get("freq_r"),
                            p.get("freq_l"),
                            p.get("freq_html"),
                        )
                elif page_freq:
                    rev, hfr, hfl = page_freq
                    used_src = f"one_page@{rev}"
                    html = p.get("freq_html") or ""
                    overall_only = (
                        'class="freq-r">ALL:' in html
                        or not (p.get("freq_l") or "").strip()
                    )
                    if overall_only and hfr and hfl:
                        p["freq_r"] = hfr
                        p["freq_l"] = hfl
                    else:
                        if not (p.get("freq_r") or "").strip() and hfr:
                            p["freq_r"] = hfr
                        if not (p.get("freq_l") or "").strip() and hfl:
                            p["freq_l"] = hfl
                    risp_r = (p.get("freq_risp_r") or "").strip()
                    risp_l = (p.get("freq_risp_l") or "").strip()
                    vs_r = (p.get("freq_r") or "").strip()
                    vs_l = (p.get("freq_l") or "").strip()
                    if vs_r and vs_l:
                        p["freq_html"] = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
                    elif vs_r:
                        p["freq_html"] = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
                    page_changed = True

            if page_changed or ar_changed or ad_changed:
                restored.append(
                    {
                        "team": team,
                        "name": p.get("name"),
                        "mlb_id": mid_of(p),
                        "source": used_src,
                        "freq_r": p.get("freq_r"),
                        "freq_l": p.get("freq_l"),
                        "arsenal_updated": ar_changed,
                        "advance_updated": ad_changed,
                        "one_page_updated": page_changed,
                        "preserved_risp_r": p.get("freq_risp_r") or "",
                        "preserved_risp_l": p.get("freq_risp_l") or "",
                        "notes": p.get("notes") or "",
                        "page_was_already_good": page_ok,
                    }
                )

    if restored:
        one["updated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        one_path.write_text(json.dumps(one, indent=2, ensure_ascii=False) + "\n")
        ars_path.write_text(json.dumps(ars_doc, indent=2, ensure_ascii=False) + "\n")
        adv_path.write_text(json.dumps(adv_doc, indent=2, ensure_ascii=False) + "\n")

    report = {
        "updated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "hist_revs": list(HIST_REVS),
        "untouched_good": untouched_good,
        "restored_count": len(restored),
        "restored": restored,
        "skipped_no_hist": skipped_no_hist,
    }
    out = RUNS / "dec16_restore_missing_hand_splits_report.json"
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(
        f"restored={len(restored)} untouched_good={untouched_good} "
        f"skipped_no_hist={len(skipped_no_hist)}"
    )
    for r in restored:
        print(
            f"  {r['team']} {r['name']} <- {r['source']} "
            f"R={r['freq_r']!r} L={r['freq_l']!r}"
        )


if __name__ == "__main__":
    main()
