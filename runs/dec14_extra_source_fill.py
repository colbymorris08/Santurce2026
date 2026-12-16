#!/usr/bin/env python3
"""Fill remaining Dec 14 roster pages from Prospect Savant, Savant, and StatsAPI feeds.

Never invents pitch mixes, heat maps, or slash lines. Labels league and season.
Does not use Romeo Sanabria or DSL Bustamante 834289.
"""
from __future__ import annotations

import json
import re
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
import build_pregame_arsenal as bpa
import fill_remaining_holes as holes
import fill_velo_bands as velo

DATA = ROOT / "data"
RUNS = ROOT / "runs"
CACHE = RUNS / "dec14_extra_fill_feeds"
REPORT = RUNS / "dec14_extra_source_fill_report.json"
UA = {"User-Agent": "Santurce2026/extra-source-fill"}

PITCH_NAME = {
    "FF": "4-Seam",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "ST": "Sweeper",
    "CU": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
}
CALL_MAP = {
    "Foul": "Foul",
    "In play, out(s)": "InPlay",
    "In play, run(s)": "InPlay",
    "In play, no out": "InPlay",
    "Swinging Strike": "StrikeSwinging",
    "Swinging Strike (Blocked)": "StrikeSwinging",
    "Foul Tip": "FoulTip",
    "Missed Bunt": "MissedBunt",
}
SWING = {"StrikeSwinging", "Foul", "FoulTip", "InPlay", "MissedBunt"}
WHIFF = {"StrikeSwinging", "MissedBunt"}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump_pretty(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def dump_compact(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")))


def http_json(url: str, timeout: float = 45.0):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def find_rec(rows, name, pid=None, team=None):
    want = ligapr.norm_name(name)
    hits = []
    for row in rows or []:
        rid = None
        for key in ("mlb_id", "player_id", "id"):
            if row.get(key) not in (None, ""):
                try:
                    rid = int(row.get(key))
                except (TypeError, ValueError):
                    rid = None
                if rid is not None:
                    break
        if pid and rid == int(pid):
            hits.append(row)
            continue
        if ligapr.norm_name(row.get("name") or "") == want and (team is None or row.get("team") in (None, "", team)):
            hits.append(row)
    if not hits:
        return None
    if team:
        team_hits = [r for r in hits if r.get("team") == team]
        if team_hits:
            return team_hits[0]
    return hits[0]


def game_logs(pid: int, seasons, sports, group="pitching"):
    out = {}
    for season in seasons:
        for sport in sports:
            url = (
                f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
                f"?stats=gameLog&group={group}&season={season}&sportId={sport}"
            )
            try:
                doc = http_json(url)
            except Exception:
                continue
            time.sleep(0.04)
            for split in ((doc.get("stats") or [{}])[0].get("splits") or []):
                pk = (split.get("game") or {}).get("gamePk")
                if pk:
                    out[int(pk)] = str(split.get("date") or "")
    return sorted(out.items(), key=lambda x: x[1] or "")


def cached_feed(game_pk: int) -> dict:
    CACHE.mkdir(parents=True, exist_ok=True)
    path = CACHE / f"feed_{game_pk}.json"
    if path.exists():
        return json.loads(path.read_text())
    feed = http_json(f"https://statsapi.mlb.com/api/v1.1/game/{game_pk}/feed/live")
    path.write_text(json.dumps(feed, ensure_ascii=False))
    time.sleep(0.04)
    return feed


def pa_result(event_type: str | None) -> str | None:
    return {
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
        "sac_fly": "SacFly",
        "sac_bunt": "SacBunt",
    }.get(str(event_type or ""))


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


def pitches_from_feed(pid: int, name: str, throws: str, game_pk: int, game_date: str) -> tuple[list[dict], list[dict]]:
    feed = cached_feed(game_pk)
    events: list[dict] = []
    raw: list[dict] = []
    inning_bases: dict[tuple, dict[str, bool]] = {}

    def inning_state(about: dict) -> dict[str, bool]:
        key = (about.get("inning"), about.get("halfInning"))
        if key not in inning_bases:
            inning_bases[key] = {"1B": False, "2B": False, "3B": False}
        return inning_bases[key]

    for play in ((feed.get("liveData") or {}).get("plays") or {}).get("allPlays") or []:
        matchup = play.get("matchup") or {}
        about = play.get("about") or {}
        in_key = (about.get("inning"), about.get("halfInning"))
        bases = dict(inning_state(about))
        is_pid = (matchup.get("pitcher") or {}).get("id") == pid
        pa_res = pa_result((play.get("result") or {}).get("eventType")) if is_pid else None
        for event in play.get("playEvents") or []:
            if not event.get("isPitch"):
                _apply_runner_moves(bases, event)
                continue
            if not is_pid:
                _apply_runner_moves(bases, event)
                continue
            details = event.get("details") or {}
            cnt = event.get("count") or {}
            pitch_data = event.get("pitchData") or {}
            coords = pitch_data.get("coordinates") or {}
            breaks = pitch_data.get("breaks") or {}
            code = bas._pitch_code((details.get("type") or {}).get("code"))
            if not code or code in bas._CHART_SKIP_CODES:
                _apply_runner_moves(bases, event)
                continue
            call = str((details.get("call") or {}).get("description") or "")
            pitch_result = CALL_MAP.get(
                call,
                "CalledStrike" if "Strike" in call and "Swinging" not in call else "Ball",
            )
            rec = {
                "eventType": "Pitch",
                "pitcher": {"id": pid, "name": name},
                "count": {"balls": cnt.get("balls"), "strikes": cnt.get("strikes")},
                "runners": _risp_start(bases),
                "inning": about.get("inning"),
                "inningTop": str(about.get("halfInning") or "").lower() == "top",
                "inningPlateAppearanceNumber": play.get("atBatIndex"),
                "plateAppearanceResult": pa_res,
                "batterInfo": {"battingSide": (matchup.get("batSide") or {}).get("code")},
                "pitcherInfo": {"pitchingSide": "Left" if throws == "L" else "Right"},
                "game": {"id": game_pk, "season": int(str(game_date)[:4]) if game_date else None},
                "pitch": {
                    "pitchKind": code,
                    "pitchType": code,
                    "pitchResult": pitch_result,
                    "px": coords.get("pX"),
                    "pz": coords.get("pZ"),
                    "pitchSpeedMph": pitch_data.get("startSpeed"),
                    "strikeZoneInchesTop": (pitch_data.get("strikeZoneTop") or 3.5) * 12,
                    "strikeZoneInchesBottom": (pitch_data.get("strikeZoneBottom") or 1.5) * 12,
                },
            }
            events.append(rec)
            raw.append(
                {
                    "type": code,
                    "velo": pitch_data.get("startSpeed"),
                    "spin": breaks.get("spinRate"),
                    "ivb": breaks.get("breakVerticalInduced"),
                    "hb_pitcher": breaks.get("breakHorizontal"),
                    "result": pitch_result,
                    "hand": (matchup.get("batSide") or {}).get("code"),
                }
            )
            _apply_runner_moves(bases, event)
        for r in play.get("runners") or []:
            _apply_runner_moves(bases, {"runners": [r]})
        inning_bases[in_key] = bases
    return events, raw


def pack_ps(pid: int, season: int) -> list[dict]:
    rows = bpa.http_json(f"{bpa.PS_BASE}/stuff/{pid}/{season}", timeout=25)
    if not isinstance(rows, list):
        return []
    pitches = []
    for row in rows:
        ptype = str(row.get("pitch_type") or "").strip().upper()
        if not ptype:
            continue
        pfx_x = bpa.to_float(row.get("pfx_x"))
        pfx_z = bpa.to_float(row.get("pfx_z"))
        pitches.append(
            {
                "type": ptype,
                "name": row.get("pitch_name") or PITCH_NAME.get(ptype, ptype),
                "velo": round(bpa.to_float(row.get("release_speed")) or 0, 1),
                "spin": int(round(bpa.to_float(row.get("release_spin_rate")) or 0)),
                "ivb": bpa.ivb_in(pfx_z),
                "hb_pitcher": bpa.pitcher_view_hb_in(pfx_x),
                "hb_hitter": bpa.hitter_view_hb_in(pfx_x),
                "usage": round(bpa.to_float(row.get("usage")) or 0, 1),
                "pitches": int(row.get("pitches") or 0),
                "ps_stuff": round(bpa.to_float(row.get("psStuff")) or 0, 1),
                "whiff": bpa.to_float(row.get("swing_miss_percent")),
                "xwoba": bpa.to_float(row.get("xwoba")),
            }
        )
    pitches.sort(key=lambda p: -(p.get("pitches") or 0))
    return pitches


def arsenal_from_raw(raw: list[dict]) -> list[dict]:
    by = defaultdict(list)
    for row in raw:
        if row.get("type"):
            by[row["type"]].append(row)
    total = sum(len(v) for v in by.values())
    out = []
    for code, rows in by.items():
        velos = [float(r["velo"]) for r in rows if r.get("velo") is not None]
        spins = [float(r["spin"]) for r in rows if r.get("spin") is not None]
        ivbs = [float(r["ivb"]) for r in rows if r.get("ivb") is not None]
        hbs = [float(r["hb_pitcher"]) for r in rows if r.get("hb_pitcher") is not None]
        swings = [r for r in rows if r.get("result") in SWING]
        whiffs = [r for r in swings if r.get("result") in WHIFF]
        hb = round(sum(hbs) / len(hbs), 2) if hbs else None
        out.append(
            {
                "type": code,
                "name": PITCH_NAME.get(code, code),
                "usage": round(100.0 * len(rows) / total, 1) if total else 0,
                "pitches": len(rows),
                "velo": round(sum(velos) / len(velos), 1) if velos else None,
                "spin": int(round(sum(spins) / len(spins))) if spins else None,
                "ivb": round(sum(ivbs) / len(ivbs), 2) if ivbs else None,
                "hb_pitcher": hb,
                "hb_hitter": None if hb is None else round(-hb, 2),
                "whiff": round(100.0 * len(whiffs) / len(swings), 1) if swings else None,
            }
        )
    out.sort(key=lambda p: -(p.get("pitches") or 0))
    return out


def attach_hand_usage(arsenal: list[dict], platoon: dict) -> None:
    by_l = {r["type"]: r for r in platoon.get("vs_LHB") or []}
    by_r = {r["type"]: r for r in platoon.get("vs_RHB") or []}
    for pitch in arsenal:
        code = pitch.get("type")
        left = by_l.get(code) or {}
        right = by_r.get(code) or {}
        pitch["usage_l"] = left.get("usage")
        pitch["pitches_l"] = left.get("pitches")
        pitch["usage_r"] = right.get("usage")
        pitch["pitches_r"] = right.get("pitches")


def platoon_from_events(events: list[dict]) -> dict:
    counts = {"vs_RHB": defaultdict(int), "vs_LHB": defaultdict(int)}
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
        rows = [{"type": code, "pitches": n, "usage": round(100.0 * n / total, 1)} for code, n in bag.items()]
        rows.sort(key=lambda r: -(r["pitches"] or 0))
        out[bucket] = rows
    return out


def velo_bands_from_events(events: list[dict]) -> dict[str, dict]:
    by_code = defaultdict(list)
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


def mix_from_counter_rows(rows: list[dict]) -> list[dict]:
    return [
        {"type": r.get("type"), "pitches": r.get("pitches"), "usage": r.get("usage")}
        for r in rows or []
    ]


def one_page_patch(ars_row: dict, throws: str, notes: str) -> dict:
    arsenal = ars_row.get("arsenal") or []
    platoon = ars_row.get("platoon") or {}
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
        overall = [{"type": p.get("type"), "usage": p.get("usage")} for p in arsenal if p.get("usage") is not None]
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
    return {
        "velo": velo_cols,
        "freq_r": vs_r or overall_freq,
        "freq_l": vs_l,
        "freq_risp_r": risp_r,
        "freq_risp_l": risp_l,
        "freq_html": freq_html,
        "notes": notes,
        "needs_data": not bool(arsenal),
        "appeared_lbprc": False,
        "throws": throws,
    }


def pull_events(pid: int, name: str, throws: str, logs: list[tuple[int, str]]) -> tuple[list[dict], list[dict], list[dict]]:
    events, raw, errors = [], [], []
    for pk, date in logs:
        try:
            ev, rw = pitches_from_feed(pid, name, throws, pk, date)
            events.extend(ev)
            raw.extend(rw)
        except Exception as exc:  # noqa: BLE001
            errors.append({"game_pk": pk, "error": str(exc)})
    return events, raw, errors


def write_heat(heat_doc: dict, pid: int, name: str, team: str, events: list[dict], window: str, source_label: str) -> dict:
    heat = bas.aggregate_location_heat(events, split="batter_hand")
    rec = {
        "located": int(heat.get("located") or 0),
        "vs_r": heat.get("vs_r") or {},
        "vs_l": heat.get("vs_l") or {},
        "name": name,
        "team": team,
        "mlb_id": pid,
        "window": window,
        "window_used": window,
        "raw": len(events),
        "kept": int(heat.get("located") or 0),
        "sources": {source_label: int(heat.get("located") or 0)},
    }
    if rec["located"] > 0:
        heat_doc.setdefault("pitchers", {})[str(pid)] = rec
    return rec


def apply_pitcher_fill(docs, target: dict, arsenal: list[dict], events: list[dict], note: str, source: str, movement_source: str) -> dict:
    name, team, pid, throws = target["name"], target["team"], target["id"], target["throws"]
    platoon = platoon_from_events(events) if events else {}
    if platoon:
        attach_hand_usage(arsenal, platoon)
    packed = bas.aggregate_pitcher_count_mixes(events) if events else {}
    mix = next(iter(packed.values()), {}) if packed else {}
    situation = bas.hand_situation_mix(events) if events else {}
    bands = velo_bands_from_events(events) if events else {}
    pitches_n = sum(int(p.get("pitches") or 0) for p in arsenal)
    fields = {
        "name": name,
        "team": team,
        "throws": throws,
        "player_id": pid,
        "mlb_id": pid,
        "arsenal": arsenal,
        "pitches": pitches_n,
        "platoon": platoon,
        "count_mix": mix.get("count_mix") or ({"overall": mix_from_counter_rows(arsenal)} if arsenal else {}),
        "usage_by_count": mix.get("usage_by_count") or {},
        "count_hand_mix": situation or {},
        "ps_source": target.get("ps_source"),
        "ps_season": target.get("ps_season"),
        "statcast_source": target.get("statcast_source"),
        "movement_source": movement_source,
        "level_hint": target.get("level_hint"),
        "note": note,
        "source": source,
        "view": "hitter",
    }
    if bands:
        for pitch in arsenal:
            band = bands.get(pitch.get("type"))
            if band:
                velo.apply_band(pitch, band)
        fields["synergy_id"] = str(pid)
    for lst_name in ("arsenals", "advp"):
        rec = find_rec(docs[lst_name]["pitchers"], name, pid, team)
        if rec is None:
            rec = {"name": name, "team": team}
            docs[lst_name]["pitchers"].append(rec)
        keep_summer = rec.get("summer_line")
        keep_winter = rec.get("winter_line")
        keep_lbprc = rec.get("lbprc_line")
        rec.update({k: deepcopy(v) for k, v in fields.items() if v not in (None,)})
        if keep_summer is not None:
            rec["summer_line"] = keep_summer
        if keep_winter is not None:
            rec["winter_line"] = keep_winter
        if keep_lbprc is not None:
            rec["lbprc_line"] = keep_lbprc
    stuff_rows = docs["stuff"] if isinstance(docs["stuff"], list) else docs["stuff"].get("pitchers") or []
    st = find_rec(stuff_rows, name, pid, team)
    if st is None:
        st = {"name": name, "player_id": pid, "team": team}
        stuff_rows.append(st)
    st.update(
        {
            "name": name,
            "player_id": pid,
            "team": team,
            "throws": throws,
            "arsenal": deepcopy(arsenal),
            "pitches": pitches_n,
            "source": movement_source,
            "level_hint": target.get("level_hint"),
        }
    )
    if isinstance(docs["stuff"], dict):
        docs["stuff"]["pitchers"] = stuff_rows
    heat = write_heat(docs["heat"], pid, name, team, events, movement_source, target.get("heat_label") or movement_source)
    for team_pack in (docs["onepage"].get("teams") or {}).values():
        for pl in         team_pack.get("pitchers") or []:
            if pl.get("name") == name or pl.get("mlb_id") == pid:
                jersey = pl.get("jersey")
                name_display = pl.get("name_display")
                # Preserve scout notes; never overwrite with generated sample-talk.
                keep_notes = pl.get("notes")
                patch = one_page_patch(fields, throws, "")
                patch["notes"] = keep_notes if keep_notes is not None else ""
                pl.update(patch)
                pl["mlb_id"] = pid
                pl["name"] = name
                if jersey is not None:
                    pl["jersey"] = jersey
                if name_display is not None:
                    pl["name_display"] = name_display
    card = find_rec(docs["card"].get("players") or [], name, pid, team)
    if card and isinstance(card.get("pitcher"), dict):
        card["pitcher"]["src"] = source
        card["id"] = pid
    return {
        "pitches": pitches_n,
        "arsenal_n": len(arsenal),
        "feed_events": len(events),
        "heat_located": heat.get("located"),
        "platoon": {k: sum(int(r.get("pitches") or 0) for r in v) for k, v in platoon.items()},
        "velo_bands": {c: f"{b['velo_p25']:.0f}-{b['velo_p75']:.0f}" for c, b in bands.items()},
        "ff_velo": next((p.get("velo") for p in arsenal if p.get("type") == "FF"), None),
    }


def fill_molina(docs) -> dict:
    summer = {
        "team": "ABQ",
        "team_name": "Albuquerque Isotopes",
        "season": "Summer 2019",
        "league": "PCL",
        "league_name": "Pacific Coast League",
        "level": "AAA",
        "g": 17,
        "games": 17,
        "pa": 45,
        "ab": 40,
        "r": 5,
        "h": 6,
        "doubles": 2,
        "triples": 0,
        "hr": 2,
        "rbi": 6,
        "sb": 1,
        "cs": 0,
        "bb": 2,
        "so": 8,
        "ba": ".150",
        "obp": ".186",
        "slg": ".350",
        "ops": ".536",
        "sport_id": 11,
        "source": "MLB Stats API 2019 AAA hitting (sportId 11); latest summer sample, not 2026",
    }
    rec = None
    for row in docs["hitters"].get("hitters") or docs["hitters"].get("players") or []:
        if row.get("name") == "Nelson Molina" or row.get("mlb_id") == 641891:
            rec = row
            break
    if rec is None:
        # compact file uses hitters list at end; fall back to brute search
        blob = docs["hitters"]
        for key in blob:
            if isinstance(blob.get(key), list):
                for row in blob[key]:
                    if isinstance(row, dict) and (row.get("name") == "Nelson Molina" or row.get("mlb_id") == 641891):
                        rec = row
                        break
    if rec is None:
        return {"status": "missing hitter record"}
    rec["summer_line"] = summer
    rec["no_data_note"] = (
        "No 2026-27 LBPRC sample and no 2024-2026 StatsAPI hitting split. "
        "Top bar is 2019 AAA Albuquerque: 17 G, 45 PA, .150/.186/.350. "
        "Second bar stays 2023-24 LBPRC Caguas/RA12: 24 G, 62 PA, .086/.100/.086. "
        "Savant 2017-19 spring/exhibition rows have no pitch type or location. "
        "MiLB/LBPRC live feeds have pitch counts but no pitch type, velo, or location, "
        "so pitch-type tables and heat maps stay blank. Local Trackman/Synergy have no Molina file."
    )
    rec["window_used"] = "2019 AAA summer bar + 2023-24 LBPRC winter bar (MLB Stats API)"
    card = find_rec(docs["card"].get("players") or [], "Nelson Molina", 641891, "CAG")
    if card and isinstance(card.get("hitter"), dict):
        card["hitter"]["src"] = "LBPRC 2023-24 (MLB Stats API; no 2026-27 sample); summer bar 2019 AAA Albuquerque"
    return {"status": "summer_line filled", "summer": summer, "pitch_tables": "blank; no pitch-type tracking"}


def bump_asset_v() -> str:
    path = ROOT / "pregame.html"
    text = path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    path.write_text(text)
    return f"{old} -> {new}"


def main() -> None:
    docs = {
        "arsenals": load("pregame_pitcher_arsenals.json"),
        "advp": load("advance_opposing_pitchers.json"),
        "heat": load("advance_heatmaps.json"),
        "onepage": load("pitcher_one_page.json"),
        "card": load("pregame_card_stats.json"),
        "stuff": load("pregame_opposing_stuff.json"),
        "hitters": load("advance_opposing_hitters.json"),
    }
    report = {"updated": now(), "players": {}, "ASSET_V": None}

    # Garcia: Prospect Savant 2025 AAA + 2025 AAA live feeds
    garcia_ps = pack_ps(674114, 2025)
    garcia_logs = game_logs(674114, (2025,), (11,))
    garcia_events, garcia_raw, garcia_err = pull_events(674114, "Ryan Garcia", "R", garcia_logs)
    garcia_note = (
        "No 2026-27 LBPRC sample. Slash stays 2026 AA Chattanooga (8 GS, 37.2 IP, 6.45 ERA). "
        f"Pitch mix/movement from Prospect Savant 2025 AAA Round Rock ({sum(p['pitches'] for p in garcia_ps)} pitches). "
        f"Usage vs hand, count mix, and heat maps from StatsAPI 2025 AAA live feeds ({len(garcia_events)} pitches). "
        "2026 AA and 2026 LMB live feeds have pitch counts but no type/location. Baseball Savant MLB search returned 0 pitches. Not LBPRC."
    )
    report["players"]["Ryan Garcia"] = apply_pitcher_fill(
        docs,
        {
            "name": "Ryan Garcia",
            "team": "CAR",
            "id": 674114,
            "throws": "R",
            "ps_source": "Prospect Savant",
            "ps_season": 2025,
            "statcast_source": "StatsAPI 2025 AAA Round Rock live feeds",
            "level_hint": "AAA",
            "heat_label": "StatsAPI 2025 AAA live feeds",
        },
        garcia_ps,
        garcia_events,
        garcia_note,
        "MiLB AA 2026 slash; Prospect Savant 2025 AAA mix (not LBPRC)",
        "Prospect Savant 2025 AAA Round Rock; heat/usage from StatsAPI 2025 AAA live feeds; not LBPRC",
    )
    report["players"]["Ryan Garcia"]["ps"] = garcia_ps
    report["players"]["Ryan Garcia"]["games"] = len(garcia_logs)
    report["players"]["Ryan Garcia"]["feed_errors"] = garcia_err
    report["players"]["Ryan Garcia"]["raw_feed_pitches"] = len(garcia_raw)

    # Bustamante: PS 2023 FSL + 2023 FSL feeds. No AAA on BRef.
    bust_ps = pack_ps(806628, 2023)
    bust_logs = game_logs(806628, (2023,), (14,))
    bust_events, bust_raw, bust_err = pull_events(806628, "Alex Bustamante", "R", bust_logs)
    bust_note = (
        "No 2026-27 LBPRC sample. Identity confirmed: BRef bustam001ale, StatsAPI 806628, "
        "R/R, 6-3 195, born 2000-06-22 Tucson AZ. BRef career high is A ball; no AA/AAA row. "
        "Slash stays 2026 Pioneer League Glacier (36 G, 47.0 IP, 2.49 ERA, 4 SV). "
        f"Pitch mix/movement from Prospect Savant 2023 Florida State League Tampa ({sum(p['pitches'] for p in bust_ps)} pitches). "
        f"Usage vs hand, count mix, and heat maps from StatsAPI 2023 FSL live feeds ({len(bust_events)} pitches). "
        "2025 FSL Prospect Savant is only 127 pitches / 5.2 IP. 2024 MLB spring Statcast was 45 pitches and is replaced by the larger 2023 FSL sample. "
        "2025 LMB, 2025 Atlantic, and 2026 Pioneer feeds/pages have no tracked pitch mix. Not LBPRC. DSL 834289 was not used."
    )
    report["players"]["Alex Bustamante"] = apply_pitcher_fill(
        docs,
        {
            "name": "Alex Bustamante",
            "team": "PON",
            "id": 806628,
            "throws": "R",
            "ps_source": "Prospect Savant",
            "ps_season": 2023,
            "statcast_source": "StatsAPI 2023 Florida State League live feeds",
            "level_hint": "A",
            "heat_label": "StatsAPI 2023 FSL live feeds",
        },
        bust_ps,
        bust_events,
        bust_note,
        "Pioneer League 2026 slash; Prospect Savant 2023 FSL mix (not LBPRC)",
        "Prospect Savant 2023 Florida State League Tampa; heat/usage from StatsAPI 2023 FSL live feeds; not LBPRC",
    )
    report["players"]["Alex Bustamante"]["ps"] = bust_ps
    report["players"]["Alex Bustamante"]["games"] = len(bust_logs)
    report["players"]["Alex Bustamante"]["feed_errors"] = bust_err
    report["players"]["Alex Bustamante"]["identity"] = {
        "bref": "bustam001ale",
        "statsapi": 806628,
        "levels": "NCAA / Rk / A / Atlantic / Mexican / Pioneer; no AAA",
    }

    # Stuka: 2021 Low-A live feeds are the tracked sample
    stuka_logs = game_logs(682247, (2021,), (14,))
    stuka_events, stuka_raw, stuka_err = pull_events(682247, "Ted Stuka", "R", stuka_logs)
    stuka_ars = arsenal_from_raw(stuka_raw)
    stuka_note = (
        "No 2026-27 LBPRC sample and no 2024-2026 StatsAPI season split. Slash stays 2023 FCL Tigers "
        "(15 G, 17.0 IP, 7.94 ERA). Prospect Savant 2023 Rk has pitch counts but no Statcast movement. "
        f"Pitch mix, velo, movement, usage, and heat maps from StatsAPI 2021 Low-A Lakeland live feeds "
        f"({len(stuka_events)} tracked pitches). 2022 A+ and 2023 FCL feeds have pitch counts but no type/location. "
        "Baseball Savant returned 0 pitches. Not LBPRC."
    )
    report["players"]["Ted Stuka"] = apply_pitcher_fill(
        docs,
        {
            "name": "Ted Stuka",
            "team": "CAR",
            "id": 682247,
            "throws": "R",
            "statcast_source": "StatsAPI 2021 Low-A Lakeland live feeds",
            "level_hint": "A",
            "heat_label": "StatsAPI 2021 Low-A live feeds",
        },
        stuka_ars,
        stuka_events,
        stuka_note,
        "FCL 2023 slash; StatsAPI 2021 Low-A tracked mix (not LBPRC)",
        "StatsAPI 2021 Low-A Southeast Lakeland live feeds; not LBPRC",
    )
    report["players"]["Ted Stuka"]["games"] = len(stuka_logs)
    report["players"]["Ted Stuka"]["feed_errors"] = stuka_err
    report["players"]["Ted Stuka"]["raw_feed_pitches"] = len(stuka_raw)

    # O'Donnell: college live feeds
    od_logs = game_logs(812371, (2023, 2024), (22,))
    od_events, od_raw, od_err = pull_events(812371, "Brendan O'Donnell", "L", od_logs)
    od_ars = arsenal_from_raw(od_raw)
    od_note = (
        "No 2026-27 LBPRC sample. Slash stays Houston college 2023-24 (4 G, 4.2 IP). "
        "Prospect Savant and Baseball Savant returned no player/pitch sample. "
        f"Pitch mix, velo, movement, usage, and heat maps from StatsAPI NCAA Houston live feeds 2023-24 "
        f"({len(od_events)} tracked pitches, {len(od_logs)} games). Small college sample. Not LBPRC."
    )
    report["players"]["Brendan O'Donnell"] = apply_pitcher_fill(
        docs,
        {
            "name": "Brendan O'Donnell",
            "team": "CAG",
            "id": 812371,
            "throws": "L",
            "statcast_source": "StatsAPI NCAA Houston 2023-24 live feeds",
            "level_hint": "NCAA",
            "heat_label": "StatsAPI NCAA 2023-24 live feeds",
        },
        od_ars,
        od_events,
        od_note,
        "NCAA Houston 2023-24 slash; StatsAPI college live-feed mix (not LBPRC)",
        "StatsAPI NCAA Houston 2023-24 live feeds; not LBPRC",
    )
    report["players"]["Brendan O'Donnell"]["games"] = len(od_logs)
    report["players"]["Brendan O'Donnell"]["feed_errors"] = od_err
    report["players"]["Brendan O'Donnell"]["raw_feed_pitches"] = len(od_raw)

    # Gonzalez / Sanabria notes only
    gonz = find_rec(docs["advp"]["pitchers"], "Joan Gonzalez", 802993, "SJU")
    if gonz:
        gonz["note"] = (
            "No 2026-27 LBPRC sample yet. Summer line is 2026 LMB Tigres de Quintana Roo "
            "(33 G, 44.1 IP, 4.67 ERA). Winter 2026-27 LVBP Caracas: 1 G, 0.0 IP, 3 BB. "
            "Prospect Savant 2023-24 A+ Fort Wayne has pitch counts/rates but has_statcast_pitches=false and /stuff is empty. "
            "Baseball Savant returned 0 pitches. 2023-24 A+, 2026 LMB, and 2026 LVBP live feeds have pitch counts and some batted-ball trajectories, "
            "but no pitch type, velo, or location. Local Trackman/Synergy have no Joan Gonzalez pitcher file. Pitch mix and heat maps stay blank."
        )
    san = find_rec(docs["advp"]["pitchers"], "Alex Sanabria", team="PON")
    if san:
        san["note"] = (
            "Alex Sanabria, Ponce #46. Re-searched under Alex Sanabria and Alejandro Sanabria. "
            "StatsAPI people search 0 hits; LBPRC 2026 sport player list has only Romeo Sanabria 703804 (1B) and other non-matching Sanabrias. "
            "Baseball-Reference search Alex Sanabria 0 hits; Alejandro Sanabria resolved to Danyer Alejandro Sanabria, an outfielder/1B, not used. "
            "Sanabria pitcher search 0 hits. Local Trackman has Romeo Sanabria batter rows only. Pages left blank. Romeo Sanabria was not used."
        )
        san["source"] = None
    report["players"]["Joan Gonzalez"] = {
        "filled": ["note only"],
        "blank": ["pitch mix", "velo", "movement", "usage", "heat maps"],
        "slash": "kept 2026 LMB + 2026-27 LVBP",
    }
    report["players"]["Alex Sanabria"] = {
        "filled": [],
        "blank": "all pages; unmatched after re-search",
        "romeo_used": False,
    }
    report["players"]["Nelson Molina"] = fill_molina(docs)

    docs["arsenals"]["updated"] = now()
    docs["advp"]["updated"] = now()
    docs["heat"]["updated"] = now()
    docs["onepage"]["updated"] = now()
    docs["card"]["generated"] = now()
    docs["hitters"]["updated"] = now()

    dump_compact("pregame_pitcher_arsenals.json", docs["arsenals"])
    dump_pretty("advance_opposing_pitchers.json", docs["advp"])
    dump_compact("advance_heatmaps.json", docs["heat"])
    dump_pretty("pitcher_one_page.json", docs["onepage"])
    dump_pretty("pregame_card_stats.json", docs["card"])
    if isinstance(docs["stuff"], list):
        (DATA / "pregame_opposing_stuff.json").write_text(json.dumps(docs["stuff"], indent=2, ensure_ascii=False) + "\n")
    else:
        dump_pretty("pregame_opposing_stuff.json", docs["stuff"])
    dump_compact("advance_opposing_hitters.json", docs["hitters"])

    report["ASSET_V"] = bump_asset_v()
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report["players"][k] for k in report["players"]}, indent=2, default=str)[:4000])
    print("ASSET_V", report["ASSET_V"])


if __name__ == "__main__":
    main()
