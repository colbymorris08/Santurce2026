#!/usr/bin/env python3
"""Pull StatsAPI spray (hitData → feet) for Dec 22 CAG card hitters with no spray on the site.

Jose F. Miranda (669304; site row carried the wrong MLBAM 811368), Diego Castillo (660636),
Emanuel Hernandez (842386), Ismael Salgado (605456). Newest samples first: 2026-27 LBPRC
(sportId 17), then 2026 / 2025 MLB, AAA, AA, until MIN_BIP balls in play.

Writes runs/dec22_cag_spray_data.json; consumed by runs/dec22_publish_caguas_lineup.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import dec21_new_player_pull as pull  # noqa: E402

pull.CACHE = ROOT / "data" / "_dec22_cache"
OUT = ROOT / "runs" / "dec22_cag_spray_data.json"
MIN_BIP = 120

PLAYERS = {
    "Jose Miranda": 669304,
    "Diego Castillo": 660636,
    "Emanuel Hernandez": 842386,
    "Ismael Salgado": 605456,
}
WINDOWS = [
    (17, 2026, "LBPRC 2026-27"),
    (1, 2026, "MLB 2026"), (11, 2026, "AAA 2026"), (12, 2026, "AA 2026"),
    (1, 2025, "MLB 2025"), (11, 2025, "AAA 2025"), (12, 2025, "AA 2025"),
    (17, 2025, "Winter 2025-26"),
]


def main() -> None:
    out = {}
    for name, pid in PLAYERS.items():
        pts, used = [], []
        for sport, season, tag in WINDOWS:
            if len(pts) >= MIN_BIP:
                break
            rows = pull.pitch_rows(pid, "batter", sport, season, tag)
            got = pull.spray(rows, tag)
            if got:
                pts.extend(got)
                used.append(f"{tag} ({len(got)})")
        pts.sort(key=lambda p: p["game_date_sort"] or "", reverse=True)
        risp = [p for p in pts if p["risp"]]
        two = [p for p in pts if p["two_strikes"]]
        out[name] = {
            "mlb_id": pid,
            "windows": used,
            "spray_points": pts,
            "spray_splits": [
                {"split": "all", "n": len(pts), "points": pts},
                {"split": "risp", "n": len(risp), "points": risp},
                {"split": "two_strikes", "n": len(two), "points": two},
            ],
        }
        print(name, pid, len(pts), used)
    OUT.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
