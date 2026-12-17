#!/usr/bin/env python3
"""Dec 17: refresh bullpen_usage.json and prioritize CAR card pen + Matt Givin SP.

Rebuilds live grids from ligapr when available; otherwise enriches existing file.
Orders CAR relievers to match tonight's card PLAYERS AVAILABLE (pitchers), with
Givin listed as tonight's starter display.
"""
from __future__ import annotations

import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_ligapr_daily as ligapr  # noqa: E402

DATA = ROOT / "data"
PREGAME = ROOT / "pregame.html"
REPORT = ROOT / "runs" / "dec17_refresh_car_bullpen_usage_report.json"

# Card available pen order (SP Givin excluded from pen columns but kept as starter label).
CARD_PEN_ORDER = [
    "Jose Acosta",
    "Osvaldo Berrios",
    "Alexander Castro",
    "Gabriel Cotto",
    "Jake Gozzo",
    "Josh Mollerus",
    "Albert Oliva",
    "Eddy Reynoso",
    "Joe Riley",
    "Luis Rodriguez",
    "Ramon Rodriguez",
    "Ramesis Rosa",
    "Ted Stuka",
]
STARTER_ALIASES = {
    "mattgivin": "Matt Givin",
    "chriskachmar": "Chris Kachmar",
    "bryanmarrero": "Bryan Marrero",
    "devereauxharrison": "Devereaux Harrison",
    "yuseitobita": "Yusei Tobita",
    "kaitouchino": "Kaito Uchino",
}
ALIAS = {
    "eddiereynoso": "eddyreynoso",
    "eddierynoso": "eddyreynoso",
    "ramonrodriguz": "ramonrodriguez",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\s*\([^)]*\)\s*", " ", value)
    value = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", value, flags=re.I)
    value = re.sub(r"\bs[-\s]?\d+\b", "", value, flags=re.I)
    key = re.sub(r"[^a-z0-9]", "", value.lower())
    return ALIAS.get(key, key)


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
    return new


def prefer_display(name: str) -> str:
    key = norm(name)
    for nice in CARD_PEN_ORDER:
        if norm(nice) == key:
            return nice
    return STARTER_ALIASES.get(key) or name


def _merge_name_rows(rows: list[dict]) -> list[dict]:
    """Collapse Eddie/Eddy Reynoso, Ramon Rodriguz, etc. into one row each."""
    from copy import deepcopy

    by: dict[str, dict] = {}
    order: list[str] = []
    for r in rows or []:
        name = prefer_display(r.get("name") or "")
        key = norm(name)
        if key not in by:
            rr = deepcopy(r)
            rr["name"] = name
            by[key] = rr
            order.append(key)
            continue
        a, b = by[key], r
        ca, cb = a.get("cells") or [], b.get("cells") or []
        if len([x for x in cb if x not in (None, "", "—")]) > len(
            [x for x in ca if x not in (None, "", "—")]
        ):
            b2 = deepcopy(b)
            b2["name"] = name
            by[key] = b2
        if (b.get("last_app") or "") > (a.get("last_app") or ""):
            by[key]["last_app"] = b.get("last_app")
            by[key]["last_app_game_id"] = b.get("last_app_game_id")
    return [by[k] for k in order]


def reorder_car(team: dict) -> dict:
    want = [norm(n) for n in CARD_PEN_ORDER]
    rank = {k: i for i, k in enumerate(want)}

    def sort_rows(rows: list[dict], starter: bool = False) -> list[dict]:
        out = []
        for r in rows or []:
            rr = dict(r)
            rr["name"] = prefer_display(rr.get("name") or "")
            out.append(rr)
        if starter:
            out.sort(
                key=lambda r: (
                    0 if norm(r.get("name") or "") == "mattgivin" else 1,
                    r.get("name") or "",
                )
            )
        else:
            out.sort(
                key=lambda r: (
                    rank.get(norm(r.get("name") or ""), 500),
                    r.get("name") or "",
                )
            )
        return out

    team["relievers"] = sort_rows(team.get("relievers") or [], starter=False)
    team["starters"] = sort_rows(team.get("starters") or [], starter=True)
    # Ensure Givin is present as a starter row label even if only in relievers historically
    starter_names = {norm(r.get("name") or "") for r in team["starters"]}
    if "mattgivin" not in starter_names:
        for r in list(team["relievers"]):
            if norm(r.get("name") or "") == "mattgivin":
                team["starters"] = [dict(r, name="Matt Givin")] + team["starters"]
                break
    return team


def touch_game_day_note() -> None:
    path = DATA / "game_day_state.json"
    d = json.loads(path.read_text())
    tag = "CAR bullpen usage refreshed 12/17 (ligapr + card pen order; Givin SP)."
    note = d.get("note") or ""
    if "CAR bullpen usage refreshed 12/17" not in note:
        d["note"] = (note + " " + tag).strip()
    d["updated"] = now_iso()
    path.write_text(json.dumps(d, indent=2, ensure_ascii=False) + "\n")


def main() -> None:
    report: dict = {"updated": now_iso(), "team": "CAR"}
    existing = json.loads((DATA / "bullpen_usage.json").read_text())
    try:
        print("rebuilding live bullpen usage from ligapr…", flush=True)
        bullpen = ligapr.build_bullpen_usage(
            existing.get("league_id") or 18,
            existing.get("subleague_id") or 18,
            season=existing.get("season") or "2026-27 LBPRC",
            game_limit=existing.get("game_window") or 13,
        )
        report["rebuild"] = "ligapr"
    except Exception as exc:  # noqa: BLE001
        print(f"ligapr rebuild unavailable ({exc}); enriching existing bullpen_usage.json", flush=True)
        bullpen = existing
        report["rebuild"] = f"existing:{exc}"

    car = (bullpen.get("teams") or {}).get("CAR")
    if not car:
        raise SystemExit("bullpen_usage.json has no CAR games")
    # Merge name variants (Ramon Rodriguz → Ramon Rodriguez) before card order.
    car["relievers"] = _merge_name_rows(car.get("relievers") or [])
    car["starters"] = _merge_name_rows(car.get("starters") or [])
    bullpen["teams"]["CAR"] = reorder_car(car)
    bullpen["updated"] = now_iso()
    note = bullpen.get("note") or ""
    tag = "CAR card pen order applied 12/17 (Givin SP; Acosta–Stuka available)."
    if "CAR card pen order applied 12/17" not in note:
        bullpen["note"] = (note + " " + tag).strip()

    ligapr.write_json("bullpen_usage.json", bullpen)
    touch_game_day_note()
    asset = bump_asset_v()
    report["asset_v"] = asset
    report["car_relievers"] = [r.get("name") for r in bullpen["teams"]["CAR"].get("relievers") or []]
    report["car_starters_head"] = [r.get("name") for r in (bullpen["teams"]["CAR"].get("starters") or [])[:8]]
    report["car_games_head"] = [
        {"date": g.get("date"), "label": g.get("label"), "starter": g.get("starter")}
        for g in (bullpen["teams"]["CAR"].get("games") or [])[:6]
    ]
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({
        "asset_v": asset,
        "rebuild": report["rebuild"],
        "relievers_head": report["car_relievers"][:13],
        "starters_head": report["car_starters_head"],
    }, indent=2))


if __name__ == "__main__":
    main()
