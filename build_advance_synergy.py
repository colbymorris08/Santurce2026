#!/usr/bin/env python3
"""
Build Santurce Advance tab caches from Synergy (+ seed Rodriguez packet).

Outputs (under data/):
  advance_rodriguez.json          — Dereck Rodríguez packet (PDF sections, live JSON)
  advance_opposing_hitters.json   — Select-all + per-hitter pitch-type / RISP / bunts+SB
  pregame_spray_charts.json       — enriched with Synergy spray (keeps MLB Statcast when present)

Roster gate: only players on the current Puerto Rico (LBPRC) opposing rosters
(CAG/CAR/MAY/PON/SJU) stored under the legacy-compatible roster filename.
Grouping: PR team from local LBPRC roster (not summer club).
Sample expansion: for those players only, attach winter LBPRC + summer MLB/MiLB/LMB
events for target years (default 2025–2026). Summer-only players are excluded.

Auth: pitch-tips/.env.synergy via Playwright OIDC (Chrome channel).
Santurce org only — never Great Britain. GB credentials/tokens were wiped;
login_token() fails until a headed login with the new Santurce account.
Never writes secrets into site JSON.

Refresh:
  cd /Users/colbymorris/Santurce2026
  python3 build_advance_synergy.py --years 2025 2026 --max-events-per-team 4000
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import defaultdict
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data"
PITCH_TIPS = Path.home() / "apexstats" / "pitch-tips"
if not PITCH_TIPS.is_dir():
    PITCH_TIPS = Path("/Users/colbymorris/apexstats/pitch-tips")

SPORT_API = "https://sport.synergysportstech.com"
EVENTS_FILTER_URL = "https://baseball.synergysportstech.com/external/api/events/filter"

# Local DNS sometimes fails for baseball.synergysportstech.com; patch via DoH.
try:
    import synergy_dns_fix  # noqa: F401
except Exception:
    pass


# Newest BIP kept on each of the 8 spray charts (vs RHP/LHP × 2K, non-2K, RISP, non-RISP).
SPRAY_MAX_POINTS = 50
SPORT_ID_BASEBALL = "570aaedc46c5d11de0f8c0bd"
LEAGUE_LBPRC = "5dd2cbcc4b8b50a3e8e46172"
LEAGUE_LMB = "616a0762c122029009e74144"
LEAGUE_MLB = "573d688d080cc2cbe8aecba2"
LEAGUE_MILB = "5834a73335be47a927637a89"
LOGGING_PHASE_PITCH = 16

# Summer + winter leagues used to expand samples for PR-rostered players only.
SAMPLE_LEAGUES = {
    "LBPRC": LEAGUE_LBPRC,  # winter
    "LMB": LEAGUE_LMB,      # Mexico summer
    "MLB": LEAGUE_MLB,
    "MILB": LEAGUE_MILB,
    # Independent / other pro — used when arms lack MiLB/MLB/LMB track
    "AAPB": "6259897fbb1c6e846027a15e",  # American Association
}
SUMMER_LEAGUE_IDS = {LEAGUE_LMB, LEAGUE_MLB, LEAGUE_MILB}
WINTER_LEAGUE_IDS = {LEAGUE_LBPRC}

# PR opposing rosters (Advance tabs). SJU = Synergy SSJ (Senadores).
OPP_TEAMS = {
    "CAG": "5dd2ce614b8b50a3e8e461a2",
    "CAR": "5dd2ce884b8b50a3e8e461a8",
    "MAY": "5dd2ceb04b8b50a3e8e461ae",
    "PON": "6274570a77783bd4debe46be",
    "SJU": "67080ee4004b3d1070e35804",
}
SAN_TEAM = "5dd2cf384b8b50a3e8e461bc"
CHI_TEAM = "65fc6ecbe369791707cf9760"
HITTER_POS = {
    "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "OF", "DH", "UT", "INF", "PH", "PR",
}

SWING_RESULTS = {
    "StrikeSwinging",
    "Foul",
    "Bip",
    "InPlay",
    "FoulTip",
    "FoulBunt",
    "MissedBunt",
}
WHIFF_RESULTS = {"StrikeSwinging", "FoulTip", "MissedBunt"}
BIP_RESULTS = {"Bip", "InPlay"}

PA_TB = {
    "Single": 1,
    "Double": 2,
    "Triple": 3,
    "HomeRun": 4,
    "Homerun": 4,
}
PA_HIT = {"Single", "Double", "Triple", "HomeRun", "Homerun"}
PA_AB_OUT = {
    "Strikeout",
    "Groundout",
    "Flyout",
    "Lineout",
    "Popout",
    "Forceout",
    "FieldersChoice",
    "DoublePlay",
    "TriplePlay",
    "BuntGroundout",
    "BuntPopout",
    "SacrificeBunt",  # typically not AB — handled separately
}
PA_WALK = {"Walk", "IntentionalWalk", "HitByPitch"}
PA_SAC_BUNT = {"SacrificeBunt", "BuntGroundout", "BuntPopout"}

# Seeded from pitch-tips/scripts/build_rodriguez_advance.py (Synergy/Trackman sample used for PDF)
RODRIGUEZ_SEED = {
    "name": "Dereck Rodríguez",
    "mlb_id": 605446,
    "throws": "R",
    "bats": "R",
    "bio": "6′0″ · 208 lbs · R/R · Age 34 · MLB ID 605446",
    "subtitle": "RHP · Dorados de Chihuahua (LMB) · Advance Report",
    "source": "Synergy / Trackman sample (automated from advance packet builders)",
    "builder": "pitch-tips/scripts/build_rodriguez_advance.py",
    "seasons": {
        "lmb_2026": {
            "label": "2026 Chihuahua (LMB)",
            "w": 4,
            "l": 2,
            "era": "4.12",
            "g": 19,
            "gs": 5,
            "ip": "39.1",
            "so": 32,
            "bb": 9,
            "whip": "1.53",
            "h": 51,
            "hr": 4,
        },
        "lbprc_winter": {
            "label": "2025-2026 Winter Caguas (LBPRC)",
            "w": 2,
            "l": 3,
            "era": "2.84",
            "g": 9,
            "gs": 9,
            "ip": "44.1",
            "so": 28,
            "bb": 8,
            "whip": "1.11",
            "h": 41,
            "hr": 2,
        },
    },
    "overview": [
        "4S / SL foundation; CU is the primary third pitch.",
        "CH is LHH-leaning; FC bridges FF→SL movement.",
        "High ¾ slot. 2S omitted (<2% usage).",
        "Source: Synergy/Trackman · 629 pitches · 19 G / 5 GS.",
    ],
    "approach": [
        "vs LHH: more 4S + CH; CU posts elite K% (54.5%) in-sample — hunt chase below zone after FF elevate.",
        "vs RHH: SL jumps to ~33% usage; keep FC/SL sequence glove-side, CU as putaway.",
        "In-zone overall ~51%; Strike% 67%. Force chase on SL/CU after early FF strikes.",
        "Ahead → SL/CU; Behind → 4S/FC in zone.",
    ],
    "delivery_note": "Visual arm-slot reference (high three-quarters). Trackman RelX/RelZ ~−15″ / 74″.",
    "headshot_url": "https://img.mlbstatic.com/mlb-photos/image/upload/w_213,q_auto:best/v1/people/605446/headshot/67/current",
    "headshot_local": "assets/advance/rodriguez_headshot.png",
    "arm_slot_image": "assets/advance/rodriguez_arm_slot.png",
    "delivery": {
        "label": "High three-quarters",
        "rel_x_in": -15.0,
        "rel_z_in": 74.0,
        "arm_angle_approx_deg": 11.5,
        "note": "Visual arm-slot reference (high three-quarters). Trackman RelX/RelZ ~−15″ / 74″.",
    },
    "totals": {
        "pitches": 629,
        "strike_pct": 67.2,
        "iz_pct": 50.9,
        "k_pct": 18.1,
        "bb_pct": 5.1,
        "miss_pct": 22.6,
        "gb_pct": 44.0,
        "ev": 83.0,
    },
    "arsenal": [
        {
            "code": "4S",
            "name": "4-Seam",
            "usage": 35.8,
            "velo": 89.4,
            "ivb": 13.75,
            "hb": -4.6,
            "spin": 2256,
            "miss_l": 27.9,
            "miss_r": 26.7,
            "k_l": 21.7,
            "k_r": 20.0,
            "strike": 69.0,
            "iz": 52.0,
            "gb": 46.0,
            "usage_l": 39.2,
            "usage_r": 33.4,
            "desc": "89.4 mph · IVB +13.8 · HB -4.6 · spin 2256 · whiff 27% · use 36% · GB 46%",
        },
        {
            "code": "SL",
            "name": "Slider",
            "usage": 27.8,
            "velo": 85.5,
            "ivb": 5.5,
            "hb": 4.5,
            "spin": 2317,
            "miss_l": 14.3,
            "miss_r": 22.2,
            "k_l": 18.8,
            "k_r": 8.3,
            "strike": 74.0,
            "iz": 52.0,
            "gb": 48.0,
            "usage_l": 20.8,
            "usage_r": 32.9,
            "desc": "85.5 mph · -3.9 off FB · IVB +5.5 · HB +4.5 · spin 2317 · whiff 18% · use 28% · GB 48%",
        },
        {
            "code": "CU",
            "name": "Curveball",
            "usage": 17.8,
            "velo": 75.6,
            "ivb": -11.0,
            "hb": 9.1,
            "spin": 2487,
            "miss_l": 34.5,
            "miss_r": 34.1,
            "k_l": 54.5,
            "k_r": 20.0,
            "strike": 60.0,
            "iz": 43.0,
            "gb": 42.0,
            "usage_l": 16.0,
            "usage_r": 19.0,
            "desc": "75.6 mph · -13.8 off FB · IVB -11.0 · HB +9.1 · spin 2487 · whiff 34% · use 18% · GB 42%",
        },
        {
            "code": "FC",
            "name": "Cutter",
            "usage": 8.4,
            "velo": 87.7,
            "ivb": 11.3,
            "hb": 0.8,
            "spin": 2282,
            "miss_l": 15.4,
            "miss_r": 17.6,
            "k_l": 0.0,
            "k_r": 0.0,
            "strike": 66.0,
            "iz": 50.0,
            "gb": 36.0,
            "usage_l": 8.8,
            "usage_r": 8.1,
            "desc": "87.7 mph · -1.7 off FB · IVB +11.3 · HB +0.8 · spin 2282 · whiff 16% · use 8% · GB 36%",
        },
        {
            "code": "CH",
            "name": "Changeup",
            "usage": 8.5,
            "velo": 82.4,
            "ivb": 8.7,
            "hb": -6.9,
            "spin": 1620,
            "miss_l": 27.8,
            "miss_r": 18.2,
            "k_l": 16.7,
            "k_r": 16.7,
            "strike": 61.0,
            "iz": 43.0,
            "gb": 47.0,
            "usage_l": 14.0,
            "usage_r": 4.6,
            "desc": "82.4 mph · -7.0 off FB · IVB +8.7 · HB -6.9 · spin 1620 · whiff 23% · use 8% · GB 47%",
        },
    ],
    "usage_vs_hand": {
        "vs_LHH": {"n": 247},
        "vs_RHH": {"n": 340},
    },
    "short_vs_rhh": {
        "overall": [("4S", 33), ("SL", 33), ("CU", 19), ("FC", 8), ("CH", 5)],
        "0-0": [("SL", 37), ("4S", 28), ("CU", 16), ("FC", 15)],
        "2_strikes": [("4S", 41), ("CU", 26), ("SL", 17), ("CH", 10), ("FC", 5)],
    },
}


def _load_env() -> None:
    sys.path.insert(0, str(PITCH_TIPS / "cv"))
    from preflight.synergy_env import load_synergy_env  # noqa: WPS433

    load_synergy_env()


# GB Synergy is logged out. Headless reuse is blocked. Headed login = Santurce org only.
SYNERGY_ORG_ALLOWED = {"santurce", "san", "cangrejeros"}
GB_LOGOUT_SENTINEL = Path.home() / ".config" / "apex-preflight" / "SYNERGY_GB_LOGGED_OUT"
GB_LOGOUT_MSG = (
    "Great Britain Synergy account is logged out. No headless reuse of GB tokens "
    "or cookies. Tomorrow: set SYNERGY_ORG=santurce in pitch-tips/.env.synergy, "
    "then python3 build_advance_synergy.py --headed and sign in with the new "
    "Santurce Synergy account only (never GB)."
)
GB_BLOCKED_EMAILS = {"colby.morris08@gmail.com"}


def _synergy_org() -> str:
    return (os.environ.get("SYNERGY_ORG") or "").strip().lower()


def _is_gb_email(email: str) -> bool:
    em = (email or "").strip().lower()
    if not em:
        return False
    if em in GB_BLOCKED_EMAILS:
        return True
    compact = em.replace(" ", "").replace("-", "").replace(".", "")
    return "greatbritain" in compact or em.startswith("gb@") or ".gb@" in em


def _jwt_email(token: str) -> str:
    try:
        payload = (token or "").split(".")[1]
        payload += "=" * ((4 - len(payload) % 4) % 4)
        data = json.loads(base64.urlsafe_b64decode(payload.encode()))
        return str(data.get("email") or data.get("unique_name") or "").strip().lower()
    except Exception:
        return ""


def _refuse_gb_identity(*, email: str = "", token: str = "") -> None:
    em = (email or "").strip().lower() or _jwt_email(token)
    if _is_gb_email(em):
        raise RuntimeError(
            f"Blocked Great Britain Synergy account ({em or 'token email'}). "
            f"{GB_LOGOUT_MSG}"
        )


def _org_is_santurce() -> bool:
    org = _synergy_org()
    return (not org) or org in SYNERGY_ORG_ALLOWED


def _token_org_path(cached: Path) -> Path:
    return cached.with_name(cached.name + ".org")


def _drop_stale_token(cached: Path) -> None:
    """Delete GB leftover tokens so no script can silently reuse them."""
    sidecar = _token_org_path(cached)
    try:
        if cached.is_file():
            stamp = GB_LOGOUT_SENTINEL.stat().st_mtime if GB_LOGOUT_SENTINEL.is_file() else time.time()
            org = sidecar.read_text().strip().lower() if sidecar.is_file() else ""
            too_old = cached.stat().st_mtime < stamp + 0.01
            if too_old or org not in SYNERGY_ORG_ALLOWED:
                cached.unlink(missing_ok=True)
                sidecar.unlink(missing_ok=True)
    except OSError:
        cached.unlink(missing_ok=True)
        sidecar.unlink(missing_ok=True)


async def _login_chrome(headed: bool = False) -> str:
    _load_env()
    if not _org_is_santurce():
        raise RuntimeError(
            f"SYNERGY_ORG={_synergy_org()!r} is not Santurce. Never log into GB. {GB_LOGOUT_MSG}"
        )
    if not headed:
        raise RuntimeError(GB_LOGOUT_MSG)

    email = (os.environ.get("SYNERGY_EMAIL") or "").strip()
    password = (os.environ.get("SYNERGY_PASSWORD") or "").strip()
    _refuse_gb_identity(email=email)
    auto_fill = bool(email and password and _synergy_org() in SYNERGY_ORG_ALLOWED)

    from playwright.async_api import async_playwright

    print(
        "Headed Synergy login: Santurce org only (never GB). "
        + ("Signing in with SYNERGY_EMAIL from env." if auto_fill
           else "Log in manually in Chrome with the new Santurce account."),
        flush=True,
    )
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chrome", headless=False)
        context = await browser.new_context()
        page = await context.new_page()
        await page.goto("https://baseball-web.synergysports.com/", wait_until="domcontentloaded", timeout=60000)
        if auto_fill:
            await page.locator('input[type="password"]').first.wait_for(timeout=25000)
            await page.locator('input[type="email"], input[name="Username"], input#Username').first.fill(email)
            await page.locator('input[type="password"]').first.fill(password)
            await page.get_by_role("button", name=re.compile("login", re.I)).click()
            loops, pause_ms = 50, 600
        else:
            print("Waiting up to 4 minutes for Santurce OIDC token in the Chrome window…", flush=True)
            loops, pause_ms = 120, 2000
        user = None

        def _alive_page():
            pages = [pg for pg in context.pages if not pg.is_closed()]
            return pages[-1] if pages else None

        for _ in range(loops):
            await asyncio.sleep(pause_ms / 1000)
            page = _alive_page()
            if page is None:
                if not browser.is_connected():
                    break
                continue
            try:
                await page.wait_for_load_state("domcontentloaded", timeout=5000)
                user = await page.evaluate(
                    """() => {
                      const k = Object.keys(localStorage).find(x => x.startsWith('oidc.user:'));
                      if (!k) return null;
                      return JSON.parse(localStorage.getItem(k));
                    }"""
                )
            except Exception:
                # Navigations during OIDC redirects destroy the execution context /
                # briefly close the page; keep polling until token or timeout.
                user = None
            if user and user.get("access_token"):
                break
        if browser.is_connected():
            await browser.close()
    if not user or not user.get("access_token"):
        raise RuntimeError(
            "Synergy OIDC login failed. Headed Chrome did not yield a token. "
            "Sign in with the Santurce org only (never GB)."
        )
    tok = str(user["access_token"])
    _refuse_gb_identity(token=tok)
    return tok


def login_token(headed: bool = False, cached: Path | None = None) -> str:
    """Return a Santurce-org Bearer token. Fails until headed Santurce login.

    GB cookies/tokens are invalid. Headless calls raise. Pass headed=True
    (or --headed) tomorrow to log into the new Santurce account.
    """
    _load_env()
    cached = cached or Path("/tmp/synergy_token.txt")
    sidecar = _token_org_path(cached)
    _drop_stale_token(cached)
    if (
        cached.is_file()
        and cached.stat().st_size > 100
        and sidecar.is_file()
        and sidecar.read_text().strip().lower() in SYNERGY_ORG_ALLOWED
        and _synergy_org() in SYNERGY_ORG_ALLOWED
    ):
        age = time.time() - cached.stat().st_mtime
        if age < 3000:
            tok = cached.read_text().strip()
            _refuse_gb_identity(token=tok)
            return tok
    cached.unlink(missing_ok=True)
    sidecar.unlink(missing_ok=True)
    if not headed:
        raise RuntimeError(GB_LOGOUT_MSG)
    tok = asyncio.run(_login_chrome(headed=True))
    _refuse_gb_identity(token=tok)
    cached.parent.mkdir(parents=True, exist_ok=True)
    cached.write_text(tok)
    sidecar.write_text("santurce\n")
    return tok


def api_get(path: str, token: str, params: dict | None = None) -> Any:
    url = path if path.startswith("http") else f"{SPORT_API}{path}"
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params, doseq=True)
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "SanturceAdvance/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        return json.loads(resp.read().decode())


def api_post(url: str, token: str, body: dict, *, timeout_s: float = 180) -> Any:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode(),
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "SanturceAdvance/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout_s) as resp:
        return json.loads(resp.read().decode())


def list_league_seasons(league_id: str, token: str) -> list[dict]:
    """Return Synergy seasons for a league, newest-first.

    Season calendar year is taken from the leading YYYY in ``name``
    (e.g. "2025-2026 Winter" → 2025, "2026 Regular" → 2026).
    """
    doc = api_get(f"/api/leagues/{league_id}/seasons", token)
    rows = doc.get("result") if isinstance(doc, dict) else None
    if not isinstance(rows, list) or not rows:
        return []

    def key(r: dict) -> tuple:
        try:
            year = int(str(r.get("name") or "0")[:4])
        except ValueError:
            year = 0
        return (year, int(r.get("iid") or 0))

    return sorted(rows, key=key, reverse=True)


def season_year(row: dict) -> int:
    try:
        return int(str(row.get("name") or "0")[:4])
    except ValueError:
        return 0


def seasons_for_years(league_id: str, token: str, years: tuple[int, ...] = (2025, 2026)) -> list[dict]:
    """Pick all league seasons whose name starts with any of ``years``."""
    want = set(int(y) for y in years)
    rows = [r for r in list_league_seasons(league_id, token) if season_year(r) in want]
    # Fallback: if nothing matched (naming quirks), keep the latest season only.
    if not rows:
        all_rows = list_league_seasons(league_id, token)
        return all_rows[:1] if all_rows else []
    return rows


def latest_season_id(league_id: str, token: str) -> str | None:
    rows = list_league_seasons(league_id, token)
    if not rows:
        return None
    return str(rows[0].get("id") or "") or None


def fetch_events_pages(
    token: str,
    *,
    team_id: str | None = None,
    batter_id: str | None = None,
    pitcher_id: str | None = None,
    season_ids: list[str] | str | None = None,
    max_events: int,
    take: int = 200,
    pause_s: float = 0.12,
    timeout_s: float = 180,
    max_attempts: int = 3,
    stop_before_year: int | None = None,
    stop_outside_heat: bool = False,
    compact: bool = False,
    retain=None,
    max_scan: int | None = None,
    scan_out: dict | None = None,
) -> list[dict]:
    """Paginate Synergy events/filter by teamIds, batterId, and/or pitcherId.

    Note: with batterId/pitcherId, Synergy often ignores seasonIds — callers should
    filter client-side via ``filter_events_by_leagues_years``.
    Prefer pitcherId (Montgomery-style) for pitcher count/hand usage — teamIds
    alone often omit ``pitcher.id`` (use defense.lineup.pitcher instead).
    ``max_attempts`` includes the first try (2 = one retry). ``stop_before_year``
    drops a newest-first page that is entirely older than that season and stops.
    ``retain`` filters which rows are kept; pages that fail it are still scanned
    so a newer out-of-window league does not hide older in-window pitches.
    ``max_events`` caps retained rows. ``max_scan`` caps pages walked.
    """
    if isinstance(season_ids, str):
        season_ids = [season_ids]
    season_ids = [s for s in (season_ids or []) if s]
    out: list[dict] = []
    skip = 0
    scanned = 0
    scan_cap = max_scan if max_scan is not None else max(max_events, max_events * 8)
    complete = False
    auth_tries = 0
    while len(out) < max_events and scanned < scan_cap:
        page_take = take if retain is not None else min(take, max_events - len(out))
        if page_take <= 0:
            break
        body: dict[str, Any] = {
            "loggingPhases": [LOGGING_PHASE_PITCH],
            "skip": skip,
            "take": page_take,
        }
        if team_id:
            body["teamIds"] = [team_id]
        if batter_id:
            body["batterId"] = batter_id
        if pitcher_id:
            body["pitcherId"] = pitcher_id
        if season_ids:
            body["seasonIds"] = season_ids
        if not team_id and not batter_id and not pitcher_id:
            break
        doc = None
        for attempt in range(max(1, max_attempts)):
            try:
                doc = api_post(EVENTS_FILTER_URL, token, body, timeout_s=timeout_s)
                break
            except urllib.error.HTTPError as exc:
                label = pitcher_id or batter_id or team_id
                if exc.code == 401 and auth_tries < 1:
                    auth_tries += 1
                    print(f"  events HTTP 401 id={label} — re-login and retry")
                    tok_path = Path("/tmp/synergy_token.txt")
                    if tok_path.exists():
                        tok_path.unlink()
                    token = login_token()
                    continue
                print(f"  events HTTP {exc.code} id={label} skip={skip}")
                doc = None
                break
            except (TimeoutError, urllib.error.URLError, json.JSONDecodeError) as exc:
                label = pitcher_id or batter_id or team_id
                if attempt + 1 < max_attempts:
                    print(f"  events timeout id={label} skip={skip} — retry once: {exc}")
                    doc = None
                    continue
                print(f"  events failed id={label} skip={skip}: {exc}")
                doc = None
        if not isinstance(doc, dict):
            break
        rows = doc.get("result") if isinstance(doc, dict) else None
        if not isinstance(rows, list) or not rows:
            break
        if stop_before_year is not None:
            years_on_page = [event_season_year(ev) for ev in rows]
            if years_on_page and max(years_on_page) < stop_before_year:
                print(f"  stop before {stop_before_year} at skip={skip}")
                complete = True
                break
        if stop_outside_heat and not any(event_in_heat_window(ev) for ev in rows):
            print(f"  stop outside heat window at skip={skip}")
            break
        kept_rows = [ev for ev in rows if retain(ev)] if retain is not None else rows
        if compact:
            out.extend(_compact_heat_event(ev) for ev in kept_rows)
        else:
            out.extend(kept_rows)
        if len(out) > max_events:
            del out[max_events:]
        total = int(doc.get("totalRecords") or 0)
        skip += len(rows)
        scanned += len(rows)
        print(f"  fetched {len(out)} kept / {scanned} scanned (page)")
        if skip >= total or len(rows) < page_take:
            complete = True
            break
        time.sleep(pause_s)
    if len(out) >= max_events or scanned >= scan_cap:
        complete = True
    if scan_out is not None:
        scan_out["scanned"] = scanned
        scan_out["complete"] = complete
    return out


def _compact_heat_event(ev: dict) -> dict:
    """Keep only the fields location maps need so a full pull does not hold raw events."""
    pitch = ev.get("pitch") or {}
    pi = ev.get("pitcherInfo") or {}
    bi = ev.get("batterInfo") or {}
    count = ev.get("count") or {}
    game = ev.get("game") or {}
    league = game.get("league") if isinstance(game, dict) else None
    return {
        "eventType": "Pitch",
        "inning": ev.get("inning"),
        "inningTop": ev.get("inningTop"),
        "inningPlateAppearanceNumber": ev.get("inningPlateAppearanceNumber"),
        "plateAppearanceResult": ev.get("plateAppearanceResult"),
        "count": {
            "balls": count.get("balls") if isinstance(count, dict) else 0,
            "strikes": count.get("strikes") if isinstance(count, dict) else 0,
        },
        "pitcherInfo": {"pitchingSide": pi.get("pitchingSide") if isinstance(pi, dict) else None},
        "batterInfo": {"battingSide": bi.get("battingSide") if isinstance(bi, dict) else None},
        "game": {
            "id": game.get("id") or game.get("iid") if isinstance(game, dict) else None,
            "season": game.get("season") if isinstance(game, dict) else None,
            "league": {"id": league.get("id") if isinstance(league, dict) else ""},
        },
        "pitch": {
            "px": pitch.get("px") if isinstance(pitch, dict) else None,
            "pz": pitch.get("pz") if isinstance(pitch, dict) else None,
            "pitchResult": pitch.get("pitchResult") if isinstance(pitch, dict) else None,
            "strikeZoneInchesBottom": pitch.get("strikeZoneInchesBottom") if isinstance(pitch, dict) else None,
            "strikeZoneInchesTop": pitch.get("strikeZoneInchesTop") if isinstance(pitch, dict) else None,
        },
    }


def _norm_person(s: str) -> str:
    import unicodedata

    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z ]", "", s.lower()).strip()


def event_league_id(ev: dict) -> str:
    g = ev.get("game") or {}
    lg = g.get("league") if isinstance(g, dict) else None
    if isinstance(lg, dict):
        return str(lg.get("id") or "")
    return ""


def event_season_year(ev: dict) -> int:
    g = ev.get("game") or {}
    try:
        return int(g.get("season") or 0)
    except (TypeError, ValueError):
        return 0


def event_in_heat_window(ev: dict) -> bool:
    """Location maps: 2026 summer MLB/MiLB/LMB and LBPRC winter.

    Synergy's latest LBPRC season is named 2025 (no 2026 winter season yet).
    game.season for that winter is 2025. 2025 summer MLB/MiLB/LMB is excluded.
    """
    lid = event_league_id(ev)
    yr = event_season_year(ev)
    if lid == LEAGUE_LBPRC and yr == 2025:
        return True
    if lid in SUMMER_LEAGUE_IDS and yr == 2026:
        return True
    return False


HEAT_PRIMARY_WINDOW = "2026+2025 pool"
HEAT_2025_FALLBACK = "2025 fallback"
HEAT_2024_FALLBACK = "2024 fallback"
HEAT_2023_FALLBACK = "2023 fallback"
HEAT_FALLBACK_VERSION = 3


def event_in_heat_fallback_scan(ev: dict) -> bool:
    """Keep eligible newer leagues plus any 2024 or 2023 event for the fallback.

    Some older Synergy events, including A.J. Candelario's 2024 sample, omit
    game.league.id. The year fallbacks therefore key on season alone.
    """
    year = event_season_year(ev)
    return year in {2023, 2024} or (
        year in {2025, 2026}
        and event_league_id(ev) in (SUMMER_LEAGUE_IDS | WINTER_LEAGUE_IDS)
    )


def select_heat_window(events: list[dict]) -> tuple[list[dict], str]:
    """Choose one map window, using older seasons only when newer ones have no locations.

    After MLB/MiLB/LMB/LBPRC windows, fall back to any Synergy league with plate
    locations (Pioneer / showcase / indy) so newly added arms still get heat maps
    when pitches exist.
    """
    windows = (
        (HEAT_PRIMARY_WINDOW, [ev for ev in events if event_in_heat_window(ev)]),
        (
            HEAT_2025_FALLBACK,
            [
                ev
                for ev in events
                if event_season_year(ev) == 2025
                and event_league_id(ev) in (SUMMER_LEAGUE_IDS | WINTER_LEAGUE_IDS)
            ],
        ),
        (
            HEAT_2024_FALLBACK,
            [ev for ev in events if event_season_year(ev) == 2024],
        ),
        (
            HEAT_2023_FALLBACK,
            [ev for ev in events if event_season_year(ev) == 2023],
        ),
        (
            "2026 any league",
            [ev for ev in events if event_season_year(ev) == 2026],
        ),
        (
            "2025-2026 any league",
            [ev for ev in events if event_season_year(ev) in (2025, 2026)],
        ),
        (
            "2022-2026 any league",
            [ev for ev in events if (event_season_year(ev) or 0) >= 2022],
        ),
    )
    for label, rows in windows:
        if _located_sources(rows):
            return rows, label
    return [], "none"


def event_league_short(ev: dict) -> str:
    lid = event_league_id(ev)
    return {
        LEAGUE_LBPRC: "LBPRC",
        LEAGUE_LMB: "LMB",
        LEAGUE_MLB: "MLB",
        LEAGUE_MILB: "MILB",
    }.get(lid, lid or "?")


def event_in_bunt_window(ev: dict) -> bool:
    """Bunt sample window: 2025 winter (LBPRC) and 2026 summer (MLB/MiLB/LMB)."""
    lid = event_league_id(ev)
    yr = event_season_year(ev)
    if lid == LEAGUE_LBPRC and yr == 2025:
        return True
    if lid in SUMMER_LEAGUE_IDS and yr == 2026:
        return True
    return False


def filter_events_by_leagues_years(
    events: list[dict],
    *,
    league_ids: set[str],
    years: set[int],
) -> list[dict]:
    out = []
    for ev in events:
        lid = event_league_id(ev)
        yr = event_season_year(ev)
        if lid in league_ids and yr in years:
            out.append(ev)
    return out


def load_pr_roster_gate() -> dict[str, Any]:
    """Load opposing PR (LBPRC) rosters used as the exclusive player gate.

    Returns dict with:
      by_mlb: {mlbam: {team, name, position, mlb_id}}
      by_name: {norm_name: same}
      counts: {team_abbr: {all, hitters}}
    """
    rost = OUT / "lbprc_2025_rosters.json"
    by_mlb: dict[int, dict] = {}
    by_name: dict[str, dict] = {}
    counts: dict[str, dict[str, int]] = {}
    if not rost.is_file():
        return {"by_mlb": by_mlb, "by_name": by_name, "counts": counts}
    for t in json.loads(rost.read_text()).values():
        abbr = str(t.get("teamAbbrev") or "").upper()
        if abbr not in OPP_TEAMS:
            continue
        players = t.get("players") or []
        n_hit = 0
        for p in players:
            pos = str(p.get("position") or "").upper()
            is_hitter = pos != "P"  # include blank / UT / TWP as potential hitters
            if is_hitter:
                n_hit += 1
            try:
                mid = int(p.get("id") or 0)
            except (TypeError, ValueError):
                mid = 0
            name = str(p.get("name") or "").strip()
            rec = {"team": abbr, "name": name, "position": pos, "mlb_id": mid or None, "is_hitter": is_hitter}
            if mid:
                by_mlb[mid] = rec
            if name:
                by_name[_norm_person(name)] = rec
        counts[abbr] = {"all": len(players), "hitters": n_hit}
    return {"by_mlb": by_mlb, "by_name": by_name, "counts": counts}


def resolve_player_mlb_id(token: str, synergy_id: str, cache: dict[str, int | None]) -> int | None:
    if synergy_id in cache:
        return cache[synergy_id]
    mid: int | None = None
    try:
        doc = api_get(f"/api/players/{synergy_id}", token)
        res = doc.get("result") if isinstance(doc, dict) else None
        if isinstance(res, dict):
            raw = res.get("mlbProfileId") or res.get("ids")
            if isinstance(raw, list) and raw:
                raw = raw[0]
            try:
                mid = int(raw) if raw not in (None, "", 0, "0") else None
            except (TypeError, ValueError):
                mid = None
    except Exception:  # noqa: BLE001
        mid = None
    cache[synergy_id] = mid
    return mid


def match_pr_roster(
    *,
    name: str,
    mlb_id: int | None,
    gate: dict[str, Any],
) -> dict | None:
    """Return PR roster record if this person is on an opposing PR roster."""
    by_mlb: dict = gate["by_mlb"]
    by_name: dict = gate["by_name"]
    if mlb_id and mlb_id in by_mlb:
        return by_mlb[mlb_id]
    key = _norm_person(name)
    if key and key in by_name:
        return by_name[key]
    return None


def merge_hitter_raw(dest: dict[str, dict], raw: dict[str, dict]) -> None:
    for bid, h in raw.items():
        if bid not in dest:
            dest[bid] = h
            continue
        d = dest[bid]
        if h.get("name") and not d.get("name"):
            d["name"] = h["name"]
        for ptype, bucket in h["by_pitch"].items():
            db = d["by_pitch"][ptype]
            for k, v in bucket.items():
                if k == "games":
                    db["games"] |= set(v or [])
                elif isinstance(v, (int, float)):
                    db[k] = int(db.get(k) or 0) + int(v)
        for ptype, bucket in h["risp_by_pitch"].items():
            db = d["risp_by_pitch"][ptype]
            for k, v in bucket.items():
                if k == "games":
                    db["games"] |= set(v or [])
                elif isinstance(v, (int, float)):
                    db[k] = int(db.get(k) or 0) + int(v)
        for hand_key in _HAND_PITCH_KEYS:
            d.setdefault(hand_key, defaultdict(_pa_bucket))
            for ptype, bucket in (h.get(hand_key) or {}).items():
                db = d[hand_key][ptype]
                for k, v in bucket.items():
                    if k == "games":
                        db["games"] |= set(v or [])
                    elif isinstance(v, (int, float)):
                        db[k] = int(db.get(k) or 0) + int(v)
        for split, pts in h["spray"].items():
            d["spray"].setdefault(split, []).extend(pts)


def sample_stats(hitters: list[dict], events: list[dict] | None = None) -> dict[str, Any]:
    tot_p = sum(int((h.get("overall") or {}).get("pitches") or 0) for h in hitters)
    tot_pa = sum(int((h.get("overall") or {}).get("pa") or 0) for h in hitters)
    spray = sum(len(h.get("spray_points") or []) for h in hitters)
    out = {
        "hitters": len(hitters),
        "pitches": tot_p,
        "pa": tot_pa,
        "spray_bip": spray,
        "with_mlb_id": sum(1 for h in hitters if h.get("mlb_id")),
    }
    if events is not None:
        out["events_total"] = len(events)
    return out


def discover_pr_roster_players(
    token: str,
    *,
    lbprc_season_ids: list[str],
    max_events_per_team: int,
    gate: dict[str, Any],
) -> dict[str, dict]:
    """Map Synergy batter id → PR roster person using winter LBPRC team pulls.

    Only players matching the local opposing PR roster gate are returned.
    Team label comes from the PR roster file (not the Synergy game club).
    """
    mlb_cache: dict[str, int | None] = {}
    found: dict[str, dict] = {}
    for abbr, tid in OPP_TEAMS.items():
        print(f"=== Discover PR roster {abbr} (winter LBPRC) ===")
        events = fetch_events_pages(
            token,
            team_id=tid,
            season_ids=lbprc_season_ids,
            max_events=max_events_per_team,
        )
        # Keep winter LBPRC only (team filter can occasionally leak)
        events = filter_events_by_leagues_years(
            events,
            league_ids=WINTER_LEAGUE_IDS,
            years=set(range(2000, 2100)),  # accept any year tagged LBPRC in pull
        )
        seen_batters: dict[str, str] = {}
        for ev in events:
            bid, name = _batter(ev)
            if bid and bid not in seen_batters:
                seen_batters[bid] = name
        print(f"  unique batters in team pull={len(seen_batters)} events={len(events)}")
        matched = 0
        for bid, name in seen_batters.items():
            mid = resolve_player_mlb_id(token, bid, mlb_cache)
            rec = match_pr_roster(name=name, mlb_id=mid, gate=gate)
            if not rec:
                continue
            if not rec.get("is_hitter"):
                continue
            # Prefer first team assignment from roster file
            if bid in found:
                continue
            found[bid] = {
                "synergy_id": bid,
                "name": rec.get("name") or name,
                "team": rec["team"],
                "mlb_id": rec.get("mlb_id") or mid,
                "position": rec.get("position"),
            }
            matched += 1
        print(f"  roster-gated hitters matched={matched} (running total={len(found)})")
        time.sleep(0.1)
    return found


def _batter(ev: dict) -> tuple[str, str]:
    b = ev.get("batter") or {}
    if not isinstance(b, dict):
        return "", ""
    bid = str(b.get("id") or "")
    name = f"{b.get('nameFirst') or ''} {b.get('nameLast') or ''}".strip()
    return bid, name


def _runners_risp(ev: dict) -> bool:
    start = ((ev.get("runners") or {}).get("runnerConfigurationStart")) or {}
    if not isinstance(start, dict):
        return False
    on2 = bool(start.get("runnerOn2b") or start.get("runnerOnSecond") or start.get("2b"))
    on3 = bool(start.get("runnerOn3b") or start.get("runnerOnThird") or start.get("3b"))
    # also occupied bases list forms
    for k, v in start.items():
        lk = str(k).lower()
        if v and ("2b" in lk or "second" in lk or "3b" in lk or "third" in lk):
            return True
    return on2 or on3


def _first_pitch(ev: dict) -> bool:
    c = ev.get("count") or {}
    try:
        return int(c.get("balls") or 0) == 0 and int(c.get("strikes") or 0) == 0
    except (TypeError, ValueError):
        return False


# Synergy pitchKind variants → canonical display name (then _pitch_code → FF/SI/…)
_NORM_PITCH_ALIASES = {
    "FourSeamFastball": "Fastball",
    "Four-Seam": "Fastball",
    "4-Seam": "Fastball",
    "Four Seam Fastball": "Fastball",
    "FastballFourSeam": "Fastball",
    "FASTBALLFOURSEAM": "Fastball",
    "Fastball": "Fastball",
    "Sinker": "Sinker",
    "TwoSeamFastball": "Sinker",
    "Two-Seam": "Sinker",
    "Cutter": "Cutter",
    "Slider": "Slider",
    "Curveball": "Curveball",
    "Changeup": "Changeup",
    "Splitter": "Splitter",
    "Sweeper": "Sweeper",
    "Knuckleball": "Knuckleball",
    "KnuckleCurve": "KnuckleCurve",
    "Slurve": "Slurve",
    "Eephus": "Eephus",
    "PitchOut": "PitchOut",
    "PITCHOUT": "PitchOut",
    "IntentionalBall": "IntentionalBall",
    "Unknown": "Unknown",
    "UNKNOWN": "Unknown",
}

# Compact UPPER alnum forms Synergy sometimes emits (no separators)
_COMPACT_PITCH_CODES = {
    "FF": "FF",
    "FA": "FF",
    "4S": "FF",
    "FASTBALL": "FF",
    "FASTBALLFOURSEAM": "FF",
    "FOURSEAMFASTBALL": "FF",
    "FOURSEAM": "FF",
    "4SEAM": "FF",
    "4SEAMFASTBALL": "FF",
    "SI": "SI",
    "FT": "SI",
    "2S": "SI",
    "SINKER": "SI",
    "TWOSEAMFASTBALL": "SI",
    "TWOSEAM": "SI",
    "2SEAM": "SI",
    "2SEAMFASTBALL": "SI",
    "FC": "FC",
    "CUTTER": "FC",
    "SL": "SL",
    "SLIDER": "SL",
    "CU": "CU",
    "CURVEBALL": "CU",
    "CURVE": "CU",
    "CH": "CH",
    "CHANGEUP": "CH",
    "CHANGE": "CH",
    "FS": "FS",
    "SPLITTER": "FS",
    "SPLIT": "FS",
    "FO": "FO",
    "FORKBALL": "FO",
    "ST": "ST",
    "SWEEPER": "ST",
    "KN": "KN",
    "KNUCKLEBALL": "KN",
    "KC": "KC",
    "KNUCKLECURVE": "KC",
    "SV": "SV",
    "SLURVE": "SV",
    "EP": "EP",
    "EEPHUS": "EP",
    "IB": "IB",
    "INTENTIONALBALL": "IB",
    "PO": "PO",
    "PITCHOUT": "PO",
    "UN": "UN",
    "UNKNOWN": "UN",
    "UNK": "UN",
}


def _norm_pitch(kind: str | None) -> str:
    k = (kind or "UNK").strip()
    if k in _NORM_PITCH_ALIASES:
        return _NORM_PITCH_ALIASES[k]
    # Case-insensitive + compact fallback (FASTBALLFOURSEAM, etc.)
    compact = re.sub(r"[^A-Za-z0-9]", "", k).upper()
    code = _COMPACT_PITCH_CODES.get(compact)
    if code:
        rev = {
            "FF": "Fastball",
            "SI": "Sinker",
            "FC": "Cutter",
            "SL": "Slider",
            "CU": "Curveball",
            "CH": "Changeup",
            "FS": "Splitter",
            "FO": "Forkball",
            "ST": "Sweeper",
            "KN": "Knuckleball",
            "KC": "KnuckleCurve",
            "SV": "Slurve",
            "EP": "Eephus",
            "IB": "IntentionalBall",
            "PO": "PitchOut",
            "UN": "Unknown",
        }
        return rev.get(code, k)
    return k


def _hit_label(pa: str | None, contact: dict) -> str:
    pa = pa or ""
    if pa in ("HomeRun", "Homerun"):
        return "HR"
    if pa == "Triple":
        return "3B"
    if pa == "Double":
        return "2B"
    if pa == "Single":
        return "1B"
    if "Sacrifice" in pa or "Bunt" in pa:
        return "SAC"
    if pa in ("Error",) or "Error" in pa:
        return "E"
    ct = str((contact or {}).get("contactType") or "")
    if pa and pa not in ("", "None"):
        return "OUT"
    if ct:
        return "BIP"
    return "BIP"


def _is_swing(result: str | None) -> bool:
    return (result or "") in SWING_RESULTS


def _is_whiff(result: str | None) -> bool:
    return (result or "") in WHIFF_RESULTS


def _is_bip_result(result: str | None) -> bool:
    return (result or "") in BIP_RESULTS


def _is_bunt_event(ev: dict, pa: str | None) -> bool:
    """Bunts stay out of the GB% denominator (Roleta is ground balls, not bunts)."""
    contact = ev.get("contact") or {}
    intent = str(contact.get("contactIntent") or "") if isinstance(contact, dict) else ""
    ct = str(contact.get("contactType") or "") if isinstance(contact, dict) else ""
    pa_s = str(pa or "")
    if intent.lower().startswith("bunt"):
        return True
    blob = f"{ct} {pa_s}".lower()
    return "bunt" in blob


def _is_ground_ball(ev: dict, pa: str | None = None) -> bool:
    """Ground ball among balls in play. Synergy contact.contactType is GroundBall."""
    contact = ev.get("contact") or {}
    ct = ""
    if isinstance(contact, dict):
        ct = re.sub(r"[^a-z]", "", str(contact.get("contactType") or "").lower())
    if ct:
        return ct in {"groundball", "ground"} or ct.startswith("groundball")
    pa_c = re.sub(r"[^a-z]", "", str(pa if pa is not None else ev.get("plateAppearanceResult") or "").lower())
    return pa_c in {"groundout", "groundedintodoubleplay", "groundedintotripleplay"}


def _count_strikes(ev: dict) -> int:
    c = ev.get("count") or {}
    try:
        return int(c.get("strikes") or 0)
    except (TypeError, ValueError):
        return 0


def _hand_bucket_keys(throws: str | None, risp: bool, two_k: bool) -> list[str]:
    """Pitch-type buckets for one pitch: hand, RISP/non-RISP, and pre-2K/2K."""
    if throws not in ("R", "L"):
        return []
    h = throws.lower()
    return [
        f"vs_{h}_by_pitch",
        f"risp_vs_{h}_by_pitch" if risp else f"non_risp_vs_{h}_by_pitch",
        f"twok_vs_{h}_by_pitch" if two_k else f"pre2k_vs_{h}_by_pitch",
    ]


_HAND_PITCH_KEYS = (
    "vs_r_by_pitch",
    "vs_l_by_pitch",
    "risp_vs_r_by_pitch",
    "risp_vs_l_by_pitch",
    "non_risp_vs_r_by_pitch",
    "non_risp_vs_l_by_pitch",
    "pre2k_vs_r_by_pitch",
    "pre2k_vs_l_by_pitch",
    "twok_vs_r_by_pitch",
    "twok_vs_l_by_pitch",
)


def _pa_bucket() -> dict[str, Any]:
    return {
        "pa": 0,
        "ab": 0,
        "h": 0,
        "tb": 0,
        "bb": 0,
        "ibb": 0,
        "hbp": 0,
        "sf": 0,
        "singles": 0,
        "doubles": 0,
        "triples": 0,
        "hr": 0,
        "first_pitches": 0,
        "first_pitch_swings": 0,
        "swings": 0,
        "whiffs": 0,
        "pitches": 0,
        "gb": 0,
        "bip": 0,
        "bunts": 0,
        "sb_1b": 0,
        "sb_2b": 0,
        "sb_3b": 0,
        "games": set(),
    }


def _rate(n: int, d: int) -> float | None:
    if d <= 0:
        return None
    return round(100.0 * n / d, 1)


def _ops(bucket: dict) -> float | None:
    ab = int(bucket.get("ab") or 0)
    h = int(bucket.get("h") or 0)
    tb = int(bucket.get("tb") or 0)
    bb = int(bucket.get("bb") or 0)
    hbp = int(bucket.get("hbp") or 0)
    sf = int(bucket.get("sf") or 0)
    pa_ob = ab + bb + hbp + sf
    if ab <= 0 or pa_ob <= 0:
        return None
    avg = h / ab
    obp = (h + bb + hbp) / pa_ob
    slg = tb / ab
    return round(obp + slg, 3)


# FanGraphs Guts! 2026 MLB wOBA linear weights (fangraphs.com/tools/guts).
# Standard FG wOBA omits SB/CS (those are separate run values for baserunning).
FG_WOBA_W = {
    "bb": 0.698,
    "hbp": 0.729,
    "single": 0.890,
    "double": 1.261,
    "triple": 1.596,
    "hr": 2.049,
}


def _fg_woba(
    *,
    ab: int,
    bb: int,
    ibb: int = 0,
    hbp: int = 0,
    sf: int = 0,
    singles: int = 0,
    doubles: int = 0,
    triples: int = 0,
    hr: int = 0,
) -> float | None:
    ab = int(ab or 0)
    bb = int(bb or 0)
    ibb = int(ibb or 0)
    hbp = int(hbp or 0)
    sf = int(sf or 0)
    if ab < 0 or bb < 0 or ibb < 0 or ibb > bb:
        return None
    denom = ab + bb - ibb + hbp + sf
    if denom <= 0:
        return None
    ubb = bb - ibb
    w = FG_WOBA_W
    num = (
        w["bb"] * ubb
        + w["hbp"] * hbp
        + w["single"] * int(singles or 0)
        + w["double"] * int(doubles or 0)
        + w["triple"] * int(triples or 0)
        + w["hr"] * int(hr or 0)
    )
    return round(num / denom, 3)


def _fg_woba_from_bucket(bucket: dict) -> float | None:
    """Compute FG wOBA from bucket hit types.

    League rollups often under-count 1B when some source rows lack hit-type
    breakdown. Trust H + XBH and backfill singles (same idea as summer lines).
    """
    singles = int(bucket.get("singles") or 0)
    doubles = int(bucket.get("doubles") or 0)
    triples = int(bucket.get("triples") or 0)
    hr = int(bucket.get("hr") or 0)
    h = int(bucket.get("h") or 0)
    part_sum = singles + doubles + triples + hr
    if h != part_sum:
        if doubles + triples + hr > h:
            return None
        if h <= 0 and part_sum <= 0:
            return None
        singles = max(0, h - doubles - triples - hr)
    return _fg_woba(
        ab=int(bucket.get("ab") or 0),
        bb=int(bucket.get("bb") or 0),
        ibb=int(bucket.get("ibb") or 0),
        hbp=int(bucket.get("hbp") or 0),
        sf=int(bucket.get("sf") or 0),
        singles=singles,
        doubles=doubles,
        triples=triples,
        hr=hr,
    )


# Back-compat aliases (older scripts/imports). include_sb is ignored — FG wOBA omits SB/CS.
BREF_WOBA_W = FG_WOBA_W


def _bref_woba(*, include_sb: bool = False, **kwargs) -> float | None:
    return _fg_woba(**kwargs)


def _bref_woba_from_bucket(bucket: dict, *, include_sb: bool = False) -> float | None:
    return _fg_woba_from_bucket(bucket)


def _spray_game_date(game: dict | None) -> tuple[str | None, str | None]:
    """Return (display MM/DD/YYYY or as-is, sortable YYYY-MM-DD)."""
    if not isinstance(game, dict):
        return None, None
    raw = game.get("gameDate") or game.get("date") or game.get("startDate")
    if not raw:
        return None, None
    s = str(raw).strip()
    # MM/DD/YYYY
    import re as _re
    m = _re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})$", s)
    if m:
        mm, dd, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return s, f"{yy:04d}-{mm:02d}-{dd:02d}"
    m = _re.match(r"^(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return s, f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    return s, s


def recent_spray_points(pts: list, n: int = SPRAY_MAX_POINTS) -> list:
    """Keep the most recent n spray points that have a pitcher hand.

    The site applies this cap per chart (pitcher hand × 2K / non-2K / RISP / non-RISP).
    The stored list is the union of those charts, so do not run this on the union
    with n=50 or a full chart will be trimmed by balls that belong on another chart.
    Synergy events/filter pagination is newest-first, so append order is already
    recent→old when dates are missing. When game_date_sort is present, sort by it.
    Balls with no pitcher hand are skipped whenever the list has any L/R tag, so
    a newer season that omitted pitchingSide does not hide older balls that have it.
    """
    if not pts:
        return []
    handed = [p for p in pts if p.get("pitcher_hand") in ("L", "R")]
    pool = handed or list(pts)
    if len(pool) <= n:
        return list(pool)
    if any(p.get("game_date_sort") or p.get("game_date") for p in pool):
        def key(p: dict):
            return (
                str(p.get("game_date_sort") or p.get("game_date") or ""),
                str(p.get("game_id") or ""),
            )
        return sorted(pool, key=key, reverse=True)[:n]
    return list(pool[:n])

def _terminal_pa_indexes(events: list[dict]) -> set[int]:
    """Index of the pitch that finished each plate appearance.

    Synergy stamps plateAppearanceResult on every pitch of the PA, and pitches
    arrive first-pitch-first. OPS / PA must follow the last pitch (its type,
    hand, RISP, and 2K), not the 0-0 pitch.
    """
    best: dict[str, tuple[tuple[int, int], int]] = {}
    for i, ev in enumerate(events):
        if not ev.get("plateAppearanceResult"):
            continue
        game = ev.get("game") or {}
        gid = str(game.get("id") or game.get("iid") or "")
        key = f"{gid}:{ev.get('inning')}:{ev.get('inningTop')}:{ev.get('inningPlateAppearanceNumber')}"
        c = ev.get("count") or {}
        try:
            balls = int(c.get("balls") or 0)
            strikes = int(c.get("strikes") or 0)
        except (TypeError, ValueError):
            balls, strikes = 0, 0
        score = (balls + strikes, i)
        prev = best.get(key)
        if prev is None or score >= prev[0]:
            best[key] = (score, i)
    return {i for _, i in best.values()}


def aggregate_events(events: list[dict], team_abbr: str) -> dict[str, Any]:
    """Aggregate pitch events into per-hitter + select-all tables."""
    hitters: dict[str, dict[str, Any]] = {}

    def ensure(bid: str, name: str) -> dict:
        if bid not in hitters:
            hitters[bid] = {
                "synergy_id": bid,
                "name": name,
                "team": team_abbr,
                "overall": defaultdict(_pa_bucket),
                "by_pitch": defaultdict(_pa_bucket),
                "risp_by_pitch": defaultdict(_pa_bucket),
                **{k: defaultdict(_pa_bucket) for k in _HAND_PITCH_KEYS},
                "spray": {"all": [], "nobody_on": [], "risp": [], "non_risp": [], "two_strikes": [], "non_two_strikes": []},
                "seen_pa": set(),
            }
        elif name and not hitters[bid]["name"]:
            hitters[bid]["name"] = name
        return hitters[bid]

    terminal_pa = _terminal_pa_indexes(events)
    for i, ev in enumerate(events):
        if str(ev.get("eventType") or "") not in ("Pitch", "Pickoff", ""):
            # still inspect pickoffs lightly
            pass
        bid, name = _batter(ev)
        if not bid:
            continue
        h = ensure(bid, name)
        pitch = ev.get("pitch") or {}
        result = pitch.get("pitchResult")
        kind = _norm_pitch(pitch.get("pitchKind"))
        contact = ev.get("contact") or {}
        pa = ev.get("plateAppearanceResult")
        risp = _runners_risp(ev)
        throws = _pitcher_throws(ev)
        fp = _first_pitch(ev)
        two_k = _count_strikes(ev) >= 2
        game = ev.get("game") or {}
        gid = str(game.get("id") or game.get("iid") or "")

        # Steal inference from runner start/end occupancy shifts on non-BIP events
        if str(ev.get("eventType") or "") == "Pickoff":
            continue

        buckets = [h["overall"][kind], h["by_pitch"][kind]]
        if risp:
            buckets.append(h["risp_by_pitch"][kind])
            buckets.append(h["overall"]["__RISP__"])
        for key in _hand_bucket_keys(throws, risp, two_k):
            buckets.append(h[key][kind])

        for b in buckets:
            b["pitches"] += 1
            if gid:
                b["games"].add(gid)
            if fp:
                b["first_pitches"] += 1
                if _is_swing(result):
                    b["first_pitch_swings"] += 1
            if _is_swing(result):
                b["swings"] += 1
            if _is_whiff(result):
                b["whiffs"] += 1
        if _is_bip_result(result) and not _is_bunt_event(ev, pa):
            is_gb = _is_ground_ball(ev, pa)
            for b in buckets:
                b["bip"] += 1
                if is_gb:
                    b["gb"] += 1

        # PA outcome once, on the pitch that finished the PA
        pa_key = f"{gid}:{ev.get('inning')}:{ev.get('inningTop')}:{ev.get('inningPlateAppearanceNumber')}"
        if pa and i in terminal_pa and pa_key not in h["seen_pa"]:
            h["seen_pa"].add(pa_key)
            targets = [h["overall"][kind], h["by_pitch"][kind]]
            if risp:
                targets.append(h["risp_by_pitch"][kind])
            for key in _hand_bucket_keys(throws, risp, two_k):
                targets.append(h[key][kind])
            for b in targets:
                b["pa"] += 1
                if pa in PA_HIT:
                    b["h"] += 1
                    b["tb"] += PA_TB.get(pa, 1)
                    b["ab"] += 1
                    if pa == "Single":
                        b["singles"] += 1
                    elif pa == "Double":
                        b["doubles"] += 1
                    elif pa == "Triple":
                        b["triples"] += 1
                    elif pa in ("HomeRun", "Homerun"):
                        b["hr"] += 1
                elif pa in PA_WALK:
                    if pa == "HitByPitch":
                        b["hbp"] += 1
                    elif pa == "IntentionalWalk":
                        b["bb"] += 1
                        b["ibb"] += 1
                    else:
                        b["bb"] += 1
                elif pa in ("SacrificeFly", "SacFly"):
                    b["sf"] += 1
                elif pa in PA_SAC_BUNT or "Bunt" in pa:
                    # One per PA. Extra seasons (2025 summer, older winter) stay out.
                    if event_in_bunt_window(ev):
                        b["bunts"] += 1
                elif pa in PA_AB_OUT or pa.endswith("out") or pa.endswith("Out"):
                    b["ab"] += 1

        # Spray points from landing location — store EVERY BIP with risp/2K flags
        # so UI can multi-select RISP∪non-RISP and 2K∪non-2K independently.
        lx = contact.get("landingLocationX")
        ly = contact.get("landingLocationY")
        if lx is not None and ly is not None and result in BIP_RESULTS:
            c = ev.get("count") or {}
            strikes = int(c.get("strikes") or 0)
            start = ((ev.get("runners") or {}).get("runnerConfigurationStart")) or {}
            empty = not any(bool(v) for v in start.values()) if isinstance(start, dict) else True
            two_k = strikes >= 2
            gdate, gsort = _spray_game_date(game if isinstance(game, dict) else {})
            pt = {
                "x_ft": round(float(lx), 1),
                "y_ft": round(float(ly), 1),
                "hit": _hit_label(pa, contact),
                "event": pa or contact.get("contactType") or "BIP",
                "coord": "synergy_feet",
                "field_zone": contact.get("fieldZone"),
                "risp": bool(risp),
                "two_strikes": bool(two_k),
                "empty_bases": bool(empty),
                "strikes": strikes,
                "game_id": gid or None,
                "game_date": gdate,
                "game_date_sort": gsort,
                "inning": ev.get("inning"),
                "pa_number": ev.get("inningPlateAppearanceNumber"),
                "pitcher_hand": throws if throws in ("L", "R") else None,
            }
            h["spray"].setdefault("all", []).append(pt)
            if empty:
                h["spray"]["nobody_on"].append(pt)
            if risp:
                h["spray"]["risp"].append(pt)
            else:
                h["spray"].setdefault("non_risp", []).append(pt)
            if two_k:
                h["spray"]["two_strikes"].append(pt)
            else:
                h["spray"].setdefault("non_two_strikes", []).append(pt)

        # SB per base: occupancy drops with advance flags when present
        start = ((ev.get("runners") or {}).get("runnerConfigurationStart")) or {}
        end = ((ev.get("runners") or {}).get("runnerConfigurationEnd")) or {}
        if isinstance(start, dict) and isinstance(end, dict):
            # Heuristic: runner on 1B at start, not on 1B at end, on 2B at end, and pitch not BIP/walk → steal of 2B
            def on(cfg: dict, *keys: str) -> bool:
                for k, v in cfg.items():
                    lk = str(k).lower()
                    if v and any(x in lk for x in keys):
                        return True
                return False

            if result in (None, "Ball", "StrikeTaken", "StrikeSwinging", "Foul", "FoulTip"):
                if on(start, "1b", "first") and on(end, "2b", "second") and not on(end, "1b", "first"):
                    h["overall"][kind]["sb_1b"] += 1  # steal of 2nd (from 1B)
                    h["by_pitch"]["__SB__"]["sb_1b"] += 1
                if on(start, "2b", "second") and on(end, "3b", "third") and not on(end, "2b", "second"):
                    h["overall"][kind]["sb_2b"] += 1
                    h["by_pitch"]["__SB__"]["sb_2b"] += 1
                if on(start, "3b", "third") and not on(end, "3b", "third") and (pa in ("StolenBaseHome",) or False):
                    h["overall"][kind]["sb_3b"] += 1
                    h["by_pitch"]["__SB__"]["sb_3b"] += 1

    return hitters


def _freeze_bucket(b: dict) -> dict:
    games = b.get("games") or set()
    g = len(games) if isinstance(games, set) else int(games or 0)
    out = {
        "pitches": int(b.get("pitches") or 0),
        "pa": int(b.get("pa") or 0),
        "ab": int(b.get("ab") or 0),
        "h": int(b.get("h") or 0),
        "ops": _ops(b),
        "woba": _fg_woba_from_bucket(b),
        "first_pitch_swing_pct": _rate(int(b.get("first_pitch_swings") or 0), int(b.get("first_pitches") or 0)),
        "whiff_pct": _rate(int(b.get("whiffs") or 0), int(b.get("swings") or 0)),
        "swing_pct": _rate(int(b.get("swings") or 0), int(b.get("pitches") or 0)),
        "gb": int(b.get("gb") or 0),
        "bip": int(b.get("bip") or 0),
        "gb_pct": _rate(int(b.get("gb") or 0), int(b.get("bip") or 0)),
        "tb": int(b.get("tb") or 0),
        "bb": int(b.get("bb") or 0),
        "ibb": int(b.get("ibb") or 0),
        "hbp": int(b.get("hbp") or 0),
        "sf": int(b.get("sf") or 0),
        "singles": int(b.get("singles") or 0),
        "doubles": int(b.get("doubles") or 0),
        "triples": int(b.get("triples") or 0),
        "hr": int(b.get("hr") or 0),
        "swings": int(b.get("swings") or 0),
        "whiffs": int(b.get("whiffs") or 0),
        "first_pitches": int(b.get("first_pitches") or 0),
        "first_pitch_swings": int(b.get("first_pitch_swings") or 0),
        "bunts": int(b.get("bunts") or 0),
        "sb_from_1b": int(b.get("sb_1b") or 0),
        "sb_from_2b": int(b.get("sb_2b") or 0),
        "sb_from_3b": int(b.get("sb_3b") or 0),
        "games": g,
    }
    # per 162
    if g > 0:
        scale = 162.0 / g
        out["bunts_per_162"] = round(out["bunts"] * scale, 1)
        out["sb_1b_per_162"] = round(out["sb_from_1b"] * scale, 1)
        out["sb_2b_per_162"] = round(out["sb_from_2b"] * scale, 1)
        out["sb_3b_per_162"] = round(out["sb_from_3b"] * scale, 1)
    else:
        out["bunts_per_162"] = None
        out["sb_1b_per_162"] = None
        out["sb_2b_per_162"] = None
        out["sb_3b_per_162"] = None
    return out



def load_mlb_id_map() -> dict[str, int]:
    """Map normalized player name → MLBAM id from LBPRC rosters (+ MLB hitting fallback)."""
    import re
    import unicodedata

    def norm(s: str) -> str:
        s = unicodedata.normalize("NFKD", s or "")
        s = "".join(c for c in s if not unicodedata.combining(c))
        return re.sub(r"[^a-z ]", "", s.lower()).strip()

    by: dict[str, int] = {}
    rost = OUT / "lbprc_2025_rosters.json"
    if rost.exists():
        for t in json.loads(rost.read_text()).values():
            for p in t.get("players") or []:
                if p.get("id") and p.get("name"):
                    by[norm(p["name"])] = int(p["id"])
    mlb = OUT / "mlb_2026_hitting.json"
    if mlb.exists():
        for row in json.loads(mlb.read_text()):
            nm = row.get("playerFullName") or row.get("playerName")
            if nm and row.get("playerId") and norm(nm) not in by:
                by[norm(nm)] = int(row["playerId"])
    return by


def load_summer_2026_sb_bunts() -> dict[int, dict]:
    """Aggregate 2026 summer SB/CS/sac bunts by MLBAM id (MLB + MiLB + LMB)."""
    from collections import defaultdict

    agg: dict[int, dict] = defaultdict(
        lambda: {"sb": 0, "cs": 0, "bunts": 0, "games": 0, "pa": 0, "sources": []}
    )
    files = (
        ("mlb_2026_hitting.json", "MLB"),
        ("milb_2026_hitting.json", "MiLB"),
        ("mexico_2026_hitting.json", "LMB"),
    )
    for fname, label in files:
        path = OUT / fname
        if not path.exists():
            continue
        rows = json.loads(path.read_text())
        if not isinstance(rows, list):
            continue
        for r in rows:
            pid = r.get("playerId")
            if not pid:
                continue
            a = agg[int(pid)]
            a["sb"] += int(r.get("stolenBases") or 0)
            a["cs"] += int(r.get("caughtStealing") or 0)
            a["bunts"] += int(r.get("sacBunts") or 0)
            a["games"] += int(r.get("gamesPlayed") or 0)
            a["pa"] += int(r.get("plateAppearances") or 0)
            if label not in a["sources"]:
                a["sources"].append(label)
    return dict(agg)


def attach_summer_sb_bunts(hitters: list[dict]) -> int:
    """Attach 2026 summer SB/CS/bunts onto advance hitters (by mlb_id)."""
    by = load_summer_2026_sb_bunts()
    n = 0
    for h in hitters:
        mid = h.get("mlb_id")
        if not mid:
            continue
        a = by.get(int(mid))
        if not a:
            continue
        h["summer_sb"] = int(a.get("sb") or 0)
        h["summer_cs"] = int(a.get("cs") or 0)
        h["summer_bunts"] = int(a.get("bunts") or 0)
        h["summer_games"] = int(a.get("games") or 0)
        src = "+".join(a.get("sources") or [])
        h["summer_sb_source"] = f"2026 summer Stats API ({src})" if src else "2026 summer Stats API"
        n += 1
    return n


# 2026 regular season only. sportId 1 = MLB, 11–16 = MiLB, 23 = LMB.
SUMMER_LINE_SPORTS = (
    (1, "MLB"),
    (11, "MiLB"),
    (12, "MiLB"),
    (13, "MiLB"),
    (14, "MiLB"),
    (16, "MiLB"),
    (23, "LMB"),
)
SUMMER_LINE_SOURCE = (
    "MLB Stats API season hitting, 2026 regular season "
    "(sportId 1 MLB, 11 AAA / 12 AA / 13 A+ / 14 A / 16 RK MiLB, 23 LMB). "
    "One row per hitter: the team assignment with the most plate appearances."
)
PITCHER_SUMMER_LINE_SOURCE = (
    "MLB Stats API season pitching, 2026 regular season "
    "(sportId 1 MLB, 11 AAA / 12 AA / 13 A+ / 14 A / 16 RK MiLB, 23 LMB). "
    "One row per pitcher: the team assignment with the most innings pitched. "
    "Counting stats, rates, and SB/CS allowed come from that team split; "
    "FIP is unavailable from this source and is not computed."
)
_LEAGUE_SHORT = {
    "American League": "AL",
    "National League": "NL",
    "International League": "INT",
    "Pacific Coast League": "PCL",
    "Eastern League": "EAS",
    "Southern League": "SOU",
    "Texas League": "TEX",
    "Midwest League": "MID",
    "South Atlantic League": "SAL",
    "Carolina League": "CRL",
    "California League": "CAL",
    "Florida State League": "FSL",
    "Northwest League": "NWL",
    "Arizona Complex League": "ACL",
    "Florida Complex League": "FCL",
    "Mexican League": "LMB",
    "Liga Mexicana de Beisbol": "LMB",
    "Liga Mexicana de Béisbol": "LMB",
}


def _statsapi_json(url: str) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Santurce2026/summer-line"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode())


def _fmt_slash_rate(v: Any) -> str | None:
    """BA/OBP/SLG/OPS as .223 (no leading zero). 1.033 stays 1.033."""
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", ".---", "-.--", "---", "-"):
        return None
    if s.startswith("."):
        s = "0" + s
    try:
        n = float(s)
    except ValueError:
        return None
    out = f"{n:.3f}"
    if out.startswith("0"):
        out = out[1:]
    return out


def _int_stat(st: dict, key: str) -> int | None:
    v = st.get(key)
    if v is None or v == "":
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _league_code(name: str, family: str) -> str:
    if name in _LEAGUE_SHORT:
        return _LEAGUE_SHORT[name]
    if not name:
        return family
    parts = [w for w in name.replace("-", " ").split() if w.lower() not in ("league", "de", "la", "del")]
    if not parts:
        return family
    if len(parts) == 1:
        return parts[0][:3].upper()
    return "".join(p[0] for p in parts if p[:1].isalpha()).upper()[:4] or family


def fetch_2026_summer_lines(mlb_ids: list[int], season: int = 2026) -> dict[int, dict]:
    """Primary summer line per MLBAM id (most PA across MLB / MiLB / LMB)."""
    ids = sorted({int(i) for i in mlb_ids if i})
    if not ids:
        return {}
    abbrev: dict[int, str] = {}
    fetches_ok = 0
    for sport_id, _family in SUMMER_LINE_SPORTS:
        try:
            d = _statsapi_json(
                "https://statsapi.mlb.com/api/v1/teams"
                f"?sportId={sport_id}&season={season}"
            )
            fetches_ok += 1
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"teams fail sportId={sport_id}: {exc}")
            continue
        for t in d.get("teams") or []:
            tid = t.get("id")
            if not tid:
                continue
            abbrev[int(tid)] = (
                t.get("abbreviation") or t.get("teamCode") or t.get("name") or ""
            )
    by_player: dict[int, list[dict]] = defaultdict(list)
    chunks = [ids[i : i + 40] for i in range(0, len(ids), 40)]
    for sport_id, family in SUMMER_LINE_SPORTS:
        for chunk in chunks:
            url = (
                "https://statsapi.mlb.com/api/v1/people?personIds="
                + ",".join(str(x) for x in chunk)
                + f"&hydrate=stats(group=[hitting],type=[season],season={season},"
                + f"sportId={sport_id})"
            )
            try:
                d = _statsapi_json(url)
                fetches_ok += 1
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                print(f"stats fail sportId={sport_id}: {exc}")
                continue
            for p in d.get("people") or []:
                pid = p.get("id")
                if not pid:
                    continue
                for g in p.get("stats") or []:
                    for split in g.get("splits") or []:
                        if str(split.get("season") or "") != str(season):
                            continue
                        if split.get("gameType") not in (None, "", "R"):
                            continue
                        st = split.get("stat") or {}
                        pa = _int_stat(st, "plateAppearances") or 0
                        ab = _int_stat(st, "atBats") or 0
                        if pa <= 0 and ab <= 0:
                            continue
                        team = split.get("team") or {}
                        league = split.get("league") or {}
                        sport = split.get("sport") or {}
                        # Season totals with numTeams have no club. Keep a real assignment.
                        tid = team.get("id")
                        if not tid:
                            continue
                        by_player[int(pid)].append({
                            "family": family,
                            "sport_id": sport_id,
                            "level": sport.get("abbreviation") or "",
                            "pa": pa,
                            "ab": ab,
                            "g": _int_stat(st, "gamesPlayed") or 0,
                            "team_id": int(tid) if tid else None,
                            "team_name": team.get("name") or "",
                            "team": (abbrev.get(int(tid)) if tid else None) or "",
                            "league_name": league.get("name") or "",
                            "stat": st,
                        })
            time.sleep(0.05)
    if fetches_ok == 0:
        raise RuntimeError(f"MLB Stats API returned no {season} summer hitting payloads")
    out: dict[int, dict] = {}
    for pid, rows in by_player.items():
        rows.sort(key=lambda r: (r["pa"], r["ab"], r["g"]), reverse=True)
        best = rows[0]
        st = best["stat"]
        team = best["team"] or best["team_name"] or None
        league_name = best["league_name"]
        line = {
            "team": team,
            "team_name": best["team_name"] or team,
            "season": f"Summer {season}",
            "league": _league_code(league_name, best["family"]),
            "circuit": best["family"],
            "league_name": league_name or None,
            "level": best["level"] or None,
            "pa": best["pa"],
            "ab": best["ab"],
            "r": _int_stat(st, "runs"),
            "h": _int_stat(st, "hits"),
            "doubles": _int_stat(st, "doubles"),
            "triples": _int_stat(st, "triples"),
            "hr": _int_stat(st, "homeRuns"),
            "rbi": _int_stat(st, "rbi"),
            "sb": _int_stat(st, "stolenBases"),
            "cs": _int_stat(st, "caughtStealing"),
            "bb": _int_stat(st, "baseOnBalls"),
            "ibb": _int_stat(st, "intentionalWalks"),
            "hbp": _int_stat(st, "hitByPitch"),
            "sf": _int_stat(st, "sacFlies"),
            "so": _int_stat(st, "strikeOuts"),
            "ba": _fmt_slash_rate(st.get("avg")),
            "obp": _fmt_slash_rate(st.get("obp")),
            "slg": _fmt_slash_rate(st.get("slg")),
            "ops": _fmt_slash_rate(st.get("ops")),
            "games": best["g"],
            "sport_id": best["sport_id"],
            "assignments": len(rows),
        }
        h = int(line["h"] or 0)
        doubles = int(line["doubles"] or 0)
        triples = int(line["triples"] or 0)
        hr = int(line["hr"] or 0)
        singles = max(0, h - doubles - triples - hr)
        line["singles"] = singles
        line["woba"] = _fg_woba(
            ab=int(line["ab"] or 0),
            bb=int(line["bb"] or 0),
            ibb=int(line["ibb"] or 0),
            hbp=int(line["hbp"] or 0),
            sf=int(line["sf"] or 0),
            singles=singles,
            doubles=doubles,
            triples=triples,
            hr=hr,
        )
        out[pid] = line
    return out


def attach_summer_stat_lines(hitters: list[dict]) -> int:
    """Attach one 2026 summer stat line (most-PA MLB/MiLB/LMB team) per hitter."""
    ids = [int(h["mlb_id"]) for h in hitters if h.get("mlb_id")]
    by = fetch_2026_summer_lines(ids)
    n = 0
    for h in hitters:
        mid = h.get("mlb_id")
        if not mid:
            h.pop("summer_line", None)
            continue
        line = by.get(int(mid))
        if not line:
            h.pop("summer_line", None)
            continue
        h["summer_line"] = line
        n += 1
    return n


def _fmt_pitching_rate(v: Any, decimals: int) -> str | None:
    if v is None:
        return None
    s = str(v).strip()
    if s in ("", ".---", "-.--", "---", "-"):
        return None
    try:
        return f"{float(s):.{decimals}f}"
    except (TypeError, ValueError):
        return None


def fetch_2026_pitcher_summer_lines(mlb_ids: list[int]) -> dict[int, dict]:
    """Primary 2026 summer pitching line per MLBAM id (most IP team split)."""
    ids = sorted({int(i) for i in mlb_ids if i})
    if not ids:
        return {}
    abbrev: dict[int, str] = {}
    fetches_ok = 0
    for sport_id, _family in SUMMER_LINE_SPORTS:
        try:
            d = _statsapi_json(
                "https://statsapi.mlb.com/api/v1/teams"
                f"?sportId={sport_id}&season=2026"
            )
            fetches_ok += 1
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            print(f"pitcher teams fail sportId={sport_id}: {exc}")
            continue
        for t in d.get("teams") or []:
            tid = t.get("id")
            if not tid:
                continue
            abbrev[int(tid)] = (
                t.get("abbreviation") or t.get("teamCode") or t.get("name") or ""
            )

    by_player: dict[int, list[dict]] = defaultdict(list)
    chunks = [ids[i : i + 40] for i in range(0, len(ids), 40)]
    for sport_id, family in SUMMER_LINE_SPORTS:
        for chunk in chunks:
            url = (
                "https://statsapi.mlb.com/api/v1/people?personIds="
                + ",".join(str(x) for x in chunk)
                + "&hydrate=stats(group=[pitching],type=[season],season=2026,"
                + f"sportId={sport_id})"
            )
            try:
                d = _statsapi_json(url)
                fetches_ok += 1
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
                print(f"pitcher stats fail sportId={sport_id}: {exc}")
                continue
            for p in d.get("people") or []:
                pid = p.get("id")
                if not pid:
                    continue
                for g in p.get("stats") or []:
                    for split in g.get("splits") or []:
                        if str(split.get("season") or "") != "2026":
                            continue
                        if split.get("gameType") not in (None, "", "R"):
                            continue
                        st = split.get("stat") or {}
                        outs = _int_stat(st, "outs") or 0
                        if outs <= 0:
                            continue
                        team = split.get("team") or {}
                        league = split.get("league") or {}
                        sport = split.get("sport") or {}
                        # Ignore combined season totals: a real team assignment is required.
                        tid = team.get("id")
                        if not tid:
                            continue
                        by_player[int(pid)].append({
                            "family": family,
                            "sport_id": sport_id,
                            "level": sport.get("abbreviation") or "",
                            "outs": outs,
                            "g": _int_stat(st, "gamesPlayed") or _int_stat(st, "gamesPitched") or 0,
                            "gs": _int_stat(st, "gamesStarted") or 0,
                            "team_id": int(tid),
                            "team_name": team.get("name") or "",
                            "team": abbrev.get(int(tid)) or "",
                            "league_name": league.get("name") or "",
                            "stat": st,
                        })
            time.sleep(0.05)
    if fetches_ok == 0:
        raise RuntimeError("MLB Stats API returned no 2026 summer pitching payloads")

    out: dict[int, dict] = {}
    for pid, rows in by_player.items():
        rows.sort(
            key=lambda r: (
                r["outs"],
                r["g"],
                r["gs"],
                _int_stat(r["stat"], "strikeOuts") or 0,
            ),
            reverse=True,
        )
        best = rows[0]
        st = best["stat"]
        team = best["team"] or best["team_name"] or None
        league_name = best["league_name"]
        out[pid] = {
            "team": team,
            "team_name": best["team_name"] or team,
            "season": "Summer 2026",
            "league": _league_code(league_name, best["family"]),
            "circuit": best["family"],
            "league_name": league_name or None,
            "level": best["level"] or None,
            "ip": str(st.get("inningsPitched") or "") or None,
            "outs": best["outs"],
            "g": best["g"],
            "gs": best["gs"],
            "k": _int_stat(st, "strikeOuts"),
            "bb": _int_stat(st, "baseOnBalls"),
            "k9": _fmt_pitching_rate(st.get("strikeoutsPer9Inn"), 1),
            "bb9": _fmt_pitching_rate(st.get("walksPer9Inn"), 1),
            "era": _fmt_pitching_rate(st.get("era"), 2),
            "fip": None,
            "whip": _fmt_pitching_rate(st.get("whip"), 2),
            "h": _int_stat(st, "hits"),
            "hr": _int_stat(st, "homeRuns"),
            "sb_allowed": _int_stat(st, "stolenBases"),
            "cs_allowed": _int_stat(st, "caughtStealing"),
            "sport_id": best["sport_id"],
            "assignments": len(rows),
            "source": "MLB Stats API 2026 regular-season pitching team split",
            "field_sources": {
                "team_through_hr": "MLB Stats API season pitching team split",
                "sb_allowed": "MLB Stats API pitching stolenBases",
                "cs_allowed": "MLB Stats API pitching caughtStealing",
                "fip": None,
            },
        }
    return out


def attach_pitcher_summer_stat_lines(pitchers: list[dict]) -> int:
    """Attach one 2026 summer line (most-IP MLB/MiLB/LMB team) per pitcher."""
    ids = [int(p["mlb_id"]) for p in pitchers if p.get("mlb_id")]
    by = fetch_2026_pitcher_summer_lines(ids)
    n = 0
    for p in pitchers:
        mid = p.get("mlb_id")
        if not mid:
            p.pop("summer_line", None)
            continue
        line = by.get(int(mid))
        if not line:
            p.pop("summer_line", None)
            continue
        p["summer_line"] = line
        n += 1
    return n


_HITTER_PITCH_KEYS = (
    "by_pitch_type",
    "risp_by_pitch_type",
    "vs_r_by_pitch_type",
    "vs_l_by_pitch_type",
    "risp_vs_r_by_pitch_type",
    "risp_vs_l_by_pitch_type",
    "non_risp_vs_r_by_pitch_type",
    "non_risp_vs_l_by_pitch_type",
    "pre2k_vs_r_by_pitch_type",
    "pre2k_vs_l_by_pitch_type",
    "twok_vs_r_by_pitch_type",
    "twok_vs_l_by_pitch_type",
)


def strip_hitter_chart_junk_pitches(hitters: list[dict]) -> int:
    """Drop KN/KC/EP/UN rows from hitter pitch tables (site + PDF)."""
    removed = 0
    for h in hitters:
        for key in _HITTER_PITCH_KEYS:
            rows = h.get(key) or []
            keep = []
            for r in rows:
                code = _pitch_code(r.get("pitch_type") or r.get("type") or "")
                label = str(r.get("pitch_type") or "")
                if code in _CHART_SKIP_CODES or "knucklecurve" in label.lower().replace(" ", ""):
                    removed += 1
                    continue
                keep.append(r)
            h[key] = keep
    return removed


def serialize_hitters(raw: dict[str, dict], season_games: dict[str, int], mlb_ids: dict[str, int] | None = None) -> list[dict]:
    rows = []
    for bid, h in raw.items():
        by_pitch = []
        for ptype, bucket in h["by_pitch"].items():
            if ptype.startswith("__"):
                continue
            fr = _freeze_bucket(bucket)
            if fr["pitches"] < 5:
                continue
            by_pitch.append({"pitch_type": ptype, **fr})
        by_pitch.sort(key=lambda r: -r["pitches"])

        risp = []
        for ptype, bucket in h["risp_by_pitch"].items():
            fr = _freeze_bucket(bucket)
            if fr["pitches"] < 3:
                continue
            risp.append({"pitch_type": ptype, **fr})
        risp.sort(key=lambda r: -r["pitches"])

        def pack_hand(src_key: str, min_pitches: int = 5) -> list[dict]:
            out = []
            for ptype, bucket in (h.get(src_key) or {}).items():
                if str(ptype).startswith("__"):
                    continue
                fr = _freeze_bucket(bucket)
                if fr["pitches"] < min_pitches:
                    continue
                out.append({"pitch_type": ptype, **fr})
            out.sort(key=lambda r: -r["pitches"])
            return out

        vs_r = pack_hand("vs_r_by_pitch", 5)
        vs_l = pack_hand("vs_l_by_pitch", 5)
        risp_vs_r = pack_hand("risp_vs_r_by_pitch", 3)
        risp_vs_l = pack_hand("risp_vs_l_by_pitch", 3)
        non_risp_vs_r = pack_hand("non_risp_vs_r_by_pitch", 5)
        non_risp_vs_l = pack_hand("non_risp_vs_l_by_pitch", 5)
        pre2k_vs_r = pack_hand("pre2k_vs_r_by_pitch", 5)
        pre2k_vs_l = pack_hand("pre2k_vs_l_by_pitch", 5)
        twok_vs_r = pack_hand("twok_vs_r_by_pitch", 3)
        twok_vs_l = pack_hand("twok_vs_l_by_pitch", 3)

        # overall across pitches
        overall_acc = _pa_bucket()
        for ptype, bucket in h["by_pitch"].items():
            if ptype.startswith("__"):
                continue
            for k in ("pitches", "pa", "ab", "h", "tb", "bb", "ibb", "hbp", "sf", "singles", "doubles", "triples", "hr", "gb", "bip", "first_pitches", "first_pitch_swings", "swings", "whiffs", "bunts", "sb_1b", "sb_2b", "sb_3b"):
                overall_acc[k] = int(overall_acc.get(k) or 0) + int(bucket.get(k) or 0)
            overall_acc["games"] |= set(bucket.get("games") or [])

        # Prefer LBPRC season G for per-162 when available (name match)
        g_season = season_games.get(h["name"].lower())
        fr_all = _freeze_bucket(overall_acc)
        if g_season and g_season > 0:
            scale = 162.0 / g_season
            fr_all["games_season"] = g_season
            fr_all["bunts_per_162"] = round(fr_all["bunts"] * scale, 1)
            fr_all["sb_1b_per_162"] = round(fr_all["sb_from_1b"] * scale, 1)
            fr_all["sb_2b_per_162"] = round(fr_all["sb_from_2b"] * scale, 1)
            fr_all["sb_3b_per_162"] = round(fr_all["sb_from_3b"] * scale, 1)

        spray_splits = []
        for split, pts in h["spray"].items():
            spray_splits.append({"split": split, "n": len(pts), "points": recent_spray_points(pts)})
        # Deduped BIP list for multi-select filters (prefer explicit "all")
        all_pts = list(h["spray"].get("all") or [])
        if not all_pts:
            seen = set()
            for split, pts in h["spray"].items():
                for pt in pts:
                    key = (pt.get("x_ft"), pt.get("y_ft"), pt.get("hit"), pt.get("event"), pt.get("risp"), pt.get("two_strikes"))
                    if key in seen:
                        continue
                    seen.add(key)
                    all_pts.append(pt)

        import re as _re
        import unicodedata as _ud
        def _norm(s: str) -> str:
            s = _ud.normalize("NFKD", s or "")
            s = "".join(c for c in s if not _ud.combining(c))
            return _re.sub(r"[^a-z ]", "", s.lower()).strip()
        mid = (mlb_ids or {}).get(_norm(h["name"]))
        row = {
            "name": h["name"],
            "synergy_id": bid,
            "team": h["team"],
            "overall": fr_all,
            "by_pitch_type": by_pitch,
            "risp_by_pitch_type": risp,
            "vs_r_by_pitch_type": vs_r,
            "vs_l_by_pitch_type": vs_l,
            "risp_vs_r_by_pitch_type": risp_vs_r,
            "risp_vs_l_by_pitch_type": risp_vs_l,
            "non_risp_vs_r_by_pitch_type": non_risp_vs_r,
            "non_risp_vs_l_by_pitch_type": non_risp_vs_l,
            "pre2k_vs_r_by_pitch_type": pre2k_vs_r,
            "pre2k_vs_l_by_pitch_type": pre2k_vs_l,
            "twok_vs_r_by_pitch_type": twok_vs_r,
            "twok_vs_l_by_pitch_type": twok_vs_l,
            "spray_splits": spray_splits,
            "spray_points": recent_spray_points(all_pts, 800),
        }
        if mid:
            row["mlb_id"] = mid
            row["headshot_url"] = (
                f"https://img.mlbstatic.com/mlb-photos/image/upload/w_213,q_auto:best/v1/people/{mid}/headshot/67/current"
            )
        rows.append(row)
    rows.sort(key=lambda r: -(r["overall"].get("pitches") or 0))
    return rows


def select_all_aggregate(hitters: list[dict]) -> dict:
    """Roster Select-All rollup from frozen per-hitter pitch rows."""
    by_pitch: dict[str, dict] = defaultdict(_pa_bucket)
    risp: dict[str, dict] = defaultdict(_pa_bucket)
    vs_r: dict[str, dict] = defaultdict(_pa_bucket)
    vs_l: dict[str, dict] = defaultdict(_pa_bucket)
    risp_vs_r: dict[str, dict] = defaultdict(_pa_bucket)
    risp_vs_l: dict[str, dict] = defaultdict(_pa_bucket)
    non_risp_vs_r: dict[str, dict] = defaultdict(_pa_bucket)
    non_risp_vs_l: dict[str, dict] = defaultdict(_pa_bucket)
    pre2k_vs_r: dict[str, dict] = defaultdict(_pa_bucket)
    pre2k_vs_l: dict[str, dict] = defaultdict(_pa_bucket)
    twok_vs_r: dict[str, dict] = defaultdict(_pa_bucket)
    twok_vs_l: dict[str, dict] = defaultdict(_pa_bucket)
    overall = _pa_bucket()

    def add_row(dest: dict, row: dict) -> None:
        dest["pitches"] += int(row.get("pitches") or 0)
        dest["pa"] += int(row.get("pa") or 0)
        dest["ab"] += int(row.get("ab") or 0)
        dest["h"] += int(row.get("h") or 0)
        dest["swings"] += int(row.get("swings") or 0)
        dest["whiffs"] += int(row.get("whiffs") or 0)
        dest["first_pitches"] += int(row.get("first_pitches") or 0)
        dest["first_pitch_swings"] += int(row.get("first_pitch_swings") or 0)
        dest["bunts"] += int(row.get("bunts") or 0)
        dest["sb_1b"] += int(row.get("sb_from_1b") or 0)
        dest["sb_2b"] += int(row.get("sb_from_2b") or 0)
        dest["sb_3b"] += int(row.get("sb_from_3b") or 0)
        dest["gb"] += int(row.get("gb") or 0)
        dest["bip"] += int(row.get("bip") or 0)
        dest["bb"] += int(row.get("bb") or 0)
        dest["ibb"] += int(row.get("ibb") or 0)
        dest["hbp"] += int(row.get("hbp") or 0)
        dest["sf"] += int(row.get("sf") or 0)
        dest["singles"] += int(row.get("singles") or 0)
        dest["doubles"] += int(row.get("doubles") or 0)
        dest["triples"] += int(row.get("triples") or 0)
        dest["hr"] += int(row.get("hr") or 0)
        if "tb" in row:
            dest["tb"] += int(row.get("tb") or 0)
        else:
            dest["tb"] += int(row.get("h") or 0)

    for h in hitters:
        for row in h.get("by_pitch_type") or []:
            add_row(by_pitch[row["pitch_type"]], row)
            add_row(overall, row)
        for row in h.get("risp_by_pitch_type") or []:
            add_row(risp[row["pitch_type"]], row)
        for row in h.get("vs_r_by_pitch_type") or []:
            add_row(vs_r[row["pitch_type"]], row)
        for row in h.get("vs_l_by_pitch_type") or []:
            add_row(vs_l[row["pitch_type"]], row)
        for row in h.get("risp_vs_r_by_pitch_type") or []:
            add_row(risp_vs_r[row["pitch_type"]], row)
        for row in h.get("risp_vs_l_by_pitch_type") or []:
            add_row(risp_vs_l[row["pitch_type"]], row)
        for row in h.get("non_risp_vs_r_by_pitch_type") or []:
            add_row(non_risp_vs_r[row["pitch_type"]], row)
        for row in h.get("non_risp_vs_l_by_pitch_type") or []:
            add_row(non_risp_vs_l[row["pitch_type"]], row)
        for row in h.get("pre2k_vs_r_by_pitch_type") or []:
            add_row(pre2k_vs_r[row["pitch_type"]], row)
        for row in h.get("pre2k_vs_l_by_pitch_type") or []:
            add_row(pre2k_vs_l[row["pitch_type"]], row)
        for row in h.get("twok_vs_r_by_pitch_type") or []:
            add_row(twok_vs_r[row["pitch_type"]], row)
        for row in h.get("twok_vs_l_by_pitch_type") or []:
            add_row(twok_vs_l[row["pitch_type"]], row)
        o = h.get("overall") or {}
        g = int(o.get("games_season") or o.get("games") or 0)
        if g:
            overall["games"].add(f"{h.get('synergy_id')}:{g}")

    def pack(src: dict[str, dict]) -> list[dict]:
        out = []
        for ptype, b in src.items():
            fr = _freeze_bucket(b)
            if fr["ops"] is None and fr["ab"] > 0:
                fr["ops"] = round((fr["h"] / fr["ab"]) * 2.0, 3)
                fr["ops_note"] = "approx from H/AB when TB incomplete in rollup"
            out.append({"pitch_type": ptype, **fr})
        out.sort(key=lambda r: -r["pitches"])
        return out

    fr_all = _freeze_bucket(overall)
    # Prefer sum of season G across hitters for per-162 when available
    g_sum = sum(int((h.get("overall") or {}).get("games_season") or 0) for h in hitters)
    if g_sum > 0:
        scale = 162.0 / g_sum
        fr_all["games_season"] = g_sum
        fr_all["bunts_per_162"] = round(fr_all["bunts"] * scale, 1)
        fr_all["sb_1b_per_162"] = round(fr_all["sb_from_1b"] * scale, 1)
        fr_all["sb_2b_per_162"] = round(fr_all["sb_from_2b"] * scale, 1)
        fr_all["sb_3b_per_162"] = round(fr_all["sb_from_3b"] * scale, 1)

    return {
        "name": "Select All (opposing)",
        "team": "ALL",
        "overall": fr_all,
        "by_pitch_type": pack(by_pitch),
        "risp_by_pitch_type": pack(risp),
        "vs_r_by_pitch_type": pack(vs_r),
        "vs_l_by_pitch_type": pack(vs_l),
        "risp_vs_r_by_pitch_type": pack(risp_vs_r),
        "risp_vs_l_by_pitch_type": pack(risp_vs_l),
        "non_risp_vs_r_by_pitch_type": pack(non_risp_vs_r),
        "non_risp_vs_l_by_pitch_type": pack(non_risp_vs_l),
        "pre2k_vs_r_by_pitch_type": pack(pre2k_vs_r),
        "pre2k_vs_l_by_pitch_type": pack(pre2k_vs_l),
        "twok_vs_r_by_pitch_type": pack(twok_vs_r),
        "twok_vs_l_by_pitch_type": pack(twok_vs_l),
    }


def load_season_games() -> dict[str, int]:
    path = OUT / "lbprc_2025_hitting.json"
    if not path.is_file():
        return {}
    rows = json.loads(path.read_text())
    out = {}
    for r in rows:
        if r.get("teamAbbrev") == "SAN":
            continue
        name = (r.get("playerFullName") or r.get("playerName") or "").strip().lower()
        g = int(r.get("gamesPlayed") or 0)
        if name and g:
            out[name] = max(out.get(name, 0), g)
    return out


def merge_spray_into_pregame(hitters: list[dict]) -> None:
    """Upsert Synergy spray rows for the given hitters — never wipe the full cache."""
    path = OUT / "pregame_spray_charts.json"
    existing = json.loads(path.read_text()) if path.is_file() else {}
    synergy_players = list(existing.get("synergy") or [])
    by_key: dict[tuple, int] = {}
    for i, row in enumerate(synergy_players):
        by_key[(str(row.get("team") or ""), _norm_person(row.get("name") or ""))] = i
        mid = int(row.get("mlb_id") or row.get("player_id") or 0)
        if mid > 0:
            by_key[("mlb", mid)] = i

    upserted = 0
    for h in hitters:
        splits = h.get("spray_splits") or []
        if isinstance(splits, list):
            n = sum(s.get("n") or 0 for s in splits)
        else:
            n = len(h.get("spray_points") or [])
        points = h.get("spray_points") or next(
            (s.get("points") for s in splits if isinstance(s, dict) and s.get("split") == "all"),
            [],
        )
        if n <= 0 and not points:
            continue
        payload = {
            "name": h["name"],
            "synergy_id": h.get("synergy_id"),
            "team": h.get("team"),
            "mlb_id": h.get("mlb_id"),
            "source": "Synergy LBPRC events (landingLocationX/Y)",
            "splits": splits,
            "points": points,
        }
        key = (str(h.get("team") or ""), _norm_person(h.get("name") or ""))
        mid = int(h.get("mlb_id") or 0)
        idx = by_key.get(key)
        if idx is None and mid > 0:
            idx = by_key.get(("mlb", mid))
        if idx is not None:
            synergy_players[idx] = {**synergy_players[idx], **payload}
        else:
            by_key[key] = len(synergy_players)
            if mid > 0:
                by_key[("mlb", mid)] = len(synergy_players)
            synergy_players.append(payload)
        upserted += 1

    synergy_players.sort(
        key=lambda r: -sum(s.get("n") or 0 for s in (r.get("splits") or []) if isinstance(s, dict))
    )
    existing["synergy"] = synergy_players
    existing["synergy_note"] = (
        "Synergy spray uses landingLocationX/Y in feet (home→CF = +Y, toward RF = +X). "
        f"Each of the eight charts (vs RHP and vs LHP × 2K, non-2K, RISP, non-RISP) "
        f"uses the newest {SPRAY_MAX_POINTS} balls in play with that pitcher hand and that split. "
        "Balls with no pitcher hand are omitted. A ball can sit on a count chart and a runner chart. "
        "Fewer than 50 means that is the whole sample, through the prior year including Puerto Rico. "
        "MLB Statcast sprays retained under .mlb when available."
    )
    existing["spray_recent_cap"] = SPRAY_MAX_POINTS
    existing["updated_synergy"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    path.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n")
    print(f"spray synergy upserted={upserted} total={len(synergy_players)} → {path}")


def enrich_rodriguez_from_synergy(token: str, season_lmb: str | list[str] | None) -> dict:
    """Attach live Synergy pitch-kind mix for Chihuahua sample when available."""
    packet = json.loads(json.dumps(RODRIGUEZ_SEED))  # deep copy
    season_ids = season_lmb if isinstance(season_lmb, list) else ([season_lmb] if season_lmb else [])
    season_ids = [s for s in season_ids if s]
    if not season_ids:
        packet["synergy_live"] = {"ok": False, "note": "No LMB season id"}
        return packet
    # Pull a capped CHI sample and summarize pitchKind frequency (pitcher field often empty on team filter)
    try:
        rows = fetch_events_pages(token, team_id=CHI_TEAM, season_ids=season_ids, max_events=1600, take=200)
    except Exception as exc:  # noqa: BLE001
        packet["synergy_live"] = {"ok": False, "note": str(exc)}
        return packet
    kinds: dict[str, int] = defaultdict(int)
    for ev in rows:
        if str(ev.get("eventType") or "") != "Pitch":
            continue
        # Prefer RHP three-quarters matches Rodriguez profile when pitcher missing
        pi = ev.get("pitcherInfo") or {}
        if pi.get("pitchingSide") and str(pi.get("pitchingSide")).lower().startswith("l"):
            continue
        kind = _norm_pitch((ev.get("pitch") or {}).get("pitchKind"))
        kinds[kind] += 1
    total = sum(kinds.values()) or 1
    packet["synergy_live"] = {
        "ok": True,
        "sample_pitches": sum(kinds.values()),
        "team": "Dorados de Chihuahua",
        "season_id": season_ids[0] if len(season_ids) == 1 else None,
        "season_ids": season_ids,
        "pitch_kind_usage": [
            {"pitch_type": k, "n": n, "usage": round(100.0 * n / total, 1)}
            for k, n in sorted(kinds.items(), key=lambda kv: -kv[1])
        ],
        "note": (
            "Team-filter sample (pitcher attribution often blank on Synergy team query). "
            "Primary arsenal/usage vs hand remain from the curated Synergy/Trackman advance packet."
        ),
    }
    return packet


def _pitcher(ev: dict) -> tuple[str, str]:
    """Return (synergy_id, name). Team filters often blank pitcher — fall back to defense lineup."""
    p = ev.get("pitcher") or {}
    if not isinstance(p, dict) or not p.get("id"):
        p = (((ev.get("defense") or {}).get("lineup") or {}).get("pitcher")) or {}
    if not isinstance(p, dict):
        return "", ""
    pid = str(p.get("id") or "")
    name = f"{p.get('nameFirst') or p.get('firstName') or ''} {p.get('nameLast') or p.get('lastName') or ''}".strip()
    if not name:
        name = str(p.get("name") or "").strip()
    return pid, name


def _pitch_code(kind: str | None) -> str:
    """Map Synergy pitchKind → Statcast-style codes used by advance UI.

    Synergy emits mixed forms: CamelCase (FourSeamFastball), spaced names,
    short codes (FF), and concatenated UPPER enums (FASTBALLFOURSEAM).
    Always return a short abbreviation; never leak long labels into count_mix.
    """
    k = (kind or "").strip()
    if not k:
        return "UN"
    aliases = {
        "Fastball": "FF",
        "FourSeamFastball": "FF",
        "Four-Seam": "FF",
        "4-Seam": "FF",
        "Four Seam Fastball": "FF",
        "FastballFourSeam": "FF",
        "Sinker": "SI",
        "TwoSeamFastball": "SI",
        "Two-Seam": "SI",
        "Cutter": "FC",
        "Slider": "SL",
        "Curveball": "CU",
        "Changeup": "CH",
        "Splitter": "FS",
        "Sweeper": "ST",
        "Knuckleball": "KN",
        "KnuckleCurve": "KC",
        "Slurve": "SV",
        "Eephus": "EP",
        "IntentionalBall": "IB",
        "PitchOut": "PO",
        "Unknown": "UN",
    }
    if k in aliases:
        return aliases[k]
    compact = re.sub(r"[^A-Za-z0-9]", "", k).upper()
    if compact in _COMPACT_PITCH_CODES:
        return _COMPACT_PITCH_CODES[compact]
    if len(compact) <= 3 and compact.isalpha():
        return compact
    # Via display-name normalization (handles mixed-case Synergy labels)
    named = _norm_pitch(k)
    if named in aliases:
        return aliases[named]
    named_compact = re.sub(r"[^A-Za-z0-9]", "", named).upper()
    if named_compact in _COMPACT_PITCH_CODES:
        return _COMPACT_PITCH_CODES[named_compact]
    return "UN"


def _bat_side(ev: dict) -> str | None:
    """Synergy Left/Right hitter filter → L / R (mirrors UI LHH / RHH)."""
    bi = ev.get("batterInfo") or {}
    side = bi.get("battingSide") or bi.get("batSide") or bi.get("side")
    if not side:
        batter = ev.get("batter") or {}
        side = batter.get("battingSide") or batter.get("batSide")
    if not side:
        return None
    s = str(side).strip().lower()
    if s.startswith("l"):
        return "L"
    if s.startswith("r"):
        return "R"
    return None


def _pitcher_throws(ev: dict) -> str | None:
    """Pitcher throwing hand → L / R for hitter vs R / vs L tables.

    Synergy events expose this as pitcherInfo.pitchingSide ("Right"/"Left").
    """
    pi = ev.get("pitcherInfo") or {}
    side = (
        pi.get("pitchingSide")
        or pi.get("throwingHand")
        or pi.get("throwingSide")
        or pi.get("throws")
        or pi.get("throwHand")
        or pi.get("hand")
        or pi.get("pitcherThrows")
    )
    if not side:
        p = ev.get("pitcher") or {}
        if not isinstance(p, dict) or not p.get("id"):
            p = (((ev.get("defense") or {}).get("lineup") or {}).get("pitcher")) or {}
        if isinstance(p, dict):
            side = (
                p.get("pitchingSide")
                or p.get("throwingHand")
                or p.get("throwingSide")
                or p.get("throws")
                or p.get("throwHand")
                or p.get("hand")
            )
    if not side:
        return None
    s = str(side).strip().lower()
    if s.startswith("l"):
        return "L"
    if s.startswith("r"):
        return "R"
    return None


def discover_pr_roster_pitchers(
    token: str,
    *,
    lbprc_season_ids: list[str],
    max_events_per_team: int,
    gate: dict[str, Any],
) -> dict[str, dict]:
    """Map Synergy pitcher id → PR roster pitcher via winter team pulls.

    Uses defense.lineup.pitcher (team filter events usually lack pitcher.id).
    Stops paging early once unique pitcher discovery plateaus (much faster than
    pulling the full team event corpus).
    """
    mlb_cache: dict[str, int | None] = {}
    found: dict[str, dict] = {}
    # Discovery only needs IDs — 1200 events/team is plenty; caller may pass less.
    disc_cap = min(int(max_events_per_team or 1200), 1200)
    for abbr, tid in OPP_TEAMS.items():
        print(f"=== Discover PR pitchers {abbr} (winter LBPRC) ===")
        # Manual paginate with early stop on unique-pitcher plateau
        seen: dict[str, str] = {}
        events: list[dict] = []
        skip = 0
        take = 200
        stagnant_pages = 0
        prev_n = 0
        while len(events) < disc_cap:
            body = {
                "loggingPhases": [LOGGING_PHASE_PITCH],
                "skip": skip,
                "take": min(take, disc_cap - len(events)),
                "teamIds": [tid],
                "seasonIds": lbprc_season_ids,
            }
            try:
                doc = api_post(EVENTS_FILTER_URL, token, body)
            except urllib.error.HTTPError as exc:
                print(f"  events HTTP {exc.code} id={tid} skip={skip}")
                break
            rows = doc.get("result") if isinstance(doc, dict) else None
            if not isinstance(rows, list) or not rows:
                break
            events.extend(rows)
            for ev in rows:
                pid, name = _pitcher(ev)
                if pid and pid not in seen:
                    seen[pid] = name
            print(f"  fetched {len(events)}/{disc_cap} unique_pitchers={len(seen)}")
            if len(seen) == prev_n:
                stagnant_pages += 1
            else:
                stagnant_pages = 0
            prev_n = len(seen)
            total = int(doc.get("totalRecords") or 0)
            skip += len(rows)
            if stagnant_pages >= 2 and len(seen) >= 3:
                print(f"  early-stop discovery (plateau) unique={len(seen)}")
                break
            if skip >= total or len(rows) < take:
                break
            time.sleep(0.08)
        events = filter_events_by_leagues_years(
            events,
            league_ids=WINTER_LEAGUE_IDS,
            years=set(range(2000, 2100)),
        )
        # Re-scan after filter
        seen = {}
        for ev in events:
            pid, name = _pitcher(ev)
            if pid and pid not in seen:
                seen[pid] = name
        print(f"  unique defense pitchers in team pull={len(seen)} events={len(events)}")
        matched = 0
        for pid, name in seen.items():
            mid = resolve_player_mlb_id(token, pid, mlb_cache)
            rec = match_pr_roster(name=name, mlb_id=mid, gate=gate)
            if not rec:
                continue
            pos = str(rec.get("position") or "").upper()
            if rec.get("is_hitter") and pos not in ("P", "TWP", ""):
                continue
            if pid in found:
                continue
            found[pid] = {
                "synergy_id": pid,
                "name": rec.get("name") or name,
                "team": rec["team"],
                "mlb_id": rec.get("mlb_id") or mid,
                "position": rec.get("position") or "P",
            }
            matched += 1
        print(f"  roster-gated pitchers matched={matched} (running total={len(found)})")
        time.sleep(0.1)
    return found


HITTER_AHEAD_COUNTS = {(2, 0), (3, 1), (3, 0)}
SITUATION_KEYS = ("overall", "0-0", "hitter_ahead", "1k", "2_strikes", "3-2", "risp")


def _pitch_in_zone(pitch: dict) -> bool | None:
    """True/False when px/pz is present. None when the pitch has no location."""
    try:
        px = float(pitch["px"])
        pz = float(pitch["pz"])
    except (KeyError, TypeError, ValueError):
        return None
    bot, top = _pitch_zone_feet(pitch)
    return abs(px) <= _PLATE_HALF_FT and bot <= pz <= top


def hand_situation_mix(events: list[dict]) -> dict[str, dict]:
    """Pitch mix by batter hand for the advance rows.

    Hitter ahead is only 2-0, 3-1, and 3-0. 1K is any one-strike count.
    RISP means a runner on 2nd or 3rd. 3-2 is that count by itself.
    2K is any two-strike count. IZ% is located pitches over the plate.
    """
    sides = {
        hand: {key: defaultdict(int) for key in SITUATION_KEYS}
        for hand in ("L", "R")
    }
    zone = {
        hand: {key: [0, 0] for key in SITUATION_KEYS}
        for hand in ("L", "R")
    }
    for ev in events:
        pitch = ev.get("pitch") or {}
        code = _pitch_code(pitch.get("pitchKind") or pitch.get("pitchType"))
        if not code or code in _CHART_SKIP_CODES:
            continue
        side = _bat_side(ev)
        if side not in sides:
            continue
        count = ev.get("count") or {}
        try:
            balls, strikes = int(count.get("balls") or 0), int(count.get("strikes") or 0)
        except (TypeError, ValueError):
            balls, strikes = 0, 0
        bag = sides[side]
        keys = ["overall"]
        if balls == 0 and strikes == 0:
            keys.append("0-0")
        if (balls, strikes) in HITTER_AHEAD_COUNTS:
            keys.append("hitter_ahead")
        if strikes == 1:
            keys.append("1k")
        if strikes >= 2:
            keys.append("2_strikes")
        if balls == 3 and strikes == 2:
            keys.append("3-2")
        if _runners_risp(ev):
            keys.append("risp")
        in_zone = _pitch_in_zone(pitch)
        for key in keys:
            bag[key][code] += 1
            if in_zone is not None:
                zone[side][key][0] += 1
                if in_zone:
                    zone[side][key][1] += 1

    def pack(counter: dict) -> list[dict]:
        total = sum(counter.values())
        rows = [
            {"type": code, "pitches": n, "usage": round(100.0 * n / total, 1) if total else 0}
            for code, n in counter.items()
        ]
        rows.sort(key=lambda row: -(row["pitches"] or 0))
        return rows

    out: dict[str, dict] = {}
    for key in SITUATION_KEYS:
        out[key] = {
            "vs_LHB": pack(sides["L"][key]),
            "vs_RHB": pack(sides["R"][key]),
        }
    iz: dict[str, dict] = {}
    for side, hand_key in (("L", "vs_LHB"), ("R", "vs_RHB")):
        iz[hand_key] = {}
        for key in SITUATION_KEYS:
            located, inside = zone[side][key]
            iz[hand_key][key] = round(100.0 * inside / located, 1) if located >= 8 else None
    out["iz"] = iz
    return out


def aggregate_pitcher_count_mixes(events: list[dict]) -> dict[str, dict]:
    """Build Synergy overall / 0-0 / 2-strike + vs LHH/RHH pitch-type usage by pitcher.

    Mirrors Synergy UI Count + Left/Right (hitter) filters using:
      count.balls / count.strikes, batterInfo.battingSide, pitch.pitchKind
    """
    by: dict[str, dict] = {}
    for ev in events:
        pid, name = _pitcher(ev)
        if not pid:
            continue
        pitch = ev.get("pitch") or {}
        code = _pitch_code(pitch.get("pitchKind"))
        # KN / KC / EP / UN are noise for advance charts — never enter count/hand mixes
        if not code or code in _CHART_SKIP_CODES:
            continue
        c = ev.get("count") or {}
        try:
            balls, strikes = int(c.get("balls") or 0), int(c.get("strikes") or 0)
        except (TypeError, ValueError):
            balls, strikes = 0, 0
        side = _bat_side(ev)
        rec = by.setdefault(
            pid,
            {
                "synergy_id": pid,
                "name": name,
                "pitches": 0,
                "zero_zero": defaultdict(int),
                "two_strikes": defaultdict(int),
                "overall": defaultdict(int),
                "vs_L": defaultdict(int),
                "vs_R": defaultdict(int),
                "leagues": defaultdict(int),
                "years": set(),
            },
        )
        if name and not rec.get("name"):
            rec["name"] = name
        rec["pitches"] += 1
        rec["overall"][code] += 1
        if balls == 0 and strikes == 0:
            rec["zero_zero"][code] += 1
        if strikes >= 2:
            rec["two_strikes"][code] += 1
        if side == "L":
            rec["vs_L"][code] += 1
        elif side == "R":
            rec["vs_R"][code] += 1
        lid = event_league_id(ev)
        for abbr, lid0 in SAMPLE_LEAGUES.items():
            if lid == lid0:
                rec["leagues"][abbr] += 1
                break
        yr = event_season_year(ev)
        if yr:
            rec["years"].add(yr)

    def pack(counter: dict, total: int) -> list[dict]:
        rows = [
            {"type": k, "pitches": n, "usage": round(100.0 * n / total, 1) if total else 0}
            for k, n in counter.items()
        ]
        rows.sort(key=lambda r: -(r["pitches"] or 0))
        return rows

    out = {}
    for pid, rec in by.items():
        zz_n = sum(rec["zero_zero"].values())
        tw_n = sum(rec["two_strikes"].values())
        ov_n = sum(rec["overall"].values())
        l_n = sum(rec["vs_L"].values())
        r_n = sum(rec["vs_R"].values())
        platoon = {}
        if l_n >= 8:
            platoon["vs_LHB"] = pack(rec["vs_L"], l_n)
        if r_n >= 8:
            platoon["vs_RHB"] = pack(rec["vs_R"], r_n)
        out[pid] = {
            "synergy_id": pid,
            "name": rec["name"],
            "pitches": rec["pitches"],
            "count_mix": {
                "overall": pack(rec["overall"], ov_n),
                "0-0": pack(rec["zero_zero"], zz_n),
                "2_strikes": pack(rec["two_strikes"], tw_n),
            },
            "platoon": platoon,
            "hand_n": {"vs_LHH": l_n, "vs_RHH": r_n},
            "leagues": dict(rec["leagues"]),
            "years": sorted(rec["years"]),
            "source": "Synergy events/filter pitcherId · Count + Left/Right (hitter)",
        }
    return out


# Synergy vs Prospect Savant / Statcast often disagree on breaking-ball labels
# (e.g. Sweeper ST vs Curve CU). Try aliases when joining hand usage onto PS rows.
_PITCH_TYPE_ALIASES = {
    "ST": ("CU", "SL", "SV"),
    "CU": ("ST", "KC", "SV"),
    "KC": ("CU", "ST"),
    "SV": ("SL", "ST", "CU"),
    "FF": ("FA", "4S"),
    "FA": ("FF", "4S"),
    "4S": ("FF", "FA"),
    "SI": ("FT", "2S"),
    "FT": ("SI", "2S"),
}

# Never surface knuckle / knucklecurve / eephus / unknown on advance charts
_CHART_SKIP_CODES = frozenset({"UN", "KN", "EP", "KC", "UNKNOWN", "UNK"})


def _lookup_pitch_row(by_code: dict, code: str):
    """Exact type match, then one-hop alias if unique among available Synergy types."""
    c = _pitch_code(code) if code else ""
    if not c or c in _CHART_SKIP_CODES:
        return None
    hit = by_code.get(c)
    if hit:
        return hit
    for alt in _PITCH_TYPE_ALIASES.get(c, ()):
        if alt in by_code:
            return by_code[alt]
    return None


def _align_synergy_type_to_arsenal(syn_type: str, arsenal_types: set[str]) -> str:
    """Remap Synergy type onto a PS arsenal code when labels diverge (ST→CU)."""
    code = _pitch_code(syn_type)
    if not code or code in _CHART_SKIP_CODES:
        return code
    arsenal_norm = {_pitch_code(t) for t in arsenal_types} - {""}
    if not arsenal_norm or code in arsenal_norm:
        return code
    for alt in _PITCH_TYPE_ALIASES.get(code, ()):
        if alt in arsenal_norm:
            return alt
    return code


def _dedupe_mix_rows(rows: list | None) -> list:
    """Normalize pitch codes, drop KN/EP/UN, merge duplicate codes, recompute usage %."""
    bag: dict[str, dict] = {}
    for r in rows or []:
        code = _pitch_code(r.get("type") or r.get("code") or r.get("pitch"))
        if not code or code in _CHART_SKIP_CODES:
            continue
        pitches = int(r.get("pitches") or 0)
        usage = r.get("usage")
        cur = bag.get(code)
        if not cur:
            bag[code] = {"type": code, "pitches": pitches, "_uw": 0.0, "_un": 0.0}
            cur = bag[code]
        else:
            cur["pitches"] = int(cur.get("pitches") or 0) + pitches
        if usage is not None:
            try:
                u = float(usage)
            except (TypeError, ValueError):
                u = None
            if u is not None:
                w = pitches if pitches > 0 else 1
                cur["_uw"] += u * w
                cur["_un"] += w
    total = sum(int(v.get("pitches") or 0) for v in bag.values())
    out = []
    for code, row in bag.items():
        item = {"type": code, "pitches": int(row.get("pitches") or 0)}
        if total > 0 and item["pitches"] > 0:
            item["usage"] = round(100.0 * item["pitches"] / total, 1)
        elif row.get("_un"):
            item["usage"] = round(row["_uw"] / row["_un"], 1)
        out.append(item)
    out.sort(key=lambda r: -(r.get("pitches") or 0))
    return out


def _remap_mix_types(rows: list | None, arsenal_types: set[str]) -> list:
    remapped = []
    for r in rows or []:
        row = dict(r)
        row["type"] = _align_synergy_type_to_arsenal(row.get("type"), arsenal_types)
        remapped.append(row)
    return _dedupe_mix_rows(remapped)


def _enrich_arsenal_hand(pitches: list, platoon: dict) -> list:
    """Attach Synergy vs-LHH/RHH usage only — never touch PS movement fields."""
    if not pitches or not platoon:
        return pitches
    by_l = {
        _pitch_code(p.get("type")): p
        for p in (platoon.get("vs_LHB") or [])
        if _pitch_code(p.get("type")) and _pitch_code(p.get("type")) not in _CHART_SKIP_CODES
    }
    by_r = {
        _pitch_code(p.get("type")): p
        for p in (platoon.get("vs_RHB") or [])
        if _pitch_code(p.get("type")) and _pitch_code(p.get("type")) not in _CHART_SKIP_CODES
    }
    out = []
    for p in pitches:
        row = dict(p)
        code = _pitch_code(row.get("type") or row.get("code"))
        if code in _CHART_SKIP_CODES:
            continue
        left = _lookup_pitch_row(by_l, code)
        right = _lookup_pitch_row(by_r, code)
        if left:
            row["usage_l"] = left.get("usage")
            row["pitches_l"] = left.get("pitches")
        if right:
            row["usage_r"] = right.get("usage")
            row["pitches_r"] = right.get("pitches")
        if code:
            row["type"] = code
        out.append(row)
    return out


_PS_MOVE_KEYS = ("velo", "spin", "ivb", "hb", "hb_pitcher", "hb_hitter", "ps_stuff", "whiff", "xwoba")


def _has_ps_movement(pitches: list | None) -> bool:
    for p in pitches or []:
        if any(p.get(k) is not None for k in _PS_MOVE_KEYS):
            return True
    return False


def merge_synergy_count_into_arsenals(pitcher_mixes: dict[str, dict]) -> dict[str, int]:
    """Attach Synergy count + hand usage onto arsenals without overwriting PS movement.

    Prospect Savant owns velo / IVB / HB / spin / plot rows.
    Synergy owns Overall / 0–0 / 2K count mixes and vs LHH / vs RHH usage.
    """
    path = OUT / "pregame_pitcher_arsenals.json"
    stats = {"count": 0, "hand": 0, "matched": 0, "arsenal_rows": 0}
    if not path.is_file() or not pitcher_mixes:
        return stats
    data = json.loads(path.read_text())
    by_mlb: dict[int, dict] = {}
    by_name: dict[str, dict] = {}
    for rec in pitcher_mixes.values():
        mid = rec.get("mlb_id")
        if mid:
            try:
                by_mlb[int(mid)] = rec
            except (TypeError, ValueError):
                pass
        key = _norm_person(rec.get("name") or "")
        if key:
            by_name[key] = rec
    for p in data.get("pitchers") or []:
        syn = None
        try:
            mid = int(p.get("player_id") or 0)
        except (TypeError, ValueError):
            mid = 0
        if mid and mid in by_mlb:
            syn = by_mlb[mid]
        else:
            syn = by_name.get(_norm_person(p.get("name") or ""))
        if not syn:
            continue
        stats["matched"] += 1
        cm = syn.get("count_mix") or {}
        if cm.get("0-0") or cm.get("2_strikes") or cm.get("overall"):
            if p.get("count_mix") and not p.get("statcast_count_mix") and p.get("statcast_source"):
                p["statcast_count_mix"] = p.get("count_mix")
            arsenal_types = {
                str(a.get("type") or "").upper()
                for a in (p.get("arsenal") or [])
                if a.get("type")
            }
            cm = {
                "overall": _remap_mix_types(cm.get("overall"), arsenal_types),
                "0-0": _remap_mix_types(cm.get("0-0"), arsenal_types),
                "2_strikes": _remap_mix_types(cm.get("2_strikes"), arsenal_types),
            }
            cm = {k: v for k, v in cm.items() if v}
            p["count_mix"] = cm
            ubc = dict(p.get("usage_by_count") or {})
            # Wire Synergy 0-0 / 2K into Usage tab (Statcast fine buckets rare)
            if cm.get("0-0"):
                ubc["0-0"] = cm["0-0"]
            if cm.get("2_strikes"):
                ubc["2_strikes"] = cm["2_strikes"]
            if cm.get("overall") and "overall" not in ubc:
                ubc["overall"] = cm["overall"]
            p["usage_by_count"] = ubc
            p["synergy_count_source"] = syn.get("source")
            p["synergy_count_pitches"] = syn.get("pitches")
            p["synergy_id"] = syn.get("synergy_id")
            p["synergy_leagues"] = syn.get("leagues")
            p["synergy_years"] = syn.get("years")
            stats["count"] += 1
        platoon = syn.get("platoon") or {}
        overall = (cm.get("overall") or []) if cm else []
        has_ps = _has_ps_movement(p.get("arsenal")) or (
            str(p.get("ps_source") or "").startswith("Prospect Savant")
        )
        # Synergy-only fill when no PS arsenal exists — never replace PS movement rows.
        if overall and not p.get("arsenal") and not has_ps:
            p["arsenal"] = [
                {
                    "type": r.get("type"),
                    "name": r.get("type"),
                    "usage": r.get("usage"),
                    "pitches": r.get("pitches"),
                    "velo": None,
                    "spin": None,
                    "ivb": None,
                    "hb_pitcher": None,
                    "hb_hitter": None,
                    "ps_stuff": None,
                    "whiff": None,
                    "xwoba": None,
                }
                for r in overall
            ]
            p["pitches"] = p.get("pitches") or syn.get("pitches")
            # Do not label Synergy as Prospect Savant.
            if not p.get("ps_source") or str(p.get("ps_source")).startswith("Synergy"):
                p["ps_source"] = None
            p["synergy_usage_source"] = syn.get("source") or "Synergy pitchKind usage"
            stats["arsenal_rows"] += 1
        elif has_ps and str(p.get("ps_source") or "").startswith("Synergy"):
            # Repair mislabel from earlier merges; keep real PS movement.
            p["ps_source"] = "Prospect Savant"
        if platoon.get("vs_LHB") or platoon.get("vs_RHB"):
            if p.get("platoon") and not p.get("statcast_platoon") and p.get("statcast_source"):
                p["statcast_platoon"] = p.get("platoon")
            arsenal_types = {
                str(a.get("type") or "").upper()
                for a in (p.get("arsenal") or [])
                if a.get("type")
            }
            platoon = {
                k: _remap_mix_types(v, arsenal_types)
                for k, v in platoon.items()
                if isinstance(v, list)
            }
            p["platoon"] = platoon
            if p.get("arsenal"):
                p["arsenal"] = _enrich_arsenal_hand(p["arsenal"], platoon)
                stats["arsenal_rows"] += 1
            p["synergy_hand_n"] = syn.get("hand_n")
            p["synergy_hand_source"] = syn.get("source")
            stats["hand"] += 1
        note = p.get("note") or ""
        syn_note = (
            "Count (overall/0-0/2K) + vs LHH/RHH from Synergy pitcherId events "
            "(Count + Left/Right filters). Movement stays Prospect Savant when tracked."
        )
        if "Synergy pitcherId" not in note:
            p["note"] = (note + " " + syn_note).strip() if note else syn_note
    data["synergy_count_merged"] = stats["count"]
    data["synergy_hand_merged"] = stats["hand"]
    data["updated_synergy_counts"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    data["note"] = (
        "KNCT-style arsenal plots from hitter perspective. "
        "Movement (velo/IVB/HB/spin/plot) from Prospect Savant when tracked. "
        "Count usage (overall / 0-0 / 2 strikes) and hand splits (vs LHH / vs RHH) "
        "from Synergy pitcherId events when available; Statcast fallback for MLB-debut arms. "
        "Synergy never overwrites Prospect Savant movement fields."
    )
    path.write_text(json.dumps(data, indent=2))
    print(
        f"merged Synergy → arsenals count={stats['count']} hand={stats['hand']} "
        f"matched={stats['matched']}"
    )
    return stats



def pull_pr_pitcher_usage(
    token: str,
    *,
    lbprc_ids: list[str],
    season_meta: dict,
    year_set: set[int],
    max_events_per_team: int,
    max_events_per_pitcher: int,
    gate: dict[str, Any] | None = None,
) -> dict[str, dict]:
    """Discover PR roster pitchers and pull count + hand usage via pitcherId."""
    gate = gate or load_pr_roster_gate()
    target_league_ids = set(SAMPLE_LEAGUES.values())
    roster_pitchers = discover_pr_roster_pitchers(
        token,
        lbprc_season_ids=lbprc_ids,
        max_events_per_team=max_events_per_team,
        gate=gate,
    )
    print(f"PR roster-gated Synergy pitchers={len(roster_pitchers)}")
    pitcher_mixes: dict[str, dict] = {}
    events_by_league: dict[str, int] = defaultdict(int)
    empty = []
    ck_path = OUT / "advance_opposing_pitchers.json"
    if ck_path.is_file():
        try:
            prev = json.loads(ck_path.read_text())
            for row in prev.get("pitchers") or []:
                sid = str(row.get("synergy_id") or "")
                if sid and row.get("pitches"):
                    pitcher_mixes[sid] = row
            print(f"resumed {len(pitcher_mixes)} pitchers from checkpoint")
        except Exception as exc:  # noqa: BLE001
            print("checkpoint load failed", exc)
    for i, (pid, rec) in enumerate(
        sorted(roster_pitchers.items(), key=lambda kv: (kv[1].get("team") or "", kv[1].get("name") or "")),
        1,
    ):
        team = str(rec.get("team") or "?")
        name = rec.get("name") or pid
        if pid in pitcher_mixes and (pitcher_mixes[pid].get("pitches") or 0) >= 20:
            print(f"=== pitcher [{i}/{len(roster_pitchers)}] {team} {name} · skip (checkpoint)")
            continue
        print(f"=== pitcher [{i}/{len(roster_pitchers)}] {team} {name} · pitcherId ===")
        raw_events = fetch_events_pages(
            token,
            pitcher_id=pid,
            max_events=max_events_per_pitcher,
        )
        kept = filter_events_by_leagues_years(
            raw_events,
            league_ids=target_league_ids,
            years=year_set,
        )
        for ev in kept:
            lid = event_league_id(ev)
            for abbr, lid0 in SAMPLE_LEAGUES.items():
                if lid == lid0:
                    events_by_league[abbr] += 1
                    break
        packed = aggregate_pitcher_count_mixes(kept)
        # Force attribution to this pitcherId (pitcherId query should already be scoped)
        mix = packed.get(pid)
        if not mix and packed:
            # Rare: defense id differs; take sole key
            mix = next(iter(packed.values()))
        if not mix or not mix.get("pitches"):
            empty.append({"synergy_id": pid, "name": name, "team": team, "raw": len(raw_events), "kept": len(kept)})
            print(f"  empty kept={len(kept)} raw={len(raw_events)}")
            continue
        mix = dict(mix)
        mix["synergy_id"] = pid
        mix["name"] = name
        mix["team"] = team
        if rec.get("mlb_id"):
            mix["mlb_id"] = rec["mlb_id"]
        pitcher_mixes[pid] = mix
        cm = mix.get("count_mix") or {}
        hn = mix.get("hand_n") or {}
        print(
            f"  pitches={mix.get('pitches')} 0-0={sum(p.get('pitches') or 0 for p in (cm.get('0-0') or []))} "
            f"2K={sum(p.get('pitches') or 0 for p in (cm.get('2_strikes') or []))} "
            f"LHH={hn.get('vs_LHH')} RHH={hn.get('vs_RHH')} leagues={mix.get('leagues')}"
        )
        # Checkpoint after each pitcher so token expiry does not lose progress
        ck_path.write_text(
            json.dumps(
                {
                    "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "source": "Synergy pitcherId checkpoint (in progress)",
                    "season_meta": season_meta,
                    "pitchers": sorted(pitcher_mixes.values(), key=lambda r: -(r.get("pitches") or 0)),
                    "empty": empty,
                    "sample": {"pitchers": len(pitcher_mixes), "discovered": len(roster_pitchers)},
                },
                indent=2,
            )
        )
        time.sleep(0.08)

    n_summer_lines = attach_pitcher_summer_stat_lines(list(pitcher_mixes.values()))
    (OUT / "advance_opposing_pitchers.json").write_text(
        json.dumps(
            {
                "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "source": (
                    "Synergy events/filter pitcherId · PR roster gate · "
                    "LBPRC + MLB/MiLB/LMB 2025–2026 · Count + Left/Right (hitter)"
                ),
                "season_meta": season_meta,
                "pitchers": sorted(pitcher_mixes.values(), key=lambda r: -(r.get("pitches") or 0)),
                "summer_line_source": PITCHER_SUMMER_LINE_SOURCE,
                "empty": empty,
                "note": (
                    "Pitcher-centric pulls (not batter/team-only). "
                    "overall / 0-0 / 2_strikes from count.balls/strikes; "
                    "vs_LHB / vs_RHB from batterInfo.battingSide."
                ),
                "sample": {
                    "pitchers": len(pitcher_mixes),
                    "discovered": len(roster_pitchers),
                    "empty": len(empty),
                    "events_by_league": dict(events_by_league),
                },
            },
            indent=2,
        )
    )
    print(
        f"wrote advance_opposing_pitchers.json pitchers={len(pitcher_mixes)} "
        f"summer_lines={n_summer_lines} empty={len(empty)}"
    )
    merge_synergy_count_into_arsenals(pitcher_mixes)
    return pitcher_mixes


BUNT_PA_RESULTS = ["SacrificeBunt", "BuntGroundout", "BuntPopout"]
BUNT_SAMPLE_SOURCE = (
    "Synergy bunt plate appearances (SacrificeBunt, BuntGroundout, BuntPopout), "
    "one per PA — LBPRC 2025 winter and MLB/MiLB/LMB 2026 summer only"
)


def _bunt_pa_key(ev: dict) -> tuple:
    g = ev.get("game") or {}
    return (
        str(g.get("id") or ""),
        ev.get("inning"),
        bool(ev.get("inningTop")),
        ev.get("inningPlateAppearanceNumber"),
    )


def fetch_bunt_pa_events(token: str, batter_id: str) -> list[dict]:
    """All bunt-result PAs for a batter. Synergy stamps the result on every pitch, so callers dedupe."""
    out: list[dict] = []
    skip = 0
    take = 200
    while skip < 800:
        body = {
            "batterId": batter_id,
            "plateAppearanceResults": BUNT_PA_RESULTS,
            "skip": skip,
            "take": take,
        }
        doc = api_post(EVENTS_FILTER_URL, token, body)
        rows = doc.get("result") if isinstance(doc, dict) else None
        if not isinstance(rows, list) or not rows:
            break
        out.extend(rows)
        total = int(doc.get("totalRecords") or 0)
        skip += len(rows)
        if skip >= total or len(rows) < take:
            break
        time.sleep(0.05)
    return out


def apply_windowed_bunt_sample(h: dict, events: list[dict]) -> int:
    keys: set[tuple] = set()
    for ev in events:
        if not event_in_bunt_window(ev):
            continue
        pa = str(ev.get("plateAppearanceResult") or "")
        if pa not in PA_SAC_BUNT and "Bunt" not in pa:
            continue
        keys.add(_bunt_pa_key(ev))
    n = len(keys)
    o = h.setdefault("overall", {})
    g = int(o.get("games_season") or 0) + int(h.get("summer_games") or 0)
    if g <= 0:
        g = int(o.get("games") or 0)
    per = round(n * 162.0 / g, 1) if g else None
    o["bunts"] = n
    o["bunt_sample"] = n
    o["bunt_sample_games"] = g
    o["bunts_per_162"] = per
    o["bunt_sample_per_162"] = per
    h["bunt_sample_source"] = BUNT_SAMPLE_SOURCE
    return n


def refresh_windowed_bunt_samples(token: str, hitters: list[dict], select_all: dict | None = None) -> str:
    """Replace inflated all-league bunt totals with the winter-2025 + summer-2026 PA sample."""
    for i, h in enumerate(hitters, 1):
        bid = str(h.get("synergy_id") or "")
        name = h.get("name") or bid
        if not bid:
            continue
        try:
            events = fetch_bunt_pa_events(token, bid)
        except urllib.error.HTTPError as exc:
            if exc.code != 401:
                raise
            print(f"  bunt HTTP 401 {name} — re-login")
            token = login_token()
            events = fetch_bunt_pa_events(token, bid)
        n = apply_windowed_bunt_sample(h, events)
        print(f"  bunt [{i}/{len(hitters)}] {name} sample={n}")
        time.sleep(0.04)
    if select_all is not None:
        total = sum(int((h.get("overall") or {}).get("bunt_sample") or 0) for h in hitters)
        g = sum(int((h.get("overall") or {}).get("bunt_sample_games") or 0) for h in hitters)
        o = select_all.setdefault("overall", {})
        per = round(total * 162.0 / g, 1) if g else None
        o["bunts"] = total
        o["bunt_sample"] = total
        o["bunt_sample_games"] = g
        o["bunts_per_162"] = per
        o["bunt_sample_per_162"] = per
        select_all["bunt_sample_source"] = BUNT_SAMPLE_SOURCE
    return token


# Catcher view. px/pz are feet (Synergy). +px is the 1B side (catcher's right).
# Columns: one chase bin, three plate thirds (17" plate), one chase bin.
# Rows: batter strike zone (pitch.strikeZoneInchesBottom/Top, else 1.5–3.5 ft)
# split into thirds, plus one chase row above and one below. Outside pitches
# clamp into the edge bin. Row 0 is the top of the map.
_PLATE_HALF_FT = (17.0 / 2.0) / 12.0
_ZONE_THIRD_FT = (_PLATE_HALF_FT * 2.0) / 3.0
HEAT_X_EDGES_FT = [
    round(-_PLATE_HALF_FT - _ZONE_THIRD_FT, 4),
    round(-_PLATE_HALF_FT, 4),
    round(-_PLATE_HALF_FT + _ZONE_THIRD_FT, 4),
    round(_PLATE_HALF_FT - _ZONE_THIRD_FT, 4),
    round(_PLATE_HALF_FT, 4),
    round(_PLATE_HALF_FT + _ZONE_THIRD_FT, 4),
]
HEAT_Z_NORM_EDGES = [round(-1.0 / 3.0, 4), 0.0, round(1.0 / 3.0, 4), round(2.0 / 3.0, 4), 1.0, round(4.0 / 3.0, 4)]
HEAT_BINS = 5
HEAT_METHOD = (
    "5x5 catcher view. px/pz feet, +px = 1B (catcher's right). "
    "Columns: chase | three plate thirds (17in) | chase; pitches outside clamp to the edge bin. "
    "Rows: that pitch's strikeZoneInchesBottom/Top (else 1.5–3.5 ft) as thirds plus one chase row above and below; row 0 is up. "
    "Hitter maps split on pitcherInfo.pitchingSide. Pitcher maps split on batterInfo.battingSide. "
    "SLG = TB/AB on the terminal pitch of the PA only (Synergy copies plateAppearanceResult onto every pitch). "
    "Whiff = (StrikeSwinging+FoulTip+MissedBunt) / swings."
)


def _heat_blank() -> dict[str, Any]:
    n = HEAT_BINS * HEAT_BINS
    return {
        "tb": [0] * n,
        "ab": [0] * n,
        "whiffs": [0] * n,
        "swings": [0] * n,
        "located": 0,
    }


def _clamp_bin(value: float, edges: list[float]) -> int:
    last = len(edges) - 2
    if value < edges[0]:
        return 0
    if value >= edges[-1]:
        return last
    for i in range(last + 1):
        if value < edges[i + 1]:
            return i
    return last


def _pitch_zone_feet(pitch: dict) -> tuple[float, float]:
    try:
        top = pitch.get("strikeZoneInchesTop")
        bot = pitch.get("strikeZoneInchesBottom")
        if top is not None and bot is not None:
            top_ft = float(top) / 12.0
            bot_ft = float(bot) / 12.0
            if top_ft > bot_ft + 0.35:
                return bot_ft, top_ft
    except (TypeError, ValueError):
        pass
    return 1.5, 3.5


def _heat_cell(px: float, pz: float, bot_ft: float, top_ft: float) -> int | None:
    height = top_ft - bot_ft
    if height <= 0.2:
        return None
    col = _clamp_bin(px, HEAT_X_EDGES_FT)
    z_norm = (pz - bot_ft) / height
    row_from_bottom = _clamp_bin(z_norm, HEAT_Z_NORM_EDGES)
    row = (HEAT_BINS - 1) - row_from_bottom
    return row * HEAT_BINS + col


def _pa_slg_contribution(pa: str | None) -> tuple[bool, int]:
    """(counts as AB, total bases). Walks, HBP, and sac bunts/flies are not ABs."""
    pa = pa or ""
    if pa in PA_HIT:
        return True, int(PA_TB.get(pa, 1))
    if pa in PA_WALK or pa in ("SacrificeFly", "SacFly") or pa in PA_SAC_BUNT or "Bunt" in pa:
        return False, 0
    if pa in PA_AB_OUT or pa.endswith("out") or pa.endswith("Out"):
        return True, 0
    return False, 0


def aggregate_location_heat(events: list[dict], *, split: str) -> dict[str, Any]:
    """Bin px/pz into vs-R and vs-L grids.

    split='pitcher_hand' for hitter maps (vs RHP / vs LHP).
    split='batter_hand' for pitcher maps (SLG allowed vs RHH / vs LHH).
    """
    sides = {"R": _heat_blank(), "L": _heat_blank()}
    terminal = _terminal_pa_indexes(events)
    seen_pa: set[str] = set()
    located = 0
    for i, ev in enumerate(events):
        pitch = ev.get("pitch") or {}
        if not isinstance(pitch, dict):
            continue
        try:
            px = float(pitch["px"])
            pz = float(pitch["pz"])
        except (KeyError, TypeError, ValueError):
            continue
        hand = _pitcher_throws(ev) if split == "pitcher_hand" else _bat_side(ev)
        if hand not in sides:
            continue
        bot, top = _pitch_zone_feet(pitch)
        cell = _heat_cell(px, pz, bot, top)
        if cell is None:
            continue
        side = sides[hand]
        side["located"] += 1
        located += 1
        result = pitch.get("pitchResult")
        if _is_swing(result):
            side["swings"][cell] += 1
            if _is_whiff(result):
                side["whiffs"][cell] += 1
        pa = ev.get("plateAppearanceResult")
        if not pa or i not in terminal:
            continue
        game = ev.get("game") or {}
        gid = str(game.get("id") or game.get("iid") or "")
        pa_key = f"{gid}:{ev.get('inning')}:{ev.get('inningTop')}:{ev.get('inningPlateAppearanceNumber')}"
        if pa_key in seen_pa:
            continue
        seen_pa.add(pa_key)
        is_ab, tb = _pa_slg_contribution(str(pa))
        if is_ab:
            side["ab"][cell] += 1
            side["tb"][cell] += tb
    return {"located": located, "vs_r": sides["R"], "vs_l": sides["L"]}


def _heat_has_map(rec: dict | None) -> bool:
    return bool(rec and int(rec.get("located") or 0) > 0)


def _located_sources(events: list[dict]) -> dict[str, int]:
    """Count pitches that have px/pz, by league and game.season."""
    counts: dict[str, int] = {}
    for ev in events:
        pitch = ev.get("pitch") or {}
        if not isinstance(pitch, dict):
            continue
        try:
            float(pitch["px"])
            float(pitch["pz"])
        except (KeyError, TypeError, ValueError):
            continue
        key = f"{event_league_short(ev)} {event_season_year(ev)}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def _source_rollup(recs: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for rec in recs:
        for key, n in (rec.get("sources") or {}).items():
            out[str(key)] = out.get(str(key), 0) + int(n or 0)
    return out


def pull_location_heatmaps(token: str) -> dict[str, Any]:
    """Re-pull events only to persist px/pz zone bins. Does not rebuild other advance stats."""
    path = OUT / "advance_heatmaps.json"
    log_path = OUT / "advance_heatmaps.jsonl"
    prev: dict[str, Any] = {}
    if path.is_file():
        try:
            prev = json.loads(path.read_text())
        except Exception as exc:  # noqa: BLE001
            print("heatmap checkpoint unreadable", exc)
            prev = {}
    # Prior checkpoints mixed 2025 summer or stopped at 800 newest pitches.
    heat_window = "MLB/MiLB/LMB 2026 + LBPRC 2025"
    if prev.get("window") == heat_window:
        hitters_out = dict(prev.get("hitters") or {})
        pitchers_out = dict(prev.get("pitchers") or {})
    else:
        hitters_out = {}
        pitchers_out = {}
    # Existing shipped maps already use the primary pooled window. Preserve them
    # byte-for-byte apart from recording which selection tier supplied the map.
    for rec in list(hitters_out.values()) + list(pitchers_out.values()):
        if _heat_has_map(rec) and not rec.get("window_used"):
            rec["window_used"] = HEAT_PRIMARY_WINDOW
    if log_path.is_file():
        for line in log_path.read_text().splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            heat = row.get("heat") or {}
            key = str(row.get("key") or "")
            if not key or heat.get("window") != heat_window:
                continue
            if not _heat_has_map(heat) and not heat.get("complete"):
                continue
            if row.get("kind") == "pitcher":
                pitchers_out[key] = heat
            else:
                hitters_out[key] = heat
    for rec in list(hitters_out.values()) + list(pitchers_out.values()):
        if _heat_has_map(rec) and not rec.get("window_used"):
            rec["window_used"] = HEAT_PRIMARY_WINDOW
    if log_path.is_file():
        print(
            f"replayed log hitters={sum(1 for r in hitters_out.values() if _heat_has_map(r))} "
            f"pitchers={sum(1 for r in pitchers_out.values() if _heat_has_map(r))}"
        )

    hitter_doc = json.loads((OUT / "advance_opposing_hitters.json").read_text())
    hitters = hitter_doc.get("hitters") or []
    valid_hitter_keys = {str(row.get("synergy_id")) for row in hitters if row.get("synergy_id")}
    hitters_out = {key: value for key, value in hitters_out.items() if key in valid_hitter_keys}
    arsenal = json.loads((OUT / "pregame_pitcher_arsenals.json").read_text())
    arms = arsenal.get("pitchers") or []
    # Prefer arsenal rows (what the pitcher advance renders); fill any extra opposing arms.
    opp = json.loads((OUT / "advance_opposing_pitchers.json").read_text()).get("pitchers") or []
    by_mlb: dict[int, dict] = {}
    for row in opp:
        try:
            mid = int(row.get("mlb_id") or 0)
        except (TypeError, ValueError):
            continue
        if mid and row.get("synergy_id"):
            by_mlb[mid] = row
    pitcher_jobs: list[dict] = []
    seen_sid: set[str] = set()
    for row in list(arms) + list(opp):
        sid = str(row.get("synergy_id") or "")
        if not sid or sid in seen_sid:
            continue
        seen_sid.add(sid)
        try:
            mid = int(row.get("mlb_id") or row.get("player_id") or 0)
        except (TypeError, ValueError):
            mid = 0
        if mid < 1:
            mid = 0
        pitcher_jobs.append({
            "synergy_id": sid,
            "mlb_id": mid or None,
            "name": row.get("name") or sid,
            "team": row.get("team") or "",
            "has_event_evidence": bool(
                int(row.get("synergy_count_pitches") or row.get("pitches") or 0)
                or (row.get("count_mix") or {}).get("overall")
            ),
        })
    valid_pitcher_keys = {str(job["mlb_id"] or job["synergy_id"]) for job in pitcher_jobs}
    for job in pitcher_jobs:
        key = str(job["mlb_id"] or job["synergy_id"])
        if key not in pitchers_out:
            prior = next(
                (rec for rec in pitchers_out.values() if rec.get("name") == job["name"] and _heat_has_map(rec)),
                None,
            )
            if prior:
                pitchers_out[key] = prior
    pitchers_out = {key: value for key, value in pitchers_out.items() if key in valid_pitcher_keys}

    def _save() -> None:
        h_maps = sum(1 for r in hitters_out.values() if _heat_has_map(r))
        p_maps = sum(1 for r in pitchers_out.values() if _heat_has_map(r))
        doc = {
            "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "method": HEAT_METHOD,
            "bins": HEAT_BINS,
            "view": "catcher",
            "x_edges_ft": HEAT_X_EDGES_FT,
            "z_norm_edges": HEAT_Z_NORM_EDGES,
            "scales": {"slg": [0.200, 0.420, 0.650], "whiff_pct": [10, 25, 40]},
            "colors": "blue low, green mid, red high",
            "window": heat_window,
            "coverage": {
                "hitters": len(hitters),
                "hitters_with_maps": h_maps,
                "pitchers": len(pitcher_jobs),
                "pitchers_with_maps": p_maps,
                "located_by_source": _source_rollup(list(hitters_out.values()) + list(pitchers_out.values())),
            },
            "hitters": hitters_out,
            "pitchers": pitchers_out,
        }
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(doc))
        tmp.replace(path)
        print(f"  checkpoint hitters {h_maps}/{len(hitters)} pitchers {p_maps}/{len(pitcher_jobs)}")

    print(f"heatmap pull hitters={len(hitters)} pitchers={len(pitcher_jobs)} window={heat_window}")
    import threading
    from concurrent.futures import ThreadPoolExecutor, as_completed

    save_lock = threading.Lock()

    def live_token() -> str:
        tok_path = Path("/tmp/synergy_token.txt")
        if tok_path.is_file() and tok_path.stat().st_size > 100:
            return tok_path.read_text().strip()
        return token

    def store(bucket: dict, key: str, heat: dict) -> None:
        # A zero-event pull is a transport failure — leave it uncheckpointed so the next run retries.
        if not heat.get("raw") and not heat.get("located") and not heat.get("complete"):
            print(f"  no events for {heat.get('name')} — not checkpointed")
            return
        kind = "pitcher" if heat.get("synergy_id") and "mlb_id" in heat else "hitter"
        with log_path.open("a") as fh:
            fh.write(json.dumps({"kind": kind, "key": key, "heat": heat}) + "\n")
        with save_lock:
            bucket[key] = heat
            _save()

    def pull_hitter(item: tuple[int, dict]) -> None:
        i, h = item
        sid = str(h.get("synergy_id") or "")
        name = h.get("name") or sid
        existing = hitters_out.get(sid) or {}
        if (
            not sid
            or _heat_has_map(existing)
            or (
                existing.get("complete")
                and existing.get("fallback_version") == HEAT_FALLBACK_VERSION
                and not int((h.get("overall") or {}).get("pitches") or 0)
            )
        ):
            print(f"=== heat hitter [{i}/{len(hitters)}] {name} · skip")
            return
        print(f"=== heat hitter [{i}/{len(hitters)}] {name}", flush=True)
        scan: dict = {}
        raw = fetch_events_pages(
            live_token(), batter_id=sid, max_events=7500, take=200, pause_s=0.02,
            timeout_s=20, max_attempts=3, stop_before_year=2024,
            retain=event_in_heat_fallback_scan, max_scan=30000, compact=True, scan_out=scan,
        )
        kept, window_used = select_heat_window(raw)
        heat = aggregate_location_heat(kept, split="pitcher_hand")
        heat["name"] = name
        heat["team"] = h.get("team") or ""
        heat["window"] = heat_window
        heat["window_used"] = window_used
        heat["raw"] = int(scan.get("scanned") or len(raw))
        heat["kept"] = len(kept)
        heat["complete"] = bool(scan.get("complete"))
        heat["fallback_checked"] = True
        heat["fallback_version"] = HEAT_FALLBACK_VERSION
        heat["sources"] = _located_sources(kept)
        if not heat["located"]:
            heat["empty_reason"] = "No located pitches in eligible 2026+2025, 2025, or 2024 Synergy windows"
        print(f"  hitter {name} located={heat['located']} kept={len(kept)} raw={len(raw)}", flush=True)
        store(hitters_out, sid, heat)

    def pull_pitcher(item: tuple[int, dict]) -> None:
        i, job = item
        sid = job["synergy_id"]
        key = str(job["mlb_id"] or sid)
        name = job["name"]
        existing = pitchers_out.get(key) or {}
        if _heat_has_map(existing) or (
            existing.get("complete")
            and existing.get("fallback_version") == HEAT_FALLBACK_VERSION
            and not job.get("has_event_evidence")
        ):
            print(f"=== heat pitcher [{i}/{len(pitcher_jobs)}] {name} · skip")
            return
        print(f"=== heat pitcher [{i}/{len(pitcher_jobs)}] {name}", flush=True)
        scan: dict = {}
        raw = fetch_events_pages(
            live_token(), pitcher_id=sid, max_events=7500, take=200, pause_s=0.02,
            timeout_s=20, max_attempts=3, stop_before_year=2024,
            retain=event_in_heat_fallback_scan, max_scan=30000, compact=True, scan_out=scan,
        )
        kept, window_used = select_heat_window(raw)
        heat = aggregate_location_heat(kept, split="batter_hand")
        heat["name"] = name
        heat["team"] = job["team"]
        heat["synergy_id"] = sid
        heat["mlb_id"] = job["mlb_id"]
        heat["window"] = heat_window
        heat["window_used"] = window_used
        heat["raw"] = int(scan.get("scanned") or len(raw))
        heat["kept"] = len(kept)
        heat["complete"] = bool(scan.get("complete"))
        heat["fallback_checked"] = True
        heat["fallback_version"] = HEAT_FALLBACK_VERSION
        heat["sources"] = _located_sources(kept)
        if not heat["located"]:
            heat["empty_reason"] = "No located pitches in eligible 2026+2025, 2025, or 2024 Synergy windows"
        print(f"  pitcher {name} located={heat['located']} kept={len(kept)} raw={len(raw)}", flush=True)
        store(pitchers_out, key, heat)

    hitter_jobs = [(i, h) for i, h in enumerate(hitters, 1)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(pull_hitter, job) for job in hitter_jobs]
        for fut in as_completed(futs):
            fut.result()
    pitcher_items = [(i, job) for i, job in enumerate(pitcher_jobs, 1)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futs = [pool.submit(pull_pitcher, job) for job in pitcher_items]
        for fut in as_completed(futs):
            fut.result()
    _save()
    return json.loads(path.read_text())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--max-events-per-team", type=int, default=4000,
                    help="Cap for winter LBPRC team pulls (hitters). Pitcher discovery auto-caps at 1200 + early-stop.")
    ap.add_argument("--max-events-per-player", type=int, default=2500,
                    help="Cap for per-batter Synergy pulls (winter+summer expansion)")
    ap.add_argument("--years", nargs="+", type=int, default=[2025, 2026],
                    help="Calendar years for sample expansion (game.season)")
    ap.add_argument("--headed", action="store_true")
    ap.add_argument("--skip-fetch", action="store_true", help="Rebuild Rodriguez only")
    ap.add_argument("--pitchers-only", action="store_true",
                    help="Skip hitter expansion; discover+pull PR pitchers by pitcherId")
    ap.add_argument("--skip-pitchers", action="store_true",
                    help="Skip pitcherId count/hand pull")
    ap.add_argument("--max-events-per-pitcher", type=int, default=1000,
                    help="Cap for per-pitcher Synergy pitcherId pulls")
    ap.add_argument("--bunt-sample-only", action="store_true",
                    help="Recount hitter bunt PAs for LBPRC 2025 + 2026 summer and patch advance_opposing_hitters.json")
    ap.add_argument("--summer-lines-only", action="store_true",
                    help="Attach 2026 MLB/MiLB/LMB most-PA hitting lines onto advance_opposing_hitters.json")
    ap.add_argument("--pitcher-summer-lines-only", action="store_true",
                    help="Attach 2026 MLB/MiLB/LMB most-IP pitching lines onto advance_opposing_pitchers.json")
    ap.add_argument("--heatmaps-only", action="store_true",
                    help="Pull px/pz zone bins into data/advance_heatmaps.json (does not rebuild other advance stats)")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    if args.summer_lines_only:
        path = OUT / "advance_opposing_hitters.json"
        data = json.loads(path.read_text())
        hitters = data.get("hitters") or []
        n = attach_summer_stat_lines(hitters)
        data["summer_line_source"] = SUMMER_LINE_SOURCE
        data["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        path.write_text(json.dumps(data, indent=2))
        missing = [h.get("name") for h in hitters if not h.get("summer_line")]
        multi = sum(1 for h in hitters if int((h.get("summer_line") or {}).get("assignments") or 0) > 1)
        print(f"summer lines attached={n}/{len(hitters)} multi_assignment={multi} missing={len(missing)}")
        if missing:
            print("missing:", ", ".join(str(x) for x in missing))
        return
    if args.pitcher_summer_lines_only:
        path = OUT / "advance_opposing_pitchers.json"
        data = json.loads(path.read_text())
        pitchers = data.get("pitchers") or []
        n = attach_pitcher_summer_stat_lines(pitchers)
        data["summer_line_source"] = PITCHER_SUMMER_LINE_SOURCE
        data["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        path.write_text(json.dumps(data, indent=2))
        missing = [p.get("name") for p in pitchers if not p.get("summer_line")]
        multi = sum(1 for p in pitchers if int((p.get("summer_line") or {}).get("assignments") or 0) > 1)
        print(
            f"pitcher summer lines attached={n}/{len(pitchers)} "
            f"multi_assignment={multi} missing={len(missing)}"
        )
        if missing:
            print("missing:", ", ".join(str(x) for x in missing))
        return

    token = login_token(headed=args.headed)
    print("Synergy login ok")

    if args.heatmaps_only:
        doc = pull_location_heatmaps(token)
        cov = doc.get("coverage") or {}
        print(
            f"HEATMAPS hitters {cov.get('hitters_with_maps')}/{cov.get('hitters')} "
            f"pitchers {cov.get('pitchers_with_maps')}/{cov.get('pitchers')}"
        )
        print(doc.get("method"))
        return

    if args.bunt_sample_only:
        path = OUT / "advance_opposing_hitters.json"
        data = json.loads(path.read_text())
        refresh_windowed_bunt_samples(token, data.get("hitters") or [], data.get("select_all"))
        notes = [
            n for n in (data.get("notes") or [])
            if "SB-from-base" not in str(n) and not str(n).startswith("Bunt sample:")
        ]
        notes.append(
            "Bunt sample: " + BUNT_SAMPLE_SOURCE + ". "
            "Synergy pitch events have no steal-of-2B vs steal-of-3B field "
            "(runner-movement filters time out; occupancy heuristic was 0). "
            "Base-specific SB rows are omitted."
        )
        data["notes"] = notes
        data["bunt_sample_definition"] = BUNT_SAMPLE_SOURCE
        data["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        path.write_text(json.dumps(data, indent=2))
        tot = sum(int((h.get("overall") or {}).get("bunt_sample") or 0) for h in data.get("hitters") or [])
        print(f"patched bunt samples hitters={len(data.get('hitters') or [])} bunts={tot}")
        return

    target_years = tuple(args.years)
    year_set = set(int(y) for y in target_years)
    lbprc_seasons = seasons_for_years(LEAGUE_LBPRC, token, target_years)
    lmb_seasons = seasons_for_years(LEAGUE_LMB, token, target_years)
    mlb_seasons = seasons_for_years(LEAGUE_MLB, token, target_years)
    milb_seasons = seasons_for_years(LEAGUE_MILB, token, target_years)
    lbprc_ids = [str(s.get("id")) for s in lbprc_seasons if s.get("id")]
    lmb_ids = [str(s.get("id")) for s in lmb_seasons if s.get("id")]

    def _season_rows(rows: list[dict]) -> list[dict]:
        return [
            {"id": s.get("id"), "name": s.get("name"), "year": season_year(s)}
            for s in rows
        ]

    season_meta = {
        "target_years": list(target_years),
        "roster_source": "2026-27 LBPRC opposing rosters (CAG/CAR/MAY/PON/SJU) from the legacy-compatible lbprc_2025_rosters.json filename",
        "sample_leagues": {
            "winter": ["LBPRC"],
            "summer": ["MLB", "MILB", "LMB"],
        },
        "lbprc": _season_rows(lbprc_seasons),
        "lmb": _season_rows(lmb_seasons),
        "mlb": _season_rows(mlb_seasons),
        "milb": _season_rows(milb_seasons),
    }
    print("seasons LBPRC", [(s.get("name"), s.get("id")) for s in lbprc_seasons])
    print("seasons LMB", [(s.get("name"), s.get("id")) for s in lmb_seasons])
    print("seasons MLB", [(s.get("name"), s.get("id")) for s in mlb_seasons])
    print("seasons MILB", [(s.get("name"), s.get("id")) for s in milb_seasons])

    # Rodriguez advance packet — pull across LMB 2025+2026 when available
    packet = enrich_rodriguez_from_synergy(token, lmb_ids or None)
    packet["updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    packet["season_meta"] = {
        "target_years": list(target_years),
        "lmb": season_meta["lmb"],
        "mlb": season_meta["mlb"],
        "milb": season_meta["milb"],
    }
    (OUT / "advance_rodriguez.json").write_text(json.dumps(packet, indent=2))
    print("wrote advance_rodriguez.json")

    if args.skip_fetch:
        return

    if not lbprc_ids:
        raise SystemExit("No LBPRC seasons for target years")

    gate = load_pr_roster_gate()
    print("PR roster gate counts", gate.get("counts"))

    if args.pitchers_only:
        pull_pr_pitcher_usage(
            token,
            lbprc_ids=lbprc_ids,
            season_meta=season_meta,
            year_set=year_set,
            max_events_per_team=args.max_events_per_team,
            max_events_per_pitcher=args.max_events_per_pitcher,
            gate=gate,
        )
        print("DONE pitchers-only")
        return

    roster_players = discover_pr_roster_players(
        token,
        lbprc_season_ids=lbprc_ids,
        max_events_per_team=args.max_events_per_team,
        gate=gate,
    )
    print(f"PR roster-gated Synergy hitters={len(roster_players)}")
    by_team_counts: dict[str, int] = defaultdict(int)
    for rec in roster_players.values():
        by_team_counts[str(rec.get("team") or "?")] += 1
    print("matched by PR team", dict(sorted(by_team_counts.items())))

    season_games = load_season_games()
    all_events: list[dict] = []
    winter_events: list[dict] = []
    events_by_league: dict[str, int] = defaultdict(int)
    all_raw: dict[str, dict] = {}
    winter_raw: dict[str, dict] = {}
    target_league_ids = set(SAMPLE_LEAGUES.values())

    for i, (bid, rec) in enumerate(sorted(roster_players.items(), key=lambda kv: (kv[1].get("team") or "", kv[1].get("name") or "")), 1):
        team = str(rec.get("team") or "?")
        name = rec.get("name") or bid
        print(f"=== [{i}/{len(roster_players)}] {team} {name} · expand winter+summer ===")
        # batterId pulls ignore seasonIds reliably — filter client-side
        raw_events = fetch_events_pages(
            token,
            batter_id=bid,
            max_events=args.max_events_per_player,
        )
        kept = filter_events_by_leagues_years(
            raw_events,
            league_ids=target_league_ids,
            years=year_set,
        )
        winter = filter_events_by_leagues_years(
            kept,
            league_ids=WINTER_LEAGUE_IDS,
            years=year_set,
        )
        # Force PR team label on aggregates
        raw = aggregate_events(kept, team)
        wraw = aggregate_events(winter, team)
        # Ensure MLBAM / name from roster gate
        if bid in raw:
            raw[bid]["name"] = name
            raw[bid]["team"] = team
        if bid in wraw:
            wraw[bid]["name"] = name
            wraw[bid]["team"] = team
        merge_hitter_raw(all_raw, raw)
        merge_hitter_raw(winter_raw, wraw)
        all_events.extend(kept)
        winter_events.extend(winter)
        for ev in kept:
            lid = event_league_id(ev)
            for abbr, lid0 in SAMPLE_LEAGUES.items():
                if lid == lid0:
                    events_by_league[abbr] += 1
                    break
        print(
            f"  kept={len(kept)} winter={len(winter)} "
            f"raw_pull={len(raw_events)} leagues={dict(events_by_league)}"
        )

    mlb_ids = load_mlb_id_map()
    # Prefer roster-gate MLBAM ids
    for bid, rec in roster_players.items():
        if rec.get("mlb_id") and rec.get("name"):
            mlb_ids[_norm_person(rec["name"])] = int(rec["mlb_id"])

    hitters = serialize_hitters(all_raw, season_games, mlb_ids)
    winter_hitters = serialize_hitters(winter_raw, season_games, mlb_ids)
    # Attach PR team from roster map (serialize already has team from aggregate)
    for h in hitters:
        sid = str(h.get("synergy_id") or "")
        if sid in roster_players:
            h["team"] = roster_players[sid]["team"]
            if roster_players[sid].get("mlb_id"):
                h["mlb_id"] = roster_players[sid]["mlb_id"]
                h["headshot_url"] = (
                    f"https://img.mlbstatic.com/mlb-photos/image/upload/"
                    f"c_fill,g_auto/w_180/v1/people/{h['mlb_id']}/headshot/67/current"
                )

    n_summer = attach_summer_sb_bunts(hitters)
    n_lines = attach_summer_stat_lines(hitters)
    n_junk = strip_hitter_chart_junk_pitches(hitters)
    strip_hitter_chart_junk_pitches(winter_hitters)
    print(
        f"summer_sb_bunts attached={n_summer} summer_lines={n_lines} "
        f"junk_pitch_rows_removed={n_junk}"
    )

    select_all = select_all_aggregate(hitters)
    token = refresh_windowed_bunt_samples(token, hitters, select_all)
    sample_full = sample_stats(hitters, all_events)
    sample_winter = sample_stats(winter_hitters, winter_events)
    sample_full.update(
        {
            "max_events_per_team": args.max_events_per_team,
            "max_events_per_player": args.max_events_per_player,
            "season_years": list(target_years),
            "events_by_league": dict(events_by_league),
            "pr_roster_matched": len(roster_players),
            "pr_roster_counts": gate.get("counts"),
            "pr_matched_by_team": dict(sorted(by_team_counts.items())),
        }
    )

    payload = {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": (
            "Synergy events/filter · PR roster gate (CAG/CAR/MAY/PON/SJU) · "
            "samples from LBPRC winter + MLB/MiLB/LMB summer"
        ),
        "season_id": lbprc_ids[0] if len(lbprc_ids) == 1 else None,
        "season_ids": lbprc_ids,
        "season_meta": season_meta,
        "max_events_per_team": args.max_events_per_team,
        "max_events_per_player": args.max_events_per_player,
        "events_by_league": dict(events_by_league),
        "sample": sample_full,
        "sample_winter_only": sample_winter,
        "sample_comparison": {
            "winter_only": sample_winter,
            "winter_plus_summer": {
                "hitters": sample_full["hitters"],
                "pitches": sample_full["pitches"],
                "pa": sample_full["pa"],
                "spray_bip": sample_full["spray_bip"],
            },
            "prior_live_file_approx": {
                "hitters": 63,
                "pitches": 1411,
                "pa": 360,
                "spray_bip": 178,
                "note": "Previous Pages file (single LBPRC season, max_events/team=600)",
            },
        },
        "select_all": select_all,
        "hitters": hitters,
        "summer_line_source": SUMMER_LINE_SOURCE,
        "notes": [
            (
                "Roster gate: only LBPRC opposing PR roster players "
                f"(CAG/CAR/MAY/PON/SJU). Matched {len(roster_players)} Synergy hitters."
            ),
            (
                "Sample leagues: winter LBPRC + summer MLB / MiLB / LMB for "
                f"game.season in {list(target_years)}. Summer-only (non-PR) players excluded."
            ),
            f"Events by league: {dict(events_by_league)}.",
            (
                f"Sample winter-only → {sample_winter.get('pitches')} pitches / "
                f"{sample_winter.get('pa')} PA / {sample_winter.get('hitters')} hitters; "
                f"winter+summer → {sample_full.get('pitches')} pitches / "
                f"{sample_full.get('pa')} PA / {sample_full.get('hitters')} hitters."
            ),
            "UI grouping uses PR roster team abbreviations.",
            "First-pitch swing% = swings on 0-0 / 0-0 pitches.",
            "Whiff% = swinging-strike results / swings.",
            "OPS from the pitch that finished the PA (Synergy copies plateAppearanceResult onto every pitch).",
            "Bunt sample: " + BUNT_SAMPLE_SOURCE + ". "
            "No Synergy field for steal of 2B vs steal of 3B.",
            "2026 summer SB/CS/sac bunts from MLB/MiLB/LMB Stats API (stolenBases/caughtStealing/sacBunts) by mlb_id.",
            "Hitter advance stat bar: " + SUMMER_LINE_SOURCE,
            "Per-162 uses Synergy distinct games in sample, or LBPRC season G when name-matched.",
            "Spray points include risp + two_strikes flags for multi-select filters.",
            "Eight hitter charts: vs R / vs L, each non-RISP, RISP, pre-2K (strikes<2), and 2K. "
            "0-0 swing% = swings on 0-0 / 0-0 pitches. Swing rate = swings / pitches. "
            "Roleta % = ground balls / balls in play (contactType GroundBall; bunts excluded) by pitch type.",
            "vs R / vs L from Synergy pitcherInfo.pitchingSide (Right/Left).",
            "Chart junk filter: KN / KC (Knucklecurve) / EP / UN omitted from hitter pitch tables.",
        ],
    }
    (OUT / "advance_opposing_hitters.json").write_text(json.dumps(payload, indent=2))
    print(
        f"wrote advance_opposing_hitters.json hitters={len(hitters)} "
        f"pitches={sample_full['pitches']} winter_pitches={sample_winter['pitches']}"
    )

    if not args.skip_pitchers:
        pull_pr_pitcher_usage(
            token,
            lbprc_ids=lbprc_ids,
            season_meta=season_meta,
            year_set=year_set,
            max_events_per_team=args.max_events_per_team,
            max_events_per_pitcher=args.max_events_per_pitcher,
            gate=gate,
        )

    merge_spray_into_pregame(hitters)
    print("DONE")
    print("SAMPLE winter_only", sample_winter)
    print("SAMPLE winter+summer", {k: sample_full[k] for k in ("hitters", "pitches", "pa", "spray_bip")})
    print("LEAGUES", dict(events_by_league))


if __name__ == "__main__":
    main()
