"""Spreadsheet exporters (CSV + auto-spaced 6-sheet Excel .xlsx) matching every Streamlit tab."""

from __future__ import annotations

import csv
import io
import json
import math
from typing import Any, Sequence

from core.models import CampaignState

CALENDAR_COLUMNS = [
    ("Post ID", "post_id", 11),
    ("Publish Date", "publish_date", 19),
    ("Day", "day", 10),
    ("Week", "week", 10),
    ("Platform", "platform", 16),
    ("Format", "format", 20),
    ("Linked Asset", "linked_asset", 14),
    ("Content Pillar", "pillar", 24),
    ("Funnel Stage", "funnel_stage", 16),
    ("Concept", "concept", 24),
    ("Hook (0-3s)", "hook", 36),
    ("Caption / Outline", "caption", 48),
    ("CTA", "cta", 30),
    ("Hashtags", "hashtags", 30),
    ("Status", "status", 12),
]


def _cell(value: Any) -> str | int | float:
    """Safely convert lists/dicts/None returned by LLMs into Excel/CSV-safe values."""
    if value is None:
        return ""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    if isinstance(value, (list, tuple)):
        items = [str(x).strip() for x in value if x is not None and str(x).strip()]
        if items and all(item.startswith("#") for item in items):
            return " ".join(items)
        return ", ".join(items)
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _auto_row_height(
    values: Sequence[Any],
    col_widths: Sequence[float],
    min_height: float = 26.0,
    line_height: float = 15.0,
    padding: float = 12.0,
) -> float:
    """Estimate a comfortable Excel row height so wrapped text never clips or looks cramped."""
    max_lines = 1
    for val, width in zip(values, col_widths):
        txt = str(val or "")
        if not txt:
            continue
        usable_chars = max(8, int(width * 0.92))
        total_lines = 0
        for part in txt.split("\n"):
            total_lines += max(1, math.ceil(len(part) / usable_chars))
        if total_lines > max_lines:
            max_lines = total_lines
    return round(max(min_height, max_lines * line_height + padding), 1)


def build_calendar_csv(state: CampaignState) -> str:
    """Return UTF-8 CSV string ready to import into Google Sheets or Notion."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([label for label, _, _ in CALENDAR_COLUMNS])
    for row in state.content_calendar:
        writer.writerow([_cell(row.get(key, "")) for _, key, _ in CALENDAR_COLUMNS])
    return buf.getvalue()


def build_calendar_xlsx(state: CampaignState) -> bytes:
    """Return a clean, auto-spaced 6-sheet Excel (.xlsx) workbook ready for Excel & Google Sheets."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    wb = Workbook()

    navy_fill = PatternFill(start_color="111827", end_color="111827", fill_type="solid")
    slate_fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
    subhdr_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    zebra_fill = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")

    thin_side = Side(style="thin", color="CBD5E1")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    body_font = Font(color="0F172A", size=10)
    white_bold = Font(color="FFFFFF", bold=True, size=10)
    banner_font = Font(color="FFFFFF", bold=True, size=11)
    subhdr_font = Font(color="0F172A", bold=True, size=10)
    label_font = Font(color="1E293B", bold=True, size=10)

    wrap_top = Alignment(wrap_text=True, vertical="top", horizontal="left", indent=0)
    wrap_mid = Alignment(wrap_text=True, vertical="center", horizontal="left", indent=0)

    def _style_table_header(ws, row_num: int, cols: int) -> None:
        for col_idx in range(1, cols + 1):
            c = ws.cell(row=row_num, column=col_idx)
            c.fill = navy_fill
            c.font = white_bold
            c.alignment = wrap_mid
            c.border = cell_border
        ws.row_dimensions[row_num].height = 28

    def _style_section_banner(ws, row_num: int, text: str, span_cols: int, fill=navy_fill) -> None:
        ws.merge_cells(start_row=row_num, start_column=1, end_row=row_num, end_column=span_cols)
        cell = ws.cell(row=row_num, column=1, value=text)
        cell.fill = fill
        cell.font = banner_font
        cell.alignment = wrap_mid
        for col_idx in range(1, span_cols + 1):
            ws.cell(row=row_num, column=col_idx).border = cell_border
        ws.row_dimensions[row_num].height = 30

    def _apply_row_style(ws, row_num: int, cols: int, fill=None, font=body_font, align=wrap_top) -> None:
        for col_idx in range(1, cols + 1):
            c = ws.cell(row=row_num, column=col_idx)
            c.font = font
            c.alignment = align
            c.border = cell_border
            if fill is not None:
                c.fill = fill

    # Sheet 1: Content Calendar
    ws = wb.active
    ws.title = "Content Calendar"
    cal_widths = [w for _, _, w in CALENDAR_COLUMNS]
    ws.append([label for label, _, _ in CALENDAR_COLUMNS])
    for col_idx, width in enumerate(cal_widths, start=1):
        ws.column_dimensions[ws.cell(row=1, column=col_idx).column_letter].width = width
    _style_table_header(ws, 1, len(CALENDAR_COLUMNS))
    ws.freeze_panes = "A2"

    for row_idx, item in enumerate(state.content_calendar, start=2):
        vals = [_cell(item.get(key, "")) for _, key, _ in CALENDAR_COLUMNS]
        ws.append(vals)
        _apply_row_style(ws, row_idx, len(CALENDAR_COLUMNS), fill=zebra_fill if row_idx % 2 == 1 else None)
        ws.row_dimensions[row_idx].height = _auto_row_height(vals, cal_widths, min_height=34)

    end_col_letter = ws.cell(row=1, column=len(CALENDAR_COLUMNS)).column_letter
    ws.auto_filter.ref = f"A1:{end_col_letter}{max(2, len(state.content_calendar) + 1)}"

    # Sheet 2: Reel Scripts
    ws_reels = wb.create_sheet("Reel Scripts")
    reel_widths = [15, 48, 36, 36]
    for col_idx, w in enumerate(reel_widths, start=1):
        ws_reels.column_dimensions[ws_reels.cell(row=1, column=col_idx).column_letter].width = w

    r_ptr = 1
    reels = state.production_pack.get("reel_scripts", [])
    if not reels:
        ws_reels.cell(row=1, column=1, value="No Reel scripts generated for this campaign.")
    for reel in reels:
        banner = (
            f"{_cell(reel.get('asset_id', 'REEL'))}  ·  "
            f"{_cell(reel.get('post_id', '—'))}  ·  "
            f"{_cell(reel.get('day', 'TBD'))} ({_cell(reel.get('publish_date', '—'))})  ·  "
            f"{_cell(reel.get('platform', ''))}  —  "
            f"{_cell(reel.get('title', 'Untitled Reel'))}"
        )
        _style_section_banner(ws_reels, r_ptr, banner, 4, fill=navy_fill)
        r_ptr += 1

        meta_line = (
            f"Duration: {_cell(reel.get('duration', ''))}   |   "
            f"Hook: {_cell(reel.get('hook_timing', '0-3s'))}   |   "
            f"Audio: {_cell(reel.get('audio_vibe', ''))}   |   "
            f"Concept: {_cell(reel.get('concept', ''))}"
        )
        ws_reels.merge_cells(start_row=r_ptr, start_column=1, end_row=r_ptr, end_column=4)
        ws_reels.cell(row=r_ptr, column=1, value=meta_line)
        _apply_row_style(ws_reels, r_ptr, 4, fill=subhdr_fill, font=subhdr_font, align=wrap_mid)
        ws_reels.row_dimensions[r_ptr].height = _auto_row_height([meta_line], [sum(reel_widths)], min_height=28)
        r_ptr += 1

        for col_idx, hdr in enumerate(["Time", "Visual Direction", "Audio / Voiceover", "On-Screen Text"], start=1):
            hc = ws_reels.cell(row=r_ptr, column=col_idx, value=hdr)
            hc.fill = slate_fill
            hc.font = white_bold
            hc.alignment = wrap_mid
            hc.border = cell_border
        ws_reels.row_dimensions[r_ptr].height = 25
        r_ptr += 1

        for s_idx, shot in enumerate(reel.get("shots", []), start=1):
            vals = [
                _cell(shot.get("time", "")),
                _cell(shot.get("visual", "")),
                _cell(shot.get("audio", "")),
                _cell(shot.get("on_screen_text", "")),
            ]
            for col_idx, v in enumerate(vals, start=1):
                ws_reels.cell(row=r_ptr, column=col_idx, value=v)
            _apply_row_style(ws_reels, r_ptr, 4, fill=zebra_fill if s_idx % 2 == 0 else None)
            ws_reels.row_dimensions[r_ptr].height = _auto_row_height(vals, reel_widths, min_height=34)
            r_ptr += 1

        ws_reels.row_dimensions[r_ptr].height = 18
        r_ptr += 1

    # Sheet 3: Carousel Slides
    ws_car = wb.create_sheet("Carousel Slides")
    car_widths = [12, 18, 34, 46, 36]
    for col_idx, w in enumerate(car_widths, start=1):
        ws_car.column_dimensions[ws_car.cell(row=1, column=col_idx).column_letter].width = w

    c_ptr = 1
    carousels = state.production_pack.get("carousels", [])
    if not carousels:
        ws_car.cell(row=1, column=1, value="No Carousels generated for this campaign.")
    for car in carousels:
        banner = (
            f"{_cell(car.get('asset_id', 'CAR'))}  ·  "
            f"{_cell(car.get('post_id', '—'))}  ·  "
            f"{_cell(car.get('day', 'TBD'))} ({_cell(car.get('publish_date', '—'))})  ·  "
            f"{_cell(car.get('platform', ''))}  —  "
            f"{_cell(car.get('title', 'Untitled Carousel'))}"
        )
        _style_section_banner(ws_car, c_ptr, banner, 5, fill=navy_fill)
        c_ptr += 1

        meta_line = f"Concept: {_cell(car.get('concept', ''))}   |   Slides: {_cell(car.get('slide_count', len(car.get('slides', []))))}"
        ws_car.merge_cells(start_row=c_ptr, start_column=1, end_row=c_ptr, end_column=5)
        ws_car.cell(row=c_ptr, column=1, value=meta_line)
        _apply_row_style(ws_car, c_ptr, 5, fill=subhdr_fill, font=subhdr_font, align=wrap_mid)
        ws_car.row_dimensions[c_ptr].height = 26
        c_ptr += 1

        for col_idx, hdr in enumerate(["Slide #", "Role", "Headline", "Body Copy", "Visual Note"], start=1):
            hc = ws_car.cell(row=c_ptr, column=col_idx, value=hdr)
            hc.fill = slate_fill
            hc.font = white_bold
            hc.alignment = wrap_mid
            hc.border = cell_border
        ws_car.row_dimensions[c_ptr].height = 25
        c_ptr += 1

        for s_idx, slide in enumerate(car.get("slides", []), start=1):
            vals = [
                f"Slide {_cell(slide.get('slide_no', s_idx))}",
                _cell(slide.get("role", "")),
                _cell(slide.get("headline", "")),
                _cell(slide.get("body", "")),
                _cell(slide.get("visual_note", "")),
            ]
            for col_idx, v in enumerate(vals, start=1):
                ws_car.cell(row=c_ptr, column=col_idx, value=v)
            _apply_row_style(ws_car, c_ptr, 5, fill=zebra_fill if s_idx % 2 == 0 else None)
            ws_car.row_dimensions[c_ptr].height = _auto_row_height(vals, car_widths, min_height=32)
            c_ptr += 1

        ws_car.row_dimensions[c_ptr].height = 18
        c_ptr += 1

    # Sheet 4: Strategy & Concepts
    ws_strat = wb.create_sheet("Strategy & Concepts")
    strat_widths = [24, 28, 38, 40]
    for col_idx, w in enumerate(strat_widths, start=1):
        ws_strat.column_dimensions[ws_strat.cell(row=1, column=col_idx).column_letter].width = w

    sp = 1
    _style_section_banner(ws_strat, sp, f"CAMPAIGN BRIEF & STRATEGY — {state.brief.brand_name}", 4, fill=navy_fill)
    sp += 1
    brief_rows = [
        ("Objective", state.brief.objective),
        ("Target Audience", state.brief.target_audience),
        ("Platforms", ", ".join(state.brief.platforms)),
        ("Brand Voice", state.brief.brand_voice),
        ("CTA Goal", state.brief.cta_goal),
        ("Sprint Focus", state.brief.sprint_focus or "—"),
        ("Core Insight", _cell(state.research.get("core_insight", ""))),
        ("Competitive Whitespace", _cell(state.research.get("competitive_whitespace", ""))),
        ("Audience Triggers", "\n".join(f"• {t}" for t in state.research.get("audience_triggers", []))),
    ]
    for k, v in brief_rows:
        text_val = _cell(v)
        ws_strat.cell(row=sp, column=1, value=k)
        ws_strat.merge_cells(start_row=sp, start_column=2, end_row=sp, end_column=4)
        ws_strat.cell(row=sp, column=2, value=text_val)
        _apply_row_style(ws_strat, sp, 4, fill=None)
        ws_strat.cell(row=sp, column=1).fill = zebra_fill
        ws_strat.cell(row=sp, column=1).font = label_font
        ws_strat.row_dimensions[sp].height = _auto_row_height(
            [k, text_val],
            [strat_widths[0], sum(strat_widths[1:])],
            min_height=26,
        )
        sp += 1

    ws_strat.row_dimensions[sp].height = 16
    sp += 1
    _style_section_banner(ws_strat, sp, "CONTENT PILLAR MIX", 4, fill=slate_fill)
    sp += 1
    ws_strat.append(["Pillar", "Mix %", "Purpose", ""])
    ws_strat.merge_cells(start_row=sp, start_column=3, end_row=sp, end_column=4)
    _style_table_header(ws_strat, sp, 4)
    sp += 1
    for p_idx, p_item in enumerate(state.research.get("content_pillars", []), start=1):
        p_name = _cell(p_item.get("name", ""))
        p_mix = f"{_cell(p_item.get('mix_pct', ''))}%"
        p_purp = _cell(p_item.get("purpose", ""))
        ws_strat.cell(row=sp, column=1, value=p_name)
        ws_strat.cell(row=sp, column=2, value=p_mix)
        ws_strat.merge_cells(start_row=sp, start_column=3, end_row=sp, end_column=4)
        ws_strat.cell(row=sp, column=3, value=p_purp)
        _apply_row_style(ws_strat, sp, 4, fill=zebra_fill if p_idx % 2 == 0 else None)
        ws_strat.row_dimensions[sp].height = _auto_row_height(
            [p_name, p_mix, p_purp],
            [strat_widths[0], strat_widths[1], sum(strat_widths[2:])],
            min_height=28,
        )
        sp += 1

    ws_strat.row_dimensions[sp].height = 16
    sp += 1
    _style_section_banner(ws_strat, sp, "CAMPAIGN CONCEPTS (3 FUNNEL STAGES)", 4, fill=navy_fill)
    sp += 1
    for col_idx, hdr in enumerate(["Concept & Funnel", "Tagline", "Big Idea", "Hero Format & Rationale"], start=1):
        hc = ws_strat.cell(row=sp, column=col_idx, value=hdr)
        hc.fill = slate_fill
        hc.font = white_bold
        hc.alignment = wrap_mid
        hc.border = cell_border
    ws_strat.row_dimensions[sp].height = 25
    sp += 1
    for c_idx, c_item in enumerate(state.concepts, start=1):
        vals = [
            f"{_cell(c_item.get('title', ''))}\n({_cell(c_item.get('funnel_stage', ''))})",
            _cell(c_item.get("tagline", "")),
            _cell(c_item.get("big_idea", "")),
            f"Format: {_cell(c_item.get('hero_format', ''))}\nWhy: {_cell(c_item.get('rationale', ''))}",
        ]
        for col_idx, v in enumerate(vals, start=1):
            ws_strat.cell(row=sp, column=col_idx, value=v)
        _apply_row_style(ws_strat, sp, 4, fill=zebra_fill if c_idx % 2 == 0 else None)
        ws_strat.row_dimensions[sp].height = _auto_row_height(vals, strat_widths, min_height=46)
        sp += 1

    # Sheet 5: Stories & Hashtags
    ws_sh = wb.create_sheet("Stories & Hashtags")
    sh_widths = [18, 24, 60]
    for col_idx, w in enumerate(sh_widths, start=1):
        ws_sh.column_dimensions[ws_sh.cell(row=1, column=col_idx).column_letter].width = w

    hp = 1
    _style_section_banner(ws_sh, hp, "INSTAGRAM STORY SEQUENCE", 3, fill=navy_fill)
    hp += 1
    for col_idx, hdr in enumerate(["Frame", "Sticker / Format", "Copy"], start=1):
        hc = ws_sh.cell(row=hp, column=col_idx, value=hdr)
        hc.fill = slate_fill
        hc.font = white_bold
        hc.alignment = wrap_mid
        hc.border = cell_border
    ws_sh.row_dimensions[hp].height = 25
    hp += 1
    for s_idx, s_item in enumerate(state.copy_kit.get("story_sequence", []), start=1):
        vals = [
            f"Frame {_cell(s_item.get('frame', ''))}",
            _cell(s_item.get("sticker", "")),
            _cell(s_item.get("copy", "")),
        ]
        for col_idx, v in enumerate(vals, start=1):
            ws_sh.cell(row=hp, column=col_idx, value=v)
        _apply_row_style(ws_sh, hp, 3, fill=zebra_fill if s_idx % 2 == 0 else None)
        ws_sh.row_dimensions[hp].height = _auto_row_height(vals, sh_widths, min_height=28)
        hp += 1

    ws_sh.row_dimensions[hp].height = 16
    hp += 1
    _style_section_banner(ws_sh, hp, "HASHTAG CLUSTERS", 3, fill=navy_fill)
    hp += 1
    for col_idx, hdr in enumerate(["Cluster", "Tags", ""], start=1):
        hc = ws_sh.cell(row=hp, column=col_idx, value=hdr)
        hc.fill = slate_fill
        hc.font = white_bold
        hc.alignment = wrap_mid
        hc.border = cell_border
    ws_sh.merge_cells(start_row=hp, start_column=2, end_row=hp, end_column=3)
    ws_sh.row_dimensions[hp].height = 25
    hp += 1
    for t_idx, (cluster, tlist) in enumerate(state.copy_kit.get("hashtags", {}).items(), start=1):
        c_val = _cell(cluster)
        t_val = _cell(tlist)
        ws_sh.cell(row=hp, column=1, value=c_val)
        ws_sh.merge_cells(start_row=hp, start_column=2, end_row=hp, end_column=3)
        ws_sh.cell(row=hp, column=2, value=t_val)
        _apply_row_style(ws_sh, hp, 3, fill=zebra_fill if t_idx % 2 == 0 else None)
        ws_sh.cell(row=hp, column=1).font = label_font
        ws_sh.row_dimensions[hp].height = _auto_row_height([c_val, t_val], [sh_widths[0], sum(sh_widths[1:])], min_height=28)
        hp += 1

    # Sheet 6: KPIs & QA Scorecard
    ws_kpi = wb.create_sheet("KPIs & QA Scorecard")
    kpi_widths = [24, 32, 32, 36]
    for col_idx, w in enumerate(kpi_widths, start=1):
        ws_kpi.column_dimensions[ws_kpi.cell(row=1, column=col_idx).column_letter].width = w

    kp = 1
    _style_section_banner(ws_kpi, kp, "FUNNEL KPIs", 4, fill=navy_fill)
    kp += 1
    for col_idx, hdr in enumerate(["Stage", "Metric", "Why It Matters", ""], start=1):
        hc = ws_kpi.cell(row=kp, column=col_idx, value=hdr)
        hc.fill = slate_fill
        hc.font = white_bold
        hc.alignment = wrap_mid
        hc.border = cell_border
    ws_kpi.merge_cells(start_row=kp, start_column=3, end_row=kp, end_column=4)
    ws_kpi.row_dimensions[kp].height = 25
    kp += 1
    for k_idx, kpi in enumerate(state.growth_plan.get("kpis", []), start=1):
        v1, v2, v3 = _cell(kpi.get("stage", "")), _cell(kpi.get("metric", "")), _cell(kpi.get("why_it_matters", ""))
        ws_kpi.cell(row=kp, column=1, value=v1)
        ws_kpi.cell(row=kp, column=2, value=v2)
        ws_kpi.merge_cells(start_row=kp, start_column=3, end_row=kp, end_column=4)
        ws_kpi.cell(row=kp, column=3, value=v3)
        _apply_row_style(ws_kpi, kp, 4, fill=zebra_fill if k_idx % 2 == 0 else None)
        ws_kpi.row_dimensions[kp].height = _auto_row_height([v1, v2, v3], [kpi_widths[0], kpi_widths[1], sum(kpi_widths[2:])], min_height=28)
        kp += 1

    ws_kpi.row_dimensions[kp].height = 16
    kp += 1
    _style_section_banner(ws_kpi, kp, "A/B TEST BACKLOG", 4, fill=navy_fill)
    kp += 1
    for col_idx, hdr in enumerate(["Variable", "Variant A", "Variant B", "Success Metric"], start=1):
        hc = ws_kpi.cell(row=kp, column=col_idx, value=hdr)
        hc.fill = slate_fill
        hc.font = white_bold
        hc.alignment = wrap_mid
        hc.border = cell_border
    ws_kpi.row_dimensions[kp].height = 25
    kp += 1
    for a_idx, ab in enumerate(state.growth_plan.get("ab_tests", []), start=1):
        vals = [_cell(ab.get(key, "")) for key in ("variable", "variant_a", "variant_b", "success_metric")]
        for col_idx, v in enumerate(vals, start=1):
            ws_kpi.cell(row=kp, column=col_idx, value=v)
        _apply_row_style(ws_kpi, kp, 4, fill=zebra_fill if a_idx % 2 == 0 else None)
        ws_kpi.row_dimensions[kp].height = _auto_row_height(vals, kpi_widths, min_height=30)
        kp += 1

    ws_kpi.row_dimensions[kp].height = 16
    kp += 1
    _style_section_banner(ws_kpi, kp, "DISTRIBUTION TACTICS", 4, fill=slate_fill)
    kp += 1
    for t_idx, tip in enumerate(state.growth_plan.get("distribution_tips", []), start=1):
        t_val = f"• {_cell(tip)}"
        ws_kpi.merge_cells(start_row=kp, start_column=1, end_row=kp, end_column=4)
        ws_kpi.cell(row=kp, column=1, value=t_val)
        _apply_row_style(ws_kpi, kp, 4, fill=zebra_fill if t_idx % 2 == 0 else None)
        ws_kpi.row_dimensions[kp].height = _auto_row_height([t_val], [sum(kpi_widths)], min_height=26)
        kp += 1

    ws_kpi.row_dimensions[kp].height = 16
    kp += 1
    overall = state.critique.get("overall_score", "N/A")
    verdict = _cell(state.critique.get("verdict", ""))
    _style_section_banner(ws_kpi, kp, f"BRAND CRITIC QA SCORECARD — {overall}/10 ({verdict})", 4, fill=navy_fill)
    kp += 1
    for col_idx, hdr in enumerate(["Dimension", "Score", "Reviewer Note", ""], start=1):
        hc = ws_kpi.cell(row=kp, column=col_idx, value=hdr)
        hc.fill = slate_fill
        hc.font = white_bold
        hc.alignment = wrap_mid
        hc.border = cell_border
    ws_kpi.merge_cells(start_row=kp, start_column=3, end_row=kp, end_column=4)
    ws_kpi.row_dimensions[kp].height = 25
    kp += 1
    for s_idx, sc in enumerate(state.critique.get("scores", []), start=1):
        v1, v2, v3 = _cell(sc.get("dimension", "")), f"{_cell(sc.get('score', ''))}/10", _cell(sc.get("note", ""))
        ws_kpi.cell(row=kp, column=1, value=v1)
        ws_kpi.cell(row=kp, column=2, value=v2)
        ws_kpi.merge_cells(start_row=kp, start_column=3, end_row=kp, end_column=4)
        ws_kpi.cell(row=kp, column=3, value=v3)
        _apply_row_style(ws_kpi, kp, 4, fill=zebra_fill if s_idx % 2 == 0 else None)
        ws_kpi.row_dimensions[kp].height = _auto_row_height([v1, v2, v3], [kpi_widths[0], kpi_widths[1], sum(kpi_widths[2:])], min_height=26)
        kp += 1

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
