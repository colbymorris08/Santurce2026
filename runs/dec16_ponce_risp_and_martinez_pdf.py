#!/usr/bin/env python3
"""1) Fill Ponce (then remaining) one-page RISP from Savant caches.
   2) Build Michael Martinez LBPRC 2026-27 Killgore-style Trackman PDF.
"""
from __future__ import annotations

import csv
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_advance_synergy as bas  # noqa: E402
import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
RUNS = ROOT / "runs"
DL = Path("/Users/colbymorris/Downloads")
SAVANT = RUNS / "dec14_last30_cache" / "savant"
REPORT = RUNS / "dec16_ponce_risp_and_martinez_pdf_report.json"


def nk(s: str) -> str:
    return "".join(c for c in str(s).lower() if c.isalnum())


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def has_risp_mix(risp: dict | None) -> bool:
    if not risp:
        return False
    n = sum(int(x.get("pitches") or 0) for side in ("vs_RHB", "vs_LHB") for x in (risp.get(side) or []))
    return n > 0


def page_has_risp(p: dict) -> bool:
    return bool(p.get("freq_risp_r") or p.get("freq_risp_l") or ("RISP" in (p.get("freq_html") or "")))


def risp_from_savant(path: Path):
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8-sig")
    if "pitch_type" not in text.split("\n", 1)[0]:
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


def merge_risp(row: dict | None, risp: dict) -> bool:
    if row is None or not has_risp_mix(risp):
        return False
    chm = dict(row.get("count_hand_mix") or {})
    if has_risp_mix(chm.get("risp")):
        return False
    chm["risp"] = deepcopy(risp)
    row["count_hand_mix"] = chm
    return True


def index_rows(rows):
    out = {}
    for p in rows or []:
        for k in (str(p.get("mlb_id") or ""), str(p.get("player_id") or ""), str(p.get("id") or ""), nk(p.get("name") or "")):
            if k:
                out[k] = p
    return out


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


def fill_risp() -> dict:
    one = load("pitcher_one_page.json")
    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    off = load("official_active_pitchers.json")
    ars_i = index_rows(ars.get("pitchers") or [])
    adv_i = index_rows(adv.get("pitchers") or [])

    official = set()
    for t, lst in (off.get("teams") or {}).items():
        for p in lst or []:
            official.add((t, nk(p.get("name") or "")))
            if p.get("id") is not None:
                official.add((t, str(p["id"])))

    # Prefer Ponce first in processing order
    team_order = ["PON", "SAN", "CAG", "CAR", "MAY", "SJU"]
    missing = []
    for t in team_order:
        pack = (one.get("teams") or {}).get(t) or {}
        for p in pack.get("pitchers") or []:
            if page_has_risp(p):
                continue
            is_off = (t, nk(p.get("name") or "")) in official or (t, str(p.get("mlb_id"))) in official
            missing.append((t, p, is_off))

    filled = []
    still = []
    for team, p, is_off in missing:
        name = p.get("name") or ""
        keys = [str(p.get("mlb_id") or ""), nk(name)]
        ar = next((ars_i[k] for k in keys if k in ars_i), None)
        ad = next((adv_i[k] for k in keys if k in adv_i), None)
        risp = None
        source = None

        for bag, label in ((ar, "arsenal"), (ad, "advance")):
            cand = ((bag or {}).get("count_hand_mix") or {}).get("risp")
            if has_risp_mix(cand):
                risp, source = cand, f"existing_{label}"
                break

        pid = None
        try:
            pid = int(p.get("mlb_id") or (ar or {}).get("mlb_id") or (ar or {}).get("player_id") or 0)
        except (TypeError, ValueError):
            pid = 0
        if risp is None and pid and pid > 0:
            cand = risp_from_savant(SAVANT / f"{pid}.csv")
            if cand is not None:
                risp, source = cand, f"savant_cache {pid}.csv"

        if risp is None or not has_risp_mix(risp):
            still.append(
                {
                    "team": team,
                    "name": name,
                    "mlb_id": p.get("mlb_id"),
                    "official": is_off,
                    "why": "no Savant/StatsAPI RISP sample; Trackman PBP has no runner occupancy",
                }
            )
            continue

        apply_one_page_risp(p, risp)
        merge_risp(ar, risp)
        merge_risp(ad, risp)
        filled.append(
            {
                "team": team,
                "name": name,
                "mlb_id": p.get("mlb_id"),
                "official": is_off,
                "source": source,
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

    # Ponce snapshot
    pon_off = {(nk(p["name"]), str(p.get("id"))) for p in off["teams"]["PON"]}
    pon_status = []
    for p in one["teams"]["PON"]["pitchers"]:
        is_off = nk(p.get("name") or "") in {x[0] for x in pon_off} or str(p.get("mlb_id")) in {x[1] for x in pon_off}
        if not is_off:
            continue
        pon_status.append(
            {
                "name": p.get("name"),
                "mlb_id": p.get("mlb_id"),
                "has_risp": page_has_risp(p),
                "freq_risp_r": p.get("freq_risp_r") or "",
                "freq_risp_l": p.get("freq_risp_l") or "",
            }
        )

    return {
        "filled": filled,
        "still": still,
        "ponce_official": pon_status,
        "counts": {
            "filled": len(filled),
            "still_blank": len(still),
            "official_filled": sum(1 for r in filled if r["official"]),
            "ponce_official_with_risp": sum(1 for r in pon_status if r["has_risp"]),
            "ponce_official_total": len(pon_status),
            "ponce_official_blank": sum(1 for r in pon_status if not r["has_risp"]),
        },
    }


def load_killgore_builder():
    path = RUNS / "dec11_build_hartman_killgore_deliverables.py"
    spec = importlib.util.spec_from_file_location("hk", path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def build_martinez_pdf() -> dict:
    hk = load_killgore_builder()
    agg = json.loads((DATA / "trackman/pitchers/cangrejeros_de_santurce_martinez_michael.json").read_text())
    hand_cache = json.loads((DATA / "trackman/san_pen_dec10_cache/agg_michael_martinez.json").read_text())
    team_pack = (hand_cache.get("teams") or {}).get("Cangrejeros de Santurce") or {}

    overall = hk.stats_table_from_agg(((agg.get("stats_by_pitch_type") or {}).get("statsByPitchType")) or [])
    vs_l = hk.stats_table_from_agg(team_pack.get("Left") or [])
    vs_r = hk.stats_table_from_agg(team_pack.get("Right") or [])
    if not overall:
        raise SystemExit("Martinez aggregate stats empty — refuse to invent")

    velo_ranges = (agg.get("velo_ranges") or {}).get("pitchTypeRanges") or []
    n = sum(int(x.get("pitches") or 0) for x in overall)
    n_l = sum(int(x.get("pitches") or 0) for x in vs_l)
    n_r = sum(int(x.get("pitches") or 0) for x in vs_r)

    xlsx = DL / "_tmp_Michael_Martinez_LBPRC_2026-27_Trackman.xlsx"
    pdf = DL / "Michael_Martinez_LBPRC_2026-27_Trackman.pdf"
    hk.write_killgore_style_xlsx(
        xlsx,
        title="Michael Martinez  #35  RHP  —  Cangrejeros de Santurce (SAN)",
        subtitle=(
            f"LBPRC 2026-27 — Trackman pitcherAggregated (reports.trackmanbaseball.com)  |  "
            f"season aggregate n={n} · vs LHH n={n_l} · vs RHH n={n_r}"
        ),
        overall=overall,
        vs_l=vs_l or None,
        vs_r=vs_r or None,
        velo_ranges=velo_ranges or None,
        footer="Michael Martinez — LBPRC 2026-27 Trackman",
        sheet_title="Martinez LBPRC",
    )
    hk.xlsx_to_pdf(xlsx, pdf)
    xlsx.unlink(missing_ok=True)

    mix = ", ".join(
        f"{hk.LABEL.get(hk.kcode(x['pitchType']), x['pitchType'])} {x.get('usage')}%"
        for x in overall
    )
    return {
        "pdf": str(pdf),
        "pitches": n,
        "vs_lhh_pitches": n_l,
        "vs_rhh_pitches": n_r,
        "mix": mix,
        "overall": [
            {
                "pitch": hk.LABEL.get(hk.kcode(x["pitchType"]), x["pitchType"]),
                "pitches": x.get("pitches"),
                "usage": x.get("usage"),
                "velo": x.get("velocity"),
                "spin": x.get("spinRate"),
                "ivb": x.get("inducedVerticalBreak"),
                "hb": x.get("horizontalBreak"),
            }
            for x in overall
        ],
        "source": agg.get("source"),
        "located_pitches": agg.get("located_pitches"),
    }


def main() -> None:
    print("=== RISP fill (Ponce first) ===", flush=True)
    risp = fill_risp()
    print("counts", risp["counts"], flush=True)
    for row in risp["filled"]:
        if row["team"] == "PON":
            print("  PON filled", row["name"], row["source"], row["freq_risp_r"], "/", row["freq_risp_l"], flush=True)

    print("=== Martinez Trackman PDF ===", flush=True)
    mart = build_martinez_pdf()
    print("pdf", mart["pdf"], "pitches", mart["pitches"], "mix", mart["mix"], flush=True)

    asset = bump_asset_v()
    report = {"updated": now(), "ASSET_V": asset, "risp": risp, "martinez_pdf": mart}
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print("ASSET_V", asset)
    print("wrote", REPORT)


if __name__ == "__main__":
    main()
