#!/usr/bin/env python3
"""Set the Mayaguez pitcher roster to the Dec 28, 2026 lineup card.

Card pitchers, in card order:
  C. Greene, F. Abad, L. Ramos, M. Ausua, S. Colon, S. Bentz, L. Quinones,
  C. Francisco, K. Mella, A. Reyes, L. Vega, R. Kelly, M. Flynn.

C. Greene is Conner Greene (MLBAM 641632, RHP), signed by Mayaguez on Dec 26.
Pitch mix and heat map come from his 2026 LIDOM StatsAPI feeds (pitch tracking
present). Mexican League 2026 has a season line but no pitch types or velocity.
Throws stay with StatsAPI / existing scouting rows. The card marks Quinones and
Vega as L; StatsAPI lists both as R, so throws are not flipped.

Off-card Mayaguez pitchers are removed from the official active list and set
Inactive on the LBPRC roster. Their advance rows stay in the file.
"""
from __future__ import annotations

import json
import sys
import time
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import build_ligapr_daily as ligapr  # noqa: E402
import dec21_new_player_pull as pull  # noqa: E402

DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec28_may_pitcher_roster_report.json"
NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
GREENE_ID = 641632

# Card order. Jersey blank on the card keeps the existing number.
CARD = [
    {"name": "Conner Greene", "id": GREENE_ID, "jersey": "", "throws": "R", "card": "C. Greene"},
    {"name": "Fernando Abad", "id": 472551, "jersey": "44", "throws": "L", "card": "F. Abad"},
    {"name": "Luis Ramos", "id": 624401, "jersey": "39", "throws": "L", "card": "L. Ramos"},
    {"name": "Miguel Ausua", "id": 682118, "jersey": "61", "throws": "L", "card": "M. Ausua"},
    {"name": "Shadai Colon", "id": -198603702, "jersey": "69", "throws": "L", "card": "S. Colon"},
    {"name": "Sebastian Bentz", "id": 694547, "jersey": "46", "throws": "L", "card": "S. Bentz"},
    {"name": "Luis Quiñones", "id": 687879, "jersey": "51", "throws": "R", "card": "L. Quinones"},
    {"name": "Carlos Francisco", "id": 687956, "jersey": "66", "throws": "R", "card": "C. Francisco"},
    {"name": "Keury Mella", "id": 622492, "jersey": "40", "throws": "R", "card": "K. Mella"},
    {"name": "Angel Reyes", "id": 681938, "jersey": "34", "throws": "R", "card": "A. Reyes"},
    {"name": "Lucas Vega", "id": 837223, "jersey": "54", "throws": "R", "card": "L. Vega"},
    {"name": "Rafael Kelly", "id": 670908, "jersey": "52", "throws": "R", "card": "R. Kelly"},
    {"name": "Michael Flynn", "id": 663901, "jersey": "45", "throws": "R", "card": "M. Flynn"},
]
CARD_IDS = {p["id"] for p in CARD}
CARD_NAMES = {ligapr.norm_name(p["name"]) for p in CARD}


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def dump(name: str, doc, compact: bool = False) -> None:
    path = DATA / name
    if compact:
        path.write_text(json.dumps(doc, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    else:
        path.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def season_line(season: int, sport: int, league: str, source: str) -> dict:
    doc = pull.cached_json(
        f"season_{GREENE_ID}_{season}_{sport}.json",
        f"https://statsapi.mlb.com/api/v1/people/{GREENE_ID}/stats?stats=season&group=pitching&season={season}&sportId={sport}",
    )
    splits = [s for st in doc.get("stats") or [] for s in st.get("splits") or []]
    if not splits:
        raise SystemExit(f"no season line for Greene {season} sport {sport}")
    s = splits[0]
    st = s.get("stat") or {}
    ip = st.get("inningsPitched")
    outs = None
    if ip is not None:
        whole, _, frac = str(ip).partition(".")
        outs = int(whole) * 3 + int(frac or 0)
    k = st.get("strikeOuts")
    bb = st.get("baseOnBalls")
    return {
        "team": (s.get("team") or {}).get("abbreviation") or (s.get("team") or {}).get("name"),
        "team_name": (s.get("team") or {}).get("name"),
        "season": str(season),
        "league": league,
        "league_name": (s.get("league") or {}).get("name") or league,
        "level": league,
        "ip": ip,
        "outs": outs,
        "g": st.get("gamesPlayed"),
        "gs": st.get("gamesStarted"),
        "w": st.get("wins"),
        "l": st.get("losses"),
        "sv": st.get("saves"),
        "k": k,
        "bb": bb,
        "k9": st.get("strikeoutsPer9Inn"),
        "bb9": st.get("walksPer9Inn"),
        "era": st.get("era"),
        "whip": st.get("whip"),
        "h": st.get("hits"),
        "hr": st.get("homeRuns"),
        "er": st.get("earnedRuns"),
        "source": source,
    }


def greene_packet() -> tuple[dict, dict, dict]:
    pull.CACHE = DATA / "_dec28_greene_cache"
    rows = pull.pitch_rows(GREENE_ID, "pitcher", 17, 2026, "LIDOM 2026")
    tracked = [r for r in rows if r["type"] not in pull.SKIP_TYPES]
    if len(tracked) < 40:
        raise SystemExit(f"LIDOM pitch sample too thin: {len(tracked)}")
    src = "MLB StatsAPI pitch tracking, LIDOM 2026 Leones del Escogido"
    built = pull.build_arsenal(rows, "R", src)
    heat = pull.heat(rows, "bat_side")
    heat.update({
        "name": "Conner Greene",
        "team": "MAY",
        "mlb_id": GREENE_ID,
        "window": "LIDOM 2026",
        "window_used": "LIDOM 2026",
        "sources": [src],
    })
    summer = season_line(2026, 23, "LMB", "MLB StatsAPI Mexican League 2026 season")
    winter = season_line(2026, 17, "LIDOM", "MLB StatsAPI LIDOM 2026 season")
    adv = {
        "name": "Conner Greene",
        "team": "MAY",
        "throws": "R",
        "player_id": GREENE_ID,
        "mlb_id": GREENE_ID,
        "synergy_id": None,
        "pitches": built["pitches"],
        "arsenal": built["arsenal"],
        "platoon": built["platoon"],
        "count_mix": built["count_mix"],
        "usage_by_count": built["usage_by_count"],
        "count_hand_mix": built["count_hand_mix"],
        "hand_n": built["hand_n"],
        "summer_line": summer,
        "winter_line": winter,
        "lbprc_line": None,
        "view": "hitter",
        "roster_status": "Active",
        "jersey": "",
        "source": src,
        "note": (
            "Signed by Mayaguez Dec 26 from Leones del Escogido. "
            "Arsenal and heat map are LIDOM 2026 pitch tracking. "
            "Mexican League 2026 feeds have locations only, no pitch type or velocity. "
            "No LBPRC line yet. Card lists him first with no jersey."
        ),
    }
    arsenal = {k: deepcopy(v) for k, v in adv.items() if k != "roster_status"}
    return adv, arsenal, heat


def sync_official(report: dict) -> None:
    off = load("official_active_pitchers.json")
    before = [r["name"] for r in off["teams"]["MAY"]]
    off["teams"]["MAY"] = [
        {"id": p["id"], "name": p["name"], "jersey": p["jersey"], "throws": p["throws"]}
        for p in CARD
    ]
    off["updated"] = NOW
    off["note"] = (
        (off.get("note") or "")
        + " Dec 28 MAY pitcher card: 13 arms, Greene added, Ausua #61, Vega #54, Kelly #52; "
        "off-card Goddard, Stofel, Goudeau, Taguchi, Demurias, Imai."
    )
    dump("official_active_pitchers.json", off)
    report["official_before"] = before
    report["official_after"] = [r["name"] for r in off["teams"]["MAY"]]


def sync_roster(report: dict) -> None:
    rost = load("lbprc_2025_rosters.json")
    may = rost["688"]
    by_id = {int(p["id"]): p for p in may["players"] if p.get("id") is not None}
    activated, inactivated, jersey_changes = [], [], []
    if GREENE_ID not in by_id:
        may["players"].append({
            "name": "Conner Greene",
            "position": "P",
            "jersey": "",
            "status": "Active",
            "id": GREENE_ID,
            "throws": "R",
            "bats": "R",
        })
        activated.append("Conner Greene")
        by_id[GREENE_ID] = may["players"][-1]
    for p in CARD:
        row = by_id.get(p["id"])
        if row is None:
            # Colon / name fallback
            row = next((r for r in may["players"] if ligapr.norm_name(r.get("name")) == ligapr.norm_name(p["name"])), None)
        if row is None:
            raise SystemExit(f"roster missing {p['name']}")
        if row.get("status") != "Active":
            row["status"] = "Active"
            activated.append(row["name"])
        if p["jersey"] and str(row.get("jersey") or "") != p["jersey"]:
            jersey_changes.append({"name": row["name"], "from": row.get("jersey"), "to": p["jersey"]})
            row["jersey"] = p["jersey"]
        if not row.get("throws"):
            row["throws"] = p["throws"]
    for row in may["players"]:
        if not ligapr._is_pitcher_roster_pos(row.get("position")):
            continue
        pid = int(row["id"]) if row.get("id") is not None else None
        on_card = pid in CARD_IDS or ligapr.norm_name(row.get("name")) in CARD_NAMES
        if row.get("status") == "Active" and not on_card:
            row["status"] = "Inactive"
            inactivated.append(row["name"])
    dump("lbprc_2025_rosters.json", rost)
    report["roster"] = {
        "activated": activated,
        "inactivated": inactivated,
        "jersey_changes": jersey_changes,
    }


def sync_pitcher_files(adv_row: dict, arsenal_row: dict, heat: dict, report: dict) -> None:
    adv = load("advance_opposing_pitchers.json")
    ars = load("pregame_pitcher_arsenals.json")

    def upsert(rows, new):
        for i, r in enumerate(rows):
            ids = {r.get("player_id"), r.get("mlb_id"), r.get("id")}
            if GREENE_ID in ids or (ligapr.norm_name(r.get("name")) == "connergreene" and r.get("team") == "MAY"):
                rows[i] = new
                return "update"
        rows.append(new)
        return "add"

    report["advance_greene"] = upsert(adv["pitchers"], adv_row)
    report["arsenal_greene"] = upsert(ars["pitchers"], arsenal_row)

    jersey_by_name = {ligapr.norm_name(p["name"]): p for p in CARD}
    for rows in (adv["pitchers"], ars["pitchers"]):
        for r in rows:
            if r.get("team") != "MAY":
                continue
            key = ligapr.norm_name(r.get("name"))
            if key in jersey_by_name:
                r["roster_status"] = "Active"
                if jersey_by_name[key]["jersey"]:
                    r["jersey"] = jersey_by_name[key]["jersey"]
            elif r.get("roster_status") != "Inactive":
                r["roster_status"] = "Inactive"
    adv["updated"] = NOW
    ars["updated"] = NOW
    dump("advance_opposing_pitchers.json", adv)
    dump("pregame_pitcher_arsenals.json", ars, compact=True)

    hm = load("advance_heatmaps.json")
    hm["pitchers"][str(GREENE_ID)] = heat
    hm["updated"] = NOW
    dump("advance_heatmaps.json", hm, compact=True)
    report["heat_located"] = heat.get("located")
    report["lidom_pitches"] = adv_row["pitches"]
    report["arsenal"] = [
        {"type": p["type"], "pitches": p["pitches"], "usage": p["usage"], "velo": p["velo"]}
        for p in adv_row["arsenal"]
    ]


def sync_one_page(report: dict) -> None:
    built = ligapr.build_pitcher_one_page()
    one = load("pitcher_one_page.json")
    may = built["teams"]["MAY"]
    # Keep the published one-page order rule, but stamp card jerseys.
    jersey = {ligapr.norm_name(p["name"]): p["jersey"] for p in CARD}
    for row in may["pitchers"]:
        key = ligapr.norm_name(row.get("name"))
        if key in jersey and jersey[key]:
            row["jersey"] = jersey[key]
    one["teams"]["MAY"] = may
    one["updated"] = NOW
    one["generated"] = NOW
    dump("pitcher_one_page.json", one)
    active = [r["name"] for r in may["pitchers"] if ligapr.norm_name(r["name"]) in CARD_NAMES or r.get("mlb_id") in CARD_IDS]
    report["one_page_may_rows"] = len(may["pitchers"])
    report["one_page_card_present"] = active
    greene = next((r for r in may["pitchers"] if r.get("mlb_id") == GREENE_ID), None)
    report["greene_one_page"] = None if not greene else {
        "needs_data": greene.get("needs_data"),
        "freq_r": greene.get("freq_r"),
        "freq_l": greene.get("freq_l"),
        "velo": greene.get("velo"),
        "throws": greene.get("throws"),
    }


def sync_jerseys(report: dict) -> None:
    game = load("game_day_state.json")
    overrides = game.setdefault("jersey_overrides", {})
    changed = {}
    for p in CARD:
        if not p["jersey"]:
            continue
        key = str(p["id"])
        if overrides.get(key) != p["jersey"] and key in overrides:
            changed[p["name"]] = {"from": overrides.get(key), "to": p["jersey"]}
            overrides[key] = p["jersey"]
        elif p["name"] in ("Miguel Ausua", "Lucas Vega", "Rafael Kelly"):
            if overrides.get(key) != p["jersey"]:
                changed[p["name"]] = {"from": overrides.get(key), "to": p["jersey"]}
                overrides[key] = p["jersey"]
    dump("game_day_state.json", game)
    report["jersey_overrides"] = changed


def main() -> None:
    report = {"updated": NOW, "source": "Mayaguez lineup card Monday December 28, 2026"}
    adv_row, arsenal_row, heat = greene_packet()
    sync_official(report)
    sync_roster(report)
    sync_pitcher_files(adv_row, arsenal_row, heat, report)
    sync_one_page(report)
    sync_jerseys(report)
    report["summer_line"] = adv_row["summer_line"]
    report["winter_line"] = adv_row["winter_line"]
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "official": report["official_after"],
        "inactivated": report["roster"]["inactivated"],
        "greene_pitches": report["lidom_pitches"],
        "heat": report["heat_located"],
        "one_page": report["greene_one_page"],
    }, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
