#!/usr/bin/env python3
"""Fill RISP for remaining official blanks via Synergy events API.

Targets with known synergy_id: Jose Acosta, Jean Ortega.
Does not print tokens.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("SYNERGY_ORG", "santurce")

import build_advance_synergy as bas  # noqa: E402
import build_ligapr_daily as ligapr  # noqa: E402

REPORT = ROOT / "runs" / "dec16_synergy_api_risp_fill.json"

TARGETS = [
    {
        "name": "Jose Acosta",
        "team": "CAR",
        "sid": "5c40cd30b90c1f0444e5924e",
        "mlb_id": 845182,
    },
    {
        "name": "Jean Ortega",
        "team": "SJU",
        "sid": "6a03ee1a8d5f953964d5e4cc",
        "mlb_id": 458960,
    },
]


def retain(ev: dict) -> bool:
    year = bas.event_season_year(ev) or 0
    return year >= 2022 and bas.event_league_id(ev) in set(bas.SAMPLE_LEAGUES.values())


def apply_one_page_risp(row: dict, risp: dict) -> None:
    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
    vs_r = row.get("freq_r") or ""
    vs_l = row.get("freq_l") or ""
    if vs_l:
        freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    else:
        freq_html = ligapr._freq_html_overall(vs_r, risp_r, risp_l)
    row["freq_risp_r"] = risp_r
    row["freq_risp_l"] = risp_l
    row["freq_html"] = freq_html


def wire_into_json(name: str, team: str, mlb_id: int | None, mix: dict) -> dict:
    """Attach count_hand_mix (incl risp) to arsenals, advance, one-page."""
    ars = json.loads((ROOT / "data" / "pregame_pitcher_arsenals.json").read_text())
    adv = json.loads((ROOT / "data" / "advance_opposing_pitchers.json").read_text())
    one = json.loads((ROOT / "data" / "pitcher_one_page.json").read_text())
    touched = {"arsenal": 0, "advance": 0, "one_page": 0}
    risp = mix.get("risp") or {}

    for p in ars.get("pitchers") or []:
        if p.get("name") == name and (p.get("team") == team or not team):
            p["count_hand_mix"] = mix
            touched["arsenal"] += 1
        elif mlb_id and p.get("mlb_id") == mlb_id:
            p["count_hand_mix"] = mix
            touched["arsenal"] += 1

    for p in adv.get("pitchers") or []:
        if p.get("name") == name and (p.get("team") == team or not team):
            p["count_hand_mix"] = mix
            touched["advance"] += 1
        elif mlb_id and p.get("mlb_id") == mlb_id:
            p["count_hand_mix"] = mix
            touched["advance"] += 1

    for tcode, pack in (one.get("teams") or {}).items():
        if team and tcode != team:
            continue
        for p in pack.get("pitchers") or []:
            if p.get("name") == name or (mlb_id and p.get("mlb_id") == mlb_id):
                apply_one_page_risp(p, risp)
                touched["one_page"] += 1

    (ROOT / "data" / "pregame_pitcher_arsenals.json").write_text(
        json.dumps(ars, indent=2, ensure_ascii=False) + "\n"
    )
    (ROOT / "data" / "advance_opposing_pitchers.json").write_text(
        json.dumps(adv, indent=2, ensure_ascii=False) + "\n"
    )
    (ROOT / "data" / "pitcher_one_page.json").write_text(
        json.dumps(one, indent=2, ensure_ascii=False) + "\n"
    )
    return touched


def main() -> None:
    headed = "--headed" in sys.argv
    try:
        tok = bas.login_token(headed=False)
        print("token ok (cached)", flush=True)
    except Exception as exc:
        print(f"cached token unavailable: {type(exc).__name__}", flush=True)
        if not headed:
            print("re-run with --headed for Santurce login", flush=True)
            raise
        tok = bas.login_token(headed=True)
        print("token ok (headed)", flush=True)

    results: dict = {"started": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    for t in TARGETS:
        print(f"fetch {t['name']} {t['sid']}", flush=True)
        try:
            events = bas.fetch_events_pages(
                tok,
                pitcher_id=t["sid"],
                max_events=800,
                take=200,
                pause_s=0.05,
                timeout_s=90,
                max_attempts=2,
                stop_before_year=2022,
                retain=retain,
                max_scan=5000,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"  FAIL {exc}", flush=True)
            results[t["name"]] = {"error": str(exc)}
            continue
        mix = bas.hand_situation_mix(events)
        risp = mix.get("risp") or {}
        n_r = sum(int(x.get("pitches") or 0) for x in (risp.get("vs_RHB") or []))
        n_l = sum(int(x.get("pitches") or 0) for x in (risp.get("vs_LHB") or []))
        print(f"  events={len(events)} risp R={n_r} L={n_l}", flush=True)
        touched = {}
        if n_r + n_l > 0:
            touched = wire_into_json(t["name"], t["team"], t.get("mlb_id"), mix)
            print(f"  wired {touched}", flush=True)
        results[t["name"]] = {
            "events": len(events),
            "risp_n": [n_r, n_l],
            "risp": risp,
            "sid": t["sid"],
            "team": t["team"],
            "mlb_id": t.get("mlb_id"),
            "wired": touched,
        }

    REPORT.write_text(json.dumps(results, indent=2) + "\n")
    print(f"wrote {REPORT}", flush=True)


if __name__ == "__main__":
    main()
