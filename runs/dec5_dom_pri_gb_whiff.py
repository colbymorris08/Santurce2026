#!/usr/bin/env python3
"""Fill GB% + whiff% for Dominican exhibition hitters (and refresh advance overall).

Sources (nothing invented):
  - Baseball Savant / pybaseball Statcast (MLB 2025-2026) when pitch-level rows exist
  - MLB Stats API season groundOuts/airOuts for GB% when Statcast BIP is thin
  - Same season line already stored on the card for which window to query
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
UA = {"User-Agent": "SanturcePregame/1.0"}

SWING = {
    "swinging_strike", "swinging_strike_blocked", "foul_tip", "foul",
    "hit_into_play", "foul_bunt", "missed_bunt", "bunt_foul_tip", "swinging_pitchout",
}
WHIFF = {
    "swinging_strike", "swinging_strike_blocked", "missed_bunt", "swinging_pitchout",
}

SPORT_LABEL = {
    "MLB": 1, "AAA": 11, "AA": 12, "A+": 13, "A": 14, "Rookie": 16, "LIDOM": 17, "DSL": 17,
}


def get(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, obj) -> None:
    (DATA / name).write_text(json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n")


def pct(n, d):
    if not d:
        return None
    return round(100.0 * n / d, 1)


def base_src(src: str) -> str:
    if not src:
        return ""
    return src.split(" · ")[0].strip()


def parse_src(src: str) -> tuple[str | None, int | None]:
    src = base_src(src)
    if not src:
        return None, None
    m = re.match(r"^(MLB|AAA|AA|A\+|A|Rookie|LIDOM|DSL)\s+(20\d{2})", src)
    if not m:
        return None, None
    return m.group(1), int(m.group(2))


def api_gb(pid: int, label: str, season: int) -> float | None:
    sport = SPORT_LABEL.get(label)
    if not sport:
        return None
    url = (
        f"https://statsapi.mlb.com/api/v1/people/{pid}/stats"
        f"?stats=season&group=hitting&season={season}&sportId={sport}"
    )
    try:
        d = get(url)
    except Exception:
        return None
    splits = (d.get("stats") or [{}])[0].get("splits") or []
    if not splits:
        return None
    st = (next((x for x in splits if not x.get("team")), splits[0]).get("stat") or {})
    go = int(st.get("groundOuts") or 0)
    ao = int(st.get("airOuts") or 0)
    # Hits are not in GO/AO; this is the Stats API GO/(GO+AO) rate used when BIP tags are unavailable.
    return pct(go, go + ao)


def hand_whiff_from_statcast(df, hand: str) -> float | None:
    if df is None or getattr(df, "empty", True):
        return None
    sub = df[df["p_throws"] == hand] if "p_throws" in df.columns else df.iloc[0:0]
    if sub.empty:
        return None
    swings = sub["description"].isin(SWING)
    whiffs = sub["description"].isin(WHIFF)
    return pct(int(whiffs.sum()), int(swings.sum()))


def whiff_from_df(df) -> tuple[float | None, float | None, float | None, float | None]:
    if df is None or df.empty:
        return None, None, None, None
    if "game_type" in df.columns:
        df = df[df["game_type"].isin(["R", "F", "D", "L", "W", "C"])]
    swings = df["description"].isin(SWING)
    whiffs = df["description"].isin(WHIFF)
    bip = df[df["description"] == "hit_into_play"]
    gb = pct(int((bip["bb_type"] == "ground_ball").sum()), len(bip)) if len(bip) else None
    sw_n = int(swings.sum())
    wh = pct(int(whiffs.sum()), sw_n) if sw_n >= 25 else None
    wh_l = hand_whiff_from_statcast(df, "L")
    wh_r = hand_whiff_from_statcast(df, "R")
    return gb, wh, wh_l, wh_r


def gb_whiff_statcast(pid: int) -> tuple[float | None, float | None, float | None, float | None, str]:
    """Savant pitch-level: prefer 2025-26, then older windows for whiff/GB."""
    try:
        from pybaseball import statcast_batter
    except Exception as e:
        return None, None, None, None, f"pybaseball missing ({e})"
    windows = [
        ("2025-03-01", "2026-11-01", "Statcast 2025-26"),
        ("2023-03-01", "2025-03-01", "Statcast 2023-25"),
        ("2018-03-01", "2023-03-01", "Statcast 2018-23"),
        ("2015-03-01", "2018-03-01", "Statcast 2015-18"),
    ]
    best_gb = None
    best_wh = None
    best_wh_l = None
    best_wh_r = None
    best_src = ""
    for start, end, tag in windows:
        try:
            df = statcast_batter(start, end, pid)
        except Exception:
            continue
        if df is None or df.empty:
            continue
        gb, wh, wh_l, wh_r = whiff_from_df(df)
        n = len(df)
        src = f"{tag} n={n}"
        if gb is not None and best_gb is None:
            best_gb, best_src = gb, src
        if wh is not None and best_wh is None:
            best_wh, best_wh_l, best_wh_r = wh, wh_l, wh_r
            if not best_src:
                best_src = src
        if best_gb is not None and best_wh is not None:
            break
    if not best_src:
        return None, None, None, None, "statcast empty"
    return best_gb, best_wh, best_wh_l, best_wh_r, best_src


_MILB_WH: dict[int, list[tuple[int, float, int]]] = {}


def load_milb_whiff_cache() -> None:
    if _MILB_WH:
        return
    for year in (2026, 2025):
        path = DATA / f"milb_{year}_hitting.json"
        if not path.is_file():
            continue
        rows = json.loads(path.read_text())
        for r in rows:
            pid = r.get("playerId")
            sw = r.get("totalSwings")
            sm = r.get("swingAndMisses")
            if not pid or not sw:
                continue
            wh = pct(int(sm or 0), int(sw))
            if wh is None:
                continue
            _MILB_WH.setdefault(int(pid), []).append((year, wh, int(sw)))


def milb_whiff(pid: int, season: int | None) -> tuple[float | None, str]:
    load_milb_whiff_cache()
    opts = _MILB_WH.get(pid) or []
    if not opts:
        return None, ""
    if season:
        for y, wh, sw in opts:
            if y == season:
                return wh, f"MILB Statcast swings {y} n={sw}"
    y, wh, sw = max(opts, key=lambda x: x[2])
    return wh, f"MILB Statcast swings {y} n={sw}"


def mexico_whiff(pid: int) -> tuple[float | None, str]:
    path = DATA / "mexico_2026_hitting.json"
    if not path.is_file():
        return None, ""
    for r in json.loads(path.read_text()):
        if int(r.get("playerId") or 0) != pid:
            continue
        sw, sm = r.get("totalSwings"), r.get("swingAndMisses")
        wh = pct(int(sm or 0), int(sw or 0))
        if wh is not None:
            return wh, f"LMB 2026 swings n={sw}"
    return None, ""


def apply_milb_whiff(pid: int, season: int | None, wh, wh_l, wh_r, sc_src: str):
    """Fill whiff from MILB/LMB tracked swings when Savant has no 25+ swing sample."""
    if wh is not None:
        return wh, wh_l, wh_r, sc_src
    wh_m, wh_src = milb_whiff(pid, season)
    if wh_m is None:
        wh_m, wh_src = mexico_whiff(pid)
    if wh_m is not None:
        return wh_m, wh_m, wh_m, wh_src or sc_src
    return wh, wh_l, wh_r, sc_src


def main():
    load_milb_whiff_cache()
    card = load("pregame_card_stats.json")
    adv = load("advance_opposing_hitters.json")
    dom = [p for p in card["players"] if p.get("team") == "DOM" and p.get("role") == "H"]
    adv_by = {(h.get("mlb_id"), h.get("team")): h for h in adv["hitters"]}

    for p in dom:
        pid = int(p["id"])
        name = p["name"]
        h = p.setdefault("hitter", {})
        src_line = base_src(h.get("src") or "")
        label, season = parse_src(src_line)
        print(f"{name} ({pid}) window={src_line}")

        gb_sc, wh, wh_l, wh_r, sc_src = gb_whiff_statcast(pid)
        time.sleep(0.35)
        gb_api = api_gb(pid, label, season) if label and season else None
        time.sleep(0.1)
        wh, wh_l, wh_r, sc_src = apply_milb_whiff(pid, season, wh, wh_l, wh_r, sc_src)

        gb = gb_sc if gb_sc is not None else gb_api
        bits = []
        if gb_sc is not None:
            bits.append(f"GB {sc_src}")
        elif gb_api is not None:
            bits.append(f"GB StatsAPI GO/AO {label} {season}")
        if wh is not None:
            bits.append(f"WH {sc_src}")

        h["gb"] = gb
        h["wh"] = wh
        h["wh_l"] = wh_l
        h["wh_r"] = wh_r
        if wh_l is not None or wh_r is not None:
            h["wh_l_pa"] = h.get("pa") if wh_l is not None else None
            h["wh_r_pa"] = h.get("pa") if wh_r is not None else None
        h["src"] = src_line
        if bits:
            h["src"] = src_line + " · " + "; ".join(bits)
        print(f"  gb={gb} wh={wh} wh_l={wh_l} wh_r={wh_r} :: {bits or 'NO GB/WHIFF FOUND'}")

        ah = adv_by.get((pid, "DOM"))
        if ah:
            o = ah.setdefault("overall", {})
            if gb is not None:
                o["gb_pct"] = gb
            if wh is not None:
                o["whiff_pct"] = wh
            note = ah.get("no_data_note") or ""
            if bits:
                ah["no_data_note"] = note + " GB/whiff: " + "; ".join(bits) + "."

    # PRI pitchers already have card GB/WH from LBPRC/summer lines — verify none missing.
    for p in card["players"]:
        if p.get("team") != "PRI" or p.get("role") != "P":
            continue
        pit = p.get("pitcher") or {}
        if pit.get("gb") is None or pit.get("wh") is None:
            print("PRI missing", p["name"], pit)

    card["generated"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    adv["updated"] = card["generated"]
    dump("pregame_card_stats.json", card)
    dump("advance_opposing_hitters.json", adv)
    print("done")


if __name__ == "__main__":
    main()
