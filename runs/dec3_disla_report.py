#!/usr/bin/env python3
"""Render exports/Arturo_Disla_Aggregate_Report.{xlsx,pdf} from runs/dec3/disla_aggregate.json."""
from __future__ import annotations

import json
import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Wedge  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.drawing.image import Image as XLImage  # noqa: E402
from openpyxl.styles import Alignment, Font, PatternFill  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.pagesizes import landscape, letter  # noqa: E402
from reportlab.lib.styles import getSampleStyleSheet  # noqa: E402
from reportlab.lib.units import inch  # noqa: E402
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "runs" / "dec3"
EXP = ROOT / "exports"
EXP.mkdir(exist_ok=True)
D = json.loads((RAW / "disla_aggregate.json").read_text())
P = D["player"]
STEM = "Arturo_Disla_Aggregate_Report"
HDR_FILL = PatternFill("solid", fgColor="8B0000")
HDR_FONT = Font(bold=True, color="FFFFFF")


def f3(v):
    return "—" if v is None else (f"{v:.3f}".lstrip("0") if v < 1 else f"{v:.3f}")


def pct(v):
    return "—" if v is None else f"{100 * v:.1f}%"


def spray_png(path: Path) -> None:
    fig, ax = plt.subplots(figsize=(6.2, 6.2))
    ax.add_patch(Wedge((0, 0), 330, 45, 135, facecolor="#e8f3e0", edgecolor="#555"))
    ax.add_patch(Wedge((0, 0), 95, 45, 135, facecolor="#d9c9a8", edgecolor="#999", alpha=0.6))
    col = {"HR": "#c0392b", "3B": "#e67e22", "2B": "#f1c40f", "1B": "#27ae60", "OUT": "#7f8c8d"}
    mk = {"MLB ST 2025": "s", "LIDOM 2025-26": "o", "LIDOM 2026-27": "^", "LBPRC 2026-27": "D"}
    for pt in D["spray"]:
        ax.scatter(pt["x_ft"], pt["y_ft"], c=col.get(pt["hit"], "#7f8c8d"), marker=mk.get(pt["window"], "o"),
                   s=60, edgecolors="k", linewidths=0.6, zorder=3)
    ax.set_xlim(-260, 260)
    ax.set_ylim(-10, 360)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(f"Arturo Disla (R) — {len(D['spray'])} batted balls w/ coordinates\n"
                 "color = result · marker = window (○ LIDOM25-26 ▲ LIDOM26-27 ◆ LBPRC □ ST25)", fontsize=8)
    from matplotlib.lines import Line2D
    ax.legend(handles=[Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markeredgecolor="k", label=k)
                       for k, c in col.items()], loc="lower right", fontsize=7, frameon=False)
    fig.savefig(path, dpi=160, bbox_inches="tight")
    plt.close(fig)


def line_row(name, l):
    return [name, l["g"], l["pa"], l["ab"], l["r"], l["h"], l["2b"], l["3b"], l["hr"], l["rbi"], l["bb"], l["so"],
            f3(l["avg"]), f3(l["obp"]), f3(l["slg"]), f3(l["ops"]), pct(l["k_pct"]), pct(l["bb_pct"])]


LINE_HDR = ["Window", "G", "PA", "AB", "R", "H", "2B", "3B", "HR", "RBI", "BB", "SO", "AVG", "OBP", "SLG", "OPS", "K%", "BB%"]


def tables() -> dict[str, tuple[list, list[list]]]:
    t: dict[str, tuple[list, list[list]]] = {}
    ident = [
        ["Name", P["name"]], ["MLBAM ID", P["mlb_id"]], ["Team / #", f"{P['team']} (Indios de Mayagüez) #{P['jersey']}"],
        ["Position / Bats / Throws", f"{P['pos']} / {P['bats']} / {P['throws']}"], ["Born", f"{P['birth_date']} (age {P['age']}) — {P['birth']}"],
        ["Size", f"{P['height']}, {P['weight']} lb"], ["Roster note", P["roster_note"]],
        ["Aggregate windows", "LIDOM 2025-26 + LIDOM 2026-27 (Águilas Cibaeñas) + LBPRC 2026-27 (2 G with MAY) + MLB Spring Training 2025 (Rangers)"],
        ["Context only (not in aggregate)", "MiLB 2023-26 (DSL→A→A+→AA Frisco) and ABL 2024-25 (Melbourne) — see Context sheet"],
        ["Sample warning", "Aggregate = 12 G / 28 PA. Treat as scouting notes, not true-talent rates."],
    ]
    t["Summary"] = (["Field", "Value"], ident)
    rows = [line_row(w, D["lines"][w]) for w in ("LIDOM 2025-26", "LIDOM 2026-27", "LBPRC 2026-27", "MLB ST 2025",
                                                  "WINTER (LIDOM+LBPRC)", "AGGREGATE (all 4)")]
    t["Aggregate"] = (LINE_HDR, rows)
    srows = [[r[0], "", *r[2:]] for r in (line_row(k, v) for k, v in D["situational"].items() if v["pa"])]
    for r in srows:
        r[4] = ""  # R not tracked per split
    t["Splits"] = (LINE_HDR, srows)
    drows = [[k, v["pitches"], v["swings"], v["swing_pct"], v["whiffs"], v["whiff_pct"], v["first_pitches"], v["first_pitch_swings"]]
             for k, v in D["discipline"].items()]
    t["Discipline"] = (["Group", "Pitches", "Swings", "Swing%", "Whiffs", "Whiff% (of swings)", "1st pitches", "1st-pitch swings"], drows)
    pa = [[x["date"], x["window"], x["game"], f"{x['half'][:3].title()} {x['inning']}", x["pitcher"], x["pitch_hand"], x["pitches"],
           x["event"], "RISP" if x["risp"] else ("empty" if x["bases_empty"] else "on"), x["trajectory"] or "", x["hardness"] or "",
           x["launch_speed"] or "", x["launch_angle"] or "", x["distance"] or "", x["rbi"]] for x in D["pas"]]
    t["PA Log"] = (["Date", "Window", "Game", "Inn", "Pitcher", "Hand", "Pitches", "Result", "Bases", "Traj", "Hardness", "EV", "LA", "Dist", "RBI"], pa)
    sp = [[x["game_date"], x["pitch_name"] or x["pitch_type"] or "", x["release_speed"], x["p_throws"], f"{x['balls']}-{x['strikes']}",
           x["description"], x["events"], x["zone"], x["plate_x"][:6] if x["plate_x"] else "", x["plate_z"][:6] if x["plate_z"] else "",
           x["launch_speed"], x["launch_angle"]] for x in D["savant_spring_pitches"]]
    t["Savant ST25"] = (["Date", "Pitch", "Velo", "P hand", "Count", "Description", "Event", "Zone", "plate_x", "plate_z", "EV", "LA"], sp)
    sb = [[k, v["pitches"], v["swings"], v["whiffs"], v["bip"]] for k, v in D["savant_spring_by_pitch"].items()]
    t["ST25 by pitch"] = (["Pitch type (Savant)", "Pitches", "Swings", "Whiffs", "BIP"], sb)
    gl = [[g["date"], g["window"], g["game"], g["ab"], g["h"], g["hr"], g["rbi"], g["bb"], g["so"]] for g in D["game_log"]]
    t["Game Log"] = (["Date", "Window", "Game", "AB", "H", "HR", "RBI", "BB", "SO"], gl)
    cx = [[c["season"], c["level"], c["league"], c["team"], c["gameType"], c["g"], c["pa"], c["avg"], c["obp"], c["slg"], c["ops"], c["hr"],
           c["rbi"], c["bb"], c["so"], c["sb"]] for c in D["context_year_by_year"]]
    t["Context"] = (["Season", "Lvl", "League", "Team", "GT", "G", "PA", "AVG", "OBP", "SLG", "OPS", "HR", "RBI", "BB", "SO", "SB"], cx)
    ms = []
    for lab, dd in (("MiLB 2026", D["milb_2026_splits"]), ("MiLB 2025", D["milb_2025_splits"])):
        for k, st in dd.items():
            ms.append([lab, k, st.get("plateAppearances"), st.get("avg"), st.get("obp"), st.get("slg"), st.get("ops"), st.get("homeRuns"),
                       st.get("strikeOuts"), st.get("baseOnBalls")])
    t["MiLB Splits"] = (["Season", "Split", "PA", "AVG", "OBP", "SLG", "OPS", "HR", "SO", "BB"], ms)
    t["Sources"] = (["Source"], [[s] for s in D["sources"]] + [[f"Generated {D['generated']}"]])
    return t


def write_xlsx(png: Path) -> Path:
    wb = Workbook()
    wb.remove(wb.active)
    for name, (hdr, rows) in tables().items():
        ws = wb.create_sheet(name[:31])
        ws.append(hdr)
        for c in ws[1]:
            c.fill, c.font = HDR_FILL, HDR_FONT
        for r in rows:
            ws.append(r)
        for i in range(1, len(hdr) + 1):
            w = max(len(str(c.value)) if c.value is not None else 0 for c in ws[get_column_letter(i)][:60])
            ws.column_dimensions[get_column_letter(i)].width = min(max(8, w + 2), 70 if name in ("Summary", "Sources") else 34)
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
    ws = wb.create_sheet("Spray")
    ws.append(["x_ft", "y_ft", "result", "event", "window", "date", "inn", "vs hand", "EV", "LA", "traj", "zone"])
    for c in ws[1]:
        c.fill, c.font = HDR_FILL, HDR_FONT
    for s in D["spray"]:
        ws.append([s["x_ft"], s["y_ft"], s["hit"], s["event"], s["window"], s["game_date_sort"], s["inning"], s["pitcher_hand"],
                   s["launch_speed"], s["launch_angle"], s["trajectory"], s["field_zone"]])
    img = XLImage(str(png))
    img.width, img.height = 420, 420
    ws.add_image(img, "N2")
    out = EXP / f"{STEM}.xlsx"
    wb.save(out)
    return out


def write_pdf(png: Path) -> Path:
    ss = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(EXP / f"{STEM}.pdf"), pagesize=landscape(letter), leftMargin=0.4 * inch, rightMargin=0.4 * inch,
                            topMargin=0.4 * inch, bottomMargin=0.4 * inch, title="Arturo Disla — Aggregate Report")
    story = [Paragraph(f"<b>Arturo Disla</b> — MAY #{P['jersey']} · {P['pos']} · bats {P['bats']} · MLBAM {P['mlb_id']}", ss["Title"]),
             Paragraph("Aggregate: LIDOM last 2 seasons + MLB Spring Training + LBPRC (MAY) · Sources: MLB Stats API, Baseball Savant · "
                       f"Generated {D['generated']}", ss["Normal"]), Spacer(1, 6)]

    def tbl(hdr, rows, widths=None, fs=7):
        data = [hdr] + [[("" if c is None else str(c)) for c in r] for r in rows]
        t = Table(data, colWidths=widths, repeatRows=1)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#8B0000")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                               ("FONTSIZE", (0, 0), (-1, -1), fs), ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f4f4f4")])]))
        return t

    T = tables()
    story.append(Paragraph("<b>Identity</b>", ss["Heading3"]))
    story.append(tbl(*T["Summary"], widths=[2 * inch, 8 * inch], fs=8))
    story.append(Paragraph("<b>Aggregate batting line</b>", ss["Heading3"]))
    story.append(tbl(*T["Aggregate"], fs=8))
    story.append(Paragraph("<b>Platoon / situational (from play-by-play PAs)</b>", ss["Heading3"]))
    story.append(tbl(*T["Splits"]))
    story.append(Paragraph("<b>Pitch discipline</b> (winter: Stats API pitch calls; ST25: Savant, automatic balls/strikes excluded)", ss["Heading3"]))
    story.append(tbl(*T["Discipline"], fs=8))
    story.append(Spacer(1, 8))
    story.append(Image(str(png), width=4.6 * inch, height=4.6 * inch))
    story.append(Paragraph("<b>Plate-appearance log</b>", ss["Heading3"]))
    story.append(tbl(*T["PA Log"], fs=6.5))
    story.append(Paragraph("<b>Spring Training 2025 — Baseball Savant pitches</b> (only window with pitch-level Statcast)", ss["Heading3"]))
    story.append(tbl(*T["Savant ST25"], fs=6.5))
    story.append(Paragraph("<b>Context — year by year (not in aggregate)</b>", ss["Heading3"]))
    story.append(tbl(*T["Context"], fs=7))
    story.append(Paragraph("<b>MiLB platoon / situational splits</b>", ss["Heading3"]))
    story.append(tbl(*T["MiLB Splits"], fs=7))
    story.append(Paragraph("<b>Sources / caveats</b>", ss["Heading3"]))
    for s in D["sources"]:
        story.append(Paragraph("• " + s, ss["Normal"]))
    doc.build(story)
    return EXP / f"{STEM}.pdf"


def main() -> None:
    png = RAW / "disla_spray.png"
    spray_png(png)
    print(write_xlsx(png), write_pdf(png))


if __name__ == "__main__":
    main()
