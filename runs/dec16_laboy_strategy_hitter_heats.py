#!/usr/bin/env python3
"""Dec 16: Wire Jorhan Laboy into the SAN@PON strategy card + restore denser hitter heats.

Laboy (PON SP #56):
  - pregame_card_stats pitcher row: LBPRC line + Trackman L/R whiff
  - advance / arsenal notes + count_hand_mix.overall from Trackman hands
  - pitcher_one_page + game_day / one_page_notes how-to-hit text
  - keep existing RISP count_hand_mix; do not invent GB/OPS/AVG without samples

Hitter heatmaps:
  - Prefer denser historical advance_heatmaps.json records from git (same pattern as
    pitcher restores after refreshes wiped Synergy/MLB/MiLB samples)
  - Optionally overlay denser Trackman PBP grids when plateLoc coords exist
  - Never invent heat cell values
"""
from __future__ import annotations

import json
import re
import subprocess
import time
from collections import Counter, defaultdict
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
REPORT = ROOT / "runs" / "dec16_laboy_strategy_hitter_heats_report.json"

LABOY_ID = -259860308
LABOY_NAME = "Jorhan Laboy"
LABOY_SYNERGY = "6115b53de911423818fc3fc1"
CODE = {
    "FourSeam": "FF",
    "Fastball": "FF",
    "Sinker": "SI",
    "TwoSeam": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Sweeper": "ST",
    "Curveball": "CU",
    "KnuckleCurve": "CU",
    "Changeup": "CH",
    "Splitter": "FS",
}
ONEPAGE = {
    "FF": "FB",
    "SI": "SNK",
    "FC": "CUT",
    "SL": "SL",
    "ST": "SL",
    "CU": "CB",
    "CH": "CH",
    "FS": "SPL",
}
X_EDGES = [-1.1806, -0.7083, -0.2361, 0.2361, 0.7083, 1.1806]
Z_EDGES = [-0.3333, 0.0, 0.3333, 0.6667, 1.0, 1.3333]
SZ_BOT_FT = 1.5
SZ_TOP_FT = 3.5
SWING_TM = {"StrikeSwinging", "FoulBall", "FoulBallNotFieldable", "FoulBallFieldable", "InPlay"}
WHIFF_TM = {"StrikeSwinging", "FoulTip", "MissedBunt"}

NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc, *, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")
    else:
        path.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n")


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
    return f"{old} -> {new}"


def pct(n, d):
    if not d:
        return None
    return round(100.0 * n / d, 1)


def binof(v: float, edges: list[float]) -> int:
    for i in range(5):
        if v < edges[i + 1]:
            return i
    return 4


def heat_located(rec: dict | None) -> int:
    if not isinstance(rec, dict):
        return 0
    loc = int(rec.get("located") or 0)
    if loc:
        return loc
    vr = rec.get("vs_r") or {}
    vl = rec.get("vs_l") or {}
    return int(vr.get("located") or 0) + int(vl.get("located") or 0)


def blankish(rec: dict | None) -> str:
    loc = heat_located(rec)
    if not rec or loc == 0:
        return "blank"
    if loc < 25:
        return "sparse"
    return "populated"


# ---------------------------------------------------------------------------
# Laboy strategy / advance wire
# ---------------------------------------------------------------------------


def weighted_whiff(rows: list[dict]) -> tuple[float | None, int]:
    num = den = 0.0
    pitches = 0
    for r in rows or []:
        n = int(r.get("pitches") or 0)
        w = r.get("whiffPercent")
        if n <= 0 or w is None:
            continue
        pitches += n
        num += float(w) * n
        den += n
    if not den:
        return None, pitches
    return round(num / den, 1), pitches


def usage_from_rows(rows: list[dict]) -> list[dict]:
    c: Counter[str] = Counter()
    for r in rows or []:
        code = CODE.get(r.get("pitchType") or "")
        if not code:
            continue
        c[code] += int(r.get("pitches") or 0)
    tot = sum(c.values()) or 1
    return [
        {"type": t, "pitches": n, "usage": round(100.0 * n / tot, 1)}
        for t, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))
    ]


def batter_hand_lookup() -> dict[str, str]:
    """Map normalized 'Last, First' / 'First Last' → L/R for Laboy PBP batters."""
    out: dict[str, str] = {}

    def norm(s: str) -> str:
        return re.sub(r"[^a-z]", "", (s or "").lower())

    def add(name: str, bats: str | None):
        if not name or not bats:
            return
        b = str(bats).upper()[:1]
        if b not in ("L", "R"):
            return
        out[norm(name)] = b
        parts = name.replace(",", " ").split()
        if len(parts) >= 2:
            out[norm(parts[0] + parts[-1])] = b
            out[norm(parts[-1] + parts[0])] = b

    for p in load("pregame_card_stats.json").get("players") or []:
        add(p.get("name") or "", p.get("bats"))
    for h in load("advance_opposing_hitters.json").get("hitters") or []:
        add(h.get("name") or "", h.get("bats") or h.get("stand"))
    return out


def match_batter_hand(batter: str, hands: dict[str, str]) -> str | None:
    if not batter:
        return None

    def norm(s: str) -> str:
        return re.sub(r"[^a-z]", "", (s or "").lower())

    if "," in batter:
        last, first = [x.strip() for x in batter.split(",", 1)]
        for cand in (norm(first + " " + last), norm(last + first), norm(last), norm(first + last)):
            if cand in hands:
                return hands[cand]
    else:
        c = norm(batter)
        if c in hands:
            return hands[c]
    return None


def count_bucket(count: str) -> str | None:
    try:
        balls, strikes = [int(x) for x in str(count).split("-")]
    except Exception:
        return None
    if balls == 0 and strikes == 0:
        return "0-0"
    if strikes >= 2:
        return "2_strikes"
    return None


def build_laboy_count_hand_mix(hand_doc: dict, pbp_rows: list[dict], existing: dict | None) -> dict:
    hands = hand_doc.get("hands") or {}
    overall_l = usage_from_rows((hands.get("Left") or {}).get("statsByPitchType") or [])
    overall_r = usage_from_rows((hands.get("Right") or {}).get("statsByPitchType") or [])
    chm = {
        "overall": {"vs_LHB": overall_l, "vs_RHB": overall_r},
        "0-0": {"vs_LHB": [], "vs_RHB": []},
        "2_strikes": {"vs_LHB": [], "vs_RHB": []},
        "risp": deepcopy(((existing or {}).get("risp") or {"vs_LHB": [], "vs_RHB": []})),
    }
    bats = batter_hand_lookup()
    buckets: dict[str, dict[str, Counter]] = {
        "0-0": {"L": Counter(), "R": Counter()},
        "2_strikes": {"L": Counter(), "R": Counter()},
    }
    for r in pbp_rows:
        bkt = count_bucket(r.get("count") or "")
        if not bkt:
            continue
        hand = match_batter_hand(r.get("batter") or "", bats)
        if hand not in ("L", "R"):
            continue
        code = CODE.get(r.get("pitchType") or "")
        if not code:
            continue
        buckets[bkt][hand][code] += 1
    for bkt, sides in buckets.items():
        for side, key in (("L", "vs_LHB"), ("R", "vs_RHB")):
            c = sides[side]
            tot = sum(c.values())
            if not tot:
                continue
            chm[bkt][key] = [
                {"type": t, "pitches": n, "usage": round(100.0 * n / tot, 1)}
                for t, n in sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))
            ]
    return chm


def laboy_how_to_hit_note() -> str:
    return (
        "Upper 80s LHP (FF ~89, SNK ~88). CB best whiff (~47%); SL also swings-and-misses. "
        "RHH: FF/CB/CH/SNK — CH mainly to RHH; RISP RHH leans CH. "
        "LHH: FF-heavy with SL/CB, almost no CH. Attack early; don't sit CH vs LHH."
    )


def wire_laboy(report: dict) -> None:
    hand = load("trackman/pitchers_hand/leones_de_ponce_laboy_jorhan.json")
    pbp = load("trackman/pbp/pitcher_jorhan_laboy_dec16_risp.json").get("rows") or []
    pit_row = next(
        r
        for r in load("lbprc_2026_27_pitching.json")["teams"]["PON"]
        if r["name"] in ("Jorhan LaBoy", "Jorhan Laboy")
    )
    hands = hand.get("hands") or {}
    left_rows = (hands.get("Left") or {}).get("statsByPitchType") or []
    right_rows = (hands.get("Right") or {}).get("statsByPitchType") or []
    both_rows = (hands.get("Both") or {}).get("statsByPitchType") or []
    wh_l, n_l = weighted_whiff(left_rows)
    wh_r, n_r = weighted_whiff(right_rows)
    wh_both, n_both = weighted_whiff(both_rows)
    mix_l = usage_from_rows(left_rows)
    mix_r = usage_from_rows(right_rows)

    # BF estimate from IP/H/BB (no HBP in ligapr row) — used only for K%/BB%/AVG rates.
    ip = float(pit_row["ip"])
    h = int(pit_row["h"])
    bb = int(pit_row["bb"])
    k = int(pit_row["k"])
    outs = int(round(ip * 3))
    bf = outs + h + bb
    ab = max(bf - bb, 1)
    k_pct = pct(k, bf)
    bb_pct = pct(bb, bf)
    avg = round(h / ab, 3) if ab else None
    src = f"LBPRC 2026-27 ({pit_row['ip']} IP) + Trackman hand whiff (L={n_l}, R={n_r})"

    # --- card stats ---
    card = load("pregame_card_stats.json")
    player = next(p for p in card["players"] if p.get("id") == LABOY_ID or p.get("name") == LABOY_NAME)
    pit = player.setdefault("pitcher", {})
    pit.update(
        {
            "bf": bf,
            "k": k_pct,
            "bb": bb_pct,
            "avg": avg,
            "ops": pit.get("ops"),  # leave null — no SLG/OBP sample beyond H/BB
            "gb": pit.get("gb"),  # leave null — no BIP GB sample on card line
            "wh": wh_both,
            "wh_l": wh_l,
            "wh_r": wh_r,
            "gs": pit.get("gs"),
            "hand_split": True,
            "src": src,
            "vs_l": {
                "bf": None,
                "sample": n_l,
                "pitches": n_l,
                "tm_pitches": n_l,
                "swings": n_l,
                "wh": wh_l,
                "tm": True,
                "src": "Trackman LBPRC 2026-27 pitcherAggregated vs LHH",
            },
            "vs_r": {
                "bf": None,
                "sample": n_r,
                "pitches": n_r,
                "tm_pitches": n_r,
                "swings": n_r,
                "wh": wh_r,
                "tm": True,
                "src": "Trackman LBPRC 2026-27 pitcherAggregated vs RHH",
            },
            "lbprc_line": {
                "team": "PON",
                "team_name": "Leones de Ponce",
                "season": "Winter 2026-27",
                "league": "LBPRC",
                "league_name": "Liga de Beisbol Profesional Roberto Clemente",
                "level": "Winter",
                "ip": pit_row["ip"],
                "era": pit_row["era"],
                "k": k,
                "bb": bb,
                "h": h,
                "hr": pit_row.get("hr"),
                "whip": pit_row.get("whip"),
                "k9": pit_row.get("k9"),
                "bb9": pit_row.get("bb9"),
                "w": pit_row.get("w"),
                "l": pit_row.get("l"),
                "source": "ligapr.com",
            },
        }
    )
    # Keep summer_line for reference but strategy rates now LBPRC-first.
    dump("pregame_card_stats.json", card, compact=False)

    note = laboy_how_to_hit_note()
    track_src = f"Trackman LBPRC 2026-27 pitcherAggregated ({n_both} pitches)"
    trackman_usage = {
        "source": track_src,
        "pitches": n_both,
        "n_vs_LHH": n_l,
        "n_vs_RHH": n_r,
        "vs_LHB": mix_l,
        "vs_RHB": mix_r,
        "hand_used": {"vs_LHB": bool(mix_l), "vs_RHB": bool(mix_r)},
    }

    def patch_pitcher_row(row: dict) -> None:
        row["mlb_id"] = LABOY_ID
        row["player_id"] = LABOY_ID
        row["throws"] = "L"
        row["team"] = "PON"
        row["synergy_id"] = row.get("synergy_id") or LABOY_SYNERGY
        row["note"] = note
        row["window_used"] = (
            f"LBPRC 2026-27 {pit_row['ip']} IP (ERA {pit_row['era']}, {k} K / {bb} BB) + "
            f"Trackman {n_both} pitches for mix/movement/whiff"
        )
        row["source"] = src
        row["trackman_lbprc_source"] = track_src
        row["trackman_usage"] = trackman_usage
        row.setdefault("platoon", {})["vs_LHB"] = mix_l
        row.setdefault("platoon", {})["vs_RHB"] = mix_r
        chm = build_laboy_count_hand_mix(hand, pbp, row.get("count_hand_mix"))
        row["count_hand_mix"] = chm
        # overall count_mix from both
        row["count_mix"] = {
            "overall": usage_from_rows(both_rows),
        }
        # preserve winter/lbprc lines if present
        if not row.get("winter_line"):
            row["winter_line"] = pit.get("lbprc_line")
        if not row.get("lbprc_line"):
            row["lbprc_line"] = pit.get("lbprc_line")

    adv = load("advance_opposing_pitchers.json")
    ars = load("pregame_pitcher_arsenals.json")
    for bag, key in ((adv, "pitchers"), (ars, "pitchers")):
        for row in bag.get(key) or []:
            if row.get("name") == LABOY_NAME and (row.get("team") in (None, "PON") or row.get("mlb_id") in (LABOY_ID, -1154622184)):
                patch_pitcher_row(row)
    adv["updated"] = NOW
    ars["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv, compact=True)
    dump("pregame_pitcher_arsenals.json", ars, compact=True)

    # one-page
    one = load("pitcher_one_page.json")
    pon = one["teams"]["PON"]["pitchers"]
    # drop duplicate LaBoy rows with wrong id; keep one Laboy at front
    kept = []
    saw = False
    for p in pon:
        nm = (p.get("name") or "").replace("LaBoy", "Laboy")
        if nm == LABOY_NAME or p.get("name") in ("Jorhan Laboy", "Jorhan LaBoy"):
            if saw:
                continue
            saw = True
            p["name"] = LABOY_NAME
            p["name_display"] = "Laboy, Jorhan (l)"
            p["throws"] = "L"
            p["jersey"] = p.get("jersey") or "56"
            p["mlb_id"] = LABOY_ID
            p["player_id"] = LABOY_ID
            p["id"] = LABOY_ID
            p["notes"] = note
            p["needs_data"] = False
            p["appeared_lbprc"] = True
            p["freq_r"] = "FB 27%, CB 23%, CH 16%, SNK 14%"
            p["freq_l"] = "FB 35%, SL 22%, CB 18%, SNK 15%"
            # keep existing RISP R if present
            p["freq_risp_r"] = p.get("freq_risp_r") or "CH 40%, FB 30%, SNK 10%, CUT 10%"
            p["freq_html"] = (
                f'<span class="freq-r">RHH: {p["freq_r"]}</span><br>'
                f'<span class="freq-risp">RISP RHH: {p["freq_risp_r"]}</span><br>'
                f'<span class="freq-l">LHH: {p["freq_l"]}</span>'
            )
            p["velo"] = p.get("velo") or {
                "FB": "86-91\nSNK 86-90",
                "CB": "70-79",
                "SL": "76-87",
                "CH": "82-87",
                "CT": "83-88",
                "SPL": "",
            }
            kept.insert(0, p)
        else:
            kept.append(p)
    one["teams"]["PON"]["pitchers"] = kept
    one["updated"] = NOW
    dump("pitcher_one_page.json", one, compact=False)

    # notes stores
    for fname in ("pitcher_one_page_notes.json",):
        doc = load(fname)
        doc.setdefault("notes", {})["jorhanlaboy"] = note
        doc["updated"] = NOW
        dump(fname, doc, compact=False)

    gds = load("game_day_state.json")
    gds.setdefault("one_page_notes", {})["jorhanlaboy"] = note
    # confirm SP
    gds["strategy"]["teams"]["PON"]["sp"] = LABOY_ID
    gds["strategy"]["updated"] = NOW
    gds["updated"] = NOW
    dump("game_day_state.json", gds, compact=False)

    report["laboy"] = {
        "card_src": src,
        "bf_est": bf,
        "k_pct": k_pct,
        "bb_pct": bb_pct,
        "avg": avg,
        "wh_l": wh_l,
        "wh_r": wh_r,
        "wh": wh_both,
        "n_l": n_l,
        "n_r": n_r,
        "note": note,
        "count_hand_mix_overall_l": len(mix_l),
        "count_hand_mix_overall_r": len(mix_r),
        "gb_ops": "left null — no BIP/GB or SLG sample on LBPRC card line / PBP",
    }


# ---------------------------------------------------------------------------
# Hitter heatmap restore / refill
# ---------------------------------------------------------------------------


def git_heatmap_revs(limit: int = 80) -> list[str]:
    out = subprocess.check_output(
        ["git", "log", "--format=%H", f"-{limit}", "--", "data/advance_heatmaps.json"],
        cwd=ROOT,
        text=True,
    )
    return [x for x in out.strip().splitlines() if x]


def git_json(rev: str, path: str):
    raw = subprocess.check_output(["git", "show", f"{rev}:{path}"], cwd=ROOT, stderr=subprocess.DEVNULL)
    return json.loads(raw)


def heat_from_pbp_rows(rows: list[dict], *, pitcher_view_inches: bool = True) -> dict:
    g = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
    located = 0
    for r in rows:
        x = r.get("plateLocX")
        y = r.get("plateLocY")
        if x is None:
            x = r.get("x_in")
        if y is None:
            y = r.get("y_in")
        if x is None or y is None:
            continue
        if pitcher_view_inches:
            px = -(float(x) / 12.0)
            pz = float(y) / 12.0
        else:
            px = float(x)
            pz = float(y)
        zn = (pz - SZ_BOT_FT) / (SZ_TOP_FT - SZ_BOT_FT)
        col = binof(max(px, X_EDGES[0]), X_EDGES)
        row = 4 - binof(max(zn, Z_EDGES[0]), Z_EDGES)
        idx = row * 5 + col
        located += 1
        call = r.get("pitchCall") or ""
        if call in SWING_TM:
            g["swings"][idx] += 1
        if call in WHIFF_TM:
            g["whiffs"][idx] += 1
        if call == "InPlay":
            g["ab"][idx] += 1
            hr = str(r.get("hitResult") or "").lower()
            tb = (
                4
                if "home" in hr
                else 3
                if "triple" in hr
                else 2
                if "double" in hr
                else 1
                if "single" in hr
                else 0
            )
            g["tb"][idx] += tb
    g["located"] = located
    return g


def restore_hitter_heats(report: dict) -> None:
    hm = load("advance_heatmaps.json")
    hitters = hm.setdefault("hitters", {})
    before = Counter(blankish(v) for v in hitters.values())
    before["total"] = len(hitters)

    # Index current by key + best-by-name
    best_by_name: dict[str, tuple[str, dict]] = {}
    for k, v in hitters.items():
        name = v.get("name") or ""
        if not name:
            continue
        prev = best_by_name.get(name)
        if not prev or heat_located(v) > heat_located(prev[1]):
            best_by_name[name] = (k, v)

    restored = []
    revs = git_heatmap_revs(90)
    for rev in revs:
        try:
            hist = git_json(rev, "data/advance_heatmaps.json")
        except subprocess.CalledProcessError:
            continue
        for k, hv in (hist.get("hitters") or {}).items():
            if not isinstance(hv, dict):
                continue
            loc = heat_located(hv)
            if loc <= 0:
                continue
            cur = hitters.get(k)
            if cur is None:
                # only add if name missing or denser than name match
                name = hv.get("name") or ""
                if name and name in best_by_name and heat_located(best_by_name[name][1]) >= loc:
                    continue
                hitters[k] = deepcopy(hv)
                restored.append({"key": k, "name": hv.get("name"), "located": loc, "from": rev[:8], "action": "add"})
                if name:
                    best_by_name[name] = (k, hitters[k])
                continue
            if loc > heat_located(cur):
                # Prefer denser historical sample; keep team/name stamps from current when present
                merged = deepcopy(hv)
                for fld in ("name", "team", "mlb_id", "synergy_id"):
                    if cur.get(fld) and not merged.get(fld):
                        merged[fld] = cur[fld]
                hitters[k] = merged
                restored.append(
                    {
                        "key": k,
                        "name": merged.get("name"),
                        "located_before": heat_located(cur),
                        "located_after": loc,
                        "from": rev[:8],
                        "action": "replace_denser",
                        "sources": merged.get("sources"),
                    }
                )
                name = merged.get("name") or ""
                if name:
                    best_by_name[name] = (k, hitters[k])

    # Alias mlb: keys when synergy key was restored denser
    aliased = 0
    for h in load("advance_opposing_hitters.json").get("hitters") or []:
        sid = h.get("synergy_id")
        mlb = h.get("mlb_id")
        if not sid or not mlb or int(mlb) <= 0:
            continue
        syn = hitters.get(str(sid))
        mlb_key = f"mlb:{int(mlb)}"
        if syn and heat_located(syn) > heat_located(hitters.get(mlb_key)):
            hitters[mlb_key] = deepcopy(syn)
            hitters[mlb_key]["mlb_id"] = int(mlb)
            aliased += 1

    # Trackman PBP overlays when denser than current (coords required)
    pbp_filled = []
    pbp_candidates = [
        (
            "Anthony Garcia",
            "SAN",
            "5a4cb9b7c6deb2ec2b17a24e",
            571685,
            DATA / "trackman/batters_hand/garcia_anthony_pbp_all.json",
        ),
    ]
    # Also scan batters_hand *pbp* files
    for path in sorted((DATA / "trackman/batters_hand").glob("*pbp*.json")):
        try:
            rows = json.loads(path.read_text())
        except Exception:
            continue
        if not isinstance(rows, list) or not rows:
            continue
        # need plateLoc
        if not any(r.get("plateLocX") is not None or r.get("x_in") is not None for r in rows[:20]):
            continue
        stem = path.stem
        # try match name from advance
        pbp_candidates.append((stem, "", "", 0, path))

    throws_map_unused = None  # silence lint
    del throws_map_unused

    for name, team, sid, mlb, path in pbp_candidates:
        if not path.exists():
            continue
        rows = json.loads(path.read_text())
        if isinstance(rows, dict):
            rows = rows.get("rows") or rows.get("pitches") or []
        if not rows or not any(r.get("plateLocX") is not None or r.get("x_in") is not None for r in rows):
            continue
        # split by pitcher hand when present
        r_rows = [r for r in rows if str(r.get("p_throws") or r.get("pitcherHand") or "").upper()[:1] == "R"]
        l_rows = [r for r in rows if str(r.get("p_throws") or r.get("pitcherHand") or "").upper()[:1] == "L"]
        if not r_rows and not l_rows:
            # unknown hand — put all on vs_r only if we have a known name target
            if not sid:
                continue
            gr = heat_from_pbp_rows(rows)
            gl = {k: [0] * 25 for k in ("tb", "ab", "whiffs", "swings")}
            gl["located"] = 0
        else:
            gr = heat_from_pbp_rows(r_rows)
            gl = heat_from_pbp_rows(l_rows)
        loc = gr["located"] + gl["located"]
        if loc <= 0:
            continue
        keys = []
        if sid:
            keys.append(str(sid))
        if mlb and int(mlb) > 0:
            keys.append(f"mlb:{int(mlb)}")
        if not keys:
            continue
        for key in keys:
            cur = hitters.get(key)
            if heat_located(cur) >= loc:
                continue
            hitters[key] = {
                "located": loc,
                "vs_r": gr,
                "vs_l": gl,
                "name": name if name and " " in name else (cur or {}).get("name") or name,
                "team": team or (cur or {}).get("team"),
                "window": "Trackman LBPRC PBP",
                "window_used": f"Trackman PBP {path.name} n={len(rows)}",
                "raw": len(rows),
                "kept": loc,
                "sources": {"Trackman LBPRC PBP": len(rows)},
            }
            pbp_filled.append({"key": key, "name": hitters[key]["name"], "located": loc, "file": path.name})

    hm["hitters"] = hitters
    hm["updated"] = NOW
    # refresh coverage counts
    with_maps = sum(1 for v in hitters.values() if heat_located(v) > 0)
    hm["coverage"] = dict(hm.get("coverage") or {})
    hm["coverage"]["hitters"] = len({v.get("name") for v in hitters.values() if v.get("name")})
    hm["coverage"]["hitters_with_maps"] = with_maps
    dump("advance_heatmaps.json", hm, compact=True)

    after = Counter(blankish(v) for v in hitters.values())
    after["total"] = len(hitters)

    # official-active-ish: today's SAN+PON strategy pools + Active status
    gds = load("game_day_state.json")
    card = load("pregame_card_stats.json")
    by_id = {int(p["id"]): p for p in card.get("players") or [] if p.get("id") is not None}
    focus_ids = []
    for team in ("SAN", "PON"):
        st = gds["strategy"]["teams"][team]
        if st.get("sp"):
            focus_ids.append(int(st["sp"]))
        for slot in (st.get("lineup") or []) + (st.get("bench") or []):
            if isinstance(slot, dict) and slot.get("id") is not None:
                focus_ids.append(int(slot["id"]))
            elif isinstance(slot, int):
                focus_ids.append(int(slot))
    for p in card.get("players") or []:
        if p.get("role") == "H" and p.get("status") == "Active" and p.get("id") is not None:
            focus_ids.append(int(p["id"]))
    focus_ids = sorted(set(focus_ids))

    def resolve_heat(pid: int, name: str | None):
        # try mlb key, then name
        for key in (f"mlb:{pid}", str(pid)):
            if key in hitters and heat_located(hitters[key]) > 0:
                return key, hitters[key]
        # synergy via advance
        for h in load("advance_opposing_hitters.json").get("hitters") or []:
            if int(h.get("mlb_id") or 0) == pid or h.get("name") == name:
                sid = h.get("synergy_id")
                if sid and sid in hitters:
                    return sid, hitters[sid]
        if name:
            for k, v in hitters.items():
                if v.get("name") == name:
                    return k, v
        return None, None

    focus_before = Counter()
    focus_after = []
    # recompute focus against AFTER state only for after; before was approximate from pre-restore snapshot
    # We stored before overall; for focus after:
    still_blank = []
    for pid in focus_ids:
        p = by_id.get(pid)
        if not p or p.get("role") != "H":
            continue
        key, rec = resolve_heat(pid, p.get("name"))
        state = blankish(rec)
        focus_after.append(
            {
                "id": pid,
                "name": p.get("name"),
                "team": p.get("team"),
                "state": state,
                "located": heat_located(rec),
                "key": key,
            }
        )
        if state in ("blank", "sparse") and heat_located(rec) == 0:
            still_blank.append(
                {
                    "id": pid,
                    "name": p.get("name"),
                    "team": p.get("team"),
                    "why": "no Synergy/MLB/MiLB/Trackman location sample in caches or git history",
                }
            )
        elif state == "sparse":
            still_blank.append(
                {
                    "id": pid,
                    "name": p.get("name"),
                    "team": p.get("team"),
                    "why": f"only {heat_located(rec)} located pitches after denser-merge (no larger sample found)",
                    "located": heat_located(rec),
                }
            )

    # overall still blank names
    overall_blank = []
    for k, v in hitters.items():
        if blankish(v) == "blank":
            overall_blank.append({"key": k, "name": v.get("name"), "team": v.get("team"), "why": "empty grids; no denser git/Trackman sample"})

    report["heatmaps"] = {
        "before": dict(before),
        "after": dict(after),
        "restored_n": len(restored),
        "restored_sample": restored[:40],
        "aliased_mlb_keys": aliased,
        "pbp_filled": pbp_filled,
        "focus_after": focus_after,
        "still_blank_or_sparse_focus": still_blank,
        "overall_blank": overall_blank,
        "sources": [
            "git history data/advance_heatmaps.json (prefer max located)",
            "advance_opposing_hitters synergy→mlb aliases",
            "Trackman batters_hand *pbp* with plateLoc when denser",
        ],
    }
    # stash for before focus — approximate from report caller
    report["_focus_ids"] = focus_ids


def audit_before() -> dict:
    hm = load("advance_heatmaps.json")
    hitters = hm.get("hitters") or {}
    c = Counter(blankish(v) for v in hitters.values())
    c["total"] = len(hitters)
    return dict(c)


def main() -> None:
    before = audit_before()
    report: dict = {"updated": NOW, "before_heatmaps": before}
    wire_laboy(report)
    restore_hitter_heats(report)
    report["ASSET_V"] = bump_asset_v()
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        "ASSET_V": report["ASSET_V"],
        "laboy_note": report["laboy"]["note"],
        "heat_before": report["before_heatmaps"],
        "heat_after": report["heatmaps"]["after"],
        "restored_n": report["heatmaps"]["restored_n"],
        "still_focus": report["heatmaps"]["still_blank_or_sparse_focus"],
        "overall_blank": report["heatmaps"]["overall_blank"],
    }, indent=2))


if __name__ == "__main__":
    main()
