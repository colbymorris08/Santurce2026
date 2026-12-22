#!/usr/bin/env python3
"""Daily LBPRC refresh from ligapr.com (boxscores + equipo season lines + roster sync).

Writes:
  data/bullpen_usage.json          (2026-27 live)
  data/bullpen_usage_test.json     (Dec 2025 test week)
  data/pitcher_one_page.json
  data/lbprc_2026_27_hitting.json
  data/lbprc_2026_27_pitching.json
  data/roster_change_alert.json
  updates winter_line / lbprc_line on advance packets when season stats exist
  syncs data/lbprc_2025_rosters.json when ligapr lists new/removed players

Cron target: 5:00 AM America/New_York (see .github/workflows/ligapr_daily.yml).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"

UA = {
    "User-Agent": "Mozilla/5.0 (compatible; SanturceAdvance/1.0; +https://github.com/colbymorris08/Santurce2026)",
    "Accept": "application/json,text/html,*/*",
    "X-Requested-With": "XMLHttpRequest",
}

# ligapr team_id → site abbrev / Synergy-style codes used across advance JSON
LIGAPR_TEAMS = {
    1: {"abbr": "CAG", "name": "Criollos de Caguas", "slug": "criollos-de-caguas", "codes": {"CRI", "CAG"}},
    2: {"abbr": "SAN", "name": "Cangrejeros de Santurce", "slug": "cangrejeros-de-santurce", "codes": {"CAN", "SAN"}},
    3: {"abbr": "SJU", "name": "Senadores de San Juan", "slug": "senadores-de-san-juan", "codes": {"SEN", "SJU", "SSJ"}},
    4: {"abbr": "CAR", "name": "Gigantes de Carolina", "slug": "gigantes-de-carolina", "codes": {"GIG", "CAR"}},
    5: {"abbr": "MAY", "name": "Indios de Mayagüez", "slug": "indios-de-mayaguez", "codes": {"IND", "MAY"}},
    6: {"abbr": "PON", "name": "Leones de Ponce", "slug": "leones-de-ponce", "codes": {"LEO", "PON"}},
}
ABBR_TO_ID = {v["abbr"]: k for k, v in LIGAPR_TEAMS.items()}
CODE_TO_ABBR = {}
for meta in LIGAPR_TEAMS.values():
    CODE_TO_ABBR[meta["abbr"]] = meta["abbr"]
    for c in meta["codes"]:
        CODE_TO_ABBR[c] = meta["abbr"]
NAME_TO_ABBR = {meta["name"].lower(): meta["abbr"] for meta in LIGAPR_TEAMS.values()}
NAME_TO_ABBR["indios de mayaguez"] = "MAY"
NAME_TO_ABBR["cangrejeros de santurce"] = "SAN"

# Prefer current winter; fall back only for scraper self-test
CURRENT_LEAGUE_ID = 18  # LBPRC 2026-2027
FALLBACK_LEAGUE_ID = 12  # LBPRC 2025-2026
SEASON_LABEL = "2026-27 LBPRC"
BULLPEN_GAME_LIMIT = 13
# ligapr finished cards omit dates; window anchored to confirmed Dec 26 2025
# results (GIG-LEO 568, CAN-CRI 567) → last week of December 2025.
BULLPEN_TEST_GAME_ID_MIN = 564
BULLPEN_TEST_GAME_ID_MAX = 574
BULLPEN_TEST_LABEL = "Test · Dec 25–29, 2025"
BULLPEN_TEST_SEASON = "2025-26 LBPRC"
# Verified final-week dates (ligapr omits dates on finished cards; rematches
# can steal late schedule slots during greedy matching).
LBPRC_2026_27_GAME_DATE_OVERRIDES = {
    # Opening weeks 2026-27 (ligapr omits dates on finished cards).
    # Nov 9 / Nov 12 = reassignment (no games). Verified against official schedule
    # + finished boxscore titles in data/bullpen_usage.json.
    599: "2026-11-04",  # PON @ SAN
    601: "2026-11-04",  # MAY @ CAR
    602: "2026-11-05",  # SAN @ PON
    603: "2026-11-05",  # CAG @ SJU
    604: "2026-11-05",  # CAR @ MAY
    605: "2026-11-06",  # PON @ CAG
    606: "2026-11-06",  # SJU @ CAR
    607: "2026-11-06",  # MAY @ SAN
    608: "2026-11-07",  # MAY @ SAN
    610: "2026-11-07",  # CAR @ PON
    611: "2026-11-08",  # CAG @ MAY
    612: "2026-11-08",  # SAN @ CAR
    613: "2026-11-08",  # PON @ SJU
    614: "2026-11-10",  # CAR @ CAG
    615: "2026-11-10",  # MAY @ PON
    616: "2026-11-10",  # SAN @ SJU
    617: "2026-11-11",  # PON @ MAY
    618: "2026-11-11",  # SJU @ SAN
    619: "2026-11-11",  # CAR @ CAG
    # The opening-week SJU @ CAG game was not played. Greedy matchup matching
    # otherwise assigns the Nov 25 completion (#650) to the unused Nov 7 slot.
    650: "2026-11-25",  # SJU @ CAG
    # Nov 25 PON @ SAN DH vs Dec 8 rematch: ligapr IDs are not chronological, so
    # greedy matching swapped #677 (Dec 8, Yokogawa 5 IP, PON 5-1) with #718
    # (Nov 25 G1, Bermudez 3 IP, PON 7-3). Verified vs StatsAPI 872019 / 872041.
    677: "2026-12-08",  # PON @ SAN
    718: "2026-11-25",  # PON @ SAN
    # Dec 12 PON @ CAG (#685) was consumed by the unused Nov 22 postponed slot.
    685: "2026-12-12",  # PON @ CAG
}

LBPRC_2025_26_GAME_DATE_OVERRIDES = {
    560: "2025-12-22",
    561: "2025-12-22",
    562: "2025-12-22",
    563: "2025-12-23",
    564: "2025-12-23",
    565: "2025-12-29",
    566: "2025-12-26",
    567: "2025-12-26",
    568: "2025-12-26",
    569: "2025-12-27",
    570: "2025-12-27",
    571: "2025-12-27",
    572: "2025-12-28",
    573: "2025-12-28",
    574: "2025-12-28",
}

PITCH_COL_MAP = {
    "FB": ("FF", "FA", "SI", "FT", "4S"),
    "CB": ("CU", "KC"),
    "SL": ("SL", "ST", "SV"),
    "CH": ("CH",),
    "CT": ("FC",),
    "SPL": ("FS", "FO"),
}
PITCH_LABEL = {
    "FF": "FB",
    "FA": "FB",
    "SI": "SNK",
    "FT": "SNK",
    "4S": "FB",
    "CU": "CB",
    "KC": "CB",
    "SL": "SL",
    "ST": "SW",
    "SV": "SL",
    "CH": "CH",
    "FC": "CUT",
    "FS": "SPL",
    "FO": "SPL",
}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(name: str, default: Any = None) -> Any:
    path = DATA / name
    if not path.exists():
        return default
    return json.loads(path.read_text())


def write_json(name: str, value: Any, *, compact: bool = False) -> None:
    kwargs: dict[str, Any] = {"ensure_ascii": False}
    if compact:
        kwargs["separators"] = (",", ":")
    else:
        kwargs["indent"] = 2
    text = json.dumps(value, **kwargs)
    if not compact:
        text += "\n"
    (DATA / name).write_text(text)


def norm_name(value: str) -> str:
    value = unicodedata.normalize("NFKD", value or "")
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = re.sub(r"\s*\([^)]*\)\s*", " ", value)
    value = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", "", value, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", value.lower())


def http_json(url: str) -> Any:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def http_json_safe(url: str) -> Any | None:
    try:
        return http_json(url)
    except Exception as exc:  # noqa: BLE001
        print(f"  warn: {url} -> {exc}")
        return None


def parse_table(html: str) -> tuple[list[str] | None, list[list[str]]]:
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", html or "", re.S)
    header = None
    out: list[list[str]] = []
    for row in rows:
        cells = [
            " ".join(unescape(re.sub(r"<[^>]+>", "", c)).split())
            for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)
        ]
        if not cells or not any(cells):
            continue
        joined = " ".join(cells).lower()
        if "muy pronto" in joined:
            continue
        if cells[0].lower() in {"nombre", "name"} or "ERA" in cells or "BA" in cells or "OBP" in cells:
            header = cells
            continue
        out.append(cells)
    return header, out


def team_abbr_from_name(name: str | None) -> str | None:
    if not name:
        return None
    key = " ".join(name.lower().split())
    if key in NAME_TO_ABBR:
        return NAME_TO_ABBR[key]
    for n, abbr in NAME_TO_ABBR.items():
        if n in key or key in n:
            return abbr
    return None


def resolve_league(prefer: int) -> dict[str, Any]:
    """Pick the active winter league that has usable boxscore/detail HTML."""
    meta = http_json_safe(f"https://ligapr.com/leagues/{prefer}/subleagues") or {}
    sub_id = None
    if meta.get("subleagues"):
        sub_id = meta["subleagues"][0]["id"]
    else:
        sub_id = prefer
    sample = http_json_safe(f"https://ligapr.com/subleagues/{sub_id}/getBoxScores")
    html = (sample or {}).get("html") or ""
    finished = html.count("Finalizado")
    expandable = html.count('class="btn-bs bs"')
    info = {
        "league_id": prefer,
        "subleague_id": sub_id,
        "finished_games": finished,
        "expandable": expandable,
        "label": SEASON_LABEL if prefer == CURRENT_LEAGUE_ID else f"LBPRC league {prefer}",
    }
    if finished or prefer != CURRENT_LEAGUE_ID:
        return info
    # No finished 2026-27 games yet — still bind to current league (empty grids OK)
    return info


def fetch_equipo_stats(league_id: int) -> dict[str, dict[str, list[dict[str, Any]]]]:
    """Return {abbr: {hitters: [...], pitchers: [...]}} from /estadisticas/equipo."""
    out: dict[str, dict[str, list[dict[str, Any]]]] = {}
    for tid, meta in LIGAPR_TEAMS.items():
        abbr = meta["abbr"]
        data = http_json_safe(
            f"https://ligapr.com/estadisticas/equipo?league_id={league_id}&team_id={tid}"
        )
        if not data:
            out[abbr] = {"hitters": [], "pitchers": []}
            continue
        _, bats = parse_table(data.get("htmlBatting") or "")
        _, pits = parse_table(data.get("htmlPitching") or "")
        hitters = []
        for cells in bats:
            if not cells:
                continue
            # Nombre Equipo BA AB R H 2B 3B HR RBI TB BB SO OBP SLG OPS
            row = {
                "name": cells[0],
                "team": abbr,
                "ba": cells[2] if len(cells) > 2 else None,
                "ab": _toi(cells[3]) if len(cells) > 3 else None,
                "r": _toi(cells[4]) if len(cells) > 4 else None,
                "h": _toi(cells[5]) if len(cells) > 5 else None,
                "doubles": _toi(cells[6]) if len(cells) > 6 else None,
                "triples": _toi(cells[7]) if len(cells) > 7 else None,
                "hr": _toi(cells[8]) if len(cells) > 8 else None,
                "rbi": _toi(cells[9]) if len(cells) > 9 else None,
                "bb": _toi(cells[11]) if len(cells) > 11 else None,
                "so": _toi(cells[12]) if len(cells) > 12 else None,
                "obp": cells[13] if len(cells) > 13 else None,
                "slg": cells[14] if len(cells) > 14 else None,
                "ops": cells[15] if len(cells) > 15 else None,
            }
            ab = row["ab"] or 0
            h = row["h"] or 0
            bb = row["bb"] or 0
            row["pa"] = ab + bb  # ligapr table lacks SF/HBP; PA ≈ AB+BB
            hitters.append(row)
        pitchers = []
        for cells in pits:
            if not cells:
                continue
            # Nombre Equipo ERA IP W L HA RA SHO SV ER HRA HBP TBB K
            ip = cells[3] if len(cells) > 3 else None
            k = _toi(cells[14]) if len(cells) > 14 else None
            bb = _toi(cells[13]) if len(cells) > 13 else None
            h = _toi(cells[6]) if len(cells) > 6 else None
            hr = _toi(cells[11]) if len(cells) > 11 else None
            er = _toi(cells[10]) if len(cells) > 10 else None
            w = _toi(cells[4]) if len(cells) > 4 else None
            l = _toi(cells[5]) if len(cells) > 5 else None
            sv = _toi(cells[9]) if len(cells) > 9 else None
            ip_outs = ip_to_outs(ip)
            ip_f = outs_to_ip_float(ip_outs) if ip_outs else None
            pitchers.append(
                {
                    "name": cells[0],
                    "team": abbr,
                    "era": cells[2] if len(cells) > 2 else None,
                    "ip": ip,
                    "g": None,
                    "gs": None,
                    "w": w,
                    "l": l,
                    "sv": sv,
                    "h": h,
                    "hr": hr,
                    "er": er,
                    "bb": bb,
                    "k": k,
                    "k9": round(k * 9 / ip_f, 1) if k is not None and ip_f else None,
                    "bb9": round(bb * 9 / ip_f, 1) if bb is not None and ip_f else None,
                    "whip": round(((bb or 0) + (h or 0)) / ip_f, 2) if ip_f else None,
                }
            )
        out[abbr] = {"hitters": hitters, "pitchers": pitchers}
        print(f"  equipo {abbr}: {len(hitters)} H / {len(pitchers)} P")
    return out


def _toi(value: Any) -> int | None:
    try:
        return int(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def _tof(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def ip_to_outs(ip: Any) -> int | None:
    """ligapr publishes decimal IP (1.33≈1.1, 0.67≈0.2); also accepts baseball 1.1."""
    if ip is None or ip == "":
        return None
    s = str(ip).strip()
    if not s:
        return None
    try:
        val = float(s)
    except ValueError:
        return None
    # Baseball thirds notation: frac digit is 0/1/2 outs
    if "." in s:
        whole_s, frac_s = s.split(".", 1)
        if frac_s.isdigit() and len(frac_s) == 1 and int(frac_s) in (0, 1, 2):
            return int(whole_s) * 3 + int(frac_s)
    return int(round(val * 3))


def outs_to_ip_float(outs: int) -> float:
    return outs / 3.0


def format_ip(ip: Any) -> str:
    outs = ip_to_outs(ip)
    if outs is None:
        return ""
    whole, rem = divmod(outs, 3)
    if rem == 0:
        return str(whole)
    return f"{whole}.{rem}"


_ES_MONTHS = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def parse_ligapr_date(text: str | None) -> str | None:
    """Parse '04 noviembre 2026 / 07:00 p. m.' → ISO date YYYY-MM-DD."""
    if not text:
        return None
    m = re.search(
        r"(\d{1,2})\s+([A-Za-zÁÉÍÓÚáéíóú]+)\s+(20\d{2})",
        text,
        re.I,
    )
    if not m:
        return None
    day = int(m.group(1))
    month_key = "".join(
        c
        for c in unicodedata.normalize("NFKD", m.group(2).lower())
        if not unicodedata.combining(c) and c.isalpha()
    )
    month = _ES_MONTHS.get(month_key)
    if not month:
        return None
    return f"{int(m.group(3)):04d}-{month:02d}-{day:02d}"


def format_md(iso_date: str | None) -> str:
    if not iso_date:
        return ""
    try:
        y, m, d = iso_date.split("-")
        return f"{int(m)}/{int(d)}"
    except Exception:
        return ""


def game_recency_key(game: dict[str, Any]) -> tuple[str, int]:
    """Sort finished games newest-first by date, with game ID as a tiebreaker."""
    return (
        str(game.get("date") or ""),
        int(game.get("game_id") or 0),
    )


def load_schedule_dates(path_name: str = "lbprc_2025_26_schedule.json") -> list[dict[str, str]]:
    doc = load_json(path_name, {}) or {}
    return list(doc.get("games") or [])


def attach_schedule_dates(
    games: list[dict[str, Any]],
    schedule: list[dict[str, str]],
) -> list[dict[str, Any]]:
    """Fill missing game dates by matching away/home to the published schedule in order.

    ligapr card layout: left = away, right = home.
    """
    if not schedule:
        return games
    # Consume schedule slots oldest→newest while walking finished games oldest→newest
    unused = list(schedule)
    ordered = sorted(
        [g for g in games if g.get("game_id") is not None],
        key=lambda g: int(g["game_id"]),
    )
    undated = [g for g in games if g.get("game_id") is None]
    for g in ordered:
        if g.get("date"):
            continue
        away, home = g.get("left_abbr"), g.get("right_abbr")
        if not away or not home:
            continue
        for i, slot in enumerate(unused):
            if slot.get("away") == away and slot.get("home") == home:
                g["date"] = slot.get("date")
                unused.pop(i)
                break
    return sorted(ordered, key=game_recency_key, reverse=True) + undated


def build_league_game_dates(
    sub_id: int,
    schedule: list[dict[str, str]],
    *,
    max_pages: int = 8,
) -> dict[int, str]:
    """Map ligapr game_id → ISO date using league-wide boxscores + schedule."""
    by_id: dict[int, dict[str, Any]] = {}
    for page in range(1, max_pages + 1):
        suffix = "" if page == 1 else f"?page={page}"
        data = http_json_safe(f"https://ligapr.com/subleagues/{sub_id}/getBoxScores{suffix}")
        html = (data or {}).get("html") or ""
        if "Boxscore" not in html:
            break
        # parse for every team abbr by using a dummy focus that keeps all via title codes —
        # easier: inline parse without focus filter
        for m in re.finditer(r"<h6>Boxscore (.*?)</h6>(.*?)(?=<h6>Boxscore |\Z)", html, re.S):
            title = m.group(1).strip()
            body = m.group(2)
            if "Finalizado" not in body:
                continue
            score_m = re.search(
                r"Finalizado</div>\s*<span>(\d+)</span>\s*-\s*<span>(\d+)</span>", body
            )
            if not score_m:
                continue
            names = re.findall(r'class="name">([^<]+)', body)
            if len(names) < 2:
                continue
            gid_m = re.search(r"(\d+)\s*$", title)
            if not gid_m:
                continue
            gid = int(gid_m.group(1))
            date_m = re.search(r'class="date">([^<]+)', body)
            game_date = parse_ligapr_date(date_m.group(1).strip() if date_m else None)
            by_id[gid] = {
                "game_id": gid,
                "date": game_date,
                "left_abbr": team_abbr_from_name(names[0].strip()),
                "right_abbr": team_abbr_from_name(names[1].strip()),
            }
    games = attach_schedule_dates(list(by_id.values()), schedule)
    out = {
        int(g["game_id"]): g["date"]
        for g in games
        if g.get("game_id") is not None and g.get("date")
    }
    out.update(LBPRC_2025_26_GAME_DATE_OVERRIDES)
    out.update(LBPRC_2026_27_GAME_DATE_OVERRIDES)
    return out


def parse_boxscore_games(html: str, focus_abbr: str) -> list[dict[str, Any]]:
    """Parse expandable boxscores; keep games involving focus_abbr, newest first."""
    games: list[dict[str, Any]] = []
    for m in re.finditer(r"<h6>Boxscore (.*?)</h6>(.*?)(?=<h6>Boxscore |\Z)", html or "", re.S):
        title = m.group(1).strip()
        body = m.group(2)
        score_m = re.search(
            r"Finalizado</div>\s*<span>(\d+)</span>\s*-\s*<span>(\d+)</span>", body
        )
        if not score_m:
            continue
        left_score, right_score = int(score_m.group(1)), int(score_m.group(2))
        lm = re.search(r'class="last-match"(.*?)(?:btn-bs|$)', body, re.S)
        left = right = None
        if lm:
            names = re.findall(r'class="name">([^<]+)', lm.group(1))
            if len(names) >= 2:
                left, right = names[0].strip(), names[1].strip()
        left_abbr = team_abbr_from_name(left)
        right_abbr = team_abbr_from_name(right)
        if focus_abbr not in {left_abbr, right_abbr}:
            # title codes as backup (e.g. IND - LEO 572)
            codes = re.findall(r"[A-Z]{3}", title.upper())
            abbrs = {CODE_TO_ABBR.get(c) for c in codes}
            if focus_abbr not in abbrs:
                continue
        date_m = re.search(r'class="date">([^<]+)', body)
        game_date = parse_ligapr_date(date_m.group(1).strip() if date_m else None)
        bs_id_m = re.search(r'data-id="(bs-\d+)"', body)
        detail = ""
        if bs_id_m:
            did = bs_id_m.group(1)
            dm = re.search(
                rf'<div id="{re.escape(did)}"[^>]*>(.*?)(?=<div class="col-md-12 wow|$)',
                html,
                re.S,
            )
            if dm:
                detail = dm.group(1)
        pitchers_by_team = parse_pitching_detail(detail)
        # Map team order in detail to left/right by matching first pitcher table
        # to batting header order (home/away as listed: left then right in card,
        # but detail lists left team first typically).
        team_order = []
        for hdr in re.findall(
            r"header-t[^>]*>[\s\S]*?</svg>\s*([^<]+?)\s*<", detail
        ):
            name = " ".join(unescape(hdr).split())
            abbr = team_abbr_from_name(name)
            if abbr and abbr not in team_order:
                team_order.append(abbr)
        if not team_order:
            team_order = [a for a in (left_abbr, right_abbr) if a]

        by_abbr: dict[str, list[dict[str, Any]]] = {}
        for idx, plist in enumerate(pitchers_by_team):
            abbr = team_order[idx] if idx < len(team_order) else None
            if abbr:
                by_abbr[abbr] = plist

        game_no_m = re.search(r"(\d+)\s*$", title)
        games.append(
            {
                "title": title,
                "game_id": int(game_no_m.group(1)) if game_no_m else None,
                "date": game_date,
                "left": left,
                "right": right,
                "left_abbr": left_abbr,
                "right_abbr": right_abbr,
                "left_score": left_score,
                "right_score": right_score,
                "pitchers": by_abbr,
            }
        )
    return games


def parse_pitching_detail(detail_html: str) -> list[list[dict[str, Any]]]:
    parts = (detail_html or "").split("Lanzadores")
    teams: list[list[dict[str, Any]]] = []
    for part in parts[1:]:
        rows = re.findall(r"<tr>(.*?)</tr>", part, re.S)
        plist: list[dict[str, Any]] = []
        started = False
        for row in rows:
            cells = [
                " ".join(unescape(re.sub(r"<[^>]+>", "", c)).split())
                for c in re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", row, re.S)
            ]
            if not cells:
                continue
            if cells[0] in {"IP", "H"} or (len(cells) > 1 and cells[1] == "IP"):
                started = True
                continue
            if not started:
                # header row with Lanzadores already split away; first data row
                if re.search(r"\d", " ".join(cells[1:2])):
                    started = True
                else:
                    continue
            if cells[0] in {"Bateadores", "AB"} or "Bateadores" in cells[0]:
                break
            if len(cells) < 2:
                continue
            raw_name = cells[0]
            role = None
            rm = re.search(r"\(([^)]*)\)\s*$", raw_name)
            if rm:
                role = rm.group(1).strip()
            # Strip trailing decision and lone P/G role markers ("ORTIZ P", "VALLIMONT G")
            name = re.sub(r"\s*\([^)]*\)\s*$", "", raw_name).strip()
            name = re.sub(r"\s+[PG]\s*$", "", name).strip()
            ip = cells[1]
            plist.append(
                {
                    "name": name,
                    "ip": format_ip(ip),
                    "pitches": None,  # not published on ligapr boxscores
                    "role": role,
                    "starter": False,
                }
            )
        # Boxscore order: first listed arm is the starter
        if plist:
            plist[0]["starter"] = True
            teams.append(plist)
    return teams


# ligapr/StatsAPI spell some arms more than one way; merge them into one bullpen row.
BULLPEN_NAME_ALIASES = {
    norm_name(variant): canonical
    for canonical, variants in {
        "Blayne Enlow": ("BLANE ENLOW",),
        "Luis Leroy Cruz": ("LUIS CRUZ",),
        "Daryl Thompson": ("Darryl Thompson",),
        "Dereck Rodriguez": ("DEREK RODRIGUEZ",),
        "Jack Hartman": ("Jach Hartman",),
        "Jerryell Rivera": ("JERRYEL RIVERA",),
        "Bryan Marrero": ("BRYANT MARRERO",),
        "Eddy Reynoso": ("Eddie Reynoso",),
        "Kazuto Taguchi": ("KASUTU TAGUCHI",),
        "Mikell Manzano": ("MIKEL MANZANO",),
    }.items()
    for variant in (canonical, *variants)
}


def bullpen_display_name(name: str) -> str:
    return BULLPEN_NAME_ALIASES.get(norm_name(name), name)


def build_bullpen_for_team(abbr: str, games: list[dict[str, Any]]) -> dict[str, Any]:
    """Shape Ponce-PDF style bullpen usage for one team (most recent N games)."""
    recent = sorted(games, key=game_recency_key, reverse=True)[:BULLPEN_GAME_LIMIT]
    columns = []
    for g in recent:
        focus_home = g.get("right_abbr") == abbr
        focus_score = g["right_score"] if focus_home else g["left_score"]
        opp_score = g["left_score"] if focus_home else g["right_score"]
        opp = g["left_abbr"] if focus_home else g["right_abbr"]
        won = focus_score > opp_score
        starter_name = ""
        starter_ip = ""
        for p in g.get("pitchers", {}).get(abbr, []):
            if p.get("starter"):
                starter_name = p["name"]
                starter_ip = p["ip"]
                break
        if not starter_name:
            plist = g.get("pitchers", {}).get(abbr, [])
            if plist:
                starter_name = plist[0]["name"]
                starter_ip = plist[0]["ip"]
        columns.append(
            {
                "game_id": g.get("game_id"),
                "title": g.get("title"),
                "date": g.get("date"),
                "home": focus_home,
                "label": _matchup_label(g, abbr),
                "result": f"{abbr} {focus_score}-{opp_score}" if won else f"{opp or '?'} {opp_score}-{focus_score}",
                "opp": opp,
                "score_for": focus_score,
                "score_against": opp_score,
                "won": won,
                "starter": bullpen_display_name(starter_name) if starter_name else starter_name,
                "starter_ip": starter_ip,
            }
        )

    def _ip_cell(p: dict[str, Any]) -> str | None:
        cell = f"{p['ip']} IP" if p.get("ip") else ""
        if p.get("pitches") is not None:
            cell = f"{p['ip']} IP / {p['pitches']}"
        return cell or None

    def _fill_usage(only_starters: bool) -> list[dict[str, Any]]:
        usage: dict[str, dict[str, Any]] = {}
        for gi, g in enumerate(recent):
            for p in g.get("pitchers", {}).get(abbr, []):
                is_starter = bool(p.get("starter"))
                if only_starters and not is_starter:
                    continue
                if not only_starters and is_starter:
                    continue
                display = bullpen_display_name(p["name"])
                key = norm_name(display)
                slot = usage.setdefault(
                    key,
                    {
                        "name": display,
                        "last_app": None,
                        "last_app_game_id": None,
                        "cells": [None] * len(recent),
                    },
                )
                # Prefer the longer / more complete display name when variants appear
                if key not in BULLPEN_NAME_ALIASES and len(display or "") > len(slot["name"] or ""):
                    slot["name"] = display
                slot["cells"][gi] = _ip_cell(p)
                if slot["last_app"] is None:
                    slot["last_app"] = columns[gi]["label"] if gi < len(columns) else None
                    slot["last_app_game_id"] = g.get("game_id")
        return sorted(
            usage.values(),
            key=lambda r: (
                next(
                    (i for i, cell in enumerate(r.get("cells") or []) if cell),
                    len(recent),
                ),
                r["name"].split()[-1].lower(),
                r["name"].lower(),
            ),
        )

    starters = _fill_usage(only_starters=True)
    relievers = _fill_usage(only_starters=False)
    return {
        "team": abbr,
        "team_name": next(v["name"] for v in LIGAPR_TEAMS.values() if v["abbr"] == abbr),
        "games": columns,
        "starters": starters,
        "relievers": relievers,
        "notes": [],
    }


def _matchup_label(g: dict[str, Any], focus: str) -> str:
    """vs MAY 12/20 (home) or @ CAR 12/19 (away)."""
    home = g.get("right_abbr") == focus
    opp = g.get("left_abbr") if home else g.get("right_abbr")
    md = format_md(g.get("date"))
    if opp and md:
        return f"{'vs' if home else '@'} {opp} {md}"
    if opp:
        return f"{'vs' if home else '@'} {opp}"
    gid = g.get("game_id")
    if gid:
        return f"G{gid}"
    return g.get("title") or "?"


def fetch_team_boxscore_games(
    sub_id: int,
    team_id: int,
    abbr: str,
    *,
    max_pages: int = 6,
    game_dates: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """Paginate team getBoxScores (newest page first) and merge finished games."""
    by_id: dict[int, dict[str, Any]] = {}
    undated: list[dict[str, Any]] = []
    for page in range(1, max_pages + 1):
        suffix = "" if page == 1 else f"?page={page}"
        data = http_json_safe(f"https://ligapr.com/subleagues/{sub_id}/{team_id}/getBoxScores{suffix}")
        html = (data or {}).get("html") or ""
        if "Boxscore" not in html:
            break
        games = parse_boxscore_games(html, abbr)
        if not games:
            break
        for g in games:
            gid = g.get("game_id")
            if gid is not None and game_dates and gid in game_dates and not g.get("date"):
                g["date"] = game_dates[gid]
            if gid is None:
                undated.append(g)
            elif gid not in by_id:
                by_id[gid] = g
    merged = sorted(by_id.values(), key=game_recency_key, reverse=True)
    merged.extend(undated)
    return merged


# PON @ CAG #722 started 2026-12-03 and finished 2026-12-12. Official/ligapr
# date stays 12/3, but Last App should follow the calendar day the arm threw.
SUSPENDED_RESUME_LAST_APP = {
    722: {
        "resume_date": "2026-12-12",
        "resume_md": "12/12",
        "starters_who_threw_on_resume": {
            "CAG": {"HECTOR SANTIAGO"},
        },
        "relievers_who_threw_on_resume": {
            "PON": {
                "KEITO MATSUURA",
                "HAROLD CORTIJO",
                "ERIC GARCIA",
                "ALEX CLAUDIO",
                "ANDREW MARRERO",
            },
            "CAG": {
                "BLAYNE ENLOW",
                "BLANE ENLOW",
                "EDWIN SANCHEZ",
                "TYLER MYRICK",
                "JOHN MCMILLON",
                "JOSE ESPADA",
            },
        },
    }
}


def _label_md(label: str | None) -> str:
    m = re.search(r"(\d{1,2}/\d{1,2})\s*$", str(label or ""))
    return m.group(1) if m else ""


def _md_before(md: str, resume_md: str) -> bool:
    def _key(val: str) -> tuple[int, int]:
        try:
            month, day = val.split("/")
            return int(month), int(day)
        except Exception:
            return (0, 0)

    if not md:
        return True
    return _key(md) < _key(resume_md)


def apply_suspended_resume_last_app(teams_out: dict[str, Any]) -> None:
    """Keep suspended-game columns on the official date, but Last App on resume day."""
    for gid, meta in SUSPENDED_RESUME_LAST_APP.items():
        resume_md = meta["resume_md"]
        for abbr, pack in teams_out.items():
            games = pack.get("games") or []
            game = next((g for g in games if g.get("game_id") == gid), None)
            if not game:
                continue
            resume_label = (
                f"{'vs' if game.get('home') else '@'} {game.get('opp')} {resume_md}"
                if game.get("opp")
                else f"G{gid} {resume_md}"
            )
            starter_keys = {
                norm_name(n) for n in (meta.get("starters_who_threw_on_resume") or {}).get(abbr, set())
            }
            rp_keys = {
                norm_name(n) for n in (meta.get("relievers_who_threw_on_resume") or {}).get(abbr, set())
            }
            changed = False
            for section, keys in (("starters", starter_keys), ("relievers", rp_keys)):
                if not keys:
                    continue
                for row in pack.get(section) or []:
                    if norm_name(row.get("name") or "") not in keys:
                        continue
                    if not _md_before(_label_md(row.get("last_app")), resume_md):
                        continue
                    row["last_app"] = resume_label
                    row["last_app_game_id"] = gid
                    changed = True
            if changed:
                notes = list(pack.get("notes") or [])
                note = (
                    f"Game #{gid} started on the official date and finished {resume_md}. "
                    "Last App uses the resume day for arms who threw after play resumed."
                )
                if note not in notes:
                    notes.append(note)
                pack["notes"] = notes


STATSAPI_WINTER_SPORT_ID = 17
_STATSAPI_SCHEDULE_CACHE: dict[str, list[dict[str, Any]]] = {}
_STATSAPI_BOX_CACHE: dict[int, dict[str, list[dict[str, Any]]]] = {}


def _statsapi_pitching_by_abbr(game: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Pitching lines from MLB StatsAPI for a finished LBPRC game (date + teams)."""
    date = game.get("date")
    want = {game.get("left_abbr"), game.get("right_abbr")}
    if not date or None in want:
        return {}
    if date not in _STATSAPI_SCHEDULE_CACHE:
        data = http_json_safe(
            f"https://statsapi.mlb.com/api/v1/schedule?sportId={STATSAPI_WINTER_SPORT_ID}&date={date}"
        ) or {}
        _STATSAPI_SCHEDULE_CACHE[date] = [g for d in data.get("dates") or [] for g in d.get("games") or []]
    for sg in _STATSAPI_SCHEDULE_CACHE[date]:
        away = team_abbr_from_name(((sg.get("teams") or {}).get("away") or {}).get("team", {}).get("name"))
        home = team_abbr_from_name(((sg.get("teams") or {}).get("home") or {}).get("team", {}).get("name"))
        if {away, home} != want or "Final" not in ((sg.get("status") or {}).get("detailedState") or ""):
            continue
        pk = int(sg["gamePk"])
        if pk not in _STATSAPI_BOX_CACHE:
            box = http_json_safe(f"https://statsapi.mlb.com/api/v1/game/{pk}/boxscore") or {}
            out: dict[str, list[dict[str, Any]]] = {}
            for side, abbr in (("away", away), ("home", home)):
                t = (box.get("teams") or {}).get(side) or {}
                plist = []
                for pid in t.get("pitchers") or []:
                    pl = (t.get("players") or {}).get(f"ID{pid}") or {}
                    ip = ((pl.get("stats") or {}).get("pitching") or {}).get("inningsPitched")
                    nm = (pl.get("person") or {}).get("fullName")
                    if nm and ip is not None:
                        plist.append({"name": nm, "ip": format_ip(ip), "pitches": None, "role": None, "starter": False})
                if plist:
                    plist[0]["starter"] = True
                    out[abbr] = plist
            _STATSAPI_BOX_CACHE[pk] = out
        return _STATSAPI_BOX_CACHE[pk]
    return {}


def _align_to_known_names(plist: list[dict[str, Any]], known: list[str]) -> None:
    """Reuse ligapr spellings (e.g. 'LUIS CRUZ') so StatsAPI names don't split bullpen rows."""
    def toks(n: str) -> list[str]:
        return [t for t in re.split(r"\s+", re.sub(r"[^a-z\s-]", "", unicodedata.normalize("NFKD", n).encode("ascii", "ignore").decode().lower())) if t and t not in {"jr", "sr", "ii", "iii"}]

    for p in plist:
        pt = toks(p["name"])
        if not pt:
            continue
        hits = []
        for k in known:
            kt = toks(k)
            if kt and kt[-1] == pt[-1] and kt[0][:1] == pt[0][:1]:
                hits.append(k)
        if len({norm_name(h) for h in hits}) == 1:
            p["name"] = max(hits, key=len)


def fill_missing_pitching_from_statsapi(games: list[dict[str, Any]], abbr: str) -> int:
    known = [p["name"] for g in games for p in (g.get("pitchers") or {}).get(abbr, [])]
    filled = 0
    for g in games:
        if (g.get("pitchers") or {}).get(abbr):
            continue
        sa = _statsapi_pitching_by_abbr(g)
        if not sa.get(abbr):
            continue
        plist = [dict(p) for p in sa[abbr]]
        _align_to_known_names(plist, known)
        g.setdefault("pitchers", {})[abbr] = plist
        g["pitching_source"] = "statsapi"
        filled += 1
    return filled


def build_bullpen_usage(
    league_id: int,
    sub_id: int,
    *,
    season: str | None = None,
    game_limit: int | None = None,
    game_id_min: int | None = None,
    game_id_max: int | None = None,
    max_pages: int = 1,
    schedule_file: str | None = None,
) -> dict[str, Any]:
    limit = BULLPEN_GAME_LIMIT if game_limit is None else game_limit
    schedule = load_schedule_dates(schedule_file) if schedule_file else []
    # Always date columns: schedule match + hardcoded overrides (ligapr finished
    # cards omit dates). Daily cron keeps this fresh as new game_ids finish.
    print("  dating league boxscores via schedule/overrides…")
    game_dates = build_league_game_dates(sub_id, schedule)
    print(f"  dated {len(game_dates)} games")
    teams_out = {}
    for tid, meta in LIGAPR_TEAMS.items():
        abbr = meta["abbr"]
        games = fetch_team_boxscore_games(
            sub_id, tid, abbr, max_pages=max_pages, game_dates=game_dates or None
        )
        if game_id_min is not None or game_id_max is not None:
            lo = game_id_min if game_id_min is not None else 0
            hi = game_id_max if game_id_max is not None else 10**9
            games = [
                g
                for g in games
                if g.get("game_id") is not None and lo <= int(g["game_id"]) <= hi
            ]
            # Chronological within the test window (oldest → newest left-to-right feels wrong
            # for the sheet which is newest-first — keep newest first).
            games = sorted(games, key=game_recency_key, reverse=True)
        n_sa = fill_missing_pitching_from_statsapi(games[:limit] if limit else games, abbr)
        if n_sa:
            print(f"  {abbr}: {n_sa} game(s) pitching lines from StatsAPI (ligapr tables empty)")
        print(f"  boxscores {abbr}: {len(games)} finished (limit {limit})")
        teams_out[abbr] = build_bullpen_for_team(abbr, games[:limit] if limit else games)
    apply_suspended_resume_last_app(teams_out)
    return {
        "updated": now_iso(),
        "source": "https://ligapr.com/estadisticas/boxscores",
        "league_id": league_id,
        "subleague_id": sub_id,
        "season": season or SEASON_LABEL,
        "game_window": limit,
        "game_id_min": game_id_min,
        "game_id_max": game_id_max,
        "note": (
            "Cells are IP from ligapr boxscore pitching lines. "
            "Pitch counts are not published on ligapr; shown as IP only."
        ),
        "teams": teams_out,
    }


def velo_band(entry: dict[str, Any] | None) -> str:
    if not entry:
        return ""
    lo = entry.get("velo_p25")
    hi = entry.get("velo_p75")
    v = entry.get("velo")
    if lo is not None and hi is not None:
        return f"{int(round(lo))}-{int(round(hi))}"
    if v is not None:
        iv = int(round(float(v)))
        return f"{iv}-{iv}"
    return ""


def pick_pitch(arsenal: list[dict[str, Any]], codes: tuple[str, ...]) -> dict[str, Any] | None:
    by = {str(a.get("type") or a.get("code") or a.get("name") or "").upper(): a for a in arsenal}
    best = None
    for c in codes:
        a = by.get(c)
        if not a:
            continue
        if best is None or float(a.get("pitches") or 0) > float(best.get("pitches") or 0):
            best = a
    return best


def freq_line(pitches: list[dict[str, Any]] | None, limit: int = 4) -> str:
    if not pitches:
        return ""
    parts = []
    for p in pitches[:limit]:
        code = str(p.get("type") or "").upper()
        label = PITCH_LABEL.get(code, code)
        usage = p.get("usage")
        if usage is None:
            continue
        parts.append(f"{label} {float(usage):.0f}%")
    return ", ".join(parts)


def _appeared_name_keys_by_team() -> dict[str, set[str]]:
    """Normalized names of pitchers with 2026-27 LBPRC appearances (equipo + bullpen)."""
    out: dict[str, set[str]] = {abbr: set() for abbr in {m["abbr"] for m in LIGAPR_TEAMS.values()}}
    pitching = load_json("lbprc_2026_27_pitching.json", {}) or {}
    for abbr, rows in (pitching.get("teams") or {}).items():
        bag = out.setdefault(str(abbr).upper(), set())
        for row in rows or []:
            key = norm_name(row.get("name") or "")
            if key:
                bag.add(key)
    bullpen = load_json("bullpen_usage.json", {}) or {}
    for abbr, pack in (bullpen.get("teams") or {}).items():
        bag = out.setdefault(str(abbr).upper(), set())
        for section in ("starters", "relievers"):
            for row in pack.get(section) or []:
                if not any(row.get("cells") or []):
                    continue
                key = norm_name(row.get("name") or "")
                if key:
                    bag.add(key)
    return out


def _is_pitcher_roster_pos(pos: str | None) -> bool:
    return str(pos or "").upper() in {"P", "RHP", "LHP", "RHR", "LHR", "RHS", "LHS"}


def build_pitcher_one_page() -> dict[str, Any]:
    rosters = load_json("lbprc_2025_rosters.json", {}) or {}
    arsenals = {
        norm_name(p.get("name") or ""): p
        for p in (load_json("pregame_pitcher_arsenals.json", {}) or {}).get("pitchers", [])
    }
    advance = {
        norm_name(p.get("name") or ""): p
        for p in (load_json("advance_opposing_pitchers.json", {}) or {}).get("pitchers", [])
    }
    notes_file = load_json("pitcher_one_page_notes.json", {}) or {}
    notes_map = notes_file.get("notes") if isinstance(notes_file, dict) else {}
    if not isinstance(notes_map, dict):
        notes_map = {}
    appeared_by_team = _appeared_name_keys_by_team()

    teams: dict[str, Any] = {}
    for team in rosters.values():
        abbr = team.get("teamAbbrev")
        if not abbr:
            continue
        appeared = appeared_by_team.get(str(abbr).upper(), set())
        rows = []
        seen_ids: set[str] = set()
        for player in team.get("players") or []:
            name = player.get("name") or ""
            key = norm_name(name)
            has_app = key in appeared
            # Include non-P roster players who have already pitched this LBPRC season
            # (e.g. CAG Hector Santiago listed as SS but started games).
            if not _is_pitcher_roster_pos(player.get("position")) and not has_app:
                continue
            pid = player.get("id")
            id_key = str(pid) if pid is not None else f"name:{key}"
            if id_key in seen_ids:
                continue
            seen_ids.add(id_key)
            ar = arsenals.get(key) or {}
            adv = advance.get(key) or {}
            arsenal = ar.get("arsenal") or []
            throws = ar.get("throws") or adv.get("throws") or ""
            velo = {}
            for col, codes in PITCH_COL_MAP.items():
                band = velo_band(pick_pitch(arsenal, codes))
                # Prefer SI band annotation in FB cell when sinker is primary FB family
                if col == "FB":
                    si = pick_pitch(arsenal, ("SI", "FT"))
                    ff = pick_pitch(arsenal, ("FF", "FA", "4S"))
                    if si and (not ff or float(si.get("pitches") or 0) >= float(ff.get("pitches") or 0) * 0.6):
                        sb = velo_band(si)
                        fb = velo_band(ff) if ff else ""
                        if sb and fb and sb != fb:
                            band = f"{fb}\nSNK {sb}" if fb else f"SNK {sb}"
                        elif sb:
                            band = f"{sb}\nSNK"
                velo[col] = band
            # Prefer advance Synergy platoon; fall back to arsenal hand splits
            # (SAN arms often live only in arsenals).
            platoon = adv.get("platoon") or {}
            if not (platoon.get("vs_RHB") or platoon.get("vs_LHB")):
                platoon = ar.get("platoon") or {}
            vs_r = freq_line(platoon.get("vs_RHB"))
            vs_l = freq_line(platoon.get("vs_LHB"))
            overall_freq = ""
            # Trackman LBPRC 2026 usage split by batter hand (runs/dec2_trackman_pitcher_usage.py,
            # >10 IP arms). Dec 2 rule: Trackman vs RHH / vs LHH only — NEVER a Trackman ALL line.
            # Hand sides with too small a Trackman sample keep their Synergy platoon line.
            tu = ar.get("trackman_usage") or adv.get("trackman_usage") or {}
            used = tu.get("hand_used") or {}
            if used.get("vs_RHB") and tu.get("vs_RHB"):
                vs_r = freq_line(tu["vs_RHB"])
            if used.get("vs_LHB") and tu.get("vs_LHB"):
                vs_l = freq_line(tu["vs_LHB"])
            if not vs_r and not vs_l and arsenal:
                # No hand split — use overall arsenal usage (real tracked mix, not invented).
                overall = [
                    {"type": p.get("type"), "usage": p.get("usage")}
                    for p in arsenal
                    if p.get("usage") is not None
                ]
                overall.sort(key=lambda p: -float(p.get("usage") or 0))
                overall_freq = freq_line(overall)
            # RISP pitch mix from count_hand_mix (arsenal preferred; advance fallback).
            chm = ar.get("count_hand_mix") or adv.get("count_hand_mix") or {}
            risp = chm.get("risp") or {}
            risp_r = freq_line(risp.get("vs_RHB"))
            risp_l = freq_line(risp.get("vs_LHB"))
            if overall_freq and not vs_r and not vs_l:
                freq_html = _freq_html_overall(overall_freq, risp_r, risp_l)
            else:
                freq_html = _freq_html(vs_r, vs_l, risp_r, risp_l)
            note = notes_map.get(key) or notes_map.get(name) or ""
            l_mark = " (l)" if str(throws).upper().startswith("L") else ""
            rows.append(
                {
                    "jersey": player.get("jersey") or "",
                    "name": name,
                    "name_display": f"{_last_first(name)}{l_mark}",
                    "throws": throws,
                    "mlb_id": player.get("id"),
                    "velo": velo,
                    "freq_r": vs_r or overall_freq,
                    "freq_l": vs_l,
                    "freq_risp_r": risp_r,
                    "freq_risp_l": risp_l,
                    "freq_html": freq_html,
                    "notes": note,
                    "needs_data": not bool(arsenal),
                    "appeared_lbprc": has_app,
                }
            )
        # Appeared this season first, then the rest (A–Z by last within each group).
        rows.sort(
            key=lambda r: (
                0 if r.get("appeared_lbprc") else 1,
                r["name"].split()[-1].lower(),
                r["name"].lower(),
            )
        )
        teams[abbr] = {
            "team": abbr,
            "team_name": team.get("teamName"),
            "pitchers": rows,
            "appeared_count": sum(1 for r in rows if r.get("appeared_lbprc")),
        }
        print(
            f"  one-pager {abbr}: {len(rows)} pitchers "
            f"({teams[abbr]['appeared_count']} with 2026-27 LBPRC apps)"
        )

    return {
        "updated": now_iso(),
        "season": SEASON_LABEL,
        "columns": ["FB", "CB", "SL", "CH", "CT", "SPL"],
        "note": (
            "Velo bands from pregame arsenals (p25–p75 when tracked). "
            "Pitch frequency from Synergy platoon splits when present, else overall arsenal (ALL). "
            "Freq order: RHH, RISP RHH, LHH, RISP LHH (RISP lines green) from count_hand_mix when present. "
            "Order: pitchers with 2026-27 LBPRC appearances first, then the rest. "
            "Scout notes: edit data/pitcher_one_page_notes.json (keyed by normalized name)."
        ),
        "teams": teams,
    }


def _last_first(name: str) -> str:
    parts = [p for p in str(name).split() if p]
    if len(parts) < 2:
        return name
    return f"{parts[-1]}, {' '.join(parts[:-1])}"


def _freq_html(vs_r: str, vs_l: str, risp_r: str = "", risp_l: str = "") -> str:
    # Order: R all → R RISP → L all → L RISP (RISP stays green).
    bits = []
    if vs_r:
        bits.append(f'<span class="freq-r">RHH: {vs_r}</span>')
    if risp_r:
        bits.append(f'<span class="freq-risp">RISP RHH: {risp_r}</span>')
    if vs_l:
        bits.append(f'<span class="freq-l">LHH: {vs_l}</span>')
    if risp_l:
        bits.append(f'<span class="freq-risp">RISP LHH: {risp_l}</span>')
    return "<br>".join(bits)


def _freq_html_overall(overall: str, risp_r: str = "", risp_l: str = "") -> str:
    """Overall arsenal mix when L/R hand splits are unavailable (do not invent platoon %)."""
    bits = []
    if overall:
        bits.append(f'<span class="freq-r">ALL: {overall}</span>')
    # Keep RISP under the corresponding hand when only overall all-usage exists.
    if risp_r:
        bits.append(f'<span class="freq-risp">RISP RHH: {risp_r}</span>')
    if risp_l:
        bits.append(f'<span class="freq-risp">RISP LHH: {risp_l}</span>')
    return "<br>".join(bits)


def roster_snapshot(rosters: dict) -> dict[str, list[str]]:
    snap = {}
    for team in rosters.values():
        abbr = team.get("teamAbbrev")
        if not abbr:
            continue
        names = sorted(norm_name(p.get("name") or "") for p in team.get("players") or [])
        snap[abbr] = names
    return snap


def sync_rosters_from_equipo(
    equipo: dict[str, dict[str, list[dict[str, Any]]]],
    *,
    force: bool = False,
) -> dict[str, Any]:
    """When ligapr equipo lists are non-empty, merge into lbprc_2025_rosters.json."""
    rosters = load_json("lbprc_2025_rosters.json", {}) or {}
    before = roster_snapshot(rosters)
    added: list[dict[str, str]] = []
    removed: list[dict[str, str]] = []
    any_players = any(
        equipo.get(abbr, {}).get("hitters") or equipo.get(abbr, {}).get("pitchers")
        for abbr in ABBR_TO_ID
    )
    alert = {
        "updated": now_iso(),
        "season": SEASON_LABEL,
        "source": "https://ligapr.com/estadisticas/equipos",
        "changed": False,
        "ligapr_stats_ready": any_players,
        "added": added,
        "removed": removed,
        "message": "",
        "action_needed": [],
    }
    if not any_players and not force:
        alert["message"] = (
            "LBPRC 2026-27 equipo bateo/lanzadores not published yet on ligapr — "
            "kept existing workbook rosters. Will sync automatically when stats appear."
        )
        write_json("roster_change_alert.json", alert)
        return alert

    # Index existing by team + norm name
    by_team: dict[str, dict[str, dict]] = {}
    team_meta_by_abbr = {}
    for tid, team in rosters.items():
        abbr = team.get("teamAbbrev")
        team_meta_by_abbr[abbr] = (str(tid), team)
        by_team[abbr] = {norm_name(p.get("name") or ""): p for p in team.get("players") or []}

    for abbr, buckets in equipo.items():
        existing = by_team.setdefault(abbr, {})
        seen = set()
        for role, rows in (("P", buckets.get("pitchers") or []), ("H", buckets.get("hitters") or [])):
            for row in rows:
                key = norm_name(row["name"])
                if not key:
                    continue
                seen.add(key)
                if key in existing:
                    # Ensure pitcher flag if appearing on pitching table
                    if role == "P" and str(existing[key].get("position") or "").upper() != "P":
                        existing[key]["position"] = "P"
                    continue
                # Skip near-duplicate names (e.g. Jarret/Jarrett Whorff, Juan Echevarría /
                # Juan Javier Echavarria) so daily sync does not reintroduce stub rows.
                near = next(
                    (
                        ek
                        for ek in existing
                        if ek and (ek in key or key in ek)
                        and abs(len(ek) - len(key)) <= 8
                    ),
                    None,
                )
                if near:
                    if role == "P" and str(existing[near].get("position") or "").upper() != "P":
                        existing[near]["position"] = "P"
                    continue
                # New player from ligapr
                stub_id = -abs(int(hashlib.md5(f"{abbr}:{key}".encode()).hexdigest()[:8], 16))
                existing[key] = {
                    "id": stub_id,
                    "name": row["name"],
                    "position": "P" if role == "P" else "IF",
                    "jersey": "",
                    "status": "Active",
                    "source": "ligapr_equipo_sync",
                }
                added.append({"team": abbr, "name": row["name"], "role": role})
        # Removals: only drop players previously tagged from ligapr sync, or when force
        if force:
            for key, player in list(existing.items()):
                if key not in seen:
                    removed.append({"team": abbr, "name": player.get("name") or key, "role": player.get("position")})
                    del existing[key]

    # Write back
    for abbr, players_map in by_team.items():
        if abbr not in team_meta_by_abbr:
            continue
        tid, team = team_meta_by_abbr[abbr]
        team["players"] = list(players_map.values())
        rosters[tid] = team

    after = roster_snapshot(rosters)
    alert["changed"] = before != after or bool(added) or bool(removed)
    if alert["changed"]:
        write_json("lbprc_2025_rosters.json", rosters)
        alert["message"] = (
            f"Roster sync applied from ligapr equipos: +{len(added)} / -{len(removed)}."
        )
        alert["action_needed"] = [
            "Populate Synergy / advance packets for new arms and bats",
            "Add pitcher release (delivery) pictures",
            "Confirm movement charts / arsenal XY uploads",
            "Fill pitcher one-page scout notes where blank",
        ]
    else:
        alert["message"] = "ligapr equipo lists checked — no roster membership changes."
    write_json("roster_change_alert.json", alert)
    return alert


def name_parts(value: str) -> list[str]:
    """Ordered name tokens (jr/sr stripped). Surname = last part."""
    raw = unicodedata.normalize("NFKD", value or "")
    raw = "".join(c for c in raw if not unicodedata.combining(c))
    raw = re.sub(r"\s*\([^)]*\)\s*", " ", raw)
    raw = re.sub(r"[*^]+", " ", raw)
    raw = re.sub(r"\b(jr|sr|ii|iii|iv)\b\.?", " ", raw, flags=re.I)
    parts = [re.sub(r"[^a-z0-9]", "", p.lower()) for p in raw.split()]
    parts = [p for p in parts if len(p) >= 2]
    if parts:
        return parts
    key = norm_name(value)
    return [key] if key else []


def _fold_token(value: str) -> str:
    """Collapse repeated letters so Johnneswy ≈ Johneswy."""
    return re.sub(r"(.)\1+", r"\1", value or "")


def _tokens_similar(a: str, b: str) -> bool:
    if not a or not b:
        return False
    if a == b or a.startswith(b) or b.startswith(a):
        return True
    # Prefixed nicknames / spelling drift before folding doubles:
    # Danny/Daniel, Eddie/Eddy, Quiñones/Quinonez
    if a[:3] == b[:3]:
        return True
    fa, fb = _fold_token(a), _fold_token(b)
    if fa == fb or fa.startswith(fb) or fb.startswith(fa):
        return True
    return fa[:3] == fb[:3]


def lookup_equipo_row(
    index: dict[Any, dict[str, Any]],
    team: str | None,
    name: str,
) -> dict[str, Any] | None:
    """Exact team+name, then name-only, then fuzzy token / prefix match on team."""
    key = norm_name(name)
    row = index.get((team, key)) or index.get(key)
    if row:
        return row
    parts = name_parts(name)
    if not parts:
        return None
    tokens = set(parts)
    last_a = parts[-1]
    first_a = parts[0]
    candidates: list[dict[str, Any]] = []
    for k, src in index.items():
        if not isinstance(k, tuple) or len(k) != 2:
            continue
        abbr, _nk = k
        if team and abbr != team:
            continue
        src_parts = name_parts(src.get("name") or "")
        if not src_parts:
            continue
        src_tokens = set(src_parts)
        # Same token set (order-insensitive: Narita Haruse / Yuta Nakami)
        if tokens == src_tokens:
            candidates.append(src)
            continue
        # Shared surname + first-token prefix (Jarret/Jarrett, Freddie/Freddy,
        # Eddy/Eddie, Quiñones/Quinonez, Robbie/Roberto, Rey/Reymond)
        last_b = src_parts[-1]
        first_b = src_parts[0]
        if _tokens_similar(last_a, last_b) and _tokens_similar(first_a, first_b):
            candidates.append(src)
    # Dedup by identity
    uniq: list[dict[str, Any]] = []
    seen: set[int] = set()
    for c in candidates:
        i = id(c)
        if i in seen:
            continue
        seen.add(i)
        uniq.append(c)
    if len(uniq) == 1:
        return uniq[0]
    return None


def attach_winter_lines(equipo: dict[str, dict[str, list[dict[str, Any]]]]) -> None:
    """Attach lbprc_line / winter_line onto advance opposing packets."""
    h_by: dict[Any, dict[str, Any]] = {}
    p_by: dict[Any, dict[str, Any]] = {}
    for abbr, buckets in equipo.items():
        for row in buckets.get("hitters") or []:
            h_by[(abbr, norm_name(row["name"]))] = row
            h_by[norm_name(row["name"])] = row
        for row in buckets.get("pitchers") or []:
            p_by[(abbr, norm_name(row["name"]))] = row
            p_by[norm_name(row["name"])] = row

    # Standalone season files (an empty ligapr fetch must not blank good files)
    for fname, bucket in (("lbprc_2026_27_hitting.json", "hitters"), ("lbprc_2026_27_pitching.json", "pitchers")):
        teams = {a: b[bucket] for a, b in equipo.items()}
        prev = load_json(fname, {}) or {}
        if not any(teams.values()) and any((prev.get("teams") or {}).values()):
            print(f"  warn: ligapr equipo {bucket} empty — keeping existing {fname}")
            continue
        write_json(
            fname,
            {
                "updated": now_iso(),
                "season": SEASON_LABEL,
                "source": "https://ligapr.com/estadisticas/equipos",
                "teams": teams,
            },
        )

    hitters_doc = load_json("advance_opposing_hitters.json")
    if isinstance(hitters_doc, dict) and hitters_doc.get("hitters"):
        n = 0
        for h in hitters_doc["hitters"]:
            row = lookup_equipo_row(h_by, h.get("team"), h.get("name") or "")
            if not row:
                h["lbprc_line"] = h.get("lbprc_line")  # keep prior
                continue
            line = {
                "team": row["team"],
                "team_name": next(
                    (m["name"] for m in LIGAPR_TEAMS.values() if m["abbr"] == row["team"]),
                    row["team"],
                ),
                "season": SEASON_LABEL,
                "league": "LBPRC",
                "league_name": "Liga de Béisbol Profesional Roberto Clemente",
                "level": "LBPRC",
                "pa": row.get("pa"),
                "ab": row.get("ab"),
                "r": row.get("r"),
                "h": row.get("h"),
                "doubles": row.get("doubles"),
                "triples": row.get("triples"),
                "hr": row.get("hr"),
                "rbi": row.get("rbi"),
                "sb": None,
                "cs": None,
                "bb": row.get("bb"),
                "so": row.get("so"),
                "ba": row.get("ba"),
                "obp": row.get("obp"),
                "slg": row.get("slg"),
                "ops": row.get("ops"),
                "source": "ligapr.com estadisticas/equipos bateo",
            }
            h["lbprc_line"] = line
            h["winter_line"] = line
            n += 1
        hitters_doc["lbprc_line_updated"] = now_iso()
        # Hitters packet is large (spray points) — keep compact on disk.
        write_json("advance_opposing_hitters.json", hitters_doc, compact=True)
        print(f"  attached winter lines to {n} hitters")

    pitchers_doc = load_json("advance_opposing_pitchers.json")
    if isinstance(pitchers_doc, dict) and pitchers_doc.get("pitchers"):
        n = 0
        for p in pitchers_doc["pitchers"]:
            row = lookup_equipo_row(p_by, p.get("team"), p.get("name") or "")
            if not row:
                continue
            line = {
                "team": row["team"],
                "team_name": next(
                    (m["name"] for m in LIGAPR_TEAMS.values() if m["abbr"] == row["team"]),
                    row["team"],
                ),
                "season": SEASON_LABEL,
                "league": "LBPRC",
                "league_name": "Liga de Béisbol Profesional Roberto Clemente",
                "level": "LBPRC",
                "ip": row.get("ip"),
                "g": row.get("g"),
                "gs": row.get("gs"),
                "k": row.get("k"),
                "bb": row.get("bb"),
                "k9": row.get("k9"),
                "bb9": row.get("bb9"),
                "era": row.get("era"),
                "fip": None,
                "whip": row.get("whip"),
                "h": row.get("h"),
                "hr": row.get("hr"),
                "sb_allowed": None,
                "cs_allowed": None,
                "source": "ligapr.com estadisticas/equipos lanzadores",
            }
            p["lbprc_line"] = line
            p["winter_line"] = line
            n += 1
        pitchers_doc["lbprc_line_updated"] = now_iso()
        write_json("advance_opposing_pitchers.json", pitchers_doc)
        print(f"  attached winter lines to {n} pitchers")


def _bullpen_game_count(doc: dict[str, Any]) -> int:
    return sum(len(v.get("games") or []) for v in (doc.get("teams") or {}).values())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", type=int, default=CURRENT_LEAGUE_ID)
    ap.add_argument(
        "--demo-prior-season",
        action="store_true",
        help="Use 2025-26 finished boxscores to populate bullpen demo grids",
    )
    args = ap.parse_args()

    print("ligapr daily build", now_iso())
    info = resolve_league(args.league if not args.demo_prior_season else FALLBACK_LEAGUE_ID)
    print("league", info)

    print("fetching equipo season lines…")
    # Always try CURRENT season for winter lines / roster
    equipo_current = fetch_equipo_stats(CURRENT_LEAGUE_ID)

    # Live bullpen = current 2026-27 only (empty until finished games post).
    # Test bullpen = last week of Dec 2025 from prior season (separate tab).
    print("building live bullpen usage (2026-27)…")
    bullpen = build_bullpen_usage(
        CURRENT_LEAGUE_ID,
        resolve_league(CURRENT_LEAGUE_ID)["subleague_id"],
        season=SEASON_LABEL,
        max_pages=2,
        schedule_file="lbprc_2026_27_schedule.json",
    )
    bullpen["tab"] = "live"
    bullpen["season_display"] = "2026-27 LBPRC (live)"
    prev_bullpen = load_json("bullpen_usage.json", {}) or {}
    if _bullpen_game_count(bullpen) == 0 and _bullpen_game_count(prev_bullpen) > 0:
        print("  warn: ligapr returned 0 finished games — keeping existing bullpen_usage.json")
        bullpen = prev_bullpen
    else:
        write_json("bullpen_usage.json", bullpen)

    print("building test bullpen usage (Dec 2025 week)…")
    prior = resolve_league(FALLBACK_LEAGUE_ID)
    bullpen_test = build_bullpen_usage(
        prior["league_id"],
        prior["subleague_id"],
        season=BULLPEN_TEST_SEASON,
        game_limit=BULLPEN_GAME_LIMIT,
        game_id_min=BULLPEN_TEST_GAME_ID_MIN,
        game_id_max=BULLPEN_TEST_GAME_ID_MAX,
        max_pages=6,
        schedule_file="lbprc_2025_26_schedule.json",
    )
    bullpen_test["tab"] = "test"
    bullpen_test["demo"] = True
    bullpen_test["season_display"] = BULLPEN_TEST_LABEL
    bullpen_test["note"] = (
        (bullpen_test.get("note") or "")
        + f" Test snapshot: ligapr game #s {BULLPEN_TEST_GAME_ID_MIN}–{BULLPEN_TEST_GAME_ID_MAX} "
        "(last week of December 2025; finished cards have no dates, window anchored to "
        "confirmed Dec 26 results #567–#568)."
    )
    prev_test = load_json("bullpen_usage_test.json", {}) or {}
    if _bullpen_game_count(bullpen_test) == 0 and _bullpen_game_count(prev_test) > 0:
        print("  warn: ligapr returned 0 test-window games — keeping existing bullpen_usage_test.json")
        bullpen_test = prev_test
    else:
        write_json("bullpen_usage_test.json", bullpen_test)

    if args.demo_prior_season:
        print("note: --demo-prior-season is obsolete; use bullpen_usage_test.json / Test tab")

    print("building pitcher one-pagers…")
    one_page = build_pitcher_one_page()
    write_json("pitcher_one_page.json", one_page)

    print("roster sync + winter lines…")
    # Prefer current-season equipo lists for roster/winter; if empty and demo, still attach prior for visibility? No — winter line is 2026-27 only.
    alert = sync_rosters_from_equipo(equipo_current)
    attach_winter_lines(equipo_current)

    # If current season empty and demo requested, leave winter blank but keep alert honest
    summary = {
        "updated": now_iso(),
        "league": info,
        "bullpen_teams": {k: len(v.get("games") or []) for k, v in bullpen.get("teams", {}).items()},
        "bullpen_test_teams": {
            k: len(v.get("games") or []) for k, v in bullpen_test.get("teams", {}).items()
        },
        "roster_alert": {
            "changed": alert.get("changed"),
            "added": len(alert.get("added") or []),
            "removed": len(alert.get("removed") or []),
            "message": alert.get("message"),
        },
        "one_page_teams": {k: len(v.get("pitchers") or []) for k, v in one_page.get("teams", {}).items()},
    }
    write_json("ligapr_daily_summary.json", summary)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
