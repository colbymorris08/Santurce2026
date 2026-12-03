#!/usr/bin/env python3
"""Build exports/Zach_Penrod_LBPRC.xlsx (plain spreadsheet layout) then print it to PDF via LibreOffice.

Sources
  * data/trackman/penrod/penrod_zach_hands.json   (runs/dec2_penrod_trackman_pull.py; Trackman LBPRC 2026, batter-hand split)
  * data/lbprc_2026_27_pitching.json              (ligapr.com LBPRC 2026-27 line)
  * data/advance_opposing_pitchers.json           (Synergy platoon + RISP; 2026 all-league sample, labeled as such)
  * data/pitcher_one_page.json / pitcher_one_page_notes.json (velo bands, scouting note)
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.page import PageMargins

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "exports"
XLSX = OUT / "Zach_Penrod_LBPRC.xlsx"

NAME = "Zach Penrod"
CODE = {"FourSeam": "FF", "Sinker": "SI", "Cutter": "FC", "Slider": "SL", "Sweeper": "ST", "Curveball": "CU",
        "Changeup": "CH", "Splitter": "FS", "Undefined": "UN", "Fastball": "FF", "Knuckleball": "KN"}
LABEL = {"FF": "4-Seam", "SI": "Sinker", "FC": "Cutter", "SL": "Slider", "ST": "Sweeper", "CU": "Curveball",
         "CH": "Changeup", "FS": "Splitter", "UN": "Undefined", "KN": "Knuckleball"}

thin = Side(style="thin", color="999999")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
HDR_FILL = PatternFill("solid", fgColor="D9D9D9")
SEC_FILL = PatternFill("solid", fgColor="1F3864")
BOLD = Font(bold=True)


def load(name):
    return json.loads((DATA / name).read_text())


def section(ws, row, text, ncols):
    ws.cell(row=row, column=1, value=text)
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = SEC_FILL
        cell.font = Font(bold=True, color="FFFFFF")
    return row + 1


def _trim(vals):
    vals = list(vals)
    while vals and vals[-1] == "":
        vals.pop()
    return vals


def header(ws, row, cols):
    cols = _trim(cols)
    for i, h in enumerate(cols, 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font = BOLD
        c.fill = HDR_FILL
        c.border = BOX
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    return row + 1


def put(ws, row, vals, fmt=None):
    vals = _trim(vals) if all(v == "" for v in vals[-1:]) else vals
    for i, v in enumerate(vals, 1):
        c = ws.cell(row=row, column=i, value=v)
        c.border = BOX
        c.alignment = Alignment(horizontal="left" if i == 1 else "center")
        if fmt and i in fmt and isinstance(v, (int, float)):
            c.number_format = fmt[i]
    return row + 1


def main() -> None:
    tm = load("trackman/penrod/penrod_zach_hands.json")
    pit = next(r for r in load("lbprc_2026_27_pitching.json")["teams"]["CAG"] if r["name"] == NAME)
    adv = next(p for p in load("advance_opposing_pitchers.json")["pitchers"] if p["name"] == NAME)
    one = next(r for r in load("pitcher_one_page.json")["teams"]["CAG"]["pitchers"] if r["name"] == NAME)
    note = one.get("notes") or ""

    wb = Workbook()
    ws = wb.active
    ws.title = "Penrod LBPRC"
    NC = 13
    widths = [16, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8, 8]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + i)].width = w

    r = 1
    ws.cell(row=r, column=1, value="Zach Penrod  #54  LHP  —  Criollos de Caguas (CAG)").font = Font(bold=True, size=14)
    r += 1
    ws.cell(row=r, column=1, value="LBPRC 2026-27 — Trackman (reports.trackmanbaseball.com, Puerto Rico Winter League) + ligapr.com stats")
    r += 2

    # --- LBPRC line
    r = section(ws, r, "LBPRC 2026-27 line (ligapr.com)", NC)
    r = header(ws, r, ["", "IP", "ERA", "H", "HR", "BB", "K", "K/9", "BB/9", "WHIP", "W", "L", "SV"])
    r = put(ws, r, ["LBPRC", pit["ip"], pit["era"], pit["h"], pit["hr"], pit["bb"], pit["k"], pit["k9"], pit["bb9"],
                    pit["whip"], pit["w"], pit["l"], pit["sv"]])
    sl = adv.get("summer_line") or {}
    if sl:
        r = put(ws, r, [f"{sl['team']} {sl['level']} 2026", sl["ip"], sl["era"], sl["h"], sl["hr"], sl["bb"], sl["k"],
                        sl["k9"], sl["bb9"], sl["whip"], "", "", ""])
    r += 1

    # --- Trackman L/R usage + metrics
    hands = tm["hands"]
    for hand, title in (("Left", "vs LHH"), ("Right", "vs RHH")):
        rows = hands[hand]["statsByPitchType"]
        n = sum(x["pitches"] for x in rows)
        r = section(ws, r, f"Trackman LBPRC 2026 — {title}  (n = {n} pitches)", NC)
        r = header(ws, r, ["Pitch", "#", "Use %", "Velo", "Spin", "IVB", "HB", "Ext", "Rel Ht", "Rel Side",
                           "In-Zone %", "Whiff %", "Chase %"])
        for x in sorted(rows, key=lambda z: -z["pitches"]):
            code = CODE.get(x["pitchType"], x["pitchType"])
            use = round(100.0 * x["pitches"] / n, 1) if n else None
            r = put(ws, r, [LABEL.get(code, code), x["pitches"], use, x["velocity"], x["spinRate"],
                            x["inducedVerticalBreak"], x["horizontalBreak"], x["extension"], x["releaseHeight"],
                            x["releaseSide"], x["inZonePercent"], x["whiffPercent"], x["chasePercent"]],
                    fmt={3: "0.0", 4: "0.0", 6: "0.0", 7: "0.0", 8: "0.00", 9: "0.00", 10: "0.00",
                         11: "0.0", 12: "0.0", 13: "0.0"})
        r += 1

    # --- Velo ranges by hand
    r = section(ws, r, "Trackman velocity range (min / avg / max)", NC)
    r = header(ws, r, ["Pitch", "LHH min", "LHH avg", "LHH max", "RHH min", "RHH avg", "RHH max", "", "", "", "", "", ""])
    vr = {}
    for hand, key in (("Left", "L"), ("Right", "R")):
        for x in hands[hand]["velo_ranges"]:
            vr.setdefault(CODE.get(x["pitchType"], x["pitchType"]), {})[key] = x
    for code in sorted(vr, key=lambda c: -(vr[c].get("R", vr[c].get("L"))["avgValue"])):
        row = [LABEL.get(code, code)]
        for k in ("L", "R"):
            x = vr[code].get(k)
            row += [x["minValue"], x["avgValue"], x["maxValue"]] if x else ["", "", ""]
        r = put(ws, r, row + [""] * 6, fmt={i: "0.0" for i in range(2, 8)})
    r += 1

    # --- Synergy usage L/R + RISP (2026 all-league sample)
    r = section(ws, r, f"Synergy 2026 usage % (all leagues, n = {adv.get('pitches', 0)}) — vs LHH / vs RHH, RISP", NC)
    r = header(ws, r, ["Pitch", "vs LHH #", "vs LHH %", "vs RHH #", "vs RHH %", "RISP L #", "RISP L %", "RISP R #",
                       "RISP R %", "", "", "", ""])

    def idx(rows):
        return {x["type"]: x for x in rows or []}

    pl = adv["platoon"]
    rs = (adv.get("count_hand_mix") or {}).get("risp") or {}
    L, R_, RL, RR = idx(pl.get("vs_LHB")), idx(pl.get("vs_RHB")), idx(rs.get("vs_LHB")), idx(rs.get("vs_RHB"))
    codes = sorted(set(L) | set(R_) | set(RL) | set(RR), key=lambda c: -((R_.get(c) or {}).get("pitches", 0) + (L.get(c) or {}).get("pitches", 0)))
    for c in codes:
        g = lambda d, k: (d.get(c) or {}).get(k, "")
        r = put(ws, r, [LABEL.get(c, c), g(L, "pitches"), g(L, "usage"), g(R_, "pitches"), g(R_, "usage"),
                        g(RL, "pitches"), g(RL, "usage"), g(RR, "pitches"), g(RR, "usage"), "", "", "", ""],
                fmt={3: "0.0", 5: "0.0", 7: "0.0", 9: "0.0"})
    r += 1

    # --- Notes
    r = section(ws, r, "Notes", NC)
    notes = [
        f"Scout note: {note}" if note else "",
        "Velo bands (one-pager): " + ", ".join(f"{k} {v}" for k, v in (one.get("velo") or {}).items() if v),
        "Trackman auto-tags: his slider shows mostly as Cutter / Undefined (27% of LBPRC pitches untagged, no IVB/HB).",
        "Trackman usage is shown vs LHH and vs RHH only (batter side); RISP usage is Synergy (Trackman has no RISP split).",
        "Small sample: 107 Trackman pitches (9.1 IP) — treat LBPRC splits as directional.",
    ]
    for t in notes:
        if t:
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=NC)
            c = ws.cell(row=r, column=1, value=t)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            ws.row_dimensions[r].height = 15 * (1 + len(t) // 105)
            r += 1

    # print setup: letter, portrait, fit to 1 page wide
    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.5)
    ws.print_options.horizontalCentered = True
    ws.oddFooter.center.text = "Zach Penrod — LBPRC 2026-27"
    ws.print_area = f"A1:M{r}"

    OUT.mkdir(exist_ok=True)
    wb.save(XLSX)
    print("saved", XLSX)

    soffice = shutil.which("soffice") or "/opt/homebrew/bin/soffice"
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(OUT), str(XLSX)], check=True)
    print("pdf", OUT / "Zach_Penrod_LBPRC.pdf")


if __name__ == "__main__":
    main()
