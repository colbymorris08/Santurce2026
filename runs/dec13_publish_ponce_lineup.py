#!/usr/bin/env python3
"""Publish Dec 13 2026 SAN @ PON official lineups, advance, and spray positioning.

SAN: Cangrejeros 2026-12-13 Schedule PDF (Lineup vs Ponce 12-13-26).
     PDF prints 1-9 + SP Dereck Rodriguez. Bench/pen are the last published
     SAN game-day pool (Dec 10) minus today's starters / SP.
PON: Official lineup card 12/13/2026 (SP Kai Yokogawa L #43).

Fills missing advance from cached 2026-27 LBPRC Trackman first, then StatsAPI
LBPRC. Live Trackman was unreachable. Never invents pitch types or spray.
Does not touch runs/ponce_*.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fill_positioning_from_spray as fp  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
REPORT = ROOT / "runs" / "dec13_publish_ponce_lineup_report.json"
CACHE = DATA / "trackman" / "san_pen_dec10_cache"

SAN_LINEUP = [
    (691907, "6"),
    (-365874407, "4"),
    (691002, "3"),
    (640459, "2"),
    (592656, "9"),
    (641943, "7"),
    (681023, "DH"),
    (829166, "5"),
    (623205, "8"),
]
SAN_SP = 605446
SAN_PEN = [
    572363, 688965, 553968, 531565, 803596, 800514, -286366361,
    572383, 681154, 684841, 815048, 543071, 681896,
]
SAN_BENCH = [643418, 605346, 543877, -108026908, 518542, 571685, 641561]

PON_LINEUP = [
    (702501, "8"),
    (689456, "3"),
    (571448, "5"),
    (701360, "DH"),
    (681868, "9"),
    (700083, "7"),
    (621044, "4"),
    (686766, "2"),
    (686958, "6"),
]
PON_SP = -173172553
PON_BENCH = [703804, 676560, 689748, 702596, 703638, 664757, 695467, 667576]
PON_PEN = [
    687817, 678013, -886598351, 676435, -539643335, 806586,
    806713, -560516092, 656389, 592222, -346674215, 801018,
]

SAN_NAMES = [
    "Tsung Che Cheng", "Edwin Arroyo", "Yohandy Morales", "Brian Navarreto",
    "Henry Ramos", "Joshua Palacios", "Brian Rey", "Yamvier Carrero",
    "Andrew Velazquez",
]
SAN_CARD_NAMES = [
    "Tsung Che Cheng", "Edwin Arroyo", "Yohandy Morales", "Brian Navaretto",
    "Henry Ramos", "Joshua Palacios", "Brian Rey", "Yamvier Carrero",
    "Andrew Velazquez",
]
SAN_BENCH_NAMES = [
    "Shed Long", "Jack Lopez", "Christian Vazquez", "Juan Cruz",
    "Juan Centeno", "Anthony Garcia", "Johneswy Fargas",
]
PON_NAMES = [
    "Eli Serrano", "Austin Murr", "Nolan Arenado", "Chris Arroyo",
    "Ezequiel Pagan", "John Bay", "Jesmuel Valentin", "William Simoneit",
    "Jose Torres",
]
PON_BENCH_NAMES = [
    "Romeo Sanabria", "Hemmanuel Rosario", "Jose Rivera", "Yeniel Laboy",
    "Jankel Ortiz", "Aldemar Burgos", "Juan Montero", "Kevin Santa",
]
SAN_ALL = SAN_NAMES + SAN_BENCH_NAMES
PON_ALL = PON_NAMES + PON_BENCH_NAMES

JERSEY_OVERRIDES = {
    605446: "57", 641943: "31", 640459: "66", 829166: "28", -365874407: "18",
    691907: "58", 691002: "81", 623205: "6", 592656: "19", 681023: "13",
    643418: "8", 605346: "5", 543877: "0", -108026908: "80", 518542: "33",
    571685: "44", 641561: "16",
    -173172553: "43", 702501: "51", 689456: "55", 571448: "28", 701360: "10",
    681868: "25", 700083: "44", 621044: "0", 686766: "33", 686958: "0",
    703804: "38", 676560: "31", 689748: "9", 702596: "5", 703638: "13",
    664757: "16", 695467: "8", 667576: "3",
    592222: "50", 687817: "63", 678013: "45", -886598351: "65", 676435: "35",
    -539643335: "57", 806586: "53", 806713: "40", -560516092: "60",
    656389: "70", -346674215: "29", 801018: "47",
}

SAN_STAFF = [
    ("Dereck Rodriguez", 605446, "rodriguez_dereck", "R"),
    ("Bryan Escanio", 572363, "bryan_escanio", "R"),
    ("Francisco Mateo", 688965, "francisco_mateo", "R"),
    ("Endrys Briceno", 553968, "endrys_briceno", "R"),
    ("Miguel Mejia", 531565, "miguel_mejia", "R"),
    ("Rafael Sanchez", 803596, "rafael_sanchez", "R"),
    ("Carlos Espinosa", 800514, "carlos_espinosa", "R"),
    ("Michael Martinez", -286366361, "michael_martinez", "R"),
    ("Brian Moran", 572383, "brian_moran", "L"),
    ("Keylan Killgore", 681154, "keylan_killgore", "L"),
    ("Ryan Munoz", 684841, "ryan_munoz", "L"),
    ("Josh Trentadue", 815048, "josh_trentadue", "L"),
    ("Luis Leroy Cruz", 543071, "luis_leroy_cruz", "L"),
]

CODE = {
    "FourSeam": "FF", "Fastball": "FF", "Sinker": "SI", "TwoSeam": "SI",
    "Cutter": "FC", "Slider": "SL", "Sweeper": "ST", "Curveball": "CU",
    "KnuckleCurve": "KC", "Changeup": "CH", "Splitter": "FS", "Knuckleball": "KN",
}
LABEL = {
    "FF": "4-Seam", "SI": "Sinker", "FC": "Cutter", "SL": "Slider", "ST": "Sweeper",
    "CU": "Curveball", "KC": "Curveball", "CH": "Changeup", "FS": "Splitter", "KN": "Knuckleball",
}
SWING_TM = {"StrikeSwinging", "FoulBallNotFieldable", "FoulBallFieldable", "InPlay", "FoulTip"}
WHIFF_TM = {"StrikeSwinging", "FoulTip"}
SWING_SA = {
    "Swinging Strike", "Foul", "Foul Tip", "Foul Bunt", "Missed Bunt",
    "In play, out(s)", "In play, no out", "In play, run(s)",
}
WHIFF_SA = {"Swinging Strike", "Foul Tip", "Missed Bunt"}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_TOP_FT = 3.5
SZ_BOT_FT = 1.5
WOBA_W = {"bb": 0.690, "hbp": 0.722, "1b": 0.888, "2b": 1.271, "3b": 1.616, "hr": 2.101}


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    else:
        path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def get_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "Santurce2026"})
    with urllib.request.urlopen(req, timeout=40) as resp:
        return json.loads(resp.read().decode())


def kcode(pt):
    if not pt or pt in ("Undefined", "Other", "Auto", "Unknown"):
        return None
    return CODE.get(pt, pt)


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def pct(n, d):
    return round(100.0 * n / d, 1) if d else None


def mix_list(cnt: Counter) -> list[dict]:
    tot = sum(cnt.values())
    if not tot:
        return []
    return [{"type": c, "pitches": n, "usage": round(100.0 * n / tot, 1)} for c, n in cnt.most_common()]


def batter_hands() -> dict[str, str]:
    bats = {}
    for h in load("advance_opposing_hitters.json").get("hitters") or []:
        b = str(h.get("bats") or "").upper()[:1]
        if b in ("L", "R", "S") and h.get("name"):
            bats[h["name"]] = b
            parts = h["name"].split()
            if len(parts) >= 2:
                bats[f"{parts[-1]}, {' '.join(parts[:-1])}"] = b
    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        b = str(p.get("bats") or "").upper()[:1]
        if b in ("L", "R", "S") and p.get("name"):
            bats.setdefault(p["name"], b)
            parts = p["name"].split()
            if len(parts) >= 2:
                bats.setdefault(f"{parts[-1]}, {' '.join(parts[:-1])}", b)
    return bats


def merge_tm_stats(rows: list[dict]) -> list[dict]:
    buckets: dict[str, list[dict]] = defaultdict(list)
    for x in rows or []:
        c = kcode(x.get("pitchType"))
        if c:
            buckets[c].append(x)
    tot = sum(int(r.get("pitches") or 0) for grp in buckets.values() for r in grp)
    out = []
    for code, grp in sorted(buckets.items(), key=lambda kv: -sum(int(r.get("pitches") or 0) for r in kv[1])):
        n = sum(int(r.get("pitches") or 0) for r in grp)
        if n <= 0:
            continue

        def wavg(key):
            pairs = [(int(r.get("pitches") or 0), r[key]) for r in grp if r.get(key) is not None]
            den = sum(p for p, _ in pairs)
            return sum(p * float(v) for p, v in pairs) / den if den else None

        velo, spin, ivb, hb, whiff = (
            wavg("velocity"), wavg("spinRate"), wavg("inducedVerticalBreak"),
            wavg("horizontalBreak"), wavg("whiffPercent"),
        )
        out.append({
            "type": code,
            "name": LABEL.get(code, code),
            "pitches": n,
            "usage": round(100.0 * n / tot, 1) if tot else None,
            "velo": round(velo, 1) if velo is not None else None,
            "spin": round(spin) if spin is not None else None,
            "ivb": round(ivb, 2) if ivb is not None else None,
            "hb_pitcher": round(hb, 2) if hb is not None else None,
            "hb_hitter": round(-hb, 2) if hb is not None else None,
            "whiff": round(whiff, 1) if whiff is not None else None,
        })
    return out


def heat_from_tm(rows: list[dict]) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        if r.get("x_in") is None or r.get("y_in") is None:
            continue
        px = -(float(r["x_in"]) / 12.0)
        pz = float(r["y_in"]) / 12.0
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        idx = (4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)) * 5 + binof(max(px, X_EDGES[0]), X_EDGES)
        located += 1
        call = r.get("pitchCall") or ""
        if call in SWING_TM:
            g["swings"][idx] += 1
        if call in WHIFF_TM:
            g["whiffs"][idx] += 1
        if call == "InPlay":
            g["ab"][idx] += 1
    g["located"] = located
    return g


def count_mix_from_rows(rows: list[dict]) -> dict:
    overall, c00, c2k = Counter(), Counter(), Counter()
    for r in rows:
        code = kcode(r.get("pitchType"))
        if not code:
            continue
        overall[code] += 1
        cnt = str(r.get("count") or "")
        if cnt == "0-0":
            c00[code] += 1
        if cnt.endswith("-2"):
            c2k[code] += 1
    return {"overall": mix_list(overall), "0-0": mix_list(c00), "2_strikes": mix_list(c2k)}


def san_cache_rows(slug: str) -> list[dict]:
    path = CACHE / f"pbp_{slug}.json"
    if not path.exists():
        return []
    rows = json.loads(path.read_text()).get("rows") or []
    san = [
        r for r in rows
        if "Santurce" in str(r.get("pitcher_team") or "") or "Cangrejeros" in str(r.get("pitcher_team") or "")
    ]
    return san or rows


def san_cache_agg(slug: str) -> dict:
    path = CACHE / f"agg_{slug}.json"
    if not path.exists():
        return {}
    doc = json.loads(path.read_text())
    hands = (doc.get("teams") or {}).get("Cangrejeros de Santurce") or {}
    return hands


def classify_sa(event_type: str | None) -> dict:
    ev = str(event_type or "").lower()
    out = {
        "is_pa": bool(ev), "is_ab": False, "h": 0, "1b": 0, "2b": 0, "3b": 0,
        "hr": 0, "tb": 0, "bb": 0, "hbp": 0, "sf": 0, "so": 0,
    }
    if not ev:
        return out
    if ev in ("walk", "intent_walk"):
        out["bb"] = 1
        return out
    if ev == "hit_by_pitch":
        out["hbp"] = 1
        return out
    if ev in ("sac_fly", "sac_fly_double_play"):
        out["sf"] = 1
        return out
    if ev in ("sac_bunt", "sac_bunt_double_play"):
        return out
    out["is_ab"] = True
    if ev == "single":
        out.update(h=1, **{"1b": 1, "tb": 1})
    elif ev == "double":
        out.update(h=1, **{"2b": 1, "tb": 2})
    elif ev == "triple":
        out.update(h=1, **{"3b": 1, "tb": 3})
    elif ev == "home_run":
        out.update(h=1, hr=1, tb=4)
    elif "strikeout" in ev:
        out["so"] = 1
    return out


def gameday_to_ft(cx, cy):
    return round(2.5 * (float(cx) - 125.42), 2), round(2.5 * (198.27 - float(cy)), 2)


def fill_carrero(report: dict) -> None:
    feed = get_json("https://statsapi.mlb.com/api/v1.1/game/872015/feed/live")
    plays = ((feed.get("liveData") or {}).get("plays") or {}).get("allPlays") or []
    mine = [p for p in plays if ((p.get("matchup") or {}).get("batter") or {}).get("id") == 829166]
    if not mine:
        raise SystemExit("Carrero PBP missing from StatsAPI game 872015")
    pitches = []
    spray = []
    term_events = []
    for play in mine:
        mu = play.get("matchup") or {}
        p_throws = ((mu.get("pitchHand") or {}).get("code") or "R")[:1]
        start_bases = set()
        for rn in play.get("runners") or []:
            start = (rn.get("movement") or {}).get("start")
            if start:
                start_bases.add(start)
        is_risp = bool(start_bases & {"2B", "3B"})
        ev_type = ((play.get("result") or {}).get("eventType"))
        ev_info = classify_sa(ev_type)
        term_events.append(ev_info)
        pev = [e for e in (play.get("playEvents") or []) if e.get("isPitch")]
        seen_pn = set()
        unique = []
        for e in pev:
            pn = e.get("pitchNumber")
            if pn in seen_pn:
                continue
            seen_pn.add(pn)
            unique.append(e)
        desc_blob = str((play.get("result") or {}).get("description") or "").lower()
        traj = None
        for e in reversed(unique):
            if (e.get("hitData") or {}).get("trajectory"):
                traj = (e.get("hitData") or {}).get("trajectory")
                break
        is_gb = (traj == "ground_ball") or ("ground" in desc_blob)
        for i, e in enumerate(unique):
            details = e.get("details") or {}
            desc = details.get("description") or ""
            pitches.append({
                "swung": desc in SWING_SA or desc.startswith("In play"),
                "whiff": desc in WHIFF_SA,
                "is_bip": bool(details.get("isInPlay")),
                "is_gb": is_gb and bool(details.get("isInPlay")),
            })
        hd = None
        for e in reversed(unique):
            if (e.get("hitData") or {}).get("coordinates"):
                hd = e.get("hitData")
                break
        coords = (hd or {}).get("coordinates") or {}
        if coords.get("coordX") is not None and coords.get("coordY") is not None:
            xf, yf = gameday_to_ft(coords["coordX"], coords["coordY"])
            code = {"single": "1B", "double": "2B", "triple": "3B", "home_run": "HR"}.get(
                str(ev_type or "").lower(), "OUT"
            )
            spray.append({
                "x_ft": xf, "y_ft": yf, "hit": code,
                "event": (play.get("result") or {}).get("event") or code,
                "coord": "mlb_gameday_feet",
                "source": "statsapi_lbprc_2026",
                "season": "LBPRC 2026-27",
                "game_date": "2026-12-10",
                "game_date_sort": "2026-12-10",
                "risp": is_risp,
                "two_strikes": False,
                "pitcher_hand": p_throws,
                "trajectory": traj,
            })

    pa_n = len(term_events)
    ab_n = sum(1 for e in term_events if e["is_ab"])
    h_n = sum(e["h"] for e in term_events)
    bb_n = sum(e["bb"] for e in term_events)
    hbp_n = sum(e["hbp"] for e in term_events)
    sf_n = sum(e["sf"] for e in term_events)
    so_n = sum(e["so"] for e in term_events)
    tb_n = sum(e["tb"] for e in term_events)
    s1 = sum(e["1b"] for e in term_events)
    obp_den = ab_n + bb_n + hbp_n + sf_n
    obp = (h_n + bb_n + hbp_n) / obp_den if obp_den else None
    slg = tb_n / ab_n if ab_n else None
    ops = round(obp + slg, 3) if obp is not None and slg is not None else None
    woba = round(
        (WOBA_W["bb"] * bb_n + WOBA_W["hbp"] * hbp_n + WOBA_W["1b"] * s1) / obp_den, 3
    ) if obp_den else None
    sw = sum(1 for p in pitches if p["swung"])
    wh = sum(1 for p in pitches if p["whiff"])
    bip = [p for p in pitches if p["is_bip"]]
    src = "StatsAPI LBPRC 2026-27 PBP game 872015 (2026-12-10); pitch types not in feed"
    overall = {
        "pitches": len(pitches),
        "pa": pa_n,
        "ab": ab_n,
        "h": h_n,
        "ops": ops,
        "avg": round(h_n / ab_n, 3) if ab_n else None,
        "obp": round(obp, 3) if obp is not None else None,
        "slg": round(slg, 3) if slg is not None else None,
        "whiff_pct": pct(wh, sw),
        "swing_pct": pct(sw, len(pitches)),
        "gb": sum(1 for p in bip if p["is_gb"]),
        "bip": len(bip),
        "gb_pct": pct(sum(1 for p in bip if p["is_gb"]), len(bip)),
        "tb": tb_n,
        "bb": bb_n,
        "hbp": hbp_n,
        "sf": sf_n,
        "so": so_n,
        "swings": sw,
        "whiffs": wh,
        "games": 1,
        "singles": s1,
        "doubles": 0,
        "triples": 0,
        "hr": 0,
        "woba": woba,
        "source": src,
    }
    season = get_json(
        "https://statsapi.mlb.com/api/v1/people/829166/stats?stats=season&group=hitting&season=2026&sportId=17"
    )
    st = {}
    for s in season.get("stats") or []:
        if s.get("splits"):
            st = s["splits"][0].get("stat") or {}
            break
    winter = {
        "team": "SAN",
        "team_name": "Cangrejeros de Santurce",
        "season": "2026-27 LBPRC",
        "league": "LBPRC",
        "level": "LBPRC",
        "pa": st.get("plateAppearances"),
        "ab": st.get("atBats"),
        "h": st.get("hits"),
        "doubles": st.get("doubles"),
        "triples": st.get("triples"),
        "hr": st.get("homeRuns"),
        "bb": st.get("baseOnBalls"),
        "so": st.get("strikeOuts"),
        "hbp": st.get("hitByPitch"),
        "ba": st.get("avg"),
        "obp": st.get("obp"),
        "slg": st.get("slg"),
        "ops": st.get("ops"),
        "source": "MLB StatsAPI sportId=17 season 2026",
    }

    adv = load("advance_opposing_hitters.json")
    h = next(
        x for x in adv["hitters"]
        if x.get("mlb_id") == 829166 or x.get("name") in ("Yamvier Carrier", "Yamvier Carrero")
    )
    h["name"] = "Yamvier Carrero"
    h["mlb_id"] = 829166
    h["bats"] = "R"
    h["overall"] = overall
    h["spray_points"] = spray
    h["spray_splits"] = {
        "all": len(spray),
        "risp": sum(1 for p in spray if p.get("risp")),
        "non_risp": sum(1 for p in spray if not p.get("risp")),
    }
    h["by_pitch_type"] = []
    h["vs_r_by_pitch_type"] = []
    h["vs_l_by_pitch_type"] = []
    h["window_used"] = src
    h["source"] = src
    h["lbprc_line"] = winter
    h["winter_line"] = winter
    dump("advance_opposing_hitters.json", adv, compact=True)

    spray_doc = load("pregame_spray_charts.json")
    syn = spray_doc.setdefault("synergy", [])
    entry = next(
        (e for e in syn if e.get("name") in ("Yamvier Carrero", "Yamvier Carrier") and e.get("team") == "SAN"),
        None,
    )
    if entry is None:
        entry = {"name": "Yamvier Carrero", "team": "SAN", "mlb_id": 829166}
        syn.append(entry)
    entry["name"] = "Yamvier Carrero"
    entry["points"] = spray
    entry["source"] = src
    entry["updated"] = NOW
    dump("pregame_spray_charts.json", spray_doc, compact=False)

    report["filled"].append({
        "player": "Yamvier Carrero",
        "team": "SAN",
        "source": src + "; no 2026-27 Trackman batter cache; Savant 2026 returned 0 rows",
        "pa": pa_n,
        "pitches": len(pitches),
        "spray_n": len(spray),
        "note": "Pitch-type tables left empty because StatsAPI LBPRC feed has no pitch types.",
    })


def upsert_pitcher_files(name: str, team: str, pid: int, rec: dict) -> None:
    adv = load("advance_opposing_pitchers.json")
    hit = next((p for p in adv["pitchers"] if p.get("name") == name and p.get("team") == team), None)
    if hit is None:
        hit = {"name": name, "team": team, "mlb_id": pid, "player_id": pid}
        adv["pitchers"].append(hit)
    hit.update(rec)
    adv["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv, compact=False)

    arsen = load("pregame_pitcher_arsenals.json")
    ar = next((p for p in arsen.get("pitchers") or [] if p.get("name") == name and p.get("team") == team), None)
    if ar is None:
        ar = {"name": name, "team": team, "player_id": pid, "mlb_id": pid, "view": "pitcher"}
        arsen.setdefault("pitchers", []).append(ar)
    for k in ("throws", "pitches", "arsenal", "platoon", "count_mix", "source"):
        if k in rec and rec[k] not in (None, {}, []):
            ar[k] = rec[k]
    dump("pregame_pitcher_arsenals.json", arsen, compact=True)


def fill_heatmap(pid: int, name: str, team: str, rows: list[dict], bats: dict[str, str], window: str) -> bool:
    hm = load("advance_heatmaps.json")
    key = str(pid)
    existing = (hm.get("pitchers") or {}).get(key) or {}
    if existing.get("located"):
        return False
    r_rows, l_rows = [], []
    for r in rows:
        bh = bats.get(r.get("batter") or "")
        if bh == "S":
            # Switch: Trackman cache has no stand; keep out of L/R grids rather than guess.
            continue
        if bh == "R":
            r_rows.append(r)
        elif bh == "L":
            l_rows.append(r)
    gr, gl = heat_from_tm(r_rows), heat_from_tm(l_rows)
    located = heat_from_tm(rows)["located"]
    if not located:
        return False
    hm.setdefault("pitchers", {})[key] = {
        "located": located,
        "vs_r": gr,
        "vs_l": gl,
        "name": name,
        "team": team,
        "mlb_id": pid,
        "player_id": pid,
        "window": "Trackman LBPRC 2026-27",
        "window_used": window,
        "raw": len(rows),
        "kept": located,
    }
    dump("advance_heatmaps.json", hm, compact=True)
    return True


def fill_san_staff(report: dict) -> None:
    bats = batter_hands()
    for name, pid, slug, throws in SAN_STAFF:
        adv = load("advance_opposing_pitchers.json")
        hit = next((p for p in adv["pitchers"] if p.get("name") == name and p.get("team") == "SAN"), None)
        if hit is None:
            report["already_present"].append(f"{name} missing from advance pitchers")
            continue
        hands = san_cache_agg(slug)
        rows = san_cache_rows(slug)
        changed = []
        if not hit.get("throws"):
            hit["throws"] = throws
            changed.append("throws")
        tm_l = merge_tm_stats(hands.get("Left") or [])
        tm_r = merge_tm_stats(hands.get("Right") or [])
        tm_both = merge_tm_stats((hands.get("Left") or []) + (hands.get("Right") or []))
        n_both = sum(x["pitches"] for x in tm_both) or len(rows)
        src = f"Trackman LBPRC 2026-27 cached pitcherAggregated/PBP ({n_both} pitches)"
        if not hit.get("arsenal") and tm_both:
            by_l = {x["type"]: x for x in tm_l}
            by_r = {x["type"]: x for x in tm_r}
            arsenal = []
            for t in tm_both:
                e = dict(t)
                e["usage_l"] = by_l[t["type"]]["usage"] if t["type"] in by_l else 0.0
                e["pitches_l"] = by_l[t["type"]]["pitches"] if t["type"] in by_l else 0
                e["usage_r"] = by_r[t["type"]]["usage"] if t["type"] in by_r else 0.0
                e["pitches_r"] = by_r[t["type"]]["pitches"] if t["type"] in by_r else 0
                arsenal.append(e)
            hit["arsenal"] = arsenal
            changed.append("arsenal")
        if not (hit.get("platoon") or {}).get("vs_LHB") and tm_l:
            hit.setdefault("platoon", {})["vs_LHB"] = [
                {"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_l
            ]
            changed.append("platoon_L")
        if not (hit.get("platoon") or {}).get("vs_RHB") and tm_r:
            hit.setdefault("platoon", {})["vs_RHB"] = [
                {"type": x["type"], "pitches": x["pitches"], "usage": x["usage"]} for x in tm_r
            ]
            changed.append("platoon_R")
        if not (hit.get("count_mix") or {}).get("overall") and rows:
            hit["count_mix"] = count_mix_from_rows(rows)
            hit["usage_by_count"] = hit["count_mix"]
            changed.append("count_mix")
        if not hit.get("pitches") and n_both:
            hit["pitches"] = n_both
            changed.append("pitches")
        if changed:
            if str(hit.get("note") or "").startswith("Official active roster stub"):
                hit["note"] = (
                    "Missing fields filled from cached 2026-27 LBPRC Trackman. "
                    "Existing arsenal retained when already present."
                )
            hit["source"] = hit.get("source") or src
            hit["window_used"] = hit.get("window_used") or src
            upsert_pitcher_files(name, "SAN", pid, {
                k: hit.get(k) for k in (
                    "throws", "pitches", "arsenal", "platoon", "count_mix",
                    "usage_by_count", "source", "window_used", "note",
                )
            })
        heat_added = False
        if rows:
            heat_added = fill_heatmap(pid, name, "SAN", rows, bats, src)
        if changed or heat_added:
            report["filled"].append({
                "player": name,
                "team": "SAN",
                "source": src,
                "fields": changed + (["heatmap"] if heat_added else []),
                "pitches": hit.get("pitches"),
                "pbp": len(rows),
            })
        else:
            report["already_present"].append(f"{name} advance already populated")

    # Dereck count_mix from cached player-session PBP if still empty.
    adv = load("advance_opposing_pitchers.json")
    hit = next(p for p in adv["pitchers"] if p.get("name") == "Dereck Rodriguez" and p.get("team") == "SAN")
    if not (hit.get("count_mix") or {}).get("overall"):
        rows = []
        for path in sorted((DATA / "trackman/raw/pbp_dereck").glob("*.json")):
            doc = json.loads(path.read_text())
            if (doc.get("player") or {}).get("name") != "Rodriguez, Dereck":
                continue
            body = ((doc.get("generate") or {}).get("body") or {})
            merged = {}
            for block in body.get("chartData") or []:
                if isinstance(block, dict):
                    merged.update(block)
            stats = ((merged.get("pitcherSingleSessionPitchByPitchStatsChartData") or {}).get("pitchByPitchStats") or [])
            loc = {}
            for ds in ((merged.get("pitcherSingleSessionPitchLocationChartData") or {}).get("datasets") or []):
                for pt in ds.get("points") or []:
                    if pt.get("pitchOfGame") is not None:
                        loc[int(pt["pitchOfGame"])] = pt
            gdate = ((doc.get("session") or {}).get("gameDate") or "")[:10]
            for r in stats:
                row = dict(r)
                pog = r.get("pitchOfGame")
                if pog is not None and int(pog) in loc:
                    row["x_in"] = loc[int(pog)].get("x")
                    row["y_in"] = loc[int(pog)].get("y")
                row["gameDate"] = gdate
                rows.append(row)
        if rows:
            hit["count_mix"] = count_mix_from_rows(rows)
            hit["usage_by_count"] = hit["count_mix"]
            if not hit.get("pitches"):
                hit["pitches"] = len(rows)
            if not hit.get("throws"):
                hit["throws"] = "R"
            hit["note"] = "Existing advance-packet arsenal retained; missing count/throws filled from cached Trackman LBPRC 2026-27."
            hit["source"] = hit.get("source") or f"Trackman LBPRC 2026-27 cached PBP ({len(rows)} pitches)"
            upsert_pitcher_files("Dereck Rodriguez", "SAN", 605446, {
                "throws": hit.get("throws"),
                "pitches": hit.get("pitches"),
                "count_mix": hit.get("count_mix"),
                "usage_by_count": hit.get("usage_by_count"),
                "source": hit.get("source"),
                "note": hit.get("note"),
            })
            report["filled"].append({
                "player": "Dereck Rodriguez",
                "team": "SAN",
                "source": hit["source"],
                "fields": ["count_mix", "pitches", "throws"],
                "pitches": hit.get("pitches"),
            })


def fill_cerda(report: dict) -> None:
    season = get_json(
        "https://statsapi.mlb.com/api/v1/people/693702/stats?stats=season&group=pitching&season=2026&sportId=17"
    )
    splits = []
    for s in season.get("stats") or []:
        splits.extend(s.get("splits") or [])
    st = (splits[0].get("stat") if splits else {}) or {}
    rec = {
        "throws": "R",
        "pitches": int(st.get("numberOfPitches") or 0),
        "winter_line": {
            "team": "PON",
            "season": "2026-27 LBPRC",
            "ip": st.get("inningsPitched"),
            "era": st.get("era"),
            "k": st.get("strikeOuts"),
            "bb": st.get("baseOnBalls"),
            "h": st.get("hits"),
            "whip": st.get("whip"),
            "g": st.get("gamesPlayed"),
            "bf": st.get("battersFaced"),
            "source": "MLB StatsAPI sportId=17 season 2026",
        },
        "note": (
            "No cached 2026-27 Trackman pitcher file for Junior Cerda; live Trackman unreachable. "
            "Overall LBPRC line filled from StatsAPI. Pitch types/arsenals left blank because "
            "the StatsAPI feed has no pitch types and Savant 2026 returned 0 rows."
        ),
        "source": "MLB StatsAPI LBPRC 2026-27",
    }
    upsert_pitcher_files("Junior Cerda", "PON", -886598351, rec)
    report["filled"].append({
        "player": "Junior Cerda",
        "team": "PON",
        "source": "MLB StatsAPI LBPRC 2026-27 (no Trackman cache; Savant 2026 empty)",
        "pitches": rec["pitches"],
        "ip": st.get("inningsPitched"),
        "note": rec["note"],
    })


def reorder_hitters() -> None:
    adv = load("advance_opposing_hitters.json")
    for h in adv.get("hitters") or []:
        if h.get("team") == "SAN" and h.get("name") == "Yamvier Carrier":
            h["name"] = "Yamvier Carrero"

    def reorder(team, names):
        rank = {nm: i for i, nm in enumerate(names)}
        group = [h for h in adv["hitters"] if h.get("team") == team]
        other = [h for h in adv["hitters"] if h.get("team") != team]
        group.sort(key=lambda h: (rank.get(h.get("name"), 999), h.get("name") or ""))
        adv["hitters"] = other + group

    reorder("PON", PON_ALL)
    reorder("SAN", SAN_ALL)
    adv["updated"] = NOW
    dump("advance_opposing_hitters.json", adv, compact=True)


def pos_cells(name: str, team: str, pts: list[dict], bats: str | None):
    of_map, inf_map = {}, {}
    if not pts:
        for hand in ("L", "R"):
            for count in fp.OF_COUNTS:
                for pos in fp.OF_POS:
                    of_map[fp.of_key(team, name, pos, count, hand)] = "STRAIGHT"
            for pos in fp.INF_POS:
                for sit in fp.INF_SITS:
                    code = "H" if (sit == "DP" and pos == "3B") else "BAG" if (sit == "DP" and pos == "1B") else "N"
                    inf_map[fp.inf_key(team, name, pos, sit, hand)] = code
        return of_map, inf_map
    bats_eff = bats if bats in ("R", "L", "S") else "R"
    for hand in ("L", "R"):
        bh = ("L" if hand == "R" else "R") if bats_eff == "S" else bats_eff
        for count in fp.OF_COUNTS:
            two_k = count == "2K"
            op = fp.filter_pts(pts, hand=hand, two_k=two_k, y_min=140)
            if len(op) < fp.MIN_OF:
                op = fp.filter_pts(pts, hand=hand, y_min=140)
            codes = fp.of_codes(op, bh)
            for pos in fp.OF_POS:
                of_map[fp.of_key(team, name, pos, count, hand)] = codes[pos]
        empty = fp.filter_pts(pts, hand=hand, risp=False, y_min=40, y_max=210)
        risp = fp.filter_pts(pts, hand=hand, risp=True, y_min=40, y_max=210)
        dp = fp.filter_pts(pts, hand=hand, y_min=40, y_max=210, dp_only=True)
        allp = fp.filter_pts(pts, hand=hand, y_min=40, y_max=210)
        eu = empty if len(empty) >= fp.MIN_INF else allp
        ru = risp if len(risp) >= fp.MIN_INF else (dp if len(dp) >= fp.MIN_INF else allp)
        for pos in fp.INF_POS:
            for sit in fp.INF_SITS:
                use = eu if sit == "EMPTY" else ru
                inf_map[fp.inf_key(team, name, pos, sit, hand)] = fp.inf_code_for(use, pos, sit, bh, dp) or "N"
    return of_map, inf_map


def update_positioning(report: dict) -> dict:
    pos = load("positioning_v2.json")
    adv_list = load("advance_opposing_hitters.json")["hitters"]
    adv = {(h["team"], h["name"]): h for h in adv_list}
    spray_doc = load("pregame_spray_charts.json")

    def spray_pts(name: str) -> list[dict]:
        aliases = {name}
        if name in ("Brian Navarreto", "Brian Navaretto"):
            aliases.update({"Brian Navarreto", "Brian Navaretto"})
        if name in ("Yamvier Carrero", "Yamvier Carrier"):
            aliases.update({"Yamvier Carrero", "Yamvier Carrier"})
        for e in spray_doc.get("synergy") or []:
            if e.get("name") in aliases and e.get("points"):
                return e.get("points") or []
        for alias in aliases:
            pts = (spray_doc.get(alias) or {}).get("points") or []
            if pts:
                return pts
        return []

    golden = set()
    if (pos.get("meta") or {}).get("golden_locked"):
        for nm in (pos.get("meta") or {}).get("golden_names") or []:
            golden.add(fp.norm_name(nm))

    summary = []
    jobs = [("SAN", nm) for nm in SAN_ALL] + [("PON", nm) for nm in PON_ALL]
    # Card spelling aliases used by positioning lineup names.
    jobs.append(("SAN", "Brian Navaretto"))
    jobs.append(("SAN", "Yamvier Carrier"))
    copied_of, copied_inf = {}, {}
    for team, nm in jobs:
        key = f"{team}|{fp.norm_name(nm)}"
        lookup = nm
        if nm == "Brian Navaretto":
            lookup = "Brian Navarreto"
        if nm == "Yamvier Carrier":
            lookup = "Yamvier Carrero"
        h = adv.get((team, lookup)) or adv.get((team, nm)) or {}
        pts = h.get("spray_points") or spray_pts(nm)
        bats = h.get("bats") or pos.get("hands", {}).get(key)
        of_map, inf_map = pos_cells(nm, team, pts, bats)
        preserve = fp.norm_name(nm) in golden
        if preserve:
            for k, v in of_map.items():
                pos["of"].setdefault(k, v)
            for k, v in inf_map.items():
                pos["inf"].setdefault(k, v)
            # Keep published golden cells from current store / game-day copy.
            for k, v in pos["of"].items():
                if k.startswith(f"{team}|{fp.norm_name(nm)}|"):
                    copied_of[k] = v
            for k, v in pos["inf"].items():
                if k.startswith(f"{team}|{fp.norm_name(nm)}|"):
                    copied_inf[k] = v
        else:
            pos["of"].update(of_map)
            pos["inf"].update(inf_map)
            copied_of.update(of_map)
            copied_inf.update(inf_map)
        if bats:
            pos.setdefault("hands", {})[key] = bats
        summary.append({
            "name": nm, "team": team, "bats": bats, "spray": len(pts),
            "preserved_golden": preserve,
            "non_straight_of": sum(1 for v in of_map.values() if v != "STRAIGHT"),
        })

    pad = lambda names: names + [""] * max(0, 15 - len(names))
    pos.setdefault("lineups", {})["SAN"] = pad(SAN_CARD_NAMES + SAN_BENCH_NAMES[:6])
    pos["lineups"]["PON"] = pad(PON_NAMES + PON_BENCH_NAMES[:6])
    pos["updated"] = NOW
    pos.setdefault("meta", {})["dec13_publish"] = {
        "updated": NOW,
        "note": "Dec 13 SAN@PON official lineups; spray-derived INF/OF. Golden Arenado cells preserved.",
        "san_order": SAN_CARD_NAMES + SAN_BENCH_NAMES[:6],
        "pon_order": PON_NAMES + PON_BENCH_NAMES[:6],
    }
    dump("positioning_v2.json", pos)
    report["positioning"] = summary
    return {"of": copied_of, "inf": copied_inf, "hands": {
        f"{team}|{fp.norm_name(nm)}": (adv.get((team, nm)) or {}).get("bats")
        for team, nm in jobs if (adv.get((team, nm)) or {}).get("bats")
    }}


def publish_state(pos_copy: dict) -> None:
    d = load("game_day_state.json")
    s = d["strategy"]
    s["exhibition"] = False
    s.pop("home_team", None)
    s.pop("away_team", None)
    s["opponent"] = "PON"
    s["santurceHome"] = False
    s["updated"] = NOW
    s["teams"]["SAN"] = {
        "sp": SAN_SP,
        "pen": list(SAN_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in SAN_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in SAN_BENCH],
    }
    s["teams"]["PON"] = {
        "sp": PON_SP,
        "pen": list(PON_PEN),
        "lineup": [{"id": i, "pos": p} for i, p in PON_LINEUP],
        "bench": [{"id": i, "pos": ""} for i in PON_BENCH],
    }
    d["updated"] = NOW
    d["label"] = "2026-12-13 SAN @ PON"
    d["date_key"] = "2026-12-13"
    d["published_from"] = (
        "Cangrejeros de Santurce 2026-12-13 official Schedule PDF (SP Dereck Rodriguez) + "
        "Leones de Ponce 2026-12-13 official lineup card (SP Kai Yokogawa L #43). SAN away at Ponce."
    )
    d["note"] = (
        "Dec 13 SAN @ PON: SAN 1-9/SP Rodriguez from 12/13 PDF; PON Serrano–Torres, SP Yokogawa from official card. "
        "SAN bench/pen carried from last published SAN game-day pool because the PDF printed only 1-9 + SP. "
        "PON bench/pen from card PLAYERS AVAILABLE. Nolan Arenado starts 3B and stays on Hitter Advance Select All. "
        "Strategy order syncs Hitter Advance and INF/OF positioning."
    )
    jo = d.setdefault("jersey_overrides", {})
    for pid, num in JERSEY_OVERRIDES.items():
        jo[str(pid)] = num
    pos = d.setdefault("positioning", {})
    pos.setdefault("lineups", {})["SAN"] = SAN_CARD_NAMES + SAN_BENCH_NAMES[:6]
    pos["lineups"]["PON"] = PON_NAMES + PON_BENCH_NAMES[:6]
    pos.setdefault("of", {}).update(pos_copy.get("of") or {})
    pos.setdefault("inf", {}).update(pos_copy.get("inf") or {})
    pos.setdefault("hands", {}).update({k: v for k, v in (pos_copy.get("hands") or {}).items() if v})
    d["roster_sync"] = {
        **d.get("roster_sync", {}),
        "date": "2026-12-13",
        "source": "Dec 13 SAN PDF + official PON lineup card",
    }
    dump("game_day_state.json", d)

    ra = load("roster_change_alert.json")
    ra["updated"] = NOW
    ra["changed"] = True
    ra["message"] = (
        "Dec 13 SAN @ PON published — SAN Cheng–Velazquez, SP Dereck Rodriguez from 12/13 PDF. "
        "PON Serrano–Torres, SP Kai Yokogawa (#43); Arenado starts 3B."
    )
    ra["added"] = []
    ra["removed"] = []
    ra["action_needed"] = []
    dump("roster_change_alert.json", ra)

    pcs = load("pregame_card_stats.json")
    for p in pcs.get("players") or []:
        pid = p.get("id")
        if pid in JERSEY_OVERRIDES and p.get("team") in ("SAN", "PON"):
            p["jersey"] = JERSEY_OVERRIDES[pid]
    pcs["generated"] = NOW
    dump("pregame_card_stats.json", pcs, compact=False)


def bump_asset_v() -> str:
    text = PREGAME.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    PREGAME.write_text(text)
    return f"{old} -> {new}"


def patch_strategy_id_match() -> None:
    text = PREGAME.read_text()
    old = '''function playerStrategyId(p){
  if(!p) return 0;
  const direct = [p.mlb_id, p.player_id, p.id]
    .map(Number)
    .find(id => Number.isFinite(id) && id !== 0);
  if(direct) return direct;'''
    new = '''function playerStrategyId(p){
  if(!p) return 0;
  const roster = Number(p._roster_id);
  if(Number.isFinite(roster) && roster !== 0) return roster;
  const direct = [p.mlb_id, p.player_id, p.id]
    .map(Number)
    .find(id => Number.isFinite(id) && id !== 0);
  if(direct) return direct;'''
    if old not in text:
        if "const roster = Number(p._roster_id);" in text:
            return
        raise SystemExit("playerStrategyId block not found")
    PREGAME.write_text(text.replace(old, new, 1))


def main() -> None:
    report = {
        "updated": NOW,
        "filled": [],
        "already_present": [],
        "trackman_live": "unreachable; used on-disk 2026-27 Trackman caches",
    }
    fill_carrero(report)
    fill_san_staff(report)
    fill_cerda(report)
    reorder_hitters()
    pos_copy = update_positioning(report)
    publish_state(pos_copy)
    patch_strategy_id_match()
    report["ASSET_V"] = bump_asset_v()
    report["san_lineup"] = SAN_CARD_NAMES
    report["pon_lineup"] = PON_NAMES
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in ("filled", "already_present", "ASSET_V", "san_lineup", "pon_lineup")}, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
