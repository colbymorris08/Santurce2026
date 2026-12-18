#!/usr/bin/env python3
"""Gate the MAY pitcher one-page to the Indios de Mayaguez official roster (12.14.26 docx)."""

from __future__ import annotations

import json
import time
import unicodedata
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec18_may_roster_onepage_sync_report.json"

NOW = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

# "Roster Indios de Mayaguez 12.14.26.docx" — LANZADORES - PITCHERS (active, not RESERVAS).
ROSTER_PITCHERS = [
    {"jersey": "47", "docx": "Ashton Goudeau", "id": 623485, "throws": "R"},
    {"jersey": "29", "docx": "Samuel Reyes", "id": 672795, "throws": "R"},
    {"jersey": "39", "docx": "Luis Ramos", "id": 624401, "throws": "L"},
    {"jersey": "48", "docx": "Rafael Kelly", "id": 670908, "throws": "R"},
    {"jersey": "46", "docx": "Sebastián Bentz", "id": 694547, "throws": "L"},
    {"jersey": "52", "docx": "Lucas Vega", "id": 837223, "throws": "R"},
    {"jersey": "66", "docx": "Carlos Francisco", "id": 687956, "throws": "R"},
    {"jersey": "69", "docx": "Shadai Colon", "id": -198603702, "throws": "L"},
    {"jersey": "2", "docx": "Miguel Ausua", "id": 682118, "throws": "L"},
    {"jersey": "34", "docx": "Angel Reyes", "id": 681938, "throws": "R"},
    {"jersey": "40", "docx": "Keury Mella Acosta", "id": 622492, "throws": "R"},
    {"jersey": "70", "docx": "Kazuto Taguchi", "id": 683803, "throws": "L"},
    {"jersey": "64", "docx": "Luke Stofel", "id": 814477, "throws": "R"},
    {"jersey": "60", "docx": "Eddie Demurias", "id": 681493, "throws": "R"},
    {"jersey": "45", "docx": "Michael Flynn", "id": 663901, "throws": "R"},
    {"jersey": "63", "docx": "Jackson Goddard", "id": 680725, "throws": "R"},
    {"jersey": "44", "docx": "Fernando Abad", "id": 472551, "throws": "L"},
    {"jersey": "51", "docx": "Luis Quinones", "id": 687879, "throws": "R"},
]
ROSTER_IDS = {p["id"] for p in ROSTER_PITCHERS}

# Duplicate one-page rows whose scout note belongs on the canonical roster row.
NOTE_DUPES = {-362011314: 687879}  # Luis Quinonez stub -> Luis Quiñones


def load(name: str) -> Any:
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def dump(name: str, doc: Any) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def norm_name(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]", "", value.lower())


def sync_official(report: dict) -> None:
    off = load("official_active_pitchers.json")
    rows = off["teams"]["MAY"]
    have = {int(r["id"]) for r in rows if r.get("id") is not None}
    added = []
    for p in ROSTER_PITCHERS:
        if p["id"] in have:
            continue
        one = next(r for r in load("pitcher_one_page.json")["teams"]["MAY"]["pitchers"] if r.get("mlb_id") == p["id"])
        rows.append({"id": p["id"], "name": one["name"], "jersey": p["jersey"], "throws": p["throws"]})
        added.append(one["name"])
    removed = [r["name"] for r in rows if int(r["id"]) not in ROSTER_IDS]
    off["teams"]["MAY"] = [r for r in rows if int(r["id"]) in ROSTER_IDS]
    off["updated"] = NOW
    off["note"] += (
        " Dec 18 MAY synced to Roster Indios de Mayaguez 12.14.26: added Goudeau (#47), "
        "Demurias (#60), Taguchi (#70)."
    )
    dump("official_active_pitchers.json", off)
    report["official_active_pitchers"] = {"added": added, "removed": removed}


def sync_one_page(report: dict) -> None:
    one = load("pitcher_one_page.json")
    pack = one["teams"]["MAY"]
    rows = pack["pitchers"]
    by_id = {r.get("mlb_id"): r for r in rows}
    moved_notes = []
    for dupe_id, keep_id in NOTE_DUPES.items():
        dupe, keep = by_id.get(dupe_id), by_id.get(keep_id)
        if dupe and keep and dupe.get("notes") and not keep.get("notes"):
            keep["notes"] = dupe["notes"]
            moved_notes.append({"from": dupe["name"], "to": keep["name"]})
    kept = [r for r in rows if r.get("mlb_id") in ROSTER_IDS]
    removed = [{"name": r["name"], "id": r.get("mlb_id")} for r in rows if r.get("mlb_id") not in ROSTER_IDS]
    missing = sorted(ROSTER_IDS - {r.get("mlb_id") for r in kept})
    pack["pitchers"] = kept
    pack["appeared_count"] = sum(1 for r in kept if r.get("appeared_lbprc"))
    pack["updated"] = NOW
    one["updated"] = NOW
    one["generated"] = NOW
    dump("pitcher_one_page.json", one)
    report["one_page"] = {
        "kept": [r["name"] for r in kept],
        "removed": removed,
        "missing_roster_ids": missing,
        "moved_notes": moved_notes,
        "needs_data": [r["name"] for r in kept if r.get("needs_data")],
    }


def sync_notes(report: dict) -> None:
    doc = load("pitcher_one_page_notes.json")
    notes = doc["notes"]
    added = []
    if notes.get("luisquinonez") and not notes.get("luisquinones"):
        notes["luisquinones"] = notes["luisquinonez"]
        added.append("luisquinones")
    doc["updated"] = NOW
    dump("pitcher_one_page_notes.json", doc)
    report["notes_keys_added"] = added


def main() -> None:
    report: dict[str, Any] = {
        "updated": NOW,
        "source": "Roster Indios de Mayaguez 12.14.26.docx (LANZADORES - PITCHERS)",
        "name_notes": [
            "Keury Mella Acosta kept as Keury Mella (MLBAM 622492; Acosta is maternal surname).",
            "Luis Quinones kept as Luis Quiñones (MLBAM 687879).",
            "Sebastián Bentz kept as Sebastian Bentz (accent-only difference).",
        ],
    }
    sync_official(report)
    sync_one_page(report)
    sync_notes(report)
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
