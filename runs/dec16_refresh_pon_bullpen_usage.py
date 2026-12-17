#!/usr/bin/env python3
"""Dec 16: refresh live bullpen_usage.json and enrich PON with StatsAPI pitch counts.

- Rebuilds 2026-27 live grids from ligapr boxscores (same path as daily cron).
- Matches PON columns to cached StatsAPI live feeds for numberOfPitches.
- Merges PON name variants (Quiñonez/Quinones, Torres S-N, Duprey spelling).
- Prefers card/official display names for today's available pen + Laboy SP.
- Bumps ASSET_V in pregame.html.

PON last completed game before tonight's SAN@PON is 12/13 (12/14 reassignment;
12/15 no PON game). StatsAPI pk 872056 is the same contest as ligapr #721
(CAG 5-2 / Bermudez-Garcia-Trabacchi), not a fresh 12/14 outing.
"""

from __future__ import annotations

import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_ligapr_daily as ligapr  # noqa: E402
DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec16_refresh_pon_bullpen_usage_report.json"

# Today's card available pen (SP Laboy excluded from pen) + display names.
CARD_PEN_DISPLAY = {
    "haroldcortijo": "Harold Cortijo",
    "ericgarcia": "Eric Garcia",
    "juniorcerda": "Junior Cerda",
    "nicktrabacchi": "Nick Trabacchi",
    "andrewmarrero": "Andrew Marrero",
    "lennytorres": "Lenny Torres Jr.",
    "johnaponte": "John Aponte",
    "hectorquinones": "Hector Quinones",
    "hectorquinonez": "Hector Quinones",
    "alexbustamante": "Alex Bustamante",
    "alexclaudio": "Alex Claudio",
    "omarmelendez": "Omar Melendez",
    "juliotorres": "Julio Torres",
    "sydneyduprey": "Sydney Duprey",
    "sidneyduprey": "Sydney Duprey",
}
STARTER_DISPLAY = {
    "jorhanlaboy": "Jorhan Laboy",
    "jonathanbermudez": "Jonathan Bermudez",
    "kaiyokogawa": "Kai Yokogawa",
    "kaiyokowaga": "Kai Yokogawa",
    "kyoheiyamashiro": "Kyohei Yamashiro",
    "keitomatsuura": "Keito Matsuura",
    "omarmelendez": "Omar Melendez",
}

# Strip ligapr "S-2" / "S-3" suffix noise and fold Quinonez → Quinones.
ALIAS_TO_CANON = {
    "hectorquinonez": "hectorquinones",
    "sidneyduprey": "sydneyduprey",
    "kaiyokowaga": "kaiyokogawa",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\s*\([^)]*\)\s*", " ", value)
    value = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", value, flags=re.I)
    # Drop ligapr save-notation tails: "Lenny Torres S-3"
    value = re.sub(r"\bs[-\s]?\d+\b", "", value, flags=re.I)
    key = re.sub(r"[^a-z0-9]", "", value.lower())
    return ALIAS_TO_CANON.get(key, key)


def display_name(name: str, *, starter: bool = False) -> str:
    key = norm(name)
    if key in CARD_PEN_DISPLAY:
        return CARD_PEN_DISPLAY[key]
    if starter and key in STARTER_DISPLAY:
        return STARTER_DISPLAY[key]
    if key in STARTER_DISPLAY:
        return STARTER_DISPLAY[key]
    # Title-case ligapr ALL CAPS without inventing new spellings.
    if name and name == name.upper() and any(c.isalpha() for c in name):
        cleaned = re.sub(r"\s+S-\d+\s*$", "", name, flags=re.I).strip()
        return cleaned.title()
    return re.sub(r"\s+S-\d+\s*$", "", name or "", flags=re.I).strip() or name


def ip_cell(ip: str | None, pitches: int | None) -> str | None:
    if not ip and pitches is None:
        return None
    ip_s = str(ip).rstrip("0").rstrip(".") if isinstance(ip, float) else str(ip or "").strip()
    # Normalize 6.0 → 6, 1.0 → 1 for display consistency with ligapr
    if re.fullmatch(r"\d+\.0", ip_s):
        ip_s = ip_s[:-2]
    if pitches is not None:
        return f"{ip_s} IP / {int(pitches)}"
    return f"{ip_s} IP" if ip_s else None


def load_pon_feeds() -> dict[int, dict[str, Any]]:
    """pk → {date, scores, arms: [{norm, ip, pitches, starter, name}]}"""
    out: dict[int, dict[str, Any]] = {}
    for path in ROOT.joinpath("runs").rglob("feed_872*.json"):
        try:
            feed = json.loads(path.read_text())
        except Exception:
            continue
        pk = feed.get("gamePk") or (feed.get("gameData") or {}).get("game", {}).get("pk")
        if pk is None or int(pk) in out:
            continue
        teams = (feed.get("liveData") or {}).get("boxscore", {}).get("teams") or {}
        pon_side = None
        for side in ("home", "away"):
            if (teams.get(side) or {}).get("team", {}).get("id") == 689:
                pon_side = side
                break
        if not pon_side:
            continue
        arms = []
        for idx, pid in enumerate((teams[pon_side].get("pitchers") or [])):
            pl = teams[pon_side].get("players", {}).get(f"ID{pid}") or {}
            pst = (pl.get("stats") or {}).get("pitching") or {}
            nm = (pl.get("person") or {}).get("fullName") or ""
            pitches = pst.get("numberOfPitches") or pst.get("pitchesThrown")
            arms.append(
                {
                    "name": nm,
                    "norm": norm(nm),
                    "ip": str(pst.get("inningsPitched") or "").strip(),
                    "pitches": int(pitches) if pitches is not None else None,
                    "starter": idx == 0,
                }
            )
        away_r = (teams["away"].get("teamStats") or {}).get("batting", {}).get("runs")
        home_r = (teams["home"].get("teamStats") or {}).get("batting", {}).get("runs")
        if pon_side == "home":
            score_for, score_against = home_r, away_r
        else:
            score_for, score_against = away_r, home_r
        out[int(pk)] = {
            "pk": int(pk),
            "date": (feed.get("gameData") or {}).get("datetime", {}).get("officialDate"),
            "score_for": score_for,
            "score_against": score_against,
            "arms": arms,
            "path": str(path.relative_to(ROOT)),
        }
    return out


def match_feed(game: dict[str, Any], feeds: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
    sf, sa = game.get("score_for"), game.get("score_against")
    starter_n = norm(game.get("starter") or "")
    candidates = []
    for f in feeds.values():
        if f.get("score_for") != sf or f.get("score_against") != sa:
            continue
        f_starter = f["arms"][0]["norm"] if f["arms"] else ""
        if starter_n and f_starter == starter_n:
            candidates.append(f)
        elif starter_n and any(a["norm"] == starter_n for a in f["arms"]):
            candidates.append(f)
    if not candidates:
        # Date + starter fallback (handles ligapr typo Yokowaga)
        for f in feeds.values():
            if f.get("date") != game.get("date"):
                continue
            f_starter = f["arms"][0]["norm"] if f["arms"] else ""
            if starter_n and (f_starter == starter_n or starter_n.startswith(f_starter[:8])):
                candidates.append(f)
    if not candidates:
        return None
    # Prefer feed whose date matches ligapr column date when multiple
    same_date = [c for c in candidates if c.get("date") == game.get("date")]
    return (same_date or candidates)[0]


def merge_arm_rows(rows: list[dict[str, Any]], n_games: int) -> list[dict[str, Any]]:
    merged: dict[str, dict[str, Any]] = {}
    for r in rows:
        key = norm(r.get("name") or "")
        if not key:
            continue
        slot = merged.setdefault(
            key,
            {
                "name": display_name(r.get("name") or ""),
                "last_app": None,
                "last_app_game_id": None,
                "cells": [None] * n_games,
            },
        )
        # Prefer card/official display
        slot["name"] = display_name(r.get("name") or slot["name"])
        cells = r.get("cells") or []
        for i, cell in enumerate(cells):
            if cell and not slot["cells"][i]:
                slot["cells"][i] = cell
            elif cell and slot["cells"][i]:
                # Prefer cell that includes pitch count
                if "/" in str(cell) and "/" not in str(slot["cells"][i]):
                    slot["cells"][i] = cell
        # Keep earliest (most recent column) last_app among merged
        if r.get("last_app") and (
            slot["last_app"] is None
            or _last_app_rank(r.get("last_app")) > _last_app_rank(slot["last_app"])
        ):
            slot["last_app"] = r["last_app"]
            slot["last_app_game_id"] = r.get("last_app_game_id")
    return sorted(
        merged.values(),
        key=lambda r: (
            next((i for i, c in enumerate(r.get("cells") or []) if c), n_games),
            (r.get("name") or "").split()[-1].lower(),
            (r.get("name") or "").lower(),
        ),
    )


def _last_app_rank(label: str | None) -> tuple[int, int, int]:
    """Higher tuple = more recent (Dec > Nov)."""
    m = re.search(r"(\d{1,2})/(\d{1,2})\s*$", str(label or ""))
    if not m:
        return (0, 0, 0)
    month, day = int(m.group(1)), int(m.group(2))
    year_ord = 1 if month >= 11 else 2  # Nov/Dec winter first half; Jan+ second
    return (year_ord, month, day)


def enrich_pon(pack: dict[str, Any], feeds: dict[int, dict[str, Any]]) -> dict[str, Any]:
    games = pack.get("games") or []
    matches = []
    pitch_by_gi: dict[int, dict[str, int]] = {}
    for gi, g in enumerate(games):
        feed = match_feed(g, feeds)
        if not feed:
            matches.append({"game_id": g.get("game_id"), "pk": None})
            continue
        matches.append(
            {
                "game_id": g.get("game_id"),
                "pk": feed["pk"],
                "date": feed.get("date"),
                "path": feed.get("path"),
                "n_arms": len(feed["arms"]),
            }
        )
        pitch_by_gi[gi] = {
            a["norm"]: a["pitches"]
            for a in feed["arms"]
            if a.get("pitches") is not None
        }
        # Fix starter display typos on column headers
        if g.get("starter"):
            g["starter"] = display_name(g["starter"], starter=True)

    def enrich_section(rows: list[dict[str, Any]], *, starters: bool) -> list[dict[str, Any]]:
        out = []
        for r in rows:
            name = display_name(r.get("name") or "", starter=starters)
            key = norm(name)
            cells = list(r.get("cells") or [None] * len(games))
            while len(cells) < len(games):
                cells.append(None)
            for gi, cell in enumerate(cells):
                if not cell:
                    continue
                # Parse existing IP
                m = re.match(r"^\s*([\d.]+)\s*IP", str(cell))
                ip = m.group(1) if m else None
                pitches = pitch_by_gi.get(gi, {}).get(key)
                cells[gi] = ip_cell(ip, pitches)
            out.append(
                {
                    "name": name,
                    "last_app": r.get("last_app"),
                    "last_app_game_id": r.get("last_app_game_id"),
                    "cells": cells,
                }
            )
        return merge_arm_rows(out, len(games))

    pack["starters"] = enrich_section(pack.get("starters") or [], starters=True)
    pack["relievers"] = enrich_section(pack.get("relievers") or [], starters=False)

    # Recompute last_app from cells (most recent non-null column) after merge
    for section in ("starters", "relievers"):
        for r in pack[section]:
            for gi, cell in enumerate(r.get("cells") or []):
                if cell:
                    r["last_app"] = games[gi].get("label")
                    r["last_app_game_id"] = games[gi].get("game_id")
                    break

    notes = list(pack.get("notes") or [])
    note = (
        "Pitch counts (IP / N) from StatsAPI live feeds matched to ligapr boxscores. "
        "Name variants merged (Quiñonez/Quinones, Torres S-N, Duprey). "
        "Card available pen as of 12/16 SAN@PON; SP Jorhan Laboy."
    )
    if note not in notes:
        notes.append(note)
    # Keep suspended-resume note if present from builder
    pack["notes"] = notes
    pack["pitch_count_matches"] = matches
    return pack


def prioritize_card_relievers(pack: dict[str, Any]) -> None:
    """Sort relievers: card-available arms with recent work first, then others."""
    card_keys = set(CARD_PEN_DISPLAY)
    rel = pack.get("relievers") or []

    def sort_key(r: dict[str, Any]):
        key = norm(r.get("name") or "")
        on_card = 0 if key in card_keys else 1
        last_idx = next((i for i, c in enumerate(r.get("cells") or []) if c), 99)
        return (on_card, last_idx, (r.get("name") or "").split()[-1].lower())

    pack["relievers"] = sorted(rel, key=sort_key)


def bump_asset_v() -> str:
    path = ROOT / "pregame.html"
    text = path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, num = m.group(1), int(m.group(2))
    new = f"san{num + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    path.write_text(text)
    return f"{old} -> {new}"


def touch_game_day_note() -> None:
    path = DATA / "game_day_state.json"
    gds = json.loads(path.read_text())
    gds["updated"] = now_iso()
    note = gds.get("note") or ""
    tag = "PON bullpen usage refreshed 12/16 (ligapr + StatsAPI pitch counts through 12/13)."
    if "PON bullpen usage refreshed 12/16" not in note:
        gds["note"] = (note + " " + tag).strip()
    path.write_text(json.dumps(gds, indent=2, ensure_ascii=False) + "\n")


def summarize_pon(pack: dict[str, Any]) -> list[dict[str, Any]]:
    card = set(CARD_PEN_DISPLAY)
    rows = []
    for r in pack.get("relievers") or []:
        key = norm(r.get("name") or "")
        if key not in card and key not in {"connerfloyd", "juanmarcano", "keitomatsuura"}:
            # Still include recent non-card arms briefly
            if not any((r.get("cells") or [])[:5]):
                continue
        apps = [c for c in (r.get("cells") or []) if c]
        rows.append(
            {
                "name": r.get("name"),
                "on_card_pen": key in card,
                "last_app": r.get("last_app"),
                "recent_cells": (r.get("cells") or [])[:5],
                "apps_in_window": len(apps),
            }
        )
    return rows


def load_or_rebuild_bullpen() -> tuple[dict[str, Any], str]:
    """Prefer a live ligapr rebuild; fall back to enriching the on-disk file."""
    existing = json.loads((DATA / "bullpen_usage.json").read_text())
    try:
        print("rebuilding live bullpen usage from ligapr…")
        info = ligapr.resolve_league(ligapr.CURRENT_LEAGUE_ID)
        bullpen = ligapr.build_bullpen_usage(
            ligapr.CURRENT_LEAGUE_ID,
            info["subleague_id"],
            season=ligapr.SEASON_LABEL,
            max_pages=3,
            schedule_file="lbprc_2026_27_schedule.json",
        )
        pon_games = len((bullpen.get("teams") or {}).get("PON", {}).get("games") or [])
        if pon_games == 0:
            raise RuntimeError("ligapr returned 0 PON games")
        bullpen["tab"] = "live"
        bullpen["season_display"] = "2026-27 LBPRC (live)"
        return bullpen, "ligapr_rebuild"
    except Exception as exc:
        print(f"ligapr rebuild unavailable ({exc}); enriching existing bullpen_usage.json")
        if not (existing.get("teams") or {}).get("PON", {}).get("games"):
            raise SystemExit("existing bullpen_usage.json has no PON games")
        return existing, "enrich_existing"


def main() -> int:
    bullpen, mode = load_or_rebuild_bullpen()
    feeds = load_pon_feeds()
    print(f"mode={mode}; loaded {len(feeds)} cached PON StatsAPI feeds")
    pon = bullpen.get("teams", {}).get("PON")
    if not pon:
        raise SystemExit("PON missing from bullpen data")

    enrich_pon(pon, feeds)
    prioritize_card_relievers(pon)
    matches = pon.pop("pitch_count_matches", [])

    # Re-apply suspended-resume last_app after merge (builder already ran on rebuild;
    # on enrich path the existing file should already have notes — re-run to be safe).
    ligapr.apply_suspended_resume_last_app({"PON": pon})

    bullpen["updated"] = now_iso()
    bullpen["tab"] = "live"
    bullpen["season_display"] = bullpen.get("season_display") or "2026-27 LBPRC (live)"
    bullpen["note"] = (
        "Cells are IP from ligapr boxscore pitching lines. "
        "PON cells include StatsAPI pitch counts when a cached live feed matched (IP / N). "
        "Other teams remain IP-only (ligapr does not publish pitch counts)."
    )
    ligapr.write_json("bullpen_usage.json", bullpen)
    touch_game_day_note()
    # ASSET_V may already be bumped from a prior failed run in this session
    path = ROOT / "pregame.html"
    cur = re.search(r"const ASSET_V = '(san\d+)'", path.read_text())
    if cur and cur.group(1) == "san464":
        asset = bump_asset_v()
    elif cur and cur.group(1) == "san465":
        asset = "san464 -> san465 (already bumped)"
    else:
        asset = bump_asset_v()

    summary = summarize_pon(pon)
    report = {
        "updated": bullpen["updated"],
        "mode": mode,
        "ASSET_V": asset,
        "pon_games": [
            {
                "game_id": g.get("game_id"),
                "date": g.get("date"),
                "label": g.get("label"),
                "result": g.get("result"),
                "starter": g.get("starter"),
            }
            for g in (pon.get("games") or [])[:8]
        ],
        "pitch_count_matches": matches,
        "card_pen_usage": summary,
        "n_starters": len(pon.get("starters") or []),
        "n_relievers": len(pon.get("relievers") or []),
        "note": (
            "Last PON completed game before 12/16 SAN@PON is 12/13 vs SAN. "
            "12/14 is reassignment; StatsAPI 872056 duplicates ligapr #721 (12/3)."
        ),
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print("ASSET_V", asset)
    print("PON games", len(pon.get("games") or []), "relievers", len(pon.get("relievers") or []))
    for row in summary:
        if row["on_card_pen"]:
            print(f"  {row['name']}: last {row['last_app']} | {row['recent_cells']}")
    print("wrote", REPORT.relative_to(ROOT))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
