#!/usr/bin/env python3
"""Fill Dominican exhibition hitters: pitch-type tables, SLG/whiff heat, spray.

Sources (nothing invented):
  - Baseball Savant / pybaseball Statcast pitch rows (2025-03-01 .. 2026-11-01)
  - MLB Stats API live game feeds when Statcast is empty (LIDOM / MiLB with plate/hit coords)

Writes:
  data/advance_opposing_hitters.json  (by_pitch_type*, spray_points, spray_splits, overall whiff/gb)
  data/advance_heatmaps.json          (hitters[mlb:<id>])
  data/pregame_card_stats.json        (hitter.gb / wh when Statcast gives them)
"""
from __future__ import annotations

import json
import math
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
CACHE = DATA / "_dom_cache"
CACHE.mkdir(parents=True, exist_ok=True)

UA = {"User-Agent": "SanturcePregame/1.0"}
STATCAST_START, STATCAST_END = "2025-03-01", "2026-11-01"

LABEL = {
    "FF": "Fastball", "FA": "Fastball", "SI": "Sinker", "FT": "Sinker", "FC": "Cutter",
    "SL": "Slider", "ST": "Sweeper", "SV": "Slurve", "CU": "Curveball", "KC": "Curveball",
    "CH": "Changeup", "FS": "Splitter", "FO": "Forkball", "KN": "Knuckleball",
    "EP": "Eephus", "SC": "Screwball", "CS": "Curveball",
}
SKIP_TYPES = {"IN", "PO", "AB", "UN", "NP", ""}

SWING = {
    "swinging_strike", "swinging_strike_blocked", "foul_tip", "foul",
    "hit_into_play", "foul_bunt", "missed_bunt", "bunt_foul_tip", "swinging_pitchout",
}
WHIFF = {
    "swinging_strike", "swinging_strike_blocked", "missed_bunt", "swinging_pitchout", "foul_tip",
}
TB = {"single": 1, "double": 2, "triple": 3, "home_run": 4}
HIT = {"single": "1B", "double": "2B", "triple": "3B", "home_run": "HR"}

X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=45) as r:
        return json.load(r)


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj, indent=None) -> None:
    if indent is None:
        text = json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
    else:
        text = json.dumps(obj, ensure_ascii=False, indent=indent) + "\n"
    (DATA / name).write_text(text)


def pct(n, d):
    if not d:
        return None
    return round(100.0 * n / d, 1)


def fnum(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    try:
        return float(x)
    except Exception:
        return None


def binof(v, edges):
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def field_zone(x: float, y: float) -> str:
    ang = math.degrees(math.atan2(x, y))
    depth = "Infield" if y < 140 else "Outfield"
    side = "Left" if ang < -15 else ("Right" if ang > 15 else "Center")
    return depth + side


def label_pt(code: str | None, name: str | None = None) -> str | None:
    c = (code or "").strip().upper()
    if c in SKIP_TYPES:
        return None
    if c in LABEL:
        return LABEL[c]
    n = (name or "").strip()
    if not n:
        return None
    low = n.lower()
    if "four" in low or n == "Fastball":
        return "Fastball"
    if "sink" in low or "two-seam" in low or "2-seam" in low:
        return "Sinker"
    if "cut" in low:
        return "Cutter"
    if "sweep" in low:
        return "Sweeper"
    if "slurve" in low:
        return "Slurve"
    if "slider" in low:
        return "Slider"
    if "curve" in low or "knuckle curve" in low:
        return "Curveball"
    if "change" in low:
        return "Changeup"
    if "split" in low:
        return "Splitter"
    if "fork" in low:
        return "Forkball"
    return n


def normalize_desc(d: str | None) -> str:
    if not d:
        return ""
    s = str(d).strip().lower().replace(" ", "_")
    # Stats API prose → Statcast-ish
    if "swinging_strike" in s or s == "swinging strike" or "swinging strike" in str(d).lower():
        if "blocked" in str(d).lower():
            return "swinging_strike_blocked"
        return "swinging_strike"
    if "foul tip" in str(d).lower() or s == "foul_tip":
        return "foul_tip"
    if s.startswith("foul") or "foul" == str(d).lower():
        return "foul"
    if "in_play" in s or "in play" in str(d).lower() or s == "hit_into_play":
        return "hit_into_play"
    if "missed_bunt" in s or "missed bunt" in str(d).lower():
        return "missed_bunt"
    if "called_strike" in s or "called strike" in str(d).lower():
        return "called_strike"
    if s == "ball" or str(d).lower() == "ball":
        return "ball"
    return s


def rows_from_statcast(pid: int) -> list[dict]:
    pq = CACHE / f"statcast_{pid}.parquet"
    csv_p = CACHE / f"statcast_{pid}.csv"
    df = None
    try:
        import pandas as pd
        if pq.exists():
            df = pd.read_parquet(pq)
        elif csv_p.exists():
            df = pd.read_csv(csv_p)
        else:
            from pybaseball import statcast_batter
            print(f"  Statcast pull {pid}…", flush=True)
            df = statcast_batter(STATCAST_START, STATCAST_END, pid)
            time.sleep(0.45)
            if df is not None and not df.empty:
                try:
                    df.to_parquet(pq)
                except Exception:
                    df.to_csv(csv_p, index=False)
    except Exception as e:
        print(f"  Statcast fail {pid}: {e}", flush=True)
        return []
    if df is None or getattr(df, "empty", True):
        return []
    if "game_type" in df.columns:
        df = df[df["game_type"].isin(["R", "F", "D", "L", "W", "C", "S"])]
    out = []
    for _, r in df.iterrows():
        desc = normalize_desc(r.get("description"))
        if desc.startswith("automatic"):
            continue
        pt = label_pt(str(r.get("pitch_type") or ""), str(r.get("pitch_name") or ""))
        if not pt:
            continue
        balls = r.get("balls")
        strikes = r.get("strikes")
        try:
            balls = int(balls) if balls == balls and balls is not None else None
            strikes = int(strikes) if strikes == strikes and strikes is not None else None
        except Exception:
            balls = strikes = None
        def occupied(v) -> bool:
            if v is None or v == "" or v is False:
                return False
            try:
                if isinstance(v, float) and math.isnan(v):
                    return False
            except Exception:
                pass
            return True

        out.append({
            "source": "statcast",
            "pitch_type": pt,
            "description": desc,
            "events": (str(r.get("events") or "").strip() or None),
            "p_throws": str(r.get("p_throws") or "").upper()[:1] or None,
            "balls": balls,
            "strikes": strikes,
            "plate_x": fnum(r.get("plate_x")),
            "plate_z": fnum(r.get("plate_z")),
            "sz_top": fnum(r.get("sz_top")),
            "sz_bot": fnum(r.get("sz_bot")),
            "bb_type": str(r.get("bb_type") or "") or None,
            "hc_x": fnum(r.get("hc_x")),
            "hc_y": fnum(r.get("hc_y")),
            "on_1b": occupied(r.get("on_1b")),
            "on_2b": occupied(r.get("on_2b")),
            "on_3b": occupied(r.get("on_3b")),
            "game_pk": r.get("game_pk"),
            "game_date": str(r.get("game_date") or "")[:10],
            "inning": r.get("inning"),
        })
    return out


def _pre_count(desc: str, balls_after, strikes_after, pitch_number) -> tuple[int | None, int | None]:
    if pitch_number == 1:
        return 0, 0
    if balls_after is None or strikes_after is None:
        return None, None
    b, s = int(balls_after), int(strikes_after)
    d = (desc or "").lower()
    if "ball" in d and "in play" not in d and "pitchout" not in d:
        return max(b - 1, 0), s
    if "in play" in d:
        return b, s
    if "foul" in d:
        return b, (2 if s == 2 else max(s - 1, 0))
    return b, max(s - 1, 0)


WINDOW_SPORTS = {
    "MLB": (1,),
    "AAA": (11, 1),
    "AA": (12, 11, 1),
    "A+": (13, 12, 1),
    "A": (14, 13, 1),
    "Rookie": (16, 14, 1),
    "LIDOM": (17,),
    "DSL": (17, 16),
}


def sports_for_hitter(h: dict) -> tuple[int, ...]:
    src = ((h.get("summer_line") or {}).get("src") or h.get("window_used") or "")
    for lab, sports in WINDOW_SPORTS.items():
        if src.upper().startswith(lab) or f"{lab} " in src.upper() or src.upper().startswith(lab):
            return sports
    # fallback broad but skip DSL/LIDOM unless unknown
    return (1, 11, 12, 13, 14, 16, 17)


def _extract_feed_rows(pid: int, pk: int, date: str, feed: dict) -> list[dict]:
    rows = []
    for play in (feed.get("liveData") or {}).get("plays", {}).get("allPlays") or []:
        m = play.get("matchup") or {}
        if (m.get("batter") or {}).get("id") != pid:
            continue
        hand = ((m.get("pitchHand") or {}).get("code") or "").upper()[:1] or None
        result = play.get("result") or {}
        ev_type = (result.get("eventType") or "").strip() or None
        about = play.get("about") or {}
        pitch_events = [x for x in (play.get("playEvents") or []) if x.get("isPitch")]
        max_pn = max((x.get("pitchNumber") or 0 for x in pitch_events), default=0)
        for e in pitch_events:
            details = e.get("details") or {}
            pdata = e.get("pitchData") or {}
            coords = pdata.get("coordinates") or {}
            cnt = e.get("count") or {}
            hd = e.get("hitData") or {}
            desc_raw = details.get("description") or ""
            desc = normalize_desc(desc_raw)
            pt = label_pt(
                (details.get("type") or {}).get("code"),
                (details.get("type") or {}).get("description"),
            )
            balls, strikes = _pre_count(desc_raw, cnt.get("balls"), cnt.get("strikes"), e.get("pitchNumber"))
            sz = pdata.get("strikeZoneTop"), pdata.get("strikeZoneBottom")
            hc = hd.get("coordinates") or {}
            hc_x, hc_y = fnum(hc.get("coordX")), fnum(hc.get("coordY"))
            traj = (hd.get("trajectory") or "").lower() or None
            bb = None
            if traj in ("ground_ball", "groundball", "bunt_grounder"):
                bb = "ground_ball"
            elif traj in ("fly_ball", "flyball"):
                bb = "fly_ball"
            elif traj in ("line_drive", "linedrive"):
                bb = "line_drive"
            elif traj in ("popup", "pop_up"):
                bb = "popup"
            is_last = e.get("pitchNumber") == max_pn
            rows.append({
                "source": "statsapi_feed",
                "pitch_type": pt,
                "description": desc,
                "events": ev_type if is_last else None,
                "p_throws": hand,
                "balls": balls,
                "strikes": strikes,
                "plate_x": fnum(coords.get("pX")),
                "plate_z": fnum(coords.get("pZ")),
                "sz_top": fnum(sz[0]),
                "sz_bot": fnum(sz[1]),
                "bb_type": bb,
                "hc_x": hc_x,
                "hc_y": hc_y,
                "on_1b": False,
                "on_2b": False,
                "on_3b": False,
                "game_pk": pk,
                "game_date": date,
                "inning": about.get("inning"),
            })
    return rows


def rows_from_feeds(
    pid: int,
    seasons=(2025, 2026),
    sport_ids=(1, 11, 12, 13, 14, 16, 17),
    max_games: int = 90,
) -> list[dict]:
    """Pitch + BIP rows from Stats API game logs/feeds when Savant is empty."""
    from concurrent.futures import ThreadPoolExecutor, as_completed

    cache = CACHE / f"feeds_{pid}.json"
    if cache.exists():
        doc = json.loads(cache.read_text())
        return doc.get("rows") or []

    game_pks: dict[int, str] = {}
    for season in seasons:
        for sport in sport_ids:
            url = (
                f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
                f"?stats=gameLog&group=hitting&season={season}&sportId={sport}"
            )
            try:
                doc = get(url)
            except Exception:
                continue
            time.sleep(0.05)
            for s in (doc.get("stats") or [{}])[0].get("splits") or []:
                pk = (s.get("game") or {}).get("gamePk")
                date = s.get("date")
                if pk:
                    game_pks[int(pk)] = date or ""

    ordered = sorted(game_pks.items(), key=lambda x: x[1] or "", reverse=True)
    if len(ordered) > max_games:
        ordered = ordered[:max_games]
    print(f"  feeds: scraping {len(ordered)}/{len(game_pks)} newest games for {pid} sports={sport_ids}", flush=True)

    rows: list[dict] = []

    def one(item):
        pk, date = item
        try:
            feed = get(f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live")
            return _extract_feed_rows(pid, pk, date, feed)
        except Exception:
            return []

    done = 0
    with ThreadPoolExecutor(max_workers=8) as pool:
        futs = {pool.submit(one, item): item for item in ordered}
        for fut in as_completed(futs):
            part = fut.result() or []
            rows.extend(part)
            done += 1
            if done % 25 == 0 or done == len(ordered):
                print(f"    {done}/{len(ordered)} feeds · pitches={len(rows)}", flush=True)
                cache.write_text(json.dumps({"n": len(rows), "rows": rows, "partial": done < len(ordered)}))

    cache.write_text(json.dumps({"n": len(rows), "rows": rows}))
    return rows


def bucket_pitch(rows: list[dict], pitch_type: str) -> dict:
    t = dict(
        pitch_type=pitch_type, pitches=0, pa=0, ab=0, h=0, tb=0, bb=0, hbp=0, sf=0, ibb=0,
        swings=0, whiffs=0, gb=0, bip=0, first_pitches=0, first_pitch_swings=0,
        singles=0, doubles=0, triples=0, hr=0,
        bunts=0, sb_from_1b=0, sb_from_2b=0, sb_from_3b=0, games=0,
        bunts_per_162=None, sb_1b_per_162=None, sb_2b_per_162=None, sb_3b_per_162=None,
        woba=None,
    )
    for r in rows:
        t["pitches"] += 1
        d = r["description"]
        sw = d in SWING
        t["swings"] += int(sw)
        t["whiffs"] += int(d in WHIFF)
        if r.get("balls") == 0 and r.get("strikes") == 0:
            t["first_pitches"] += 1
            t["first_pitch_swings"] += int(sw)
        if d == "hit_into_play":
            t["bip"] += 1
            t["gb"] += int(r.get("bb_type") == "ground_ball")
        ev = r.get("events")
        if not ev:
            continue
        t["pa"] += 1
        if ev == "walk":
            t["bb"] += 1
            continue
        if ev == "intent_walk":
            t["ibb"] += 1
            t["bb"] += 1
            continue
        if ev == "hit_by_pitch":
            t["hbp"] += 1
            continue
        if str(ev).startswith("sac_fly"):
            t["sf"] += 1
            continue
        if str(ev).startswith("sac_bunt"):
            continue
        t["ab"] += 1
        if ev in TB:
            t["h"] += 1
            t["tb"] += TB[ev]
            t["singles"] += int(ev == "single")
            t["doubles"] += int(ev == "double")
            t["triples"] += int(ev == "triple")
            t["hr"] += int(ev == "home_run")
    t["first_pitch_swing_pct"] = pct(t["first_pitch_swings"], t["first_pitches"])
    t["whiff_pct"] = pct(t["whiffs"], t["swings"])
    t["swing_pct"] = pct(t["swings"], t["pitches"])
    t["gb_pct"] = pct(t["gb"], t["bip"])
    pob = t["ab"] + t["bb"] + t["hbp"] + t["sf"]
    t["ops"] = round((t["h"] + t["bb"] + t["hbp"]) / pob + t["tb"] / t["ab"], 3) if t["ab"] and pob else None
    return t


def by_type(rows: list[dict]) -> list[dict]:
    order: dict[str, list] = defaultdict(list)
    for r in rows:
        if not r.get("pitch_type"):
            continue
        order[r["pitch_type"]].append(r)
    return sorted((bucket_pitch(v, k) for k, v in order.items()), key=lambda x: -x["pitches"])


def heat_side(rows: list[dict]) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        px, pz = r.get("plate_x"), r.get("plate_z")
        if px is None or pz is None:
            continue
        top = r.get("sz_top") or 3.5
        bot = r.get("sz_bot") or 1.5
        if top <= bot:
            top, bot = 3.5, 1.5
        zn = (pz - bot) / (top - bot)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        i = row * 5 + col
        located += 1
        d = r["description"]
        g["swings"][i] += int(d in SWING)
        g["whiffs"][i] += int(d in WHIFF)
        ev = r.get("events")
        if ev and ev not in ("walk", "intent_walk", "hit_by_pitch") and not str(ev).startswith("sac_fly"):
            g["ab"][i] += 1
            g["tb"][i] += TB.get(ev, 0)
    g["located"] = located
    return g


def spray_from_rows(rows: list[dict]) -> list[dict]:
    pts = []
    seen = set()
    for r in rows:
        if r.get("description") != "hit_into_play" and not (r.get("hc_x") is not None and r.get("events")):
            # keep BIP with coords
            pass
        hx, hy = r.get("hc_x"), r.get("hc_y")
        if hx is None or hy is None:
            continue
        # only terminal BIP / in-play
        if r.get("description") not in ("hit_into_play",) and not r.get("events"):
            continue
        key = (r.get("game_pk"), r.get("game_date"), round(hx, 2), round(hy, 2), r.get("events"))
        if key in seen:
            continue
        seen.add(key)
        xf = round((hx - 125.42) * 2.5, 1)
        yf = round((198.27 - hy) * 2.5, 1)
        ev = r.get("events") or ""
        hit = HIT.get(ev, "OUT")
        risp = bool(r.get("on_2b") or r.get("on_3b"))
        empty = not (r.get("on_1b") or r.get("on_2b") or r.get("on_3b"))
        two_k = r.get("strikes") == 2
        gd = r.get("game_date") or ""
        if len(gd) >= 10 and gd[4] == "-":
            gds = gd
            gdh = f"{gd[5:7]}/{gd[8:10]}/{gd[:4]}"
        else:
            gds, gdh = gd, gd
        pts.append({
            "x_ft": xf, "y_ft": yf, "hit": hit, "event": (ev.replace("_", " ").title().replace(" ", "") if ev else "InPlay"),
            "coord": "mlb_gameday_feet", "field_zone": field_zone(xf, yf),
            "risp": risp, "two_strikes": bool(two_k), "empty_bases": empty,
            "strikes": int(r["strikes"]) if r.get("strikes") is not None else 0,
            "game_id": str(r.get("game_pk") or ""),
            "game_date": gdh, "game_date_sort": gds,
            "inning": r.get("inning"), "pa_number": None,
            "pitcher_hand": r.get("p_throws"),
            "source": r.get("source"),
        })
    # newest first then cap not applied here (UI caps)
    pts.sort(key=lambda p: p.get("game_date_sort") or "", reverse=True)
    return pts


def spray_splits(pts: list[dict]) -> list[dict]:
    def sp(name, sel):
        p = [x for x in pts if sel(x)]
        return {"split": name, "n": len(p), "points": p}
    return [
        sp("all", lambda x: True),
        sp("nobody_on", lambda x: x.get("empty_bases")),
        sp("risp", lambda x: x.get("risp")),
        sp("non_risp", lambda x: not x.get("risp")),
        sp("two_strikes", lambda x: x.get("two_strikes")),
        sp("non_two_strikes", lambda x: not x.get("two_strikes")),
    ]


def overall_from_rows(rows: list[dict]) -> dict:
    """Whiff/GB/swing rates from pitch rows for overall card/advance."""
    swings = sum(1 for r in rows if r["description"] in SWING)
    whiffs = sum(1 for r in rows if r["description"] in WHIFF)
    bip = [r for r in rows if r["description"] == "hit_into_play"]
    gb = sum(1 for r in bip if r.get("bb_type") == "ground_ball")
    return {
        "whiff_pct": pct(whiffs, swings),
        "gb_pct": pct(gb, len(bip)) if bip else None,
        "swings": swings,
        "whiffs": whiffs,
        "bip": len(bip),
        "gb": gb,
        "pitches": len(rows),
    }


def merge_rows(statcast_rows: list[dict], feed_rows: list[dict]) -> tuple[list[dict], str]:
    """Prefer the denser typed sample; always keep feed BIP coords Statcast lacked."""
    typed_sc = [r for r in statcast_rows if r.get("pitch_type")]
    typed_fd = [r for r in feed_rows if r.get("pitch_type")]
    if len(typed_fd) > len(typed_sc) * 1.25 or (not typed_sc and typed_fd):
        # Feeds dominate (MiLB/LIDOM) — use feeds as primary, keep Statcast typed if any
        if typed_sc:
            return feed_rows + typed_sc, "Stats API feeds + Statcast"
        return feed_rows, "Stats API game feeds"
    if typed_sc and typed_fd:
        extra = [
            r for r in feed_rows
            if r.get("source") == "statsapi_feed"
            and r.get("hc_x") is not None
            and r.get("description") == "hit_into_play"
        ]
        return statcast_rows + extra, "Statcast + Stats API spray"
    if typed_sc:
        return statcast_rows, "Statcast 2025-26"
    return feed_rows or statcast_rows, "Stats API game feeds" if feed_rows else "Statcast 2025-26"


def fill_hitter(h: dict, card_h: dict | None, *, force_feeds: bool = False) -> dict:
    pid = int(h["mlb_id"])
    name = h["name"]
    rows = rows_from_statcast(pid)
    src = "Statcast 2025-26"
    # Thin Statcast (Suero/Ferreras/Berroa-class) or empty → pull Stats API feeds.
    if force_feeds or len(rows) < 200:
        sports = sports_for_hitter(h)
        print(f"  thin/force Statcast n={len(rows)} → Stats API feeds sports={sports}", flush=True)
        feed = rows_from_feeds(pid, sport_ids=sports, max_games=100)
        rows, src = merge_rows(rows, feed)
    typed = [r for r in rows if r.get("pitch_type")]
    print(f"  {name}: {len(typed)} typed pitches ({src})", flush=True)

    vs_r = [r for r in typed if r.get("p_throws") == "R"]
    vs_l = [r for r in typed if r.get("p_throws") == "L"]
    risp = [r for r in typed if r.get("on_2b") or r.get("on_3b")]
    non_risp = [r for r in typed if not (r.get("on_2b") or r.get("on_3b"))]
    twok = [r for r in typed if r.get("strikes") == 2]
    pre2k = [r for r in typed if r.get("strikes") != 2]

    h["by_pitch_type"] = by_type(typed)
    h["vs_r_by_pitch_type"] = by_type(vs_r)
    h["vs_l_by_pitch_type"] = by_type(vs_l)
    h["risp_by_pitch_type"] = by_type(risp)
    h["risp_vs_r_by_pitch_type"] = by_type([r for r in risp if r.get("p_throws") == "R"])
    h["risp_vs_l_by_pitch_type"] = by_type([r for r in risp if r.get("p_throws") == "L"])
    h["non_risp_vs_r_by_pitch_type"] = by_type([r for r in non_risp if r.get("p_throws") == "R"])
    h["non_risp_vs_l_by_pitch_type"] = by_type([r for r in non_risp if r.get("p_throws") == "L"])
    h["twok_vs_r_by_pitch_type"] = by_type([r for r in twok if r.get("p_throws") == "R"])
    h["twok_vs_l_by_pitch_type"] = by_type([r for r in twok if r.get("p_throws") == "L"])
    h["pre2k_vs_r_by_pitch_type"] = by_type([r for r in pre2k if r.get("p_throws") == "R"])
    h["pre2k_vs_l_by_pitch_type"] = by_type([r for r in pre2k if r.get("p_throws") == "L"])

    pts = spray_from_rows(rows)
    h["spray_points"] = pts
    h["spray_splits"] = spray_splits(pts)

    ovr = overall_from_rows(typed)
    overall = h.setdefault("overall", {})
    if ovr["whiff_pct"] is not None:
        overall["whiff_pct"] = ovr["whiff_pct"]
        overall["swings"] = ovr["swings"]
        overall["whiffs"] = ovr["whiffs"]
        overall["pitches"] = ovr["pitches"]
    if ovr["gb_pct"] is not None:
        overall["gb_pct"] = ovr["gb_pct"]
        overall["gb"] = ovr["gb"]
        overall["bip"] = ovr["bip"]

    if card_h is not None:
        if ovr["whiff_pct"] is not None:
            card_h["wh"] = ovr["whiff_pct"]
        if ovr["gb_pct"] is not None:
            card_h["gb"] = ovr["gb_pct"]

    note = h.get("no_data_note") or ""
    bit = (
        f" Pitch-type/heat/spray from {src} "
        f"(typed={len(typed)}, vsR={len(vs_r)}, vsL={len(vs_l)}, spray BIP={len(pts)})."
    )
    if bit.strip() not in note:
        h["no_data_note"] = (note + bit).strip()

    hr = heat_side(vs_r)
    hl = heat_side(vs_l)
    return {
        "located": hr["located"] + hl["located"],
        "vs_r": hr,
        "vs_l": hl,
        "name": name,
        "team": "DOM",
        "window": src,
        "raw": len(rows),
        "kept": len(typed),
        "sources": {src: len(typed)},
        "window_used": src,
    }


def save_all(adv, card, hm) -> None:
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    adv["updated"] = now
    hm["updated"] = now
    card["generated"] = now
    dump("advance_opposing_hitters.json", adv)
    dump("advance_heatmaps.json", hm, indent=2)
    dump("pregame_card_stats.json", card)


def main():
    import sys
    force_all_feeds = "--force-feeds" in sys.argv
    # Always re-pull feeds for these (thin Statcast-only samples from first pass).
    force_ids = {801523, 814299, 672642}  # Suero, Ferreras, Berroa
    only = None
    if "--only" in sys.argv:
        only = {int(x) for x in sys.argv[sys.argv.index("--only") + 1].split(",")}

    adv = load("advance_opposing_hitters.json")
    card = load("pregame_card_stats.json")
    hm = load("advance_heatmaps.json")
    card_by = {
        int(p["id"]): (p.get("hitter") or {})
        for p in card["players"]
        if p.get("team") == "DOM" and p.get("role") == "H"
    }

    dom = [h for h in adv["hitters"] if h.get("team") == "DOM"]
    print(f"filling {len(dom)} DOM hitters", flush=True)
    for h in dom:
        pid = int(h["mlb_id"])
        if only and pid not in only:
            continue
        already = len(h.get("by_pitch_type") or []) > 0 and len(h.get("spray_points") or []) > 0
        heat_ok = (hm.get("hitters") or {}).get(f"mlb:{pid}") and (
            (hm["hitters"][f"mlb:{pid}"].get("located") or 0) > 0
        )
        force = force_all_feeds or pid in force_ids
        if already and heat_ok and not force:
            print(f"== {h['name']} ({pid}) SKIP (filled) ==", flush=True)
            continue
        print(f"== {h['name']} ({pid}) ==", flush=True)
        heat = fill_hitter(h, card_by.get(pid), force_feeds=force)
        hm.setdefault("hitters", {})[f"mlb:{pid}"] = heat
        print(
            f"  pitch types={len(h['by_pitch_type'])} spray={len(h['spray_points'])} "
            f"heat loc={heat['located']} wh={h.get('overall',{}).get('whiff_pct')}",
            flush=True,
        )
        # Incremental write so a kill mid-pass keeps finished hitters.
        save_all(adv, card, hm)

    save_all(adv, card, hm)
    print("done", flush=True)


if __name__ == "__main__":
    main()
