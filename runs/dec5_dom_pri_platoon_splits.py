#!/usr/bin/env python3
"""Fill vs L / vs R K, GB, AVG, OPS on strategy card for DOM hitters + PRI pitchers.

Sources only (no invented rates):
  - MLB Stats API statSplits (sitCodes vl / vr)
  - LBPRC play-by-play via Stats API gameLog + live feeds when game logs exist
  - Statcast BIP GB% by pitcher hand when splits lack GO/AO (DOM hitters)

Updates data/pregame_card_stats.json in place.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
UA = {"User-Agent": "SanturcePregame/1.0"}
MIN_PA = 15
MIN_BF = 15

SPORT_ID = {
    "MLB": 1,
    "AAA": 11,
    "AA": 12,
    "A+": 13,
    "A": 14,
    "Rookie": 16,
    "LIDOM": 17,
    "LMB": 17,
    "MEX": 17,
    "LBPRC": 23,
    "DSL": 17,
}

SWING = {
    "swinging_strike", "swinging_strike_blocked", "foul_tip", "foul",
    "hit_into_play", "foul_bunt", "missed_bunt", "bunt_foul_tip", "swinging_pitchout",
}


def get(url: str) -> dict:
    last_err = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=35) as r:
                return json.load(r)
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(0.35 * (attempt + 1))
    raise last_err


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj) -> None:
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def pct(n, d):
    if not d:
        return None
    return round(100.0 * n / d, 1)


def fnum(x):
    if x is None or x == "":
        return None
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


def split_from_stat(stat: dict, *, kind: str) -> dict | None:
    if kind == "hitting":
        sample = int(stat.get("plateAppearances") or 0)
        so = int(stat.get("strikeOuts") or 0)
        go = int(stat.get("groundOuts") or 0)
        ao = int(stat.get("airOuts") or 0)
        return {
            "pa": sample,
            "sample": sample,
            "k": pct(so, sample),
            "gb": pct(go, go + ao) if (go + ao) else None,
            "avg": fnum(stat.get("avg")),
            "ops": fnum(stat.get("ops")),
        }
    bf = int(stat.get("battersFaced") or stat.get("plateAppearances") or 0)
    so = int(stat.get("strikeOuts") or 0)
    bb = int(stat.get("baseOnBalls") or 0)
    go = int(stat.get("groundOuts") or 0)
    ao = int(stat.get("airOuts") or 0)
    return {
        "bf": bf,
        "sample": bf,
        "k": pct(so, bf),
        "gb": pct(go, go + ao) if (go + ao) else None,
        "bb": pct(bb, bf),
        "avg": fnum(stat.get("avg")),
        "ops": fnum(stat.get("ops")),
    }


def api_splits(pid: int, *, group: str, season: int, sport_id: int) -> dict:
    out: dict = {}
    kind = "hitting" if group == "hitting" else "pitching"
    for code, key in (("vl", "vs_l"), ("vr", "vs_r")):
        url = (
            f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
            f"?stats=statSplits&group={group}&season={season}&sportId={sport_id}&sitCodes={code}"
        )
        try:
            d = get(url)
            time.sleep(0.12)
        except Exception as exc:
            print(f"  api_splits fail {pid} {season} sid={sport_id} {code}: {exc}")
            continue
        splits = (d.get("stats") or [{}])[0].get("splits") or []
        if not splits:
            continue
        stat = splits[0].get("stat") or {}
        row = split_from_stat(stat, kind=kind)
        sample = row.get("pa") or row.get("bf") or 0
        min_n = MIN_PA if kind == "hitting" else MIN_BF
        if sample < min_n:
            continue
        out[key] = row
    return out


def base_src(src: str) -> str:
    if not src:
        return ""
    return src.split(" · ")[0].strip()


def parse_hitter_src(src: str) -> tuple[int | None, list[int]]:
    src = base_src(src)
    m = re.match(r"^(MLB|AAA|AA|A\+|A|Rookie|LIDOM|DSL)\s+(20\d{2})", src)
    if not m:
        return None, []
    label, season = m.group(1), int(m.group(2))
    sid = SPORT_ID.get(label)
    if sid is None:
        return season, []
    # MiLB hitters: try same level then MLB fallback for splits.
    order = [sid]
    if label in ("AAA", "AA", "A+", "A", "Rookie") and 1 not in order:
        order.append(1)
    if label == "MLB":
        order = [1, 11, 12]
    if label == "LIDOM":
        order = [17]
    return season, order


def lookup_mexico_bf(pid: int, team_abbrev: str | None) -> tuple[int, int] | None:
    path = DATA / "mexico_2026_pitching.json"
    if not path.is_file():
        return None
    for row in json.loads(path.read_text()):
        if int(row.get("playerId") or 0) != pid:
            continue
        if team_abbrev and row.get("teamAbbrev") != team_abbrev:
            continue
        bf = int(row.get("battersFaced") or 0)
        if bf:
            return 2026, SPORT_ID["LMB"]
    return None


def pitcher_windows(src: str, pid: int) -> list[tuple[int, int]]:
    """Card src → Stats API (season, sportId), then one-year same-level fallbacks."""
    src = base_src(src)
    if src.startswith("Winter"):
        return [(2025, SPORT_ID["LBPRC"]), (2025, SPORT_ID["AAA"]), (2025, SPORT_ID["MLB"])]
    m = re.match(r"^Summer 20(\d{2})\s+(\w+)$", src)
    if m:
        year = int("20" + m.group(1))
        team = m.group(2)
        out: list[tuple[int, int]] = []
        mex = lookup_mexico_bf(pid, team)
        if mex:
            out.append(mex)
        for yr in (year, year - 1):
            out.extend([(yr, SPORT_ID["AAA"]), (yr, SPORT_ID["AA"]), (yr, SPORT_ID["MLB"])])
        return out
    return [(2025, SPORT_ID["AAA"]), (2025, SPORT_ID["MLB"])]


def statcast_hand_gb(pid: int) -> dict:
    try:
        from pybaseball import statcast_batter
    except Exception:
        return {}
    for start, end in (("2025-03-01", "2026-11-01"), ("2023-03-01", "2025-03-01"), ("2018-03-01", "2023-03-01")):
        try:
            df = statcast_batter(start, end, pid)
        except Exception:
            continue
        if df is None or df.empty:
            continue
        if "game_type" in df.columns:
            df = df[df["game_type"].isin(["R", "F", "D", "L", "W", "C"])]
        out = {}
        for hand, key in (("L", "vs_l"), ("R", "vs_r")):
            sub = df[df["p_throws"] == hand] if "p_throws" in df.columns else df.iloc[0:0]
            bip = sub[sub["description"] == "hit_into_play"] if not sub.empty else sub
            if bip.empty:
                continue
            gb = pct(int((bip["bb_type"] == "ground_ball").sum()), len(bip))
            if gb is not None:
                out[key] = gb
        if out:
            return out
    return {}


def enrich_hitter_gb(splits: dict, pid: int, *, use_statcast: bool = True) -> None:
    need = [k for k in ("vs_l", "vs_r") if splits.get(k) and splits[k].get("gb") is None]
    if not need or not use_statcast:
        return
    hand_gb = statcast_hand_gb(pid)
    for key in need:
        if hand_gb.get(key) is not None:
            splits[key]["gb"] = hand_gb[key]


def pitcher_splits_from_gamelog(pid: int, season: int = 2025, sport: int = 23) -> dict:
    url = (
        f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
        f"?stats=gameLog&group=pitching&season={season}&sportId={sport}"
    )
    try:
        d = get(url)
    except Exception:
        return {}
    splits = (d.get("stats") or [{}])[0].get("splits") or []
    if not splits:
        return {}
    agg: dict[str, defaultdict] = {"L": defaultdict(int), "R": defaultdict(int)}
    skip_et = {
        "stolen_base_2b", "stolen_base_3b", "caught_stealing_2b", "caught_stealing_3b",
        "pickoff", "balk", "wild_pitch", "passed_ball", "defensive_indiff",
    }
    for sp in splits:
        pk = (sp.get("game") or {}).get("gamePk")
        if not pk:
            continue
        try:
            feed = get(f"https://statsapi.mlb.com/api/v1.1/game/{pk}/feed/live")
        except Exception:
            continue
        time.sleep(0.05)
        for play in (feed.get("liveData") or {}).get("plays", {}).get("allPlays", []):
            m = play.get("matchup") or {}
            if (m.get("pitcher") or {}).get("id") != pid:
                continue
            hand = ((m.get("batSide") or {}).get("code") or "R").upper()
            side = "L" if hand == "L" else "R"
            res = play.get("result") or {}
            et = res.get("eventType") or ""
            if et in skip_et:
                continue
            a = agg[side]
            a["bf"] += 1
            if "strikeout" in et:
                a["so"] += 1
            if et in ("walk", "intent_walk"):
                a["bb"] += 1
            if et == "hit_by_pitch":
                a["hbp"] += 1
            if et in ("single", "double", "triple", "home_run"):
                a["h"] += 1
                a["tb"] += {"single": 1, "double": 2, "triple": 3, "home_run": 4}[et]
            if et == "sac_fly":
                a["sf"] += 1
            hd = None
            for ev in reversed(play.get("playEvents") or []):
                if ev.get("isPitch"):
                    hd = ev.get("hitData") or {}
                    break
            traj = (hd or {}).get("trajectory", "").lower() if hd else ""
            if traj == "ground_ball":
                a["go"] += 1
            elif traj in ("fly_ball", "line_drive", "popup"):
                a["ao"] += 1
            elif "ground" in et or et in (
                "force_out", "fielders_choice", "fielders_choice_out", "double_play", "triple_play",
            ):
                a["go"] += 1
            elif et in ("flyout", "popup", "lineout", "sac_fly") or "fly_out" in et or et == "field_out":
                a["ao"] += 1
    out = {}
    for side, key in (("L", "vs_l"), ("R", "vs_r")):
        a = agg[side]
        bf = a["bf"]
        if bf < MIN_BF:
            continue
        ab = bf - a["bb"] - a["hbp"] - a.get("sf", 0)
        obp_denom = bf - a.get("sf", 0)
        obp = (a["h"] + a["bb"] + a["hbp"]) / obp_denom if obp_denom else None
        slg = a["tb"] / ab if ab else None
        ops = (obp + slg) if obp is not None and slg is not None else None
        out[key] = {
            "bf": bf,
            "sample": bf,
            "k": pct(a["so"], bf),
            "gb": pct(a["go"], a["go"] + a["ao"]) if (a["go"] + a["ao"]) else None,
            "bb": pct(a["bb"], bf),
            "avg": round(a["h"] / ab, 3) if ab else None,
            "ops": round(ops, 3) if ops is not None else None,
        }
    return out


def pick_pitcher_splits(pid: int, src: str) -> tuple[dict, str]:
    """First Stats API window with both hands ≥ MIN_BF."""
    for season, sport_id in pitcher_windows(src, pid):
        got = api_splits(pid, group="pitching", season=season, sport_id=sport_id)
        if got.get("vs_l") and got.get("vs_r"):
            return got, f"Stats API statSplits pitching {season} sportId={sport_id}"
    if base_src(src).startswith("Winter"):
        got = pitcher_splits_from_gamelog(pid, season=2025, sport=SPORT_ID["LBPRC"])
        if got.get("vs_l") and got.get("vs_r"):
            return got, "Stats API LBPRC 2025 live feeds (batter-side)"
        for season, sport_id in (
            (2025, SPORT_ID["LBPRC"]),
            (2025, SPORT_ID["AAA"]),
            (2025, SPORT_ID["AA"]),
            (2025, SPORT_ID["MLB"]),
            (2024, SPORT_ID["AAA"]),
            (2024, SPORT_ID["MLB"]),
            (2023, SPORT_ID["MLB"]),
        ):
            got = api_splits(pid, group="pitching", season=season, sport_id=sport_id)
            if got.get("vs_l") and got.get("vs_r"):
                return got, f"Stats API statSplits pitching {season} sportId={sport_id} (winter fallback)"
        for season in range(2025, 2014, -1):
            got = api_splits(pid, group="pitching", season=season, sport_id=SPORT_ID["MLB"])
            if got.get("vs_l") and got.get("vs_r"):
                return got, f"Stats API MLB {season} platoon (winter career fallback)"
    return {}, ""


def main():
    card = load("pregame_card_stats.json")
    filled_log: list[str] = []
    null_log: list[str] = []

    # Pitchers before hitter Statcast pulls to reduce Stats API contention.
    players = list(card["players"])
    pri_pitchers = [p for p in players if p.get("team") == "PRI" and p.get("role") == "P"]
    dom_hitters = [p for p in players if p.get("team") == "DOM" and p.get("role") == "H"]
    rest = [p for p in players if p not in pri_pitchers and p not in dom_hitters]

    for p in pri_pitchers:
        if p.get("team") == "PRI" and p.get("role") == "P" and p.get("pitcher"):
            pid = int(p["id"])
            pit = p["pitcher"]
            src = pit.get("src") or ""
            splits, split_src = pick_pitcher_splits(pid, src)
            if splits.get("vs_l"):
                pit["vs_l"] = splits["vs_l"]
            else:
                pit.pop("vs_l", None)
            if splits.get("vs_r"):
                pit["vs_r"] = splits["vs_r"]
            else:
                pit.pop("vs_r", None)
            pit["hand_split"] = bool(pit.get("vs_l") and pit.get("vs_r"))
            tag = f"PRI {p['name']}: hand_split={pit['hand_split']} ({split_src or base_src(src)})"
            if pit.get("vs_l") and pit.get("vs_r"):
                filled_log.append(tag)
            else:
                null_log.append(f"PRI {p['name']}: no platoon ≥{MIN_BF} BF ({base_src(src)})")
            print(p["name"], pit.get("vs_l"), pit.get("vs_r"))

    for p in dom_hitters:
        if p.get("team") == "DOM" and p.get("role") == "H" and p.get("hitter"):
            pid = int(p["id"])
            h = p["hitter"]
            src = h.get("src") or ""
            season, sports = parse_hitter_src(src)
            splits: dict = {}
            split_src = ""
            years = [season] if season else []
            if season and season > 2023:
                years.append(season - 1)
            for yr in years:
                for sid in sports:
                    got = api_splits(pid, group="hitting", season=yr, sport_id=sid)
                    if got.get("vs_l") and got.get("vs_r"):
                        splits = got
                        split_src = f"Stats API hitting {yr} sportId={sid}"
                        break
                    for key in ("vs_l", "vs_r"):
                        if got.get(key) and not splits.get(key):
                            splits[key] = got[key]
                if splits.get("vs_l") and splits.get("vs_r"):
                    break
            enrich_hitter_gb(splits, pid, use_statcast=True)
            if splits.get("vs_l"):
                h["vs_l"] = splits["vs_l"]
            if splits.get("vs_r"):
                h["vs_r"] = splits["vs_r"]
            name = p["name"]
            if h.get("vs_l") and h.get("vs_r"):
                filled_log.append(f"DOM {name}: both hands ({split_src or base_src(src)})")
            elif h.get("vs_l") or h.get("vs_r"):
                side = "vs_l" if h.get("vs_l") else "vs_r"
                filled_log.append(f"DOM {name}: {side} only ({split_src or base_src(src)})")
                null_log.append(f"DOM {name}: other hand <{MIN_PA} PA ({base_src(src)})")
            else:
                null_log.append(f"DOM {name}: no platoon split ≥{MIN_PA} PA ({base_src(src)})")
            print(name, "L", h.get("vs_l"), "R", h.get("vs_r"))

    card["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    meta = card.setdefault("meta", {})
    meta["dom_pri_platoon_pull"] = {
        "ran": card["generated"],
        "filled": filled_log,
        "still_null": null_log,
    }
    dump("pregame_card_stats.json", card)
    print("done fills", len(filled_log), "nulls", len(null_log))


if __name__ == "__main__":
    main()