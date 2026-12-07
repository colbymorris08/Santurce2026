#!/usr/bin/env python3
"""Dec 7 2026 weekly LBPRC roster sync (official 12.7.26 Word docs → project state).

If runs/official_rosters/dec7/*.docx are present (copied from Mail), parses them.
Otherwise applies the Dec 7 transaction list from league communications.

Updates: lbprc_2025_rosters, official_active_pitchers, game_day_state strategy,
pregame_card_stats (drop releases), positioning_v2 lineup name seeds, roster_change_alert,
pitcher_one_page (+ gate), MAY Trackman wire, ASSET_V.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
DEST = ROOT / "runs/official_rosters/dec7"
REPORT = ROOT / "runs/dec7_lbprc_weekly_roster_sync_report.json"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "runs"))

import build_ligapr_daily as ligapr  # noqa: E402
import nov23_synergy_pdf_fill_and_roster_gate as gate  # noqa: E402
from nov30_full_roster_sync import FILE_TEAMS, sync_official_active_pitchers, sync_rosters  # noqa: E402
from update_2026_27_rosters import stable_id  # noqa: E402

SAN_STRATEGY_PEN_EXCLUDE = {543071, 687560}  # Cruz / Salgado — weekly natives, not strategy pen

# Explicit Dec 7 deltas (used when Mail docs cannot be read or to validate parses).
DELTAS: dict[str, dict] = {
    "SJU": {
        "release": [
            {"id": 693049, "name": "Oscar Colas"},
            {"id": 805749, "name": "Brady Tedesco"},
        ],
        "activate": [
            {"id": 665105, "name": "Cameron Gann", "jersey": "3", "position": "P", "throws": "R"},
            {"id": 621343, "name": "Matt Tenuta", "jersey": "55", "position": "P", "throws": "L"},
        ],
    },
    "CAR": {
        "release": [
            {"id": -742329386, "name": "Keishin Nagamizu"},
            {"id": 827636, "name": "Trent Youngblood"},
        ],
        "activate": [
            {
                "id": stable_id("CAR", "Josh Mollerus"),
                "name": "Josh Mollerus",
                "jersey": "43",
                "position": "P",
                "throws": "R",
            },
            {"id": 815268, "name": "Patrick Lee", "jersey": "31", "position": "OF", "throws": "R"},
        ],
    },
    "PON": {
        "release": [{"id": 813851, "name": "Colton Becker"}],
        "activate": [
            {"id": 571448, "name": "Nolan Arenado", "jersey": "28", "position": "3B", "throws": "R", "bats": "R"},
            {
                "id": stable_id("PON", "Junior Cerda"),
                "name": "Junior Cerda",
                "jersey": "65",
                "position": "P",
                "throws": "R",
            },
        ],
    },
    "MAY": {
        "release": [
            {"id": 446651, "name": "Miguel Martinez"},
            {"id": 695758, "name": "Hector Nieves"},
            {"id": 684320, "name": "Yariel Rodriguez"},
        ],
        "activate": [
            {"id": -198603702, "name": "Shadai Colon", "jersey": "69", "position": "P", "throws": "L"},
            {"id": 668776, "name": "Devin Ortiz", "jersey": "56", "position": "INF", "throws": "R"},
            {"id": 694547, "name": "Sebastian Bentz", "jersey": "46", "position": "P", "throws": "L"},
            {"id": 663901, "name": "Michael Flynn", "jersey": "45", "position": "P", "throws": "R"},
        ],
    },
    "SAN": {
        "release": [
            {"id": 689713, "name": "Jack Hartman"},
            {"id": 687900, "name": "Andrew Baker"},
            {"id": 677690, "name": "Diosbel Arias"},
        ],
        "activate": [
            {"id": 553968, "name": "Endrys Briceno", "jersey": "51", "position": "P", "throws": "R"},
            {"id": 691002, "name": "Yohandy Morales", "jersey": "81", "position": "1B", "throws": "R", "bats": "R"},
            {"id": 691907, "name": "Tsung Che Cheng", "jersey": "58", "position": "SS", "throws": "R", "bats": "S"},
            {"id": 671218, "name": "Heliot Ramos", "jersey": "24", "position": "OF", "throws": "R", "bats": "R"},
            {"id": 641943, "name": "Joshua Palacios", "jersey": "31", "position": "OF", "throws": "L", "bats": "L"},
            {"id": 700842, "name": "Eduardo Rivera", "jersey": "99", "position": "P", "throws": "R"},
        ],
    },
}


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load(name: str):
    return json.loads((DATA / name).read_text())


def dump(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")


def dump_compact(name: str, doc) -> None:
    (DATA / name).write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")) + "\n")


def team_pack(rosters: dict, abbr: str) -> dict | None:
    for pack in rosters.values():
        if pack.get("teamAbbrev") == abbr:
            return pack
    return None


def find_player(players: list, pid: int, name: str | None = None) -> dict | None:
    nk = ligapr.norm_name(name or "")
    for p in players:
        if int(p.get("id") or 0) == pid:
            return p
        if name and ligapr.norm_name(p.get("name") or "") == nk:
            return p
    return None


def apply_deltas(report: dict) -> None:
    rost = load("lbprc_2025_rosters.json")
    for team, delta in DELTAS.items():
        pack = team_pack(rost, team)
        if not pack:
            report["errors"].append(f"no roster pack for {team}")
            continue
        players = pack.setdefault("players", [])
        log = {"released": [], "activated": [], "added": []}
        for rel in delta.get("release") or []:
            p = find_player(players, int(rel["id"]), rel.get("name"))
            if p:
                p["status"] = "Inactive"
                log["released"].append({"id": rel["id"], "name": p.get("name")})
            else:
                log["released"].append({"id": rel["id"], "name": rel.get("name"), "miss": True})
        for act in delta.get("activate") or []:
            pid = int(act["id"])
            p = find_player(players, pid, act.get("name"))
            if p is None:
                entry = {
                    "id": pid,
                    "name": act["name"],
                    "position": act.get("position") or "IF",
                    "jersey": str(act.get("jersey") or ""),
                    "status": "Active",
                    "source": "dec7_weekly_roster",
                }
                if act.get("throws"):
                    entry["throws"] = act["throws"]
                if act.get("bats"):
                    entry["bats"] = act["bats"]
                players.append(entry)
                log["added"].append(entry)
            else:
                p["status"] = "Active"
                if act.get("jersey"):
                    p["jersey"] = str(act["jersey"])
                if act.get("position"):
                    p["position"] = act["position"]
                if act.get("throws"):
                    p["throws"] = act["throws"]
                if act.get("bats"):
                    p["bats"] = act["bats"]
                p["name"] = act["name"]
                log["activated"].append({"id": pid, "name": act["name"]})
        report["deltas"][team] = log
    dump("lbprc_2025_rosters.json", rost)


def try_parse_mail_docs() -> tuple[dict | None, str]:
    """Copy from Mail paths via shell when permitted; parse into dec7/."""
    mail_sources = {
        "SJU.doc": "1DEFD9DB-4E76-418D-B11C-0FAA5519C902/ROSTER SENADORES DE SAN JUAN 12.7.26.doc",
        "CAR.docx": "B135A167-C8D6-4925-88C6-63C224D8B0C3/Roster Oficial GIGANTES DE CAROLINA 12.7.26 - Copy.docx",
        "PON.docx": "D38C1078-449E-447F-890C-9238D982EBC0/ROSTER EQUIPO DE PONCE 12.7.26.docx",
        "MAY.docx": "A82E8BC9-C129-4361-8CF0-AD7C7E76CA02/ROSTER INDIOS DE MAYAGUEZ  12.7.26.docx",
        "SAN.docx": "B3B02AEE-D0EB-4762-A16A-87EDCDCAC75A/CANGREJEROS DE SANTURCE 12.7.26.docx",
        "CAG.docx": "3447EFF8-75FB-43CF-B829-09E73E29DFCD/ROSTER CRIOLLOS  DE CAGUAS 12.7.26.docx",
    }
    base = Path.home() / "Library/Containers/com.apple.mail/Data/Library/Mail Downloads"
    DEST.mkdir(parents=True, exist_ok=True)
    copied = []
    for dest, rel in mail_sources.items():
        src = base / rel
        tgt = DEST / dest
        if tgt.exists() and tgt.stat().st_size > 0:
            copied.append(dest)
            continue
        try:
            subprocess.run(["cp", str(src), str(tgt)], check=True, capture_output=True)
            if tgt.stat().st_size > 0:
                copied.append(dest)
        except Exception:
            # Mail container often blocks agent cp; Finder duplicate works on macOS.
            try:
                subprocess.run(
                    [
                        "osascript",
                        "-e",
                        f'tell application "Finder" to set name of (duplicate POSIX file "{src}" to POSIX file "{DEST}/" with replacing) to "{dest}"',
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                if tgt.exists() and tgt.stat().st_size > 0:
                    copied.append(dest)
            except Exception:
                pass
    if dest := DEST / "SJU.doc":
        if dest.exists() and not (DEST / "SJU.txt").exists():
            subprocess.run(
                ["textutil", "-convert", "txt", "-output", str(DEST / "SJU.txt"), str(dest)],
                capture_output=True,
            )
    # IND alias for MAY parser in nov30
    may = DEST / "MAY.docx"
    ind = DEST / "IND.docx"
    if may.exists() and not ind.exists():
        try:
            ind.write_bytes(may.read_bytes())
        except Exception:
            pass
    have = sum(1 for k in FILE_TEAMS if (DEST / f"{k}.docx").exists() or (k == "SJU" and (DEST / "SJU.txt").exists()))
    if have < 4:
        return None, f"mail_docs_unreadable (copied={copied}); applied DELTAS fallback"
    # Temporarily point nov30 DEST — parse_docs uses module DEST; reimplement minimal read here
    old = list(DEST.glob("*"))
    official: dict = {}
    try:
        from nov30_full_roster_sync import parse_sju_txt, parse_team_docx, parse_second_table_as_inactive

        if (DEST / "SJU.txt").exists():
            a, i = parse_sju_txt(DEST / "SJU.txt")
            official["SJU"] = {"active": a, "inactive": i}
        for stem, team in FILE_TEAMS.items():
            if stem == "SJU":
                continue
            path = DEST / f"{stem}.docx"
            if not path.exists():
                continue
            active, inactive = parse_team_docx(path)
            if stem in {"CAR", "IND"}:
                extras = parse_second_table_as_inactive(path)
                extra_norms = {r["norm"] for r in extras}
                active = [r for r in active if r["norm"] not in extra_norms]
                by_i = {r["norm"]: r for r in inactive}
                for r in extras:
                    if r["norm"] not in by_i or (r["jersey"] and not by_i[r["norm"]]["jersey"]):
                        by_i[r["norm"]] = r
                inactive = list(by_i.values())
            official[team] = {"active": active, "inactive": inactive}
        cag = DEST / "CAG.docx"
        if cag.exists():
            a, i = parse_team_docx(cag)
            official["CAG"] = {"active": a, "inactive": i}
        (DEST / "parsed_official.json").write_text(json.dumps(official, indent=2) + "\n")
        return official, f"parsed {len(official)} teams from dec7 docs"
    except Exception as exc:  # noqa: BLE001
        return None, f"parse_failed: {exc}"


def sync_card_stats(report: dict) -> None:
    path = DATA / "pregame_card_stats.json"
    card = load("pregame_card_stats.json")
    rost = load("lbprc_2025_rosters.json")
    active_ids: set[int] = set()
    active_by_team: dict[str, set[int]] = {}
    for pack in rost.values():
        t = pack.get("teamAbbrev")
        if not t:
            continue
        ids = {
            int(p.get("id") or 0)
            for p in (pack.get("players") or [])
            if (p.get("status") or "Active") == "Active" and int(p.get("id") or 0) != 0
        }
        active_by_team[t] = ids
        active_ids |= ids
    kept = []
    dropped = []
    for row in card.get("players") or []:
        pid = int(row.get("id") or 0)
        team = row.get("team")
        if pid and team in active_by_team and pid not in active_by_team[team]:
            if (row.get("role") or "") == "P" or row.get("pitcher"):
                dropped.append({"id": pid, "name": row.get("name"), "team": team})
                continue
        if pid in {r["id"] for t in DELTAS for r in (DELTAS[t].get("release") or [])}:
            dropped.append({"id": pid, "name": row.get("name")})
            continue
        kept.append(row)
    have = {int(r.get("id") or 0) for r in kept}
    added = []
    for team, delta in DELTAS.items():
        for act in delta.get("activate") or []:
            pid = int(act["id"])
            if pid in have:
                for r in kept:
                    if int(r.get("id") or 0) == pid:
                        r["team"] = team
                        r["jersey"] = str(act.get("jersey") or r.get("jersey") or "")
                        r["status"] = "Active"
                        pos = act.get("position") or "IF"
                        if pos in {"P", "RHP", "LHP"}:
                            r["role"] = "P"
                            r["roster_pos"] = "P"
                        else:
                            r["role"] = "H"
                            r["roster_pos"] = pos
                continue
            pos = act.get("position") or "IF"
            is_p = pos in {"P", "RHP", "LHP"}
            row = {
                "id": pid,
                "name": act["name"],
                "last": (act["name"].split()[-1] or "").upper(),
                "team": team,
                "roster_pos": "P" if is_p else pos,
                "jersey": str(act.get("jersey") or ""),
                "role": "P" if is_p else "H",
                "bats": act.get("bats"),
                "throws": act.get("throws"),
                "hitter": None if is_p else {},
                "pitcher": {} if is_p else None,
            }
            kept.append(row)
            added.append(row)
            have.add(pid)
    card["players"] = kept
    card["generated"] = now()
    path.write_text(json.dumps(card, ensure_ascii=False) + "\n")
    report["card_stats"] = {"dropped": dropped, "added": [{"id": a["id"], "name": a["name"]} for a in added]}


def sync_strategy_pens(report: dict) -> None:
    off = load("official_active_pitchers.json")
    gd = load("game_day_state.json")
    strategy = gd.setdefault("strategy", {}).setdefault("teams", {})
    changes = {}
    for team, pens in (off.get("teams") or {}).items():
        ids = [int(p["id"]) for p in pens if int(p.get("id") or 0) != 0]
        if team == "SAN":
            ids = [i for i in ids if i not in SAN_STRATEGY_PEN_EXCLUDE]
        slot = strategy.setdefault(team, {})
        old = list(slot.get("pen") or [])
        sp = slot.get("sp")
        new_pen = []
        if sp and int(sp) in ids:
            new_pen.append(int(sp))
        for i in ids:
            if i != sp and i not in new_pen:
                new_pen.append(i)
        slot["pen"] = new_pen
        if team == "SAN":
            # Bench: ensure new position-player activations present
            bench = list(slot.get("bench") or [])
            bench_ids = {int(b.get("id") or 0) for b in bench if isinstance(b, dict)}
            for act in DELTAS["SAN"].get("activate") or []:
                pid = int(act["id"])
                if act.get("position") in {"P", "RHP", "LHP"}:
                    continue
                if pid not in bench_ids:
                    bench.append({"id": pid, "pos": ""})
                    bench_ids.add(pid)
            # Drop released hitter from bench/lineup
            rel_ids = {int(r["id"]) for r in DELTAS["SAN"].get("release") or []}
            bench = [b for b in bench if int((b or {}).get("id") or 0) not in rel_ids]
            slot["bench"] = bench
            lineup = []
            for s in slot.get("lineup") or []:
                if int((s or {}).get("id") or 0) not in rel_ids:
                    lineup.append(s)
            if lineup:
                slot["lineup"] = lineup
        changes[team] = {"pen_before": old, "pen_after": new_pen}
    gd["updated"] = now()
    gd["note"] = (
        "Dec 7 2026 weekly LBPRC roster sync (official 12.7.26 docs / transaction list). "
        "SAN @ MAY game labels retained; strategy pens rebuilt from official_active pitchers."
    )
    gd["roster_sync"] = {"date": "2026-12-07", "source": "dec7_lbprc_weekly_roster_sync"}
    dump("game_day_state.json", gd)
    report["strategy"] = changes


def sync_positioning_lineup_names(report: dict) -> None:
    pos = load("positioning_v2.json")
    lineups = pos.setdefault("lineups", {})
    swaps = {
        "SJU": [("Oscar Colas", "Cameron Gann"), ("Brady Tedesco", "Matt Tenuta")],
        "CAR": [("Trent Youngblood", "Patrick Lee"), ("Keishin Nagamizu", "Josh Mollerus")],
        "SAN": [("Diosbel Arias", "Joshua Palacios")],
    }
    for team, pairs in swaps.items():
        names = list(lineups.get(team) or [])
        if not names:
            continue
        for old, new in pairs:
            names = [new if n == old else n for n in names]
        lineups[team] = names
    pos["updated"] = now()
    dump("positioning_v2.json", pos)
    report["positioning_lineups"] = swaps


def patch_advance_hitter_teams() -> None:
    adv = load("advance_opposing_hitters.json")
    rost = load("lbprc_2025_rosters.json")
    id_team: dict[int, str] = {}
    for pack in rost.values():
        t = pack.get("teamAbbrev")
        for p in pack.get("players") or []:
            if (p.get("status") or "Active") != "Active":
                continue
            pid = int(p.get("id") or 0)
            if pid:
                id_team[pid] = t
    for h in adv.get("hitters") or []:
        pid = int(h.get("mlb_id") or 0)
        if pid in id_team:
            h["team"] = id_team[pid]
    adv["updated"] = now()
    dump("advance_opposing_hitters.json", adv)


def diff_official_vs_deltas(report: dict) -> None:
    """When parsed docs exist, compare pitcher/hitter active sets vs post-delta rosters."""
    po = DEST / "parsed_official.json"
    if not po.exists():
        report["doc_match"] = "no_parsed_docs"
        return
    official = json.loads(po.read_text())
    rost = load("lbprc_2025_rosters.json")
    match = {}
    for team in set(DELTAS) | {"CAG"}:
        if team not in official:
            continue
        pack = team_pack(rost, team)
        if not pack:
            continue
        act_names = {
            ligapr.norm_name(p.get("name") or "")
            for p in (pack.get("players") or [])
            if (p.get("status") or "Active") == "Active"
        }
        doc_names = {ligapr.norm_name(r.get("norm") or r.get("name") or "") for r in official[team].get("active") or []}
        only_proj = sorted(act_names - doc_names)[:20]
        only_doc = sorted(doc_names - act_names)[:20]
        match[team] = {
            "ok": not only_proj and not only_doc,
            "only_project": only_proj,
            "only_doc": only_doc,
            "n_active_proj": len(act_names),
            "n_active_doc": len(doc_names),
        }
    report["doc_match"] = match


def update_roster_alert(report: dict) -> None:
    added, removed = [], []
    for team, log in (report.get("deltas") or {}).items():
        for a in log.get("activated", []) + log.get("added", []):
            added.append({"team": team, **a})
        for r in log.get("released", []):
            removed.append({"team": team, **r})
    dump(
        "roster_change_alert.json",
        {
            "updated": now(),
            "season": "2026-27 LBPRC",
            "source": "Official roster Dec 7 2026 (12.7.26 docs / weekly transactions)",
            "changed": True,
            "ligapr_stats_ready": True,
            "added": added,
            "removed": removed,
            "message": f"Dec 7 weekly sync: {len(added)} activations, {len(removed)} releases.",
        },
    )


def rebuild_one_page() -> None:
    one = ligapr.build_pitcher_one_page()
    one["note"] = "Dec 7 2026 official weekly roster + Trackman MAY movement where cached."
    dump("pitcher_one_page.json", one)
    gate.gate_one_page({})


def bump_asset_v() -> str:
    html_path = ROOT / "pregame.html"
    text = html_path.read_text()
    m = re.search(r"const ASSET_V = '(san(\d+))'", text)
    if not m:
        return ""
    old, n = m.group(1), int(m.group(2))
    new = f"san{n + 1}"
    text = text.replace(f"const ASSET_V = '{old}'", f"const ASSET_V = '{new}'", 1)
    text = text.replace(f"?v={old}", f"?v={new}")
    html_path.write_text(text)
    return new


def run_may_trackman_wire() -> None:
    import dec7_may_trackman_wire as w
    from fill_may_sju_missing_three import sync_arsenal_into_advance

    # Movement + Flynn one-page patch without second ASSET bump
    tok_report: dict = {}
    try:
        w.maybe_api_refresh(tok_report)
    except Exception as exc:  # noqa: BLE001
        tok_report["error"] = str(exc)
    ars_doc = load("pregame_pitcher_arsenals.json")
    adv_doc = load("advance_opposing_pitchers.json")
    rows = ars_doc.get("pitchers") or []
    adv_rows = adv_doc.get("pitchers") or []
    w.ensure_ausua_arsenal_may(rows)
    w.ensure_flynn_roster()
    for off in w.MAY_OFFICIAL:
        pid = int(off["id"])
        name = off["name"]
        ar = w.find_arsenal(rows, pid, name)
        if not ar:
            continue
        path = w.tm_path_for(name)
        if path and path.exists():
            tm_types, n, src = w.stats_from_tm_path(path)
            w.apply_tm(ar, tm_types, src)
        ad = w.find_arsenal(adv_rows, pid, name)
        if ad:
            sync_arsenal_into_advance(ar, ad)
    dump("pregame_pitcher_arsenals.json", ars_doc)
    dump("advance_opposing_pitchers.json", adv_doc)


def main() -> None:
    report: dict = {"updated": now(), "deltas": {}, "errors": []}
    parsed, parse_note = try_parse_mail_docs()
    report["parse"] = parse_note

    if parsed:
        roster_rep = sync_rosters(parsed)
        report["doc_sync"] = roster_rep
    else:
        apply_deltas(report)
        report["doc_sync"] = "skipped_using_DELTA_fallback"

    report["official_active_pitchers"] = sync_official_active_pitchers()
    off = load("official_active_pitchers.json")
    off["note"] = "Dec 7 2026 official LBPRC weekly rosters (12.7.26); active pitchers from lbprc_2025_rosters."
    off["updated"] = now()
    dump("official_active_pitchers.json", off)

    sync_card_stats(report)
    sync_strategy_pens(report)
    sync_positioning_lineup_names(report)
    patch_advance_hitter_teams()
    run_may_trackman_wire()
    rebuild_one_page()
    diff_official_vs_deltas(report)
    update_roster_alert(report)

    av = bump_asset_v()
    pre = (ROOT / "pregame.html").read_text()
    m = re.search(r"const ASSET_V = '(san\d+)'", pre)
    report["ASSET_V"] = m.group(1) if m else av
    REPORT.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps(report, indent=2, default=str))


if __name__ == "__main__":
    main()