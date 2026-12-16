#!/usr/bin/env python3
"""Restore pitcher one-page notes to user originals only.

Clears pipeline-generated sample-talk / window notes from
data/pitcher_one_page.json and writes back only notes from
data/pitcher_one_page_notes.json (accent-folded name keys).
Does not bump ASSET_V (caller / RISP fill owns that).
"""
from __future__ import annotations

import json
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPORT = ROOT / "runs" / "dec16_strip_generated_onepage_notes_report.json"

GEN_MARKERS = (
    "PR+summer blend",
    "Under 30 LBPRC",
    "Pitch mix/movement",
    "Last 30",
    "Trackman LBPRC",
    "window games have innings",
    "ID unmatched",
    "2024 ST Statcast",
    "LBPRC Trackman PBP",
    "StatsAPI tracked",
    "no league sample attached",
    "0 LBPRC pitches",
    "Slash/strategy from that window",
)


def nk(value: str) -> str:
    s = "".join(
        c
        for c in unicodedata.normalize("NFKD", str(value))
        if not unicodedata.combining(c)
    )
    return "".join(c for c in s.lower() if c.isalnum())


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_generated(text: str) -> bool:
    return any(m in text for m in GEN_MARKERS)


def lookup_user_note(name: str, user_notes: dict) -> str | None:
    key = nk(name)
    if key in user_notes and str(user_notes[key]).strip():
        return str(user_notes[key])
    # Jr. suffix variants
    for alt in (key.replace("jr", ""), key + "jr"):
        if alt and alt in user_notes and str(user_notes[alt]).strip():
            return str(user_notes[alt])
    if name in user_notes and str(user_notes[name]).strip():
        return str(user_notes[name])
    return None


def main() -> None:
    one = json.loads((DATA / "pitcher_one_page.json").read_text())
    notes_doc = json.loads((DATA / "pitcher_one_page_notes.json").read_text())
    user_notes = notes_doc.get("notes") or {}

    cleared_gen = 0
    restored_user = 0
    kept_user = 0
    already_empty = 0
    cleared_orphan_scout = 0  # scout-like text not in user file → clear per policy
    rows = []

    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            name = p.get("name") or ""
            before = str(p.get("notes") or "")
            before_s = before.strip()
            user = lookup_user_note(name, user_notes)

            if user is not None:
                after = user
                if before_s == user.strip():
                    kept_user += 1
                    action = "kept_user"
                elif is_generated(before_s):
                    restored_user += 1
                    cleared_gen += 1
                    action = "restored_user_cleared_generated"
                else:
                    restored_user += 1
                    action = "restored_user"
            else:
                after = ""
                if not before_s:
                    already_empty += 1
                    action = "already_empty"
                elif is_generated(before_s):
                    cleared_gen += 1
                    action = "cleared_generated"
                else:
                    cleared_orphan_scout += 1
                    action = "cleared_orphan_not_in_notes_file"

            p["notes"] = after
            if before != after:
                rows.append(
                    {
                        "team": team,
                        "name": name,
                        "action": action,
                        "before": before_s[:160],
                        "after": after.strip()[:160],
                    }
                )

    one["updated"] = now()
    (DATA / "pitcher_one_page.json").write_text(
        json.dumps(one, indent=2, ensure_ascii=False) + "\n"
    )

    # Verify: no generated markers remain
    remain_gen = []
    remain_nonempty_not_user = []
    for team, pack in (one.get("teams") or {}).items():
        for p in pack.get("pitchers") or []:
            n = str(p.get("notes") or "").strip()
            if not n:
                continue
            if is_generated(n):
                remain_gen.append((team, p.get("name"), n[:80]))
            user = lookup_user_note(p.get("name") or "", user_notes)
            if user is None or n.strip() != user.strip():
                remain_nonempty_not_user.append((team, p.get("name"), n[:80]))

    report = {
        "updated": now(),
        "cleared_generated": cleared_gen,
        "restored_user": restored_user,
        "kept_user": kept_user,
        "already_empty": already_empty,
        "cleared_orphan_not_in_notes_file": cleared_orphan_scout,
        "changed_rows": len(rows),
        "remaining_generated": remain_gen,
        "remaining_nonuser_notes": remain_nonempty_not_user,
        "only_user_originals_remain": not remain_gen and not remain_nonempty_not_user,
        "sample_changes": rows[:40],
    }
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in report if k != "sample_changes"}, indent=2))
    print(f"wrote {REPORT}")


if __name__ == "__main__":
    main()
