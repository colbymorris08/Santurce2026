#!/usr/bin/env python3
"""Ingest Nov 30 Synergy Multi-Game Pitch Type PDFs including L/R ALL + RISP splits.

Handles Desktop filenames like:
  2026-Goddard_Jackson.pdf
  2026-Goddard_Jackson R ALL.pdf
  2026-Goddard_Jackson L RISP.pdf
  2024-Peters_Andrew R ALL.pdf
  2026-Duprey_Sidney R RISP.pdf   (alias → Sydney Duprey)

Copies into data/synergy_app_exports/, wires arsenal + platoon + count_hand_mix.risp
into pregame_pitcher_arsenals / advance_opposing_pitchers / pitcher_one_page, bumps ASSET_V.

No Synergy login. Does not invent pitch % — only parses PDF Pitch Type tables.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "runs"))
sys.path.insert(0, str(ROOT))

import build_ligapr_daily as ligapr  # noqa: E402
import nov23_synergy_pdf_fill_and_roster_gate as gate  # noqa: E402

DESKTOP = Path.home() / "Desktop"
EXPORTS = ROOT / "data" / "synergy_app_exports"
DATA = ROOT / "data"

# Canonical roster name → team + file stem patterns found on Desktop
PLAYERS = [
    {
        "name": "Jackson Goddard",
        "team": "MAY",
        "aliases": ["Jackson Goddard"],
        "stem": "2026-Goddard_Jackson",
        "year": 2026,
    },
    {
        "name": "Conner Floyd",
        "team": "PON",
        "aliases": ["Conner Floyd"],
        "stem": "2026-Floyd_Conner",
        "year": 2026,
    },
    {
        "name": "Andrew Peters",
        "team": "SJU",
        "aliases": ["Andrew Peters"],
        "stem": "2024-Peters_Andrew",
        "year": 2024,
    },
    {
        "name": "Sydney Duprey",
        "team": "PON",
        "aliases": ["Sydney Duprey", "Sidney Duprey"],
        "stem": "2026-Duprey_Sidney",
        "year": 2026,
    },
    {
        "name": "Freddie Cabrera",
        "team": "SJU",
        "aliases": ["Freddie Cabrera", "Freddy Cabrera"],
        "stem": "2026-Cabrera_Freddie",
        "year": 2026,
    },
]

SPLIT_SUFFIXES = {
    "overall": "",  # stem.pdf
    "r_all": " R ALL",
    "l_all": " L ALL",
    "r_risp": " R RISP",
    "l_risp": " L RISP",
}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def nk(name: str) -> str:
    return ligapr.norm_name(name)


def find_desktop_pdf(stem: str, suffix: str) -> Path | None:
    """Match Desktop PDF allowing flexible whitespace around L/R ALL/RISP."""
    if suffix == "":
        p = DESKTOP / f"{stem}.pdf"
        return p if p.is_file() else None
    # Exact first
    exact = DESKTOP / f"{stem}{suffix}.pdf"
    if exact.is_file():
        return exact
    # Fuzzy: stem + optional spaces + R|L + ALL|RISP
    hand, kind = suffix.strip().split()
    pat = re.compile(
        rf"^{re.escape(stem)}\s+{hand}\s+{kind}\.pdf$",
        re.I,
    )
    for p in DESKTOP.glob(f"{stem}*.pdf"):
        if pat.match(p.name):
            return p
    return None


def copy_exports(player: dict) -> dict[str, Path]:
    """Copy available split PDFs into synergy_app_exports; return role→path."""
    EXPORTS.mkdir(parents=True, exist_ok=True)
    found: dict[str, Path] = {}
    stem = player["stem"]
    for role, suffix in SPLIT_SUFFIXES.items():
        src = find_desktop_pdf(stem, suffix)
        if not src:
            continue
        # Archive name: stem + normalized suffix without spaces issues
        if suffix == "":
            dest_name = f"{stem}.pdf"
        else:
            dest_name = f"{stem}{suffix.replace(' ', '_')}.pdf"
        dest = EXPORTS / dest_name
        shutil.copy2(src, dest)
        found[role] = dest
    return found


def parse_pdf(path: Path) -> dict:
    from pypdf import PdfReader

    text = ""
    for page in PdfReader(str(path)).pages:
        text += (page.extract_text() or "") + "\n"
    return gate.parse_pdf_text(text)


def arsenal_rows(parsed: dict) -> list[dict]:
    return gate.arsenal_from_pdf(parsed)


def side_usage_list(arsenal: list[dict]) -> list[dict]:
    return [
        {"type": a["type"], "pitches": a.get("pitches") or 0, "usage": a.get("usage")}
        for a in arsenal
        if a.get("usage") is not None
    ]


def combine_overall(r_all: list[dict], l_all: list[dict]) -> list[dict]:
    """Weighted overall from RHH+LHH ALL PDFs (real pitch counts)."""
    bag: dict[str, dict] = {}
    for a in (r_all or []) + (l_all or []):
        t = a["type"]
        cur = bag.setdefault(t, {"type": t, "name": t, "pitches": 0, "velo_w": 0.0, "velo_n": 0, "whiff_w": 0.0, "whiff_n": 0})
        n = int(a.get("pitches") or 0)
        cur["pitches"] += n
        if a.get("velo") is not None and n:
            cur["velo_w"] += float(a["velo"]) * n
            cur["velo_n"] += n
        if a.get("whiff") is not None and n:
            cur["whiff_w"] += float(a["whiff"]) * n
            cur["whiff_n"] += n
    total = sum(v["pitches"] for v in bag.values()) or 1
    out = []
    for t, v in bag.items():
        entry = {
            "type": t,
            "name": t,
            "pitches": v["pitches"],
            "usage": round(100.0 * v["pitches"] / total, 1),
            "velo": round(v["velo_w"] / v["velo_n"], 1) if v["velo_n"] else None,
            "whiff": round(v["whiff_w"] / v["whiff_n"], 1) if v["whiff_n"] else None,
            "spin": None,
            "ivb": None,
            "hb_pitcher": None,
            "hb_hitter": None,
            "ps_stuff": None,
            "xwoba": None,
        }
        out.append(entry)
    out.sort(key=lambda x: (-(x.get("usage") or 0), x["type"]))
    return out


def bump_asset() -> str:
    html_path = ROOT / "pregame.html"
    text = html_path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        raise SystemExit("ASSET_V not found")
    old, num = m.group(1), int(m.group(2))
    new = f"san{num + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    text = re.sub(r"(shared\.css\?v=)san\d+", rf"\1{new}", text)
    html_path.write_text(text)
    return new


def ensure_arsenal_row(ars_doc: dict, name: str, team: str) -> dict:
    by = {nk(p.get("name")): p for p in ars_doc.get("pitchers") or []}
    row = by.get(nk(name))
    if row:
        return row
    row = {
        "name": name,
        "player_id": None,
        "team": team,
        "throws": None,
        "arsenal": [],
        "view": "hitter",
    }
    ars_doc.setdefault("pitchers", []).append(row)
    return row


def ensure_advance_row(adv_doc: dict, name: str, team: str) -> dict:
    for p in adv_doc.get("pitchers") or []:
        if nk(p.get("name")) == nk(name):
            return p
    row = {
        "name": name,
        "team": team,
        "player_id": None,
        "throws": None,
        "arsenal": [],
        "note": "Synergy App PDF fill",
    }
    adv_doc.setdefault("pitchers", []).append(row)
    return row


def wire_player(player: dict, files: dict[str, Path], report: dict) -> None:
    parsed_roles: dict[str, dict] = {}
    arsenals: dict[str, list] = {}
    for role, path in files.items():
        parsed = parse_pdf(path)
        arsenals[role] = arsenal_rows(parsed)
        parsed_roles[role] = parsed
        report.setdefault("parsed", {}).setdefault(player["name"], {})[role] = {
            "file": path.name,
            "events": (parsed.get("basic") or {}).get("events"),
            "types": [a["type"] for a in arsenals[role]],
            "team_context": parsed.get("team_context"),
        }

    # Overall arsenal preference: combined overall PDF > R+L ALL weighted > existing
    overall = arsenals.get("overall") or []
    if not overall and (arsenals.get("r_all") or arsenals.get("l_all")):
        overall = combine_overall(arsenals.get("r_all") or [], arsenals.get("l_all") or [])

    platoon = {}
    if arsenals.get("r_all"):
        platoon["vs_RHB"] = side_usage_list(arsenals["r_all"])
    if arsenals.get("l_all"):
        platoon["vs_LHB"] = side_usage_list(arsenals["l_all"])

    risp = {}
    if arsenals.get("r_risp"):
        risp["vs_RHB"] = side_usage_list(arsenals["r_risp"])
    if arsenals.get("l_risp"):
        risp["vs_LHB"] = side_usage_list(arsenals["l_risp"])

    # Meta from best available PDF
    meta_src = (
        files.get("overall")
        or files.get("r_all")
        or files.get("l_all")
        or files.get("r_risp")
        or files.get("l_risp")
    )
    meta_parsed = (
        parsed_roles.get("overall")
        or parsed_roles.get("r_all")
        or parsed_roles.get("l_all")
        or parsed_roles.get("r_risp")
        or parsed_roles.get("l_risp")
        or {}
    )
    year = player["year"]
    file_list = sorted(p.name for p in files.values())

    ars_doc = load("pregame_pitcher_arsenals.json")
    adv_doc = load("advance_opposing_pitchers.json")
    ar = ensure_arsenal_row(ars_doc, player["name"], player["team"])
    adv = ensure_advance_row(adv_doc, player["name"], player["team"])

    # Preserve existing movement IVB/HB if present
    old_ars = {str(a.get("type")).upper(): a for a in (ar.get("arsenal") or [])}
    if overall:
        merged = []
        for a in overall:
            prev = old_ars.get(a["type"])
            if prev and (prev.get("ivb") is not None or prev.get("hb_pitcher") is not None or prev.get("hb") is not None):
                a = {**a}
                for k in ("ivb", "hb", "hb_pitcher", "hb_hitter", "spin", "ps_stuff"):
                    if prev.get(k) is not None and a.get(k) is None:
                        a[k] = prev[k]
            merged.append(a)
        ar["arsenal"] = merged
        adv["arsenal"] = json.loads(json.dumps(merged))
        ar["pitches"] = sum(int(a.get("pitches") or 0) for a in merged)
        adv["pitches"] = ar["pitches"]

    if platoon:
        ar["platoon"] = platoon
        adv["platoon"] = json.loads(json.dumps(platoon))

    chm = ar.get("count_hand_mix") or {}
    if not isinstance(chm, dict):
        chm = {}
    if overall:
        chm["overall"] = side_usage_list(overall)
    if risp:
        chm["risp"] = risp
    ar["count_hand_mix"] = chm
    adv["count_hand_mix"] = json.loads(json.dumps(chm))

    # Source notes
    src = f"Synergy App PDF splits {', '.join(file_list)} (year {year})"
    ar["synergy_usage_source"] = src
    ar["synergy_app_pdf"] = file_list[0] if file_list else None
    ar["synergy_app_pdf_year"] = year
    ar["synergy_app_pdf_path"] = f"data/synergy_app_exports/{file_list[0]}" if file_list else None
    ar["synergy_app_pdf_team_context"] = meta_parsed.get("team_context")
    ar["synergy_app_pdf_events"] = (meta_parsed.get("basic") or {}).get("events")
    ar["synergy_app_pdf_files"] = file_list
    ar["synergy_app_pdf_note"] = (
        "Synergy App Pitch Type report(s) — usage/velo/whiff; L/R ALL + RISP splits when exported; "
        "no IVB/HB/spin in PDF"
    )
    ar.pop("note", None)
    if str(ar.get("source") or "").startswith("nov30_public"):
        ar["source"] = src
    if overall or platoon or risp:
        ar["needs_data"] = False
        adv["needs_data"] = False

    adv["source"] = src
    adv["synergy_app_pdf"] = file_list[0] if file_list else None
    adv["synergy_app_pdf_year"] = year
    adv["synergy_app_pdf_files"] = file_list
    adv["window_used"] = f"synergy_app_pdf_{year}"
    if meta_parsed.get("basic"):
        b = meta_parsed["basic"]
        # Only set summer_line-ish season block when empty
        if not adv.get("summer_line") and b.get("events"):
            adv["summer_line"] = {
                "season": f"Synergy App PDF {year}",
                "league": meta_parsed.get("team_context") or "",
                "source": src,
                "g": b.get("g"),
                "note": "Rates from Synergy PDF Basic Statistics / Pitch Type tables",
            }
    note = str(adv.get("note") or "")
    if "stub" in note.lower() or "needs Synergy" in note or "PDF fill" in note or not note:
        adv["note"] = (
            f"Synergy App PDF {year}: usage/velo/whiff"
            + ("; L/R ALL platoon" if platoon else "")
            + ("; RISP×hand" if risp else "")
            + " (no IVB/HB/spin in export)."
        )

    # Alias rows (Sidney/Freddy) — mirror onto aliases for lookup safety
    for alias in player.get("aliases") or []:
        if nk(alias) == nk(player["name"]):
            continue
        alias_row = ensure_arsenal_row(ars_doc, alias, player["team"])
        for k in (
            "arsenal",
            "platoon",
            "count_hand_mix",
            "pitches",
            "synergy_usage_source",
            "synergy_app_pdf",
            "synergy_app_pdf_year",
            "synergy_app_pdf_files",
            "synergy_app_pdf_note",
            "synergy_app_pdf_team_context",
            "synergy_app_pdf_events",
            "synergy_app_pdf_path",
        ):
            if ar.get(k) is not None:
                alias_row[k] = json.loads(json.dumps(ar[k]))

    ars_doc["updated"] = now()
    adv_doc["updated"] = now()
    dump("pregame_pitcher_arsenals.json", ars_doc)
    dump("advance_opposing_pitchers.json", adv_doc)

    report.setdefault("wired", []).append(
        {
            "name": player["name"],
            "team": player["team"],
            "files": file_list,
            "overall_n": len(overall),
            "has_platoon": bool(platoon),
            "has_risp": bool(risp),
        }
    )


def rebuild_one_page(report: dict) -> None:
    # Rebuild full one-page from arsenals. Do NOT roster-gate here — that
    # shrinks the sheet from ~240 to official-only (~110) and drops extras.
    one = ligapr.build_pitcher_one_page()
    ligapr.write_json("pitcher_one_page.json", one)
    one = load("pitcher_one_page.json")
    one["note"] = (
        "Velo bands from pregame arsenals (p25–p75 when tracked). "
        "Pitch frequency from Synergy platoon splits when present, else overall arsenal (ALL). "
        "Green RISP line from count_hand_mix when present."
    )
    dump("pitcher_one_page.json", one)
    # coverage for wired names
    cov = []
    want = {nk(p["name"]) for p in PLAYERS}
    for pack in one["teams"].values():
        for p in pack["pitchers"]:
            if nk(p["name"]) in want:
                cov.append(
                    {
                        "team": pack["team"],
                        "name": p["name"],
                        "needs_data": p.get("needs_data"),
                        "velo": {k: v for k, v in (p.get("velo") or {}).items() if v},
                        "freq": (p.get("freq_html") or "")[:140],
                        "has_risp": "freq-risp" in (p.get("freq_html") or ""),
                    }
                )
    report["one_page"] = cov


def main() -> None:
    report = {"updated": now(), "copied": {}, "missing": {}, "wired": [], "parsed": {}}
    for player in PLAYERS:
        files = copy_exports(player)
        report["copied"][player["name"]] = {k: v.name for k, v in files.items()}
        missing = [role for role in SPLIT_SUFFIXES if role not in files]
        # overall optional if R+L ALL exist; RISP-only players OK
        report["missing"][player["name"]] = missing
        if not files:
            report.setdefault("skipped", []).append(player["name"])
            continue
        wire_player(player, files, report)

    rebuild_one_page(report)
    asset = bump_asset()
    report["asset_v"] = asset
    out = ROOT / "runs" / "nov30_split_pdf_ingest_report.json"
    out.write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report, indent=2))
    print("wrote", out)


if __name__ == "__main__":
    main()
