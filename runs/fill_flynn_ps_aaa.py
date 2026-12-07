#!/usr/bin/env python3
"""Fill Michael Flynn (663901) from Prospect Savant + 2026 AAA Stats API feeds."""

from __future__ import annotations

import json
import sys
import time
import urllib.request
from collections import defaultdict
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import build_advance_synergy as bas
import build_ligapr_daily as ligapr
import fill_remaining_holes as holes
import fill_velo_bands as velo
sys.path.insert(0, str(ROOT / "runs"))
from fill_may_sju_missing_three import refresh_ps, sync_arsenal_into_advance  # noqa: E402
DATA = ROOT / "data"
REPORT = ROOT / "runs" / "fill_flynn_ps_aaa_report.json"

MLB_ID = 663901
NAME = "Michael Flynn"
TEAM = "MAY"
THROWS = "R"
JERSEY = "45"
PS_SEASON = 2026
PS_PITCHES = 399


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def dump_compact(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")


def http_json(url: str, timeout: float = 45.0):
    req = urllib.request.Request(url, headers={"User-Agent": "Santurce2026/flynn-fill"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


CALL_MAP = {
    "Foul": "Foul",
    "In play, out(s)": "InPlay",
    "In play, run(s)": "InPlay",
    "In play, no out": "InPlay",
    "Swinging Strike": "StrikeSwinging",
    "Swinging Strike (Blocked)": "StrikeSwinging",
    "Foul Tip": "FoulTip",
}


def pa_result(event_type: str | None) -> str | None:
    m = {
        "single": "Single",
        "double": "Double",
        "triple": "Triple",
        "home_run": "HomeRun",
        "strikeout": "Strikeout",
        "field_out": "Groundout",
        "force_out": "Forceout",
        "grounded_into_double_play": "DoublePlay",
        "walk": "Walk",
        "hit_by_pitch": "HitByPitch",
    }
    return m.get(str(event_type or ""))


def game_pks(pid: int, *, seasons: tuple[int, ...], sport_ids: tuple[int, ...]) -> list[tuple[int, str]]:
    out: dict[int, str] = {}
    for season in seasons:
        for sport in sport_ids:
            url = (
                f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
                f"?stats=gameLog&group=pitching&season={season}&sportId={sport}"
            )
            try:
                doc = http_json(url)
            except Exception:
                continue
            time.sleep(0.05)
            for split in (doc.get("stats") or [{}])[0].get("splits") or []:
                pk = (split.get("game") or {}).get("gamePk")
                if pk:
                    out[int(pk)] = str(split.get("date") or "")
    return sorted(out.items(), key=lambda x: x[1] or "", reverse=True)


def _risp_start(bases: dict[str, bool]) -> dict:
    return {
        "runnerConfigurationStart": {
            "runnerOn2b": bases.get("2B"),
            "runnerOn3b": bases.get("3B"),
        }
    }


def _apply_runner_moves(bases: dict[str, bool], ev: dict) -> None:
    for r in ev.get("runners") or []:
        mov = (r.get("movement") or {}) if isinstance(r, dict) else {}
        start, end, out_base = mov.get("start"), mov.get("end"), mov.get("outBase")
        if start in bases:
            bases[start] = False
        if end in bases:
            bases[end] = True
        if out_base in bases:
            bases[out_base] = False


def pitches_from_feed(pid: int, game_pk: int, game_date: str) -> list[dict]:
    feed = http_json(f"https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live")
    rows: list[dict] = []
    inning_bases: dict[tuple, dict[str, bool]] = {}

    def inning_state(about: dict) -> dict[str, bool]:
        key = (about.get("inning"), about.get("halfInning"))
        if key not in inning_bases:
            inning_bases[key] = {"1B": False, "2B": False, "3B": False}
        return inning_bases[key]

    for play in (feed.get("liveData") or {}).get("plays", {}).get("allPlays", []):
        matchup = play.get("matchup") or {}
        about = play.get("about") or {}
        in_key = (about.get("inning"), about.get("halfInning"))
        bases = dict(inning_state(about))
        is_flynn = (matchup.get("pitcher") or {}).get("id") == pid
        pa_res = pa_result((play.get("result") or {}).get("eventType")) if is_flynn else None
        for event in play.get("playEvents") or []:
            if not event.get("isPitch"):
                _apply_runner_moves(bases, event)
                continue
            if not is_flynn:
                _apply_runner_moves(bases, event)
                continue
            details = event.get("details") or {}
            cnt = event.get("count") or {}
            pitch_data = event.get("pitchData") or {}
            coords = pitch_data.get("coordinates") or {}
            code = (details.get("type") or {}).get("code")
            if not code:
                continue
            call = str((details.get("call") or {}).get("description") or "")
            rows.append(
                {
                    "eventType": "Pitch",
                    "count": {"balls": cnt.get("balls"), "strikes": cnt.get("strikes")},
                    "runners": _risp_start(bases),
                    "inning": about.get("inning"),
                    "inningTop": str(about.get("halfInning") or "").lower() == "top",
                    "inningPlateAppearanceNumber": play.get("atBatIndex"),
                    "plateAppearanceResult": pa_res,
                    "batterInfo": {"battingSide": (matchup.get("batSide") or {}).get("code")},
                    "game": {"id": game_pk, "season": int(str(game_date)[:4]) if game_date else PS_SEASON},
                    "pitch": {
                        "pitchKind": code,
                        "pitchType": code,
                        "pitchResult": CALL_MAP.get(
                            call,
                            "CalledStrike"
                            if "Strike" in call and "Swinging" not in call
                            else "Ball",
                        ),
                        "px": coords.get("pX"),
                        "pz": coords.get("pZ"),
                        "pitchSpeedMph": pitch_data.get("startSpeed"),
                        "strikeZoneInchesTop": (pitch_data.get("strikeZoneTop") or 3.5) * 12,
                        "strikeZoneInchesBottom": (pitch_data.get("strikeZoneBottom") or 1.5) * 12,
                    },
                }
            )
            _apply_runner_moves(bases, event)
        for r in play.get("runners") or []:
            _apply_runner_moves(bases, {"runners": [r]})
        inning_bases[in_key] = bases
    return rows


def platoon_from_events(events: list[dict]) -> dict:
    counts: dict[str, dict[str, int]] = {"vs_RHB": defaultdict(int), "vs_LHB": defaultdict(int)}
    for ev in events:
        pitch = ev.get("pitch") or {}
        code = bas._pitch_code(pitch.get("pitchKind") or pitch.get("pitchType"))
        if not code or code in bas._CHART_SKIP_CODES:
            continue
        hand = str((ev.get("batterInfo") or {}).get("battingSide") or "R").upper()
        bucket = "vs_LHB" if hand == "L" else "vs_RHB"
        counts[bucket][code] += 1
    out = {}
    for bucket, bag in counts.items():
        total = sum(bag.values())
        if total <= 0:
            continue
        rows = [
            {"type": code, "pitches": n, "usage": round(100.0 * n / total, 1)}
            for code, n in bag.items()
        ]
        rows.sort(key=lambda r: -(r["pitches"] or 0))
        out[bucket] = rows
    return out


def velo_bands_from_events(events: list[dict]) -> dict[str, dict]:
    by_code: dict[str, list[float]] = defaultdict(list)
    for ev in events:
        pitch = ev.get("pitch") or {}
        spd = pitch.get("pitchSpeedMph")
        if spd is None:
            continue
        try:
            v = float(spd)
        except (TypeError, ValueError):
            continue
        code = bas._pitch_code(pitch.get("pitchKind") or pitch.get("pitchType"))
        if code:
            by_code[code].append(v)
    packed = {}
    for code, speeds in by_code.items():
        band = velo.bands(speeds)
        if band:
            packed[code] = band
    return packed


def patch_one_page_row(ars_row: dict) -> dict:
    arsenal = ars_row.get("arsenal") or []
    platoon = ars_row.get("platoon") or {}
    throws = ars_row.get("throws") or THROWS
    velo_cols = {}
    for col, codes in ligapr.PITCH_COL_MAP.items():
        band = ligapr.velo_band(ligapr.pick_pitch(arsenal, codes))
        if col == "FB":
            si = ligapr.pick_pitch(arsenal, ("SI", "FT"))
            ff = ligapr.pick_pitch(arsenal, ("FF", "FA", "4S"))
            if si and (not ff or float(si.get("pitches") or 0) >= float(ff.get("pitches") or 0) * 0.6):
                sb = ligapr.velo_band(si)
                fb = ligapr.velo_band(ff) if ff else ""
                if sb and fb and sb != fb:
                    band = f"{fb}\nSNK {sb}" if fb else f"SNK {sb}"
                elif sb:
                    band = f"{sb}\nSNK"
        velo_cols[col] = band
    vs_r = ligapr.freq_line(platoon.get("vs_RHB"))
    vs_l = ligapr.freq_line(platoon.get("vs_LHB"))
    overall = []
    if not vs_r and not vs_l and arsenal:
        overall = [
            {"type": p.get("type"), "usage": p.get("usage")}
            for p in arsenal
            if p.get("usage") is not None
        ]
        overall.sort(key=lambda p: -float(p.get("usage") or 0))
    overall_freq = ligapr.freq_line(overall)
    chm = ars_row.get("count_hand_mix") or {}
    risp = chm.get("risp") or {}
    risp_r = ligapr.freq_line(risp.get("vs_RHB"))
    risp_l = ligapr.freq_line(risp.get("vs_LHB"))
    if overall_freq and not vs_r and not vs_l:
        freq_html = ligapr._freq_html_overall(overall_freq, risp_r, risp_l)
    else:
        freq_html = ligapr._freq_html(vs_r, vs_l, risp_r, risp_l)
    risp_note = ""
    if risp_r or risp_l:
        risp_note = " RISP usage from AAA Stats API live feeds (runner state tracked per inning)."
    note = (
        f"Prospect Savant {PS_SEASON} AAA/MiLB ({PS_PITCHES} pitches): "
        f"ST sweeper, FC cutter, FF/SI firm. Platoon from {ars_row.get('feed_window') or 'AAA feeds'}."
        f"{risp_note}"
    )
    return {
        "jersey": JERSEY,
        "name": NAME,
        "name_display": NAME,
        "throws": throws,
        "mlb_id": MLB_ID,
        "velo": velo_cols,
        "freq_r": vs_r or overall_freq,
        "freq_l": vs_l,
        "freq_risp_r": risp_r,
        "freq_risp_l": risp_l,
        "freq_html": freq_html,
        "notes": note,
        "needs_data": not bool(arsenal),
        "appeared_lbprc": False,
    }


def find_row(rows: list[dict]) -> dict | None:
    for r in rows:
        try:
            rid = int(r.get("mlb_id") or r.get("player_id") or 0)
        except (TypeError, ValueError):
            rid = 0
        if rid == MLB_ID or ligapr.norm_name(r.get("name") or "") == ligapr.norm_name(NAME):
            return r
    return None


def bump_asset_v() -> str:
    import re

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


def main() -> None:
    report: dict = {"updated": now(), "mlb_id": MLB_ID, "name": NAME}

    pitches_ps, ps_year = holes.pack_ps(MLB_ID)
    report["prospect_savant"] = {
        "season": ps_year,
        "pitch_types": [
            {
                "type": p["type"],
                "pitches": p.get("pitches"),
                "usage": p.get("usage"),
                "velo": p.get("velo"),
                "whiff": p.get("whiff"),
            }
            for p in pitches_ps
        ],
        "total_pitches": sum(int(p.get("pitches") or 0) for p in pitches_ps),
    }

    games = game_pks(MLB_ID, seasons=(2026, 2025), sport_ids=(11,))
    report["aaa_game_logs"] = len(games)
    events: list[dict] = []
    for pk, date in games[:22]:
        try:
            events.extend(pitches_from_feed(MLB_ID, pk, date))
        except Exception as exc:  # noqa: BLE001
            report.setdefault("feed_errors", []).append({"game_pk": pk, "error": str(exc)})
        time.sleep(0.04)
    report["feed_events"] = len(events)

    heat = bas.aggregate_location_heat(events, split="batter_hand")
    vs_r_loc = int((heat.get("vs_r") or {}).get("located") or 0)
    vs_l_loc = int((heat.get("vs_l") or {}).get("located") or 0)
    report["heat_located"] = {"total": int(heat.get("located") or 0), "vs_r": vs_r_loc, "vs_l": vs_l_loc}

    platoon = platoon_from_events(events)
    report["platoon_sample"] = {
        k: sum(int(r.get("pitches") or 0) for r in v) for k, v in platoon.items()
    }

    # count mixes from eligible league filter
    packed_count = bas.aggregate_pitcher_count_mixes(
        bas.filter_events_by_leagues_years(
            events, league_ids=set(bas.SAMPLE_LEAGUES.values()), years={2024, 2025, 2026}
        )
    )
    mix = next(iter(packed_count.values()), {}) if packed_count else {}
    if not mix:
        mix = next(iter(bas.aggregate_pitcher_count_mixes(events).values()), {})

    ars = load("pregame_pitcher_arsenals.json")
    adv = load("advance_opposing_pitchers.json")
    ar = find_row(ars.get("pitchers") or [])
    ad = find_row(adv.get("pitchers") or [])
    if ar is None:
        ar = {
            "name": NAME,
            "player_id": MLB_ID,
            "mlb_id": MLB_ID,
            "team": TEAM,
            "throws": THROWS,
            "arsenal": [],
            "view": "hitter",
        }
        ars.setdefault("pitchers", []).append(ar)
    if ad is None:
        ad = {
            "name": NAME,
            "mlb_id": MLB_ID,
            "player_id": MLB_ID,
            "team": TEAM,
            "throws": THROWS,
        }
        adv.setdefault("pitchers", []).append(ad)

    ps_meta = refresh_ps(ar, MLB_ID)
    report["refresh_ps"] = ps_meta
    ar["name"] = NAME
    ar["team"] = TEAM
    ar["player_id"] = MLB_ID
    ar["mlb_id"] = MLB_ID
    ar["throws"] = THROWS
    ar["ps_season"] = ps_year or PS_SEASON
    ar["ps_source"] = "Prospect Savant"
    ar["level_hint"] = "AAA"
    ar["movement_source"] = f"Prospect Savant {ps_year or PS_SEASON} AAA"
    ar["pitches"] = sum(int(p.get("pitches") or 0) for p in (ar.get("arsenal") or []))
    if platoon:
        ar["platoon"] = platoon
    if mix.get("count_mix"):
        ar["count_mix"] = mix["count_mix"]
    if mix.get("usage_by_count"):
        ar["usage_by_count"] = mix["usage_by_count"]
    situation = bas.hand_situation_mix(
        bas.filter_events_by_leagues_years(
            events, league_ids=set(bas.SAMPLE_LEAGUES.values()), years={2024, 2025, 2026}
        )
        or events
    )
    if situation.get("risp"):
        ar["count_hand_mix"] = situation
        risp = situation["risp"]
        report["risp_sample"] = {
            "vs_RHB": sum(int(r.get("pitches") or 0) for r in risp.get("vs_RHB") or []),
            "vs_LHB": sum(int(r.get("pitches") or 0) for r in risp.get("vs_LHB") or []),
        }
    ar["feed_window"] = "Stats API AAA pitching feeds 2025–2026 (sportId=11)"
    ar.pop("note", None)

    bands = velo_bands_from_events(events)
    if bands:
        ar["synergy_id"] = str(MLB_ID)
        velo.attach_bands([ar], {str(MLB_ID): {"bands": bands, "events": len(events)}})
    report["velo_bands"] = {c: f"{b['velo_p25']:.0f}-{b['velo_p75']:.0f}" for c, b in bands.items()}

    summer = bas.fetch_2026_pitcher_summer_lines([MLB_ID])
    if MLB_ID in summer:
        ar["summer_line"] = summer[MLB_ID]
        report["summer"] = {
            "team": summer[MLB_ID].get("team"),
            "level": summer[MLB_ID].get("level"),
            "ip": summer[MLB_ID].get("ip"),
            "era": summer[MLB_ID].get("era"),
        }

    ad["name"] = NAME
    ad["team"] = TEAM
    ad["mlb_id"] = MLB_ID
    ad["player_id"] = MLB_ID
    ad["throws"] = THROWS
    report["advance_sync"] = sync_arsenal_into_advance(ar, ad)
    if ar.get("count_hand_mix"):
        ad["count_hand_mix"] = deepcopy(ar["count_hand_mix"])
    if ar.get("summer_line"):
        ad["summer_line"] = ar["summer_line"]
    ad.pop("note", None)

    ars["updated"] = now()
    adv["updated"] = now()
    dump("pregame_pitcher_arsenals.json", ars)
    dump("advance_opposing_pitchers.json", adv)

    heat_path = DATA / "advance_heatmaps.json"
    raw_bytes = heat_path.read_bytes()
    heat_doc = json.loads(raw_bytes)
    pheat = heat_doc.setdefault("pitchers", {})
    pheat[str(MLB_ID)] = {
        "located": int(heat.get("located") or 0),
        "vs_r": heat.get("vs_r") or {},
        "vs_l": heat.get("vs_l") or {},
        "name": NAME,
        "team": TEAM,
        "mlb_id": MLB_ID,
        "window": ar["feed_window"],
        "raw": len(events),
        "kept": int(heat.get("located") or 0),
        "sources": {"AAA feeds 2025-26": int(heat.get("located") or 0)},
        "window_used": f"Prospect Savant {ps_year or PS_SEASON} movement; SLG heat from AAA feeds",
    }
    heat_doc["updated"] = now()
    compact = json.dumps(heat_doc, separators=(",", ":"), ensure_ascii=False)
    text = (
        compact
        if raw_bytes[:1] != b"{" or b"\n" not in raw_bytes[:200]
        else json.dumps(heat_doc, indent=2, ensure_ascii=False)
    )
    if not text.endswith("\n") and raw_bytes.endswith(b"\n"):
        text += "\n"
    heat_path.write_text(text)

    stuff_path = DATA / "pregame_opposing_stuff.json"
    stuff = json.loads(stuff_path.read_text())
    stuff_rows = stuff if isinstance(stuff, list) else (stuff.get("pitchers") or [])
    st = find_row(stuff_rows if isinstance(stuff_rows, list) else [])
    if st is None:
        st = {
            "name": NAME,
            "player_id": MLB_ID,
            "team": TEAM,
            "arsenal": [],
            "source": "Prospect Savant",
        }
        stuff_rows.append(st)
    st["name"] = NAME
    st["player_id"] = MLB_ID
    st["team"] = TEAM
    st["throws"] = THROWS
    st["arsenal"] = deepcopy(ar.get("arsenal") or [])
    st["pitches"] = ar.get("pitches")
    st["source"] = f"Prospect Savant {ps_year or PS_SEASON}"
    st["level_hint"] = "AAA"
    if isinstance(stuff, list):
        stuff_path.write_text(json.dumps(stuff_rows, indent=2, ensure_ascii=False) + "\n")
    else:
        stuff["pitchers"] = stuff_rows
        dump("pregame_opposing_stuff.json", stuff)

    one = load("pitcher_one_page.json")
    may = one.setdefault("teams", {}).setdefault("MAY", {}).setdefault("pitchers", [])
    row_patch = patch_one_page_row(ar)
    replaced = False
    for i, row in enumerate(may):
        if int(row.get("mlb_id") or 0) == MLB_ID or ligapr.norm_name(row.get("name") or "") == ligapr.norm_name(
            NAME
        ):
            may[i] = row_patch
            replaced = True
            break
    if not replaced:
        may.append(row_patch)
    one["updated"] = now()
    dump("pitcher_one_page.json", one)

    asset_v = bump_asset_v()
    report["ASSET_V"] = asset_v
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()