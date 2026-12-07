#!/usr/bin/env python3
"""Dec 7: wire LBPRC Trackman pitcherAggregated movement + refresh one-page for MAY official arms.

Uses cached data/trackman/pitchers/*.json + raw/*.json; optional API refresh when token valid.
Never invents metrics — only fills from Trackman where pitches > 0.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
import time
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import build_ligapr_daily as ligapr  # noqa: E402
import nov23_synergy_pdf_fill_and_roster_gate as gate  # noqa: E402
from fill_may_sju_missing_three import sync_arsenal_into_advance  # noqa: E402

DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec7_may_trackman_wire_report.json"
PREGAME = ROOT / "pregame.html"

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
_FB_RAW = {"FourSeam", "Sinker", "Fastball", "TwoSeam", "2-Seam"}
LABEL = {
    "FF": "4-Seam",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "ST": "Sweeper",
    "CU": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
}

MAY_OFFICIAL = json.loads((DATA / "official_active_pitchers.json").read_text())["teams"]["MAY"]

# Extra trackman paths keyed by normalized player name
TM_EXTRA = {
    ligapr.norm_name("Luis Quiñones"): DATA / "trackman/pitchers/indios_de_mayaguez_quinones_luis.json",
    ligapr.norm_name("Miguel Ausua"): DATA / "trackman/pitchers/gigantes_de_carolina_ausua_miguel.json",
}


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


def tm_module():
    spec = importlib.util.spec_from_file_location("tm", ROOT / "runs/nov23_trackman_reports_pull.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def read_token() -> str | None:
    env = ROOT / ".env.trackman"
    if not env.exists():
        return None
    for line in env.read_text().splitlines():
        if line.startswith("TRACKMAN_REPORTS_TOKEN="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return None


def kcode(pitch_type: str) -> str:
    c = CODE.get(pitch_type, pitch_type)
    if pitch_type in _FB_RAW or c in {"FF", "SI", "FT"}:
        # keep SI separate unless only FF family in row merge
        return CODE.get(pitch_type, c) if pitch_type not in _FB_RAW else (
            "SI" if pitch_type in ("Sinker", "TwoSeam", "2-Seam") else "FF"
        )
    return c


def merge_stat_rows(rows: list[dict]) -> list[dict]:
    buckets: dict[str, list[dict]] = {}
    for x in rows:
        buckets.setdefault(kcode(x["pitchType"]), []).append(x)
    out = []
    for code in sorted(buckets, key=lambda c: -sum(r["pitches"] for r in buckets[c])):
        grp = buckets[code]
        n = sum(int(r.get("pitches") or 0) for r in grp)
        dom = max(grp, key=lambda r: int(r.get("pitches") or 0))

        def wavg(key):
            pairs = [(int(r["pitches"]), r[key]) for r in grp if r.get(key) is not None]
            if not pairs:
                return None
            tot = sum(p for p, _ in pairs)
            return sum(p * v for p, v in pairs) / tot

        out.append(
            {
                "type": code,
                "name": LABEL.get(code, code),
                "pitches": n,
                "usage": round(100.0 * n / max(1, sum(int(r.get("pitches") or 0) for r in rows)), 1),
                "velo": round(wavg("velocity") or 0, 1) if wavg("velocity") is not None else None,
                "spin": round(wavg("spinRate") or 0) if wavg("spinRate") is not None else None,
                "ivb": round(wavg("inducedVerticalBreak") or 0, 2)
                if wavg("inducedVerticalBreak") is not None
                else None,
                "hb_pitcher": round(wavg("horizontalBreak") or 0, 2)
                if wavg("horizontalBreak") is not None
                else None,
                "whiff": round(wavg("whiffPercent") or 0, 1) if wavg("whiffPercent") is not None else None,
                "raw_types": sorted({r["pitchType"] for r in grp}),
            }
        )
    tot = sum(int(r.get("pitches") or 0) for r in rows)
    for row in out:
        row["usage"] = round(100.0 * row["pitches"] / tot, 1) if tot else row["usage"]
    return out


def tm_path_for(name: str) -> Path | None:
    nk = ligapr.norm_name(name)
    if nk in TM_EXTRA and TM_EXTRA[nk].exists():
        return TM_EXTRA[nk]
    parts = name.lower().split()
    if len(parts) < 2:
        return None
    first, last = parts[0], parts[-1]
    for p in (DATA / "trackman" / "pitchers").glob("indios_de_mayaguez_*.json"):
        stem = p.stem
        if last in stem and first[:3] in stem:
            return p
    for p in (DATA / "trackman" / "pitchers").glob("*.json"):
        stem = p.stem
        if last in stem and first[:3] in stem:
            return p
    return None


def stats_from_tm_path(path: Path) -> tuple[list[dict], int, str]:
    d = json.loads(path.read_text())
    rows = (d.get("stats_by_pitch_type") or {}).get("statsByPitchType") or []
    if not rows and (DATA / "trackman" / "raw").exists():
        stem = path.stem
        raw = DATA / "trackman" / "raw" / f"pitcher_{stem}.json"
        if raw.exists():
            gen = json.loads(raw.read_text()).get("generate") or {}
            if gen.get("status") == 200:
                spec = importlib.util.spec_from_file_location("tm", ROOT / "runs/nov23_trackman_reports_pull.py")
                tm = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(tm)
                merged = tm.merge_charts(gen.get("body"))
                rows = (merged.get("pitcherSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    merged = merge_stat_rows(rows) if rows else []
    n = sum(r["pitches"] for r in merged)
    src = f"Trackman LBPRC 2026 {path.name} ({n} pitches typed)"
    return merged, n, src


def apply_tm(ars_row: dict, tm_types: list[dict], source: str) -> list[str]:
    actions = []
    if not tm_types:
        return actions
    by = {str(a.get("type") or "").upper(): a for a in ars_row.get("arsenal") or []}
    for t in tm_types:
        code = t["type"]
        if code not in by:
            entry = deepcopy(t)
            hb = entry.get("hb_pitcher")
            if hb is not None:
                entry["hb_hitter"] = -float(hb)
            by[code] = entry
            ars_row.setdefault("arsenal", []).append(entry)
            actions.append(f"add:{code}")
            continue
        cur = by[code]
        for fld, val in (
            ("velo", t.get("velo")),
            ("spin", t.get("spin")),
            ("ivb", t.get("ivb")),
            ("hb_pitcher", t.get("hb_pitcher")),
            ("whiff", t.get("whiff")),
        ):
            if val is None or (fld != "whiff" and val in ("", 0)):
                continue
            if cur.get(fld) in (None, ""):
                cur[fld] = val
                actions.append(f"{code}.{fld}")
        if cur.get("hb_pitcher") is not None and cur.get("hb_hitter") in (None, ""):
            cur["hb_hitter"] = -float(cur["hb_pitcher"])
            actions.append(f"{code}.hb_hitter")
    if actions:
        ars_row["movement_source"] = source
        ars_row["trackman_lbprc_source"] = source
        ars_row["trackman_lbprc_stem"] = source
    return actions


def find_arsenal(rows: list[dict], mlb_id: int, name: str, team: str = "MAY") -> dict | None:
    nk = ligapr.norm_name(name)
    best = None
    for r in rows:
        try:
            rid = int(r.get("player_id") or r.get("mlb_id") or 0)
        except (TypeError, ValueError):
            rid = 0
        if rid == mlb_id or ligapr.norm_name(r.get("name") or "") == nk:
            if r.get("team") == team:
                return r
            best = r
    if best and best.get("team") != team:
        best["team"] = team
    return best


def ensure_flynn_roster() -> bool:
    rosters = load("lbprc_2025_rosters.json")
    added = False
    for pack in rosters.values():
        if pack.get("teamAbbrev") != "MAY":
            continue
        players = pack.get("players") or []
        if any(int(p.get("id") or 0) == 663901 for p in players):
            return False
        players.append(
            {
                "id": 663901,
                "name": "Michael Flynn",
                "position": "P",
                "jersey": "45",
                "status": "Active",
                "throws": "R",
                "source": "dec7_may_official_active",
            }
        )
        pack["players"] = players
        added = True
    if added:
        dump("lbprc_2025_rosters.json", rosters)
    return added


def ensure_ausua_arsenal_may(rows: list[dict]) -> None:
    ausua = find_arsenal(rows, 682118, "Miguel Ausua")
    if ausua and ausua.get("team") != "MAY":
        ausua["team"] = "MAY"
        ausua["player_id"] = 682118
        ausua["mlb_id"] = 682118


def maybe_api_refresh(report: dict) -> None:
    tok = read_token()
    if not tok:
        report["api"] = {"status": "no_token"}
        return
    tm = tm_module()
    teams = tm.api_post(
        tok,
        "/api/v1/Lookup/pitcher/teams",
        {"dateRanges": tm.DATE_RANGES, "levelId": tm.LEVEL["id"], "gameType": "All"},
    )
    if teams.get("status") != 200:
        report["api"] = {"status": teams.get("status"), "note": "token_expired_use_dec1_trackman_login_token"}
        return
    report["api"] = {"status": 200, "refreshed": []}
    may_team = next((t for t in teams["body"] if "Mayaguez" in t.get("name", "")), None)
    if not may_team:
        return
    pr = tm.api_post(
        tok,
        "/api/v1/Lookup/pitchers",
        {"dateRanges": tm.DATE_RANGES, "levelId": tm.LEVEL["id"], "teamId": may_team["id"]},
    )
    if pr.get("status") != 200:
        return
    want = {ligapr.norm_name(x["name"]) for x in MAY_OFFICIAL}
    for p in pr["body"] or []:
        nk = ligapr.norm_name(p["name"].split(",")[1].strip() + " " + p["name"].split(",")[0].strip() if "," in p["name"] else p["name"])
        if nk not in want and not any(w in nk or nk in w for w in want):
            continue
        payload = {
            "gameType": tm.GAME_TYPE,
            "dateRanges": tm.DATE_RANGES,
            "seasonNames": tm.SEASON_NAMES,
            "level": tm.LEVEL,
            "team": may_team,
            "players": [p],
            "reportContentConfig": tm.PITCHER_CONTENT,
            "configData": tm.PITCHER_CONFIG,
        }
        g = tm.api_post(tok, "/api/v1/Report/sessionReviewReport/pitcherAggregated/generate", payload)
        stem = f"{tm.slug(may_team['name'])}_{tm.slug(p['name'])}"
        raw = DATA / "trackman" / "raw" / f"pitcher_{stem}.json"
        raw.parent.mkdir(parents=True, exist_ok=True)
        raw.write_text(json.dumps({"player": p, "team": may_team, "generate": g}, indent=2) + "\n")
        if g.get("status") != 200:
            continue
        merged = tm.merge_charts(g["body"])
        rep = tm.analyze_pitcher(p["name"], p["id"], may_team, merged, throws=None)
        rep["http_status"] = g["status"]
        out = DATA / "trackman" / "pitchers" / f"{stem}.json"
        out.write_text(json.dumps(rep, indent=2) + "\n")
        report["api"]["refreshed"].append({"name": p["name"], "stem": stem, "pitches": sum(
            int(r.get("pitches") or 0) for r in (rep.get("stats_by_pitch_type") or {}).get("statsByPitchType") or []
        )})
        time.sleep(0.15)


def main() -> None:
    report: dict = {"updated": now(), "players": {}, "api": {}}
    maybe_api_refresh(report)

    ars_doc = load("pregame_pitcher_arsenals.json")
    adv_doc = load("advance_opposing_pitchers.json")
    rows = ars_doc.get("pitchers") or []
    adv_rows = adv_doc.get("pitchers") or []

    ensure_ausua_arsenal_may(rows)
    flynn_roster = ensure_flynn_roster()
    report["flynn_roster_added"] = flynn_roster

    for off in MAY_OFFICIAL:
        pid = int(off["id"])
        name = off["name"]
        ar = find_arsenal(rows, pid, name)
        if ar is None:
            report["players"][name] = {"status": "no_arsenal_row"}
            continue
        path = tm_path_for(name)
        pr: dict = {"mlb_id": pid, "tm_file": str(path) if path else None}
        if path and path.exists():
            tm_types, n, src = stats_from_tm_path(path)
            pr["tm_pitches"] = n
            pr["actions"] = apply_tm(ar, tm_types, src)
            pr["status"] = "filled" if pr["actions"] else "no_changes"
        else:
            pr["status"] = "no_trackman_file"
        ad = find_arsenal(adv_rows, pid, name)
        if ad:
            pr["advance_sync"] = sync_arsenal_into_advance(ar, ad)
        report["players"][name] = pr

    ars_doc["updated"] = now()
    adv_doc["updated"] = now()
    dump("pregame_pitcher_arsenals.json", ars_doc)
    dump("advance_opposing_pitchers.json", adv_doc)

    one = ligapr.build_pitcher_one_page()
    one["note"] = (
        "Dec 7 MAY: Trackman LBPRC movement wired where cached; Flynn usage from arsenal platoon; "
        "official-active roster gate."
    )
    dump("pitcher_one_page.json", one)
    gate.gate_one_page(report)

    # Flynn note patch if still empty freq
    one = load("pitcher_one_page.json")
    for pack in (one.get("teams") or {}).values():
        for row in pack.get("pitchers") or []:
            if int(row.get("mlb_id") or 0) != 663901:
                continue
            if row.get("freq_r") or row.get("freq_html"):
                continue
            ar = find_arsenal(rows, 663901, "Michael Flynn")
            if not ar:
                break
            from fill_flynn_ps_aaa import patch_one_page_row  # noqa: WPS433

            ar = find_arsenal(load("pregame_pitcher_arsenals.json").get("pitchers") or [], 663901, "Michael Flynn")
            patched = patch_one_page_row(ar)
            row.update(patched)
            row["jersey"] = "45"
    dump("pitcher_one_page.json", one)

    if __name__ == "__main__":
        report["ASSET_V"] = bump_asset_v()
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()