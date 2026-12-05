#!/usr/bin/env python3
"""Anthony Garcia — LBPRC 2026-27 Trackman batter breakdown → ~/Downloads.

Source (only on-disk Trackman pulls):
  data/trackman/batters/cangrejeros_de_santurce_garcia_anthony.json
  data/trackman/raw/batter_cangrejeros_de_santurce_garcia_anthony_2026_27.json (season window meta)
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.patches import Rectangle, Wedge  # noqa: E402
from openpyxl import Workbook  # noqa: E402
from openpyxl.drawing.image import Image as XLImage  # noqa: E402
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side  # noqa: E402
from openpyxl.utils import get_column_letter  # noqa: E402
from openpyxl.worksheet.page import PageMargins  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
TM_BAT = DATA / "trackman/batters/cangrejeros_de_santurce_garcia_anthony.json"
TM_RAW = DATA / "trackman/raw/batter_cangrejeros_de_santurce_garcia_anthony_2026_27.json"
ADV = DATA / "advance_opposing_hitters.json"
PBP_ALL = DATA / "trackman/batters_hand/garcia_anthony_pbp_all.json"

DL = Path.home() / "Downloads"
STEM = "Anthony_Garcia_LBPRC_2026_27_Trackman_Breakdown"
XLSX = DL / f"{STEM}.xlsx"
RUN_IMG = ROOT / "runs" / f"{STEM}_spray.png"
RUN_HM = ROOT / "runs" / f"{STEM}_heatmap.png"
RUN_TL = ROOT / "runs" / f"{STEM}_timelines.png"

CODE = {
    "FourSeam": "FF",
    "Sinker": "SI",
    "Cutter": "FC",
    "Slider": "SL",
    "Curveball": "CU",
    "Changeup": "CH",
    "Splitter": "FS",
    "Sweeper": "ST",
}
LABEL = {
    "FF": "4-Seam",
    "SI": "Sinker",
    "FC": "Cutter",
    "SL": "Slider",
    "CU": "Curveball",
    "CH": "Changeup",
    "FS": "Splitter",
    "ST": "Sweeper",
}

thin = Side(style="thin", color="999999")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)
HDR_FILL = PatternFill("solid", fgColor="8B0000")
HDR_FONT = Font(bold=True, color="FFFFFF")
SEC_FILL = PatternFill("solid", fgColor="1F3864")
BOLD = Font(bold=True)
NC = 14


def load_tm() -> tuple[dict, dict]:
    bat = json.loads(TM_BAT.read_text())
    raw = json.loads(TM_RAW.read_text()) if TM_RAW.exists() else {}
    return bat, raw


def advance_meta() -> dict:
    adv = json.loads(ADV.read_text())
    return next(h for h in adv["hitters"] if h["name"] == "Anthony Garcia")


def wavg(rows: list[dict], key: str, wkey: str = "pitches") -> float | None:
    pairs = [(r[wkey], r.get(key)) for r in rows if r.get(key) is not None and r.get(wkey)]
    if not pairs:
        return None
    n = sum(p for p, _ in pairs)
    return sum(p * v for p, v in pairs) / n


def pct(v: float | None) -> str:
    return "—" if v is None else f"{v:.1f}%"


def num(v: float | None, d: int = 1) -> str:
    return "—" if v is None else f"{v:.{d}f}"


def spray_tendency(points: list[dict], bats: str) -> dict:
    pull = straight = oppo = 0
    lhh = (bats or "R").upper().startswith("L")
    for p in points:
        x, y = float(p["x_ft"]), float(p["y_ft"])
        ang = math.degrees(math.atan2(x, y))
        if lhh:
            if ang > 15:
                pull += 1
            elif ang < -15:
                oppo += 1
            else:
                straight += 1
        else:
            if ang < -15:
                pull += 1
            elif ang > 15:
                oppo += 1
            else:
                straight += 1
    n = pull + straight + oppo
    if not n:
        return {"n": 0}
    return {
        "n": n,
        "pull_pct": 100 * pull / n,
        "mid_pct": 100 * straight / n,
        "oppo_pct": 100 * oppo / n,
    }


def flatten_heatmap(hm: dict) -> list[tuple[str, float | None]]:
    rows: list[tuple[str, float | None]] = []

    def walk(prefix: str, node: dict) -> None:
        for k, v in node.items():
            lab = f"{prefix}.{k}" if prefix else k
            if isinstance(v, dict):
                walk(lab, v)
            else:
                rows.append((lab, v))

    walk("", hm)
    order = [
        "outerCorners.outerTopLeftCorner",
        "outerCorners.outerTopRightCorner",
        "outerCorners.outerBottomLeftCorner",
        "outerCorners.outerBottomRightCorner",
        "innerCorners.innerTopLeftCorner",
        "innerCorners.innerTopRightCorner",
        "innerCorners.innerBottomLeftCorner",
        "innerCorners.innerBottomRightCorner",
        "center.centerTopLeftCorner",
        "center.centerTop",
        "center.centerTopRightCorner",
        "center.centerLeft",
        "center.center",
        "center.centerRight",
        "center.centerBottomLeftCorner",
        "center.centerBottom",
        "center.centerBottomRightCorner",
    ]
    by = dict(rows)
    return [(o, by.get(o)) for o in order]


def spray_png(points: list[dict], out: Path) -> None:
    col = {
        "Single": "#27ae60",
        "Double": "#f1c40f",
        "Triple": "#e67e22",
        "HomeRun": "#c0392b",
        "Out": "#7f8c8d",
    }
    fig, ax = plt.subplots(figsize=(6.4, 6.4))
    ax.add_patch(Wedge((0, 0), 330, 45, 135, facecolor="#e8f3e0", edgecolor="#555"))
    ax.add_patch(Wedge((0, 0), 95, 45, 135, facecolor="#d9c9a8", edgecolor="#999", alpha=0.55))
    for p in points:
        ev = str(p.get("event") or p.get("hit") or "Out")
        ax.scatter(
            p["x_ft"],
            p["y_ft"],
            c=col.get(ev, "#7f8c8d"),
            s=55,
            edgecolors="k",
            linewidths=0.5,
            zorder=3,
        )
    ax.set_xlim(-280, 280)
    ax.set_ylim(-10, 360)
    ax.set_aspect("equal")
    ax.axis("off")
    ax.set_title(f"Anthony Garcia — Trackman spray / BIP landings (n={len(points)})", fontsize=10)
    from matplotlib.lines import Line2D

    ax.legend(
        handles=[
            Line2D([0], [0], marker="o", color="w", markerfacecolor=c, markeredgecolor="k", label=k)
            for k, c in col.items()
        ],
        loc="lower right",
        fontsize=7,
        frameon=False,
    )
    fig.savefig(out, dpi=160, bbox_inches="tight")
    plt.close(fig)


def heatmap_png(hm: dict, out: Path) -> None:
    # 3x3 center grid for EV heat (Trackman strike-zone grid); nulls as blank.
    keys = [
        ["centerTopLeftCorner", "centerTop", "centerTopRightCorner"],
        ["centerLeft", "center", "centerRight"],
        ["centerBottomLeftCorner", "centerBottom", "centerBottomRightCorner"],
    ]
    grid = hm.get("center") or {}
    vals = []
    for row in keys:
        r = []
        for k in row:
            v = grid.get(k)
            r.append(float(v) if v is not None else float("nan"))
        vals.append(r)

    fig, ax = plt.subplots(figsize=(4.2, 4.5))
    arr = [[v for v in row] for row in vals]
    im = ax.imshow(arr, cmap="YlOrRd", aspect="auto", vmin=70, vmax=105)
    for i in range(3):
        for j in range(3):
            v = arr[i][j]
            txt = "—" if math.isnan(v) else f"{v:.0f}"
            ax.text(j, i, txt, ha="center", va="center", fontsize=11, color="black")
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_title("Zone EV heatmap (mph)", fontsize=10)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    fig.savefig(out, dpi=160, bbox_inches="tight")
    plt.close(fig)


def timelines_png(merged: dict, out: Path) -> None:
    specs = [
        ("batterSessionTimelineChartData_1", "Exit velo (session)", "mph"),
        ("batterSessionTimelineChartData_2", "Launch angle (session)", "°"),
        ("batterSessionTimelineChartData_3", "Contact % (session)", "%"),
        ("batterSessionTimelineChartData_4", "Chase % (session)", "%"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(9, 6))
    for ax, (key, title, unit) in zip(axes.flat, specs):
        block = merged.get(key) or {}
        pts = sorted(block.get("values") or [], key=lambda z: z["x"])
        if not pts:
            ax.set_visible(False)
            continue
        xs = [datetime.fromisoformat(p["x"].replace("Z", "")) for p in pts]
        ys = [p["y"] for p in pts]
        ax.plot(xs, ys, "o-", color="#1f3864", markersize=4)
        ax.set_title(title, fontsize=9)
        ax.tick_params(axis="x", labelrotation=45, labelsize=7)
        ax.grid(alpha=0.3)
        ax.set_ylabel(unit, fontsize=8)
    fig.suptitle("Trackman session timelines (LBPRC 2026-27 window)", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close(fig)


def section(ws, row: int, text: str) -> int:
    ws.cell(row=row, column=1, value=text)
    for c in range(1, NC + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = SEC_FILL
        cell.font = Font(bold=True, color="FFFFFF")
    return row + 1


def hdr(ws, row: int, cols: list) -> int:
    for i, h in enumerate(cols[:NC], 1):
        c = ws.cell(row=row, column=i, value=h)
        c.font = BOLD
        c.fill = PatternFill("solid", fgColor="D9D9D9")
        c.border = BOX
        c.alignment = Alignment(horizontal="center", wrap_text=True)
    return row + 1


def put(ws, row: int, vals: list) -> int:
    for i, v in enumerate(vals[:NC], 1):
        c = ws.cell(row=row, column=i, value=v)
        c.border = BOX
        c.alignment = Alignment(horizontal="left" if i == 1 else "center")
    return row + 1


def write_pbp_pitch_table(ws, row: int, title: str, split_rows: list[dict]) -> int:
    row = section(ws, row, title)
    row = hdr(
        ws,
        row,
        ["Pitch", "#", "Swing %", "Whiff %", "0-0 swing %", "GB %", "Source"],
    )
    for r in split_rows:
        row = put(
            ws,
            row,
            [
                r.get("pitch_type"),
                r.get("pitches"),
                pct(r.get("swing_pct")),
                pct(r.get("whiff_pct")),
                pct(r.get("first_pitch_swing_pct")),
                pct(r.get("gb_pct")),
                r.get("source", "trackman_pbp"),
            ],
        )
    return row + 1


def build_xlsx(
    meta: dict,
    merged: dict,
    spray_pts: list[dict],
    date_rng: str,
    missing: list[str],
    *,
    pbp_n: int = 0,
) -> None:
    rows = (merged.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    rows = sorted(rows, key=lambda r: -r["pitches"])
    n_pitch = sum(r["pitches"] for r in rows)
    hm = merged.get("batterSessionHeatmapChartData") or {}
    tend = spray_tendency(spray_pts, meta.get("bats") or "R")
    disc = {
        "Swing %": wavg(rows, "swingPercent"),
        "Chase %": wavg(rows, "chasePercent"),
        "Whiff % (of swings)": wavg(rows, "whiffPercent"),
        "Avg EV": wavg(rows, "exitSpeed"),
        "Avg LA": wavg(rows, "launchAngle"),
        "FB %": wavg(rows, "flyBallPercent"),
        "GB %": wavg(rows, "groundBallPercent"),
    }

    wb = Workbook()

    # --- Summary
    ws = wb.active
    ws.title = "Summary"
    for i, w in enumerate([22, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10, 10], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    r = 1
    ws.cell(row=r, column=1, value="Anthony Garcia — Cangrejeros de Santurce (LBPRC 2026-27)").font = Font(bold=True, size=14)
    r += 1
    ws.cell(
        row=r,
        column=1,
        value=f"Trackman BatterAggregated · Puerto Rico Winter League · {date_rng}",
    )
    r += 2
    r = section(ws, r, "Sample sizes (Trackman)")
    r = hdr(ws, r, ["Metric", "Value", "Notes"])
    lb = meta.get("lbprc_line") or {}
    notes = [
        ("Trackman pitches seen", n_pitch, "BatterAggregated statsByPitchType"),
        ("Single-session PBP pitches", pbp_n or "—", "batterSingleSession pitchByPitchStats (13 games)"),
        ("Spray / BIP landing points", len(spray_pts), "batterSessionSprayChartData"),
        ("Trackman player ID", merged.get("playerId", ""), ""),
        ("Official LBPRC PA/AB (ligapr)", f"{lb.get('pa', '—')} / {lb.get('ab', '—')}", "context only; broader than Trackman pull"),
        ("Bats", meta.get("bats") or "R", ""),
    ]
    for a, b, c in notes:
        r = put(ws, r, [a, b, c])
    r += 1
    r = section(ws, r, "Spray tendency (from Trackman BIP xy)")
    r = hdr(ws, r, ["BIP n", "Pull %", "Middle %", "Oppo %", "", "", "", "", "", "", "", "", "", ""])
    if tend.get("n"):
        r = put(
            ws,
            r,
            [
                tend["n"],
                num(tend["pull_pct"], 0),
                num(tend["mid_pct"], 0),
                num(tend["oppo_pct"], 0),
            ],
        )
    r += 1
    r = section(ws, r, "Plate discipline & contact (pitch-weighted overall)")
    r = hdr(ws, r, ["Swing %", "Chase %", "Whiff %", "Avg EV", "Avg LA", "FB %", "GB %"])
    r = put(
        ws,
        r,
        [
            pct(disc["Swing %"]),
            pct(disc["Chase %"]),
            pct(disc["Whiff % (of swings)"]),
            num(disc["Avg EV"]),
            num(disc["Avg LA"]),
            pct(disc["FB %"]),
            pct(disc["GB %"]),
        ],
    )
    r += 1
    r = section(ws, r, "Not in on-disk Trackman batter pull")
    for m in missing:
        r = put(ws, r, [m])

    if RUN_IMG.exists():
        r += 2
        ws.add_image(XLImage(str(RUN_IMG)), f"A{r}")
    if RUN_HM.exists():
        ws.add_image(XLImage(str(RUN_HM)), f"H{r}")

    # --- Pitch types
    ws2 = wb.create_sheet("Pitch types")
    for i in range(1, NC + 1):
        ws2.column_dimensions[get_column_letter(i)].width = 11
    ws2.column_dimensions["A"].width = 14
    r = 1
    r = section(ws2, r, f"By pitch type (n = {n_pitch} pitches)")
    cols = [
        "Pitch",
        "#",
        "Use %",
        "PA",
        "AB",
        "H",
        "HR",
        "SO",
        "AVG",
        "SLG",
        "EV",
        "LA",
        "Swing %",
        "Chase %",
        "Whiff %",
        "FB %",
        "GB %",
    ]
    r = hdr(ws2, r, cols)
    for x in rows:
        code = CODE.get(x["pitchType"], x["pitchType"])
        use = round(100.0 * x["pitches"] / n_pitch, 1) if n_pitch else None
        r = put(
            ws2,
            r,
            [
                LABEL.get(code, code),
                x["pitches"],
                use,
                x["plateAppearances"],
                x["atBats"],
                x["hits"],
                x["homeRuns"],
                x["strikeouts"],
                x.get("battingAverage"),
                x.get("slugging"),
                x.get("exitSpeed"),
                x.get("launchAngle"),
                x.get("swingPercent"),
                x.get("chasePercent"),
                x.get("whiffPercent"),
                x.get("flyBallPercent"),
                x.get("groundBallPercent"),
            ],
        )

    # --- Heatmap table
    ws3 = wb.create_sheet("Zone heatmap")
    r = 1
    r = section(ws3, r, "Exit-speed heatmap cells (mph)")
    r = hdr(ws3, r, ["Zone cell", "EV mph"])
    for lab, v in flatten_heatmap(hm):
        r = put(ws3, r, [lab, v])

    # --- Spray log
    ws4 = wb.create_sheet("Spray BIP")
    r = 1
    r = section(ws4, r, "BIP landing coordinates")
    r = hdr(ws4, r, ["x_ft", "y_ft", "Result", "Angle°"])
    bats = meta.get("bats") or "R"
    for p in spray_pts:
        ang = math.degrees(math.atan2(float(p["x_ft"]), float(p["y_ft"])))
        r = put(ws4, r, [p["x_ft"], p["y_ft"], p.get("event") or p.get("hit"), round(ang, 1)])

    # --- Timelines
    ws5 = wb.create_sheet("Timelines")
    r = 1
    specs = [
        ("batterSessionTimelineChartData_1", "Exit speed by session"),
        ("batterSessionTimelineChartData_2", "Launch angle by session"),
        ("batterSessionTimelineChartData_3", "Contact % by session"),
        ("batterSessionTimelineChartData_4", "Chase % by session"),
    ]
    for key, title in specs:
        r = section(ws5, r, title)
        r = hdr(ws5, r, ["Session date", "Value"])
        pts = sorted((merged.get(key) or {}).get("values") or [], key=lambda z: z["x"])
        for p in pts:
            r = put(ws5, r, [p["x"][:10], p["y"]])
        r += 1
    if RUN_TL.exists():
        ws5.add_image(XLImage(str(RUN_TL)), f"E2")

    buckets = (meta.get("trackman_count_splits") or {}).get("buckets") or {}
    ws6 = wb.create_sheet("Count splits")
    r = 1
    r = section(ws6, r, "Count-to-count (Trackman single-session PBP)")
    r = hdr(ws6, r, ["Count state", "Pitches", "Swing %", "Whiff %", "Chase % (OOZ swings)"])
    for key in ("0-0", "Hitter ahead", "Pitcher ahead", "Even", "2K"):
        b = buckets.get(key) or {}
        r = put(
            ws6,
            r,
            [key, b.get("pitches"), pct(b.get("swing_pct")), pct(b.get("whiff_pct")), pct(b.get("chase_pct"))],
        )
    r += 1
    r = write_pbp_pitch_table(ws6, r, "2K vs RHP — by pitch type", meta.get("twok_vs_r_by_pitch_type") or [])
    r = write_pbp_pitch_table(ws6, r, "2K vs LHP — by pitch type", meta.get("twok_vs_l_by_pitch_type") or [])
    r = write_pbp_pitch_table(ws6, r, "Pre-2K vs RHP — by pitch type", meta.get("pre2k_vs_r_by_pitch_type") or [])
    r = write_pbp_pitch_table(ws6, r, "Pre-2K vs LHP — by pitch type", meta.get("pre2k_vs_l_by_pitch_type") or [])

    ws7 = wb.create_sheet("Hand splits")
    r = 1
    r = section(
        ws7,
        r,
        "vs RHP / vs LHP (PBP; pitcher hand from roster throws map — BatterAggregated Left/Right identical)",
    )
    r = write_pbp_pitch_table(ws7, r, "vs RHP", meta.get("vs_r_by_pitch_type") or [])
    r = write_pbp_pitch_table(ws7, r, "vs LHP", meta.get("vs_l_by_pitch_type") or [])

    for sheet in wb.worksheets:
        sheet.page_setup.orientation = "landscape"
        sheet.page_setup.fitToWidth = 1
        sheet.page_margins = PageMargins(left=0.4, right=0.4, top=0.5, bottom=0.5)

    DL.mkdir(parents=True, exist_ok=True)
    wb.save(XLSX)


def main() -> None:
    bat, raw = load_tm()
    meta = advance_meta()
    merged = bat["merged"]
    spray_pts = bat.get("spray_points") or []
    if not spray_pts:
        sprays = (merged.get("batterSessionSprayChartData") or {}).get("sprays") or []
        for s in sprays:
            for pt in s.get("points") or []:
                spray_pts.append({"x_ft": pt["x"], "y_ft": pt["y"], "event": s.get("label"), "hit": s.get("label")})

    dr = raw.get("dateRanges") or raw.get("generate", {}).get("body", {}).get("dateRanges")
    if dr:
        d0, d1 = dr[0]["utcDateFrom"][:10], dr[0]["utcDateTo"][:10]
        date_rng = f"{d0} → {d1}"
    else:
        date_rng = "2026-10-01 → 2027-03-31 (LBPRC 2026-27)"

    pbp_n = len(json.loads(PBP_ALL.read_text())) if PBP_ALL.exists() else 0
    missing = [
        "RISP / nobody-on count splits — base state not in Trackman single-session PBP rows",
        "BatterAggregated API Left/Right filters identical to Both (hand splits from PBP + throws map)",
        "Per-BIP EV/LA on spray sheet — landing xy only in spray chart",
        "OPS/wOBA on PBP split tables — not computed pitch-by-pitch",
    ]

    RUN_IMG.parent.mkdir(parents=True, exist_ok=True)
    spray_png(spray_pts, RUN_IMG)
    heatmap_png(merged.get("batterSessionHeatmapChartData") or {}, RUN_HM)
    timelines_png(merged, RUN_TL)
    build_xlsx(meta, merged, spray_pts, date_rng, missing, pbp_n=pbp_n)

    pdf = DL / f"{STEM}.pdf"
    soffice = shutil.which("soffice") or "/opt/homebrew/bin/soffice"
    if soffice and Path(soffice).exists():
        subprocess.run(
            [soffice, "--headless", "--convert-to", "pdf", "--outdir", str(DL), str(XLSX)],
            check=True,
            capture_output=True,
        )
    else:
        pdf = None

    rows = (merged.get("batterSessionStatsByPitchTypeChartData") or {}).get("statsByPitchType") or []
    n_pitch = sum(r["pitches"] for r in rows)
    print("WROTE", XLSX)
    if pdf and pdf.exists():
        print("WROTE", pdf)
    else:
        print("PDF skipped (LibreOffice not available)")
    print("samples pitches", n_pitch, "BIP", len(spray_pts))
    print("missing:", "; ".join(missing))


if __name__ == "__main__":
    main()