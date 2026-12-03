#!/usr/bin/env python3
"""Aggregate Arturo Disla (815697) into one report + wire hitter advance / spray / card / positioning.

Aggregate windows (user request): LIDOM last 2 seasons (2025-26, 2026-27), MLB spring training,
and his LBPRC games with MAY. MiLB / ABL are shown as context only (not in the aggregate line).
Source of every number: MLB Stats API game logs + play-by-play feeds, Baseball Savant (spring 2025).
Nothing is estimated.
"""
from __future__ import annotations

import csv
import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA = ROOT / "data"
RAW = ROOT / "runs" / "dec3"
PID = 815697
NAME = "Arturo Disla"
TEAM = "MAY"

WINDOWS = [
    ("LIDOM 2025-26", "Dominican Winter League (Águilas Cibaeñas)"),
    ("LIDOM 2026-27", "Dominican Winter League (Águilas Cibaeñas)"),
    ("LBPRC 2026-27", "Puerto Rico (Indios de Mayagüez)"),
    ("MLB ST 2025", "MLB Spring Training (Texas Rangers)"),
]
SWING = set("SWTLMDEXQ")
WHIFF = set("SWTMQ")


def bucket(g: dict) -> str | None:
    b = g["bucket"]
    lg = g.get("league") or ""
    if b == "WIN 2025-26":
        return "LIDOM 2025-26"
    if b == "WIN 2026-27":
        return "LBPRC 2026-27" if "Clemente" in lg else "LIDOM 2026-27"
    if b == "ST 2025":
        return "MLB ST 2025"
    return None


def rates(t: dict) -> dict:
    ab, h, bb, hbp, sf = t["ab"], t["h"], t["bb"], t["hbp"], t["sf"]
    tb = t["h"] + t["2b"] + 2 * t["3b"] + 3 * t["hr"]
    den = ab + bb + hbp + sf
    avg = h / ab if ab else None
    obp = (h + bb + hbp) / den if den else None
    slg = tb / ab if ab else None
    return {
        "avg": avg, "obp": obp, "slg": slg,
        "ops": (obp + slg) if obp is not None and slg is not None else None,
        "tb": tb,
        "k_pct": t["so"] / t["pa"] if t["pa"] else None,
        "bb_pct": t["bb"] / t["pa"] if t["pa"] else None,
    }


def zero() -> dict:
    return {k: 0 for k in ("g", "pa", "ab", "r", "h", "2b", "3b", "hr", "rbi", "bb", "so", "hbp", "sf", "sb", "cs", "gidp")}


def add(t: dict, s: dict) -> None:
    t["g"] += int(s.get("gamesPlayed") or 0)
    t["pa"] += int(s.get("plateAppearances") or 0)
    t["ab"] += int(s.get("atBats") or 0)
    t["r"] += int(s.get("runs") or 0)
    t["h"] += int(s.get("hits") or 0)
    t["2b"] += int(s.get("doubles") or 0)
    t["3b"] += int(s.get("triples") or 0)
    t["hr"] += int(s.get("homeRuns") or 0)
    t["rbi"] += int(s.get("rbi") or 0)
    t["bb"] += int(s.get("baseOnBalls") or 0)
    t["so"] += int(s.get("strikeOuts") or 0)
    t["hbp"] += int(s.get("hitByPitch") or 0)
    t["sf"] += int(s.get("sacFlies") or 0)
    t["sb"] += int(s.get("stolenBases") or 0)
    t["cs"] += int(s.get("caughtStealing") or 0)
    t["gidp"] += int(s.get("groundIntoDoublePlay") or 0)


def hit_code(ev: str) -> str:
    return {"Single": "1B", "Double": "2B", "Triple": "3B", "Home Run": "HR"}.get(ev, "OUT")


def field_zone(x: float, y: float) -> str:
    ang = math.degrees(math.atan2(x, y))
    depth = "Infield" if y < 140 else "Outfield"
    side = "Left" if ang < -15 else ("Right" if ang > 15 else "Center")
    return depth + side


def build_pas(logs: list[dict]) -> tuple[list[dict], list[dict]]:
    pas, pitches = [], []
    for g in logs:
        w = bucket(g)
        if not w:
            continue
        f = json.loads((RAW / f"feed_{g['gamePk']}.json").read_text())
        gd = f["gameData"]
        away, home = gd["teams"]["away"]["name"], gd["teams"]["home"]["name"]
        prev_play = None
        for n, p in enumerate(f["liveData"]["plays"]["allPlays"], 1):
            prior, prev_play = prev_play, p
            if p["matchup"]["batter"]["id"] != PID:
                continue
            ev = p["result"].get("event") or ""
            pe = [e for e in p["playEvents"] if e.get("isPitch")]
            # Base state at start of PA = post-play state of the previous play in the same half-inning.
            # (p["runners"] only lists runners who MOVED, so stationary runners were being dropped.)
            base_before = set()
            if prior and prior["about"]["inning"] == p["about"]["inning"] and prior["about"]["halfInning"] == p["about"]["halfInning"]:
                pm = prior["matchup"]
                for key, base in (("postOnFirst", "1B"), ("postOnSecond", "2B"), ("postOnThird", "3B")):
                    if pm.get(key):
                        base_before.add(base)
            risp = bool(base_before & {"2B", "3B"})
            hit = next((e["hitData"] for e in p["playEvents"] if e.get("hitData")), None)
            last_cnt = pe[-1]["count"] if pe else p.get("count", {})
            # strikes BEFORE the final pitch (count on the last pitch event is post-pitch)
            prev = pe[-2]["count"] if len(pe) > 1 else {"strikes": 0, "balls": 0}
            two_k_final = (prev.get("strikes", 0) >= 2) or (pe and pe[-1]["details"].get("code") in ("S", "W", "C", "T") and prev.get("strikes", 0) >= 2)
            row = {
                "window": w, "date": g["date"], "gamePk": g["gamePk"],
                "game": f"{away} @ {home}", "inning": p["about"]["inning"], "half": p["about"]["halfInning"],
                "pa_number": n, "event": ev, "pitcher": p["matchup"]["pitcher"]["fullName"],
                "pitch_hand": p["matchup"]["pitchHand"]["code"], "pitches": len(pe),
                "risp": risp, "bases_empty": not base_before, "two_strikes": bool(two_k_final),
                "rbi": p["result"].get("rbi", 0), "desc": p["result"].get("description", ""),
                "trajectory": (hit or {}).get("trajectory"), "hardness": (hit or {}).get("hardness"),
                "launch_speed": (hit or {}).get("launchSpeed"), "launch_angle": (hit or {}).get("launchAngle"),
                "distance": (hit or {}).get("totalDistance"),
                "coordX": ((hit or {}).get("coordinates") or {}).get("coordX"),
                "coordY": ((hit or {}).get("coordinates") or {}).get("coordY"),
            }
            pas.append(row)
            pre = {"balls": 0, "strikes": 0}
            for e in pe:
                code = e["details"].get("code")
                pd = e.get("pitchData") or {}
                pitches.append({
                    "window": w, "date": g["date"], "pitcher": row["pitcher"], "pitch_hand": row["pitch_hand"],
                    "type": (e["details"].get("type") or {}).get("description"),
                    "speed": pd.get("startSpeed"), "call": e["details"].get("call", {}).get("description"),
                    "code": code, "swing": code in SWING, "whiff": code in WHIFF,
                    "balls": pre["balls"], "strikes": pre["strikes"],  # count BEFORE the pitch
                    "zone": pd.get("zone"),
                })
                pre = {"balls": e["count"]["balls"], "strikes": e["count"]["strikes"]}
    return pas, pitches


def savant_rows() -> list[dict]:
    p = RAW / "savant_spring2025.csv"
    return list(csv.DictReader(p.read_text(encoding="utf-8-sig").splitlines()))


def main() -> None:
    logs = json.loads((RAW / "disla_gamelogs.json").read_text())
    person = json.loads((RAW / "disla_person.json").read_text())
    yby = json.loads((RAW / "disla_yearbyyear.json").read_text())
    splits = json.loads((RAW / "disla_statsplits.json").read_text())

    # ---- aggregate lines from official game logs
    by_w: dict[str, dict] = {w: zero() for w, _ in WINDOWS}
    for g in logs:
        w = bucket(g)
        if w:
            add(by_w[w], g["stat"])
    total, winter = zero(), zero()
    for w, t in by_w.items():
        for k in total:
            total[k] += t[k]
            if w != "MLB ST 2025":
                winter[k] += t[k]
    lines = {w: {**t, **rates(t)} for w, t in by_w.items()}
    lines["WINTER (LIDOM+LBPRC)"] = {**winter, **rates(winter)}
    lines["AGGREGATE (all 4)"] = {**total, **rates(total)}

    # ---- PA / pitch level
    pas, pitches = build_pas(logs)
    sv = savant_rows()
    # sanity: PA count from feeds must equal game-log PAs
    assert len(pas) == total["pa"], (len(pas), total["pa"])

    def sit(rows, key, val):
        r = [x for x in rows if x[key] == val]
        return r

    def line_from_pas(rows):
        t = zero()
        t["pa"] = len(rows)
        for x in rows:
            e = x["event"]
            if e in ("Walk", "Intent Walk"):
                t["bb"] += 1
            elif e == "Hit By Pitch":
                t["hbp"] += 1
            elif e.startswith("Sac Fly"):
                t["sf"] += 1
            elif e.startswith("Sac Bunt"):
                pass
            else:
                t["ab"] += 1
                if e in ("Single", "Double", "Triple", "Home Run"):
                    t["h"] += 1
                t["2b"] += e == "Double"
                t["3b"] += e == "Triple"
                t["hr"] += e == "Home Run"
                if e.startswith("Strikeout"):
                    t["so"] += 1
            t["rbi"] += x["rbi"] or 0
        return {**t, **rates(t)}

    situ = {
        "vs LHP": line_from_pas(sit(pas, "pitch_hand", "L")),
        "vs RHP": line_from_pas(sit(pas, "pitch_hand", "R")),
        "RISP": line_from_pas(sit(pas, "risp", True)),
        "Bases empty": line_from_pas(sit(pas, "bases_empty", True)),
        "Runners on, no RISP": line_from_pas([x for x in pas if not x["risp"] and not x["bases_empty"]]),
        "Two strikes (PA ended)": line_from_pas(sit(pas, "two_strikes", True)),
    }
    for w, _ in WINDOWS:
        situ[f"{w} vs LHP"] = line_from_pas([x for x in pas if x["window"] == w and x["pitch_hand"] == "L"])
        situ[f"{w} vs RHP"] = line_from_pas([x for x in pas if x["window"] == w and x["pitch_hand"] == "R"])

    # pitch discipline: winter pitches from Stats API feeds; spring 2025 from Savant (richer; excludes automatic ball/strike)
    SV_SWING = {"swinging_strike", "swinging_strike_blocked", "foul_tip", "foul", "hit_into_play", "foul_bunt", "missed_bunt"}
    SV_WHIFF = {"swinging_strike", "swinging_strike_blocked", "foul_tip", "missed_bunt"}
    pitches = [p for p in pitches if p["window"] != "MLB ST 2025"]
    for r in sv:
        d = r.get("description") or ""
        if d.startswith("automatic"):
            continue
        pitches.append({"window": "MLB ST 2025", "date": r["game_date"], "pitcher": "", "pitch_hand": r.get("p_throws"),
                        "type": r.get("pitch_name") or None, "speed": r.get("release_speed") or None, "call": d, "code": d,
                        "swing": d in SV_SWING, "whiff": d in SV_WHIFF, "balls": int(r["balls"]), "strikes": int(r["strikes"]), "zone": r.get("zone")})

    def disc(rows):
        n = len(rows)
        sw = sum(r["swing"] for r in rows)
        wh = sum(r["whiff"] for r in rows)
        fp = [r for r in rows if r["balls"] == 0 and r["strikes"] == 0]
        return {"pitches": n, "swings": sw, "whiffs": wh,
                "swing_pct": round(100 * sw / n, 1) if n else None,
                "whiff_pct": round(100 * wh / sw, 1) if sw else None,
                "first_pitches": len(fp), "first_pitch_swings": sum(r["swing"] for r in fp)}

    discipline = {"All": disc(pitches), "vs LHP": disc([p for p in pitches if p["pitch_hand"] == "L"]),
                  "vs RHP": disc([p for p in pitches if p["pitch_hand"] == "R"])}
    for w, _ in WINDOWS:
        discipline[w] = disc([p for p in pitches if p["window"] == w])

    # ---- spray (BIP with coordinates) in synergy-feet
    spray = []
    for x in pas:
        if x["coordX"] is None:
            continue
        xf = round((x["coordX"] - 125.42) * 2.5, 1)
        yf = round((198.27 - x["coordY"]) * 2.5, 1)
        spray.append({
            "x_ft": xf, "y_ft": yf, "hit": hit_code(x["event"]), "event": x["event"].replace(" ", ""),
            "coord": "mlb_gameday_feet", "field_zone": field_zone(xf, yf),
            "risp": x["risp"], "two_strikes": x["two_strikes"], "empty_bases": x["bases_empty"],
            "strikes": 2 if x["two_strikes"] else 0,
            "game_id": str(x["gamePk"]), "game_date": x["date"][5:7] + "/" + x["date"][8:] + "/" + x["date"][:4],
            "game_date_sort": x["date"], "inning": x["inning"], "pa_number": x["pa_number"],
            "pitcher_hand": x["pitch_hand"], "launch_speed": x["launch_speed"], "launch_angle": x["launch_angle"],
            "trajectory": x["trajectory"], "window": x["window"], "source": "mlb_statsapi_feed",
        })

    # ---- Savant spring pitch table
    spring = []
    for r in sv:
        spring.append({k: r.get(k) for k in (
            "game_date", "pitch_type", "pitch_name", "release_speed", "events", "description", "zone", "p_throws",
            "balls", "strikes", "plate_x", "plate_z", "launch_speed", "launch_angle", "bb_type", "hit_distance_sc")})
    spring_pt: dict[str, dict] = {}
    for r in spring:
        pt = r.get("pitch_name") or r.get("pitch_type") or "Untracked (no pitch data)"
        d = spring_pt.setdefault(pt, {"pitches": 0, "swings": 0, "whiffs": 0, "bip": 0})
        d["pitches"] += 1
        desc = r.get("description") or ""
        if desc.startswith("automatic"):
            d["pitches"] -= 1
            continue
        if desc in ("swinging_strike", "swinging_strike_blocked", "foul_tip", "foul", "hit_into_play", "foul_bunt", "missed_bunt"):
            d["swings"] += 1
        if desc in ("swinging_strike", "swinging_strike_blocked", "foul_tip", "missed_bunt"):
            d["whiffs"] += 1
        if desc == "hit_into_play":
            d["bip"] += 1

    # ---- context: year by year
    ctx = []
    for key in ("milb", "winter", "spring", "mlb"):
        for s in (yby.get(key, {}).get("stats") or []):
            for sp in s["splits"]:
                st = sp["stat"]
                if not sp.get("team") and not sp.get("sport"):
                    pass
                ctx.append({
                    "season": sp.get("season"), "level": (sp.get("sport") or {}).get("abbreviation"),
                    "league": (sp.get("league") or {}).get("name"), "team": (sp.get("team") or {}).get("name") or "(season total)",
                    "gameType": sp.get("gameType"), "g": st.get("gamesPlayed"), "pa": st.get("plateAppearances"),
                    "avg": st.get("avg"), "obp": st.get("obp"), "slg": st.get("slg"), "ops": st.get("ops"),
                    "hr": st.get("homeRuns"), "rbi": st.get("rbi"), "bb": st.get("baseOnBalls"), "so": st.get("strikeOuts"),
                    "sb": st.get("stolenBases"),
                })
    ctx.sort(key=lambda c: (c["season"] or "", c["level"] or ""))
    milb26 = {}
    for s in (splits.get("milb_2026", {}).get("stats") or []):
        for sp in s["splits"]:
            milb26[sp["split"]["description"]] = sp["stat"]
    milb25 = {}
    for s in (splits.get("milb_2025", {}).get("stats") or []):
        for sp in s["splits"]:
            milb25[sp["split"]["description"]] = sp["stat"]

    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    doc = {
        "generated": now,
        "player": {
            "name": NAME, "mlb_id": PID, "team": TEAM, "jersey": person.get("primaryNumber"),
            "pos": person["primaryPosition"]["abbreviation"], "bats": person["batSide"]["code"],
            "throws": person["pitchHand"]["code"], "birth_date": person["birthDate"], "age": person["currentAge"],
            "height": person["height"], "weight": person["weight"], "birth": f"{person['birthCity']}, {person['birthCountry']}",
            "roster_note": "Official Nov-30 MAY roster listed 'Andres Disla' (no number); MLB Stats API: Arturo Disla, #42, currentTeam Indios de Mayagüez.",
        },
        "windows": [{"window": w, "desc": d} for w, d in WINDOWS],
        "lines": lines, "situational": situ, "discipline": discipline,
        "pas": pas, "spray": spray, "savant_spring_pitches": spring, "savant_spring_by_pitch": spring_pt,
        "context_year_by_year": ctx, "milb_2026_splits": milb26, "milb_2025_splits": milb25,
        "game_log": [{"window": bucket(g), "date": g["date"], "game": f"{g['team']} vs {g['opp']}", "gamePk": g["gamePk"],
                      "ab": g["stat"]["atBats"], "h": g["stat"]["hits"], "hr": g["stat"]["homeRuns"], "rbi": g["stat"]["rbi"],
                      "bb": g["stat"]["baseOnBalls"], "so": g["stat"]["strikeOuts"]} for g in logs if bucket(g)],
        "sources": [
            "MLB Stats API statsapi.mlb.com /people/815697 (profile, yearByYear, gameLog, statSplits)",
            "MLB Stats API /game/{pk}/feed/live play-by-play (LIDOM 2025-26, LIDOM 2026-27, LBPRC 2026-27, MLB ST 2025) for PA log, platoon/RISP, discipline, hit coordinates",
            "Baseball Savant statcast_search csv (spring training 2025 — only window with pitch-level Statcast: 19 pitches)",
            "Savant has no Statcast for LIDOM, LBPRC or MiLB (A+/AA) for this player; MiLB/ABL shown as context only",
        ],
    }
    (RAW / "disla_aggregate.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    print(json.dumps({k: {kk: (round(vv, 3) if isinstance(vv, float) else vv) for kk, vv in v.items()} for k, v in lines.items()}, indent=1))
    print("sit", {k: (v["pa"], round(v["ops"], 3) if v["ops"] is not None else None) for k, v in situ.items()})
    print("disc", discipline)
    print("spray n", len(spray), "pas", len(pas), "pitches", len(pitches), "spring savant", len(spring), spring_pt)


if __name__ == "__main__":
    main()
