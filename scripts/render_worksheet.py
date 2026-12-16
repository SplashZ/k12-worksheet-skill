#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
通用多学科 A4 练习卷 PDF 渲染引擎（零第三方 Python 依赖）。

输入：标准化 JSON 试卷描述文件（包含元信息 + 多份 sheets，每份支持多页及多题型区块）
输出：严格按规范目录输出两套文件（试卷与答案分离）：
  <out-dir>/<学段>/<年级>/<科目>/<YYYY-MM-DD>/题目/{前缀}_样卷_1份.pdf
  <out-dir>/<学段>/<年级>/<科目>/<YYYY-MM-DD>/答案/{前缀}_样卷_1份_答案.pdf
  <out-dir>/<学段>/<年级>/<科目>/<YYYY-MM-DD>/题目/{前缀}_完整{N}份.pdf
  <out-dir>/<学段>/<年级>/<科目>/<YYYY-MM-DD>/答案/{前缀}_完整{N}份_答案.pdf

内置 8 种小学高频专用排版区块（section.type）：
  1. calc_grid       : 口算网格（4列×30行等，支持每5行虚线/列间点线/横线或方框或括号作答）
  2. vertical_calc   : 竖式/脱式大留白计算格
  3. pinyin_tianzige : 语文看拼音写词语（标准拼音四线三格 + 虚线十字田字格）
  4. english_lines   : 英语四线三格抄写/默写
  5. choice          : 选择题（支持单行/双列选项与括号填入）
  6. fill_blank      : 填空/默写/判断题（支持 underline / parens / judge）
  7. word_problem    : 应用题/解答题/阅读理解（支持阅读材料框 + 多行横线或空白答题区）
  8. matching        : 连线题（左右双列圆点配对）
"""

from __future__ import annotations

import argparse
import datetime
import html
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from history_store import WorksheetHistory, normalize_fingerprint


def find_browser_executable() -> str:
    """查找系统可用的 Chrome 或 Edge 可执行文件用于无头导出 PDF。"""
    candidates = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    for path in candidates:
        if os.path.exists(path):
            return path
    for name in ("chrome", "msedge", "chromium", "google-chrome"):
        found = shutil.which(name)
        if found:
            return found
    raise FileNotFoundError("未找到 Chrome 或 Microsoft Edge，无法导出 PDF。")


def html_to_pdf(html_content: str, pdf_path: Path, browser_exe: str) -> None:
    """调用无头 Chrome/Edge 将 HTML 精确导出为无默认页眉页脚的 A4 PDF。"""
    with tempfile.TemporaryDirectory() as tmpdir:
        html_file = Path(tmpdir) / "worksheet.html"
        html_file.write_text(html_content, encoding="utf-8")
        file_url = html_file.resolve().as_uri()
        pdf_path.parent.mkdir(parents=True, exist_ok=True)

        cmd = [
            browser_exe,
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            "--no-pdf-header-footer",
            f"--print-to-pdf={str(pdf_path.resolve())}",
            file_url,
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        if res.returncode != 0 or not pdf_path.exists():
            raise RuntimeError(
                f"导出 PDF 失败 (code={res.returncode}):\n{res.stderr}\n{res.stdout}"
            )


def _format_math_expr_html(expr: str) -> str:
    """将算式字符串美化为标准印刷体（真减号 −、乘号 ×、除号 ÷ 与等宽数字）。"""
    s = expr.strip()
    # 替换被空白包围的运算符或常规符号
    s = re.sub(r"\s*-\s*", " − ", s)
    s = re.sub(r"\s*\+\s*", " + ", s)
    s = re.sub(r"\s*\*\s*", " × ", s)
    s = re.sub(r"\s*/\s*", " ÷ ", s)
    s = re.sub(r"\s*=\s*", " = ", s)
    tokens = s.split()
    parts: List[str] = []
    for tok in tokens:
        if tok in ("+", "−", "×", "÷"):
            parts.append(f'<span class="op">{html.escape(tok)}</span>')
        elif tok == "=":
            parts.append('<span class="eq">=</span>')
        else:
            parts.append(f'<span class="n">{html.escape(tok)}</span>')
    return "".join(parts)


def _format_blanks_html(text: str, answers: Optional[List[str]], with_answers: bool) -> str:
    """将文本中的 ____ 或 ( ) 渲染为规整作答线/括号，答案版自动红字回填。"""
    escaped = html.escape(text)
    ans_iter = iter(answers or [])

    def repl_underline(match: re.Match) -> str:
        length = len(match.group(0))
        width_mm = max(14, min(48, length * 3.5))
        if with_answers:
            val = html.escape(next(ans_iter, ""))
            return f'<span class="inline-blank" style="min-width:{width_mm}mm;"><span class="ans-val">{val}</span></span>'
        return f'<span class="inline-blank" style="min-width:{width_mm}mm;"></span>'

    # 匹配 3 个及以上连续下划线
    out = re.sub(r"_{3,}", repl_underline, escaped)
    return out


def _render_section_calc_grid(sec: Dict[str, Any], with_answers: bool) -> str:
    cols = int(sec.get("columns", 4))
    group_rows = int(sec.get("group_rows", 5))
    answer_style = sec.get("answer_style", "underline")  # underline | box | parens
    fill_page = bool(sec.get("fill_page", False))
    font_size = float(sec.get("font_size_pt", 10.8))
    items: List[Dict[str, Any]] = sec.get("items", [])

    rows: List[List[Dict[str, Any]]] = [
        items[i : i + cols] for i in range(0, len(items), cols)
    ]
    rows_html: List[str] = []
    for r_idx, row_items in enumerate(rows):
        row_cls = ["calc-row"]
        if group_rows > 0 and (r_idx + 1) % group_rows == 0 and r_idx != len(rows) - 1:
            row_cls.append("calc-row-group-end")
        cells: List[str] = []
        for item in row_items:
            raw_expr = str(item.get("expr", ""))
            ans_str = html.escape(str(item.get("answer", "")))
            ans_span = f'<span class="ans-val">{ans_str}</span>' if with_answers else ""
            # 支持括号求未知数（如 "8 + ( ) = 15"）：直接将作答槽嵌在括号内，不再在末尾加多余横线
            if re.search(r"[（(]\s*[）)]", raw_expr):
                parts = re.split(r"[（(]\s*[）)]", raw_expr, maxsplit=1)
                left_html = _format_math_expr_html(parts[0])
                right_html = _format_math_expr_html(parts[1])
                slot = f'<span class="ans-parens">（<span class="ans-parens-inner">{ans_span}</span>）</span>'
                cells.append(
                    f'<div class="calc-cell"><span class="expr" style="font-size:{font_size}pt;">'
                    f'{left_html}{slot}{right_html}</span></div>'
                )
            else:
                expr_html = _format_math_expr_html(raw_expr)
                if answer_style == "box":
                    ans_box = f'<span class="ans-box">{ans_span}</span>'
                elif answer_style == "parens":
                    ans_box = f'<span class="ans-parens">（<span class="ans-parens-inner">{ans_span}</span>）</span>'
                else:
                    ans_box = f'<span class="ans-line">{ans_span}</span>'
                cells.append(
                    f'<div class="calc-cell"><span class="expr" style="font-size:{font_size}pt;">{expr_html}</span>{ans_box}</div>'
                )
        # 补齐末尾空单元格
        for _ in range(cols - len(row_items)):
            cells.append('<div class="calc-cell calc-cell-empty"></div>')
        rows_html.append(
            f'<div class="{" ".join(row_cls)}" style="grid-template-columns:repeat({cols},1fr);">{"".join(cells)}</div>'
        )

    grid_cls = "calc-grid calc-grid-fill" if fill_page else "calc-grid"
    return f'<div class="{grid_cls}">{"".join(rows_html)}</div>'


def _render_section_vertical_calc(sec: Dict[str, Any], with_answers: bool) -> str:
    cols = int(sec.get("columns", 3))
    box_h = float(sec.get("box_height_mm", 34))
    items: List[Dict[str, Any]] = sec.get("items", [])
    cells: List[str] = []
    for idx, item in enumerate(items, start=1):
        expr = _format_math_expr_html(str(item.get("expr", "")))
        ans = html.escape(str(item.get("answer", "")))
        steps = html.escape(str(item.get("steps", "")))
        ans_block = ""
        if with_answers:
            detail = f'<div class="vcalc-steps">{steps}</div>' if steps else ""
            ans_block = f'<div class="vcalc-ans">答案：{ans}{detail}</div>'
        cells.append(
            f'<div class="vcalc-card" style="min-height:{box_h}mm;">'
            f'<div class="vcalc-expr"><span class="q-num">{idx}.</span> <span class="expr">{expr}</span></div>'
            f'{ans_block}'
            f'</div>'
        )
    return f'<div class="vcalc-grid" style="grid-template-columns:repeat({cols},1fr);">{"".join(cells)}</div>'


def _render_tianzige_svg(char: str, size_mm: float, with_answer: bool) -> str:
    """绘制标准虚线十字田字格，答案模式红字楷体居中。"""
    char_html = (
        f'<span class="tzg-char">{html.escape(char)}</span>'
        if (with_answer and char)
        else ""
    )
    return (
        f'<div class="tzg-box" style="width:{size_mm}mm;height:{size_mm}mm;">'
        f'<svg class="tzg-svg" viewBox="0 0 100 100" preserveAspectRatio="none">'
        f'<rect x="1" y="1" width="98" height="98" fill="none" stroke="#333" stroke-width="2.2"/>'
        f'<line x1="50" y1="2" x2="50" y2="98" stroke="#999" stroke-width="1.5" stroke-dasharray="5,4"/>'
        f'<line x1="2" y1="50" x2="98" y2="50" stroke="#999" stroke-width="1.5" stroke-dasharray="5,4"/>'
        f'</svg>'
        f'{char_html}'
        f'</div>'
    )


def _render_section_pinyin_tianzige(sec: Dict[str, Any], with_answers: bool) -> str:
    cols = int(sec.get("columns", 4))
    size_mm = float(sec.get("grid_size_mm", 12.5))
    items: List[Dict[str, Any]] = sec.get("items", [])

    cards: List[str] = []
    for item in items:
        pinyin_list = item.get("pinyin", [])
        if isinstance(pinyin_list, str):
            pinyin_list = pinyin_list.split()
        answer = str(item.get("answer", ""))
        chars = list(answer)
        n_chars = max(len(pinyin_list), len(chars), 1)
        char_cols: List[str] = []
        for i in range(n_chars):
            py = html.escape(pinyin_list[i] if i < len(pinyin_list) else "")
            ch = chars[i] if i < len(chars) else ""
            char_cols.append(
                f'<div class="py-char-unit" style="width:{size_mm}mm;">'
                f'<div class="py-stave"><span class="py-text">{py}</span></div>'
                f'{_render_tianzige_svg(ch, size_mm, with_answers)}'
                f'</div>'
            )
        cards.append(f'<div class="py-word-card">{"".join(char_cols)}</div>')

    return f'<div class="py-grid" style="grid-template-columns:repeat({cols},1fr);">{"".join(cards)}</div>'


def _render_section_english_lines(sec: Dict[str, Any], with_answers: bool) -> str:
    cols = int(sec.get("columns", 2))
    items: List[Dict[str, Any]] = sec.get("items", [])
    rows: List[str] = []
    for idx, item in enumerate(items, start=1):
        prompt = html.escape(str(item.get("prompt", "")))
        ans = html.escape(str(item.get("answer", "")))
        ans_span = f'<span class="en-ans">{ans}</span>' if with_answers else ""
        rows.append(
            f'<div class="en-item">'
            f'<div class="en-prompt"><span class="q-num">{idx}.</span> {prompt}</div>'
            f'<div class="en-stave">'
            f'<div class="en-l1"></div><div class="en-l2"></div>'
            f'<div class="en-l3"></div><div class="en-l4"></div>'
            f'{ans_span}'
            f'</div>'
            f'</div>'
        )
    return f'<div class="en-grid" style="grid-template-columns:repeat({cols},1fr);">{"".join(rows)}</div>'


def _render_section_choice(sec: Dict[str, Any], with_answers: bool) -> str:
    opt_cols = int(sec.get("option_columns", 4))
    items: List[Dict[str, Any]] = sec.get("items", [])
    blocks: List[str] = []
    for idx, item in enumerate(items, start=1):
        stem = html.escape(str(item.get("stem", "")))
        ans = html.escape(str(item.get("answer", "")))
        explanation = html.escape(str(item.get("explanation", "")))
        ans_tag = f'<span class="ans-val">{ans}</span>' if with_answers else "&nbsp;&nbsp;&nbsp;&nbsp;"
        # 如果题干里含 （ ） 或 ( ) 自动替换为带答案括号，否则附加在末尾
        if re.search(r"[（(]\s*[）)]", stem):
            stem_rendered = re.sub(r"[（(]\s*[）)]", f"（ {ans_tag} ）", stem, count=1)
        else:
            stem_rendered = f"{stem}（ {ans_tag} ）"
        opts = [
            f'<div class="choice-opt">{html.escape(str(o))}</div>'
            for o in item.get("options", [])
        ]
        exp_html = (
            f'<div class="choice-exp">解析：{explanation}</div>'
            if (with_answers and explanation)
            else ""
        )
        blocks.append(
            f'<div class="choice-item">'
            f'<div class="choice-stem"><span class="q-num">{idx}.</span> {stem_rendered}</div>'
            f'<div class="choice-opts" style="grid-template-columns:repeat({opt_cols},1fr);">{"".join(opts)}</div>'
            f'{exp_html}'
            f'</div>'
        )
    return f'<div class="choice-list">{"".join(blocks)}</div>'


def _render_section_fill_blank(sec: Dict[str, Any], with_answers: bool) -> str:
    cols = int(sec.get("columns", 1))
    style = sec.get("style", "underline")  # underline | judge
    items: List[Dict[str, Any]] = sec.get("items", [])
    blocks: List[str] = []
    for idx, item in enumerate(items, start=1):
        prompt = str(item.get("prompt", ""))
        raw_ans = item.get("answer", "")
        ans_list = raw_ans if isinstance(raw_ans, list) else [str(raw_ans)]
        if style == "judge":
            mark = html.escape(ans_list[0]) if with_answers else "&nbsp;&nbsp;&nbsp;&nbsp;"
            ans_span = f'<span class="ans-val">{mark}</span>' if with_answers else mark
            blocks.append(
                f'<div class="fb-item fb-judge">'
                f'<span class="fb-text"><span class="q-num">{idx}.</span> {html.escape(prompt)}</span>'
                f'<span class="judge-box">（ {ans_span} ）</span>'
                f'</div>'
            )
        else:
            if "___" in prompt:
                rendered = _format_blanks_html(prompt, ans_list, with_answers)
            else:
                val = html.escape(" / ".join(ans_list)) if with_answers else ""
                ans_span = f'<span class="ans-val">{val}</span>' if with_answers else ""
                rendered = f'{html.escape(prompt)} <span class="inline-blank inline-blank-wide">{ans_span}</span>'
            blocks.append(
                f'<div class="fb-item"><span class="q-num">{idx}.</span> {rendered}</div>'
            )
    return f'<div class="fb-grid" style="grid-template-columns:repeat({cols},1fr);">{"".join(blocks)}</div>'


def _render_section_word_problem(sec: Dict[str, Any], with_answers: bool) -> str:
    passage = sec.get("passage")
    passage_html = ""
    if passage:
        passage_title = html.escape(str(sec.get("passage_title", "")))
        title_part = f'<div class="passage-title">{passage_title}</div>' if passage_title else ""
        paras = "".join(
            f"<p>{html.escape(line)}</p>"
            for line in str(passage).splitlines()
            if line.strip()
        )
        passage_html = f'<div class="passage-box">{title_part}{paras}</div>'

    items: List[Dict[str, Any]] = sec.get("items", [])
    blocks: List[str] = []
    for idx, item in enumerate(items, start=1):
        prompt = html.escape(str(item.get("prompt", "")))
        ans = html.escape(str(item.get("answer", "")))
        lines = int(item.get("answer_lines", sec.get("answer_lines", 0)))
        work_h = float(item.get("work_height_mm", sec.get("work_height_mm", 26)))
        if lines > 0:
            lines_html = "".join('<div class="wp-write-line"></div>' for _ in range(lines))
            area = (
                f'<div class="wp-ans-box">{ans}</div>'
                if with_answers
                else f'<div class="wp-lines">{lines_html}</div>'
            )
        else:
            area = (
                f'<div class="wp-ans-box" style="min-height:{max(14.0, work_h * 0.5)}mm;">参考解答：{ans}</div>'
                if with_answers
                else f'<div class="wp-work-area" style="height:{work_h}mm;"></div>'
            )
        blocks.append(
            f'<div class="wp-item">'
            f'<div class="wp-prompt"><span class="q-num">{idx}.</span> {prompt}</div>'
            f'{area}'
            f'</div>'
        )
    return f'{passage_html}<div class="wp-list">{"".join(blocks)}</div>'


def _render_section_matching(sec: Dict[str, Any], with_answers: bool) -> str:
    left_items: List[str] = sec.get("left", [])
    right_items: List[str] = sec.get("right", [])
    pairs: List[str] = sec.get("answer_pairs", [])
    n = max(len(left_items), len(right_items))
    rows: List[str] = []
    for i in range(n):
        l_txt = html.escape(str(left_items[i])) if i < len(left_items) else ""
        r_txt = html.escape(str(right_items[i])) if i < len(right_items) else ""
        rows.append(
            f'<div class="match-row">'
            f'<div class="match-left">{l_txt}</div>'
            f'<div class="match-dot">●</div>'
            f'<div class="match-gap"></div>'
            f'<div class="match-dot">●</div>'
            f'<div class="match-right">{r_txt}</div>'
            f'</div>'
        )
    ans_html = ""
    if with_answers and pairs:
        ans_html = (
            '<div class="match-ans">参考连线：'
            + "　|　".join(html.escape(str(p)) for p in pairs)
            + "</div>"
        )
    return f'<div class="match-box">{"".join(rows)}{ans_html}</div>'


def _render_section_number_ray(sec: Dict[str, Any], with_answers: bool) -> str:
    """
    沪教版特色：数射线（Number Ray）矢量区块。
    支持两种玩法（可同时使用）：
    - 补缺数：指定 start, end, step(默认1), blanks([4, 9, 13])
    - 看跳格列算式：指定 jumps([{"from": 4, "to": 11, "label": "+7"}, ...]) 与 equation_prompt / answer
    """
    items: List[Dict[str, Any]] = sec.get("items", [])
    blocks: List[str] = []
    for idx, item in enumerate(items, start=1):
        start = int(item.get("start", 0))
        end = int(item.get("end", 20))
        step = int(item.get("step", 1))
        blanks = set(item.get("blanks", []))
        jumps: List[Dict[str, Any]] = item.get("jumps", [])
        prompt = str(item.get("prompt", ""))
        eq_prompt = str(item.get("equation_prompt", ""))
        eq_ans = str(item.get("answer", ""))

        ticks = list(range(start, end + 1, step))
        n_ticks = max(len(ticks) - 1, 1)
        svg_w = 680.0
        has_jumps = len(jumps) > 0
        ray_y = 74.0 if has_jumps else 26.0
        svg_h = 108.0 if has_jumps else 62.0
        pad_l = 24.0
        pad_r = 34.0
        usable_w = svg_w - pad_l - pad_r

        def x_of(val: float) -> float:
            return pad_l + ((val - start) / (end - start)) * usable_w if end > start else pad_l

        svg_parts: List[str] = [
            f'<defs><marker id="nr-arrow-{idx}" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto">'
            f'<polygon points="0,0 7,3.5 0,7" fill="#333"/></marker>'
            f'<marker id="nr-jarrow-r-{idx}" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
            f'<polygon points="0,0 6,3 0,6" fill="#2563eb"/></marker>'
            f'<marker id="nr-jarrow-l-{idx}" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">'
            f'<polygon points="0,0 6,3 0,6" fill="#d97706"/></marker></defs>',
            f'<line x1="{pad_l - 8:.1f}" y1="{ray_y:.1f}" x2="{svg_w - 10:.1f}" y2="{ray_y:.1f}" '
            f'stroke="#222" stroke-width="1.8" marker-end="url(#nr-arrow-{idx})"/>',
        ]

        # 刻度与数字 / 填空框
        for t in ticks:
            tx = x_of(t)
            is_major = (t % 5 == 0) or (t == start) or (t == end)
            t_len = 8.0 if is_major else 5.5
            svg_parts.append(
                f'<line x1="{tx:.1f}" y1="{ray_y - t_len:.1f}" x2="{tx:.1f}" y2="{ray_y + 3:.1f}" '
                f'stroke="#222" stroke-width="{"1.5" if is_major else "1.1"}"/>'
            )
            if t in blanks:
                bx = tx - 12.0
                by = ray_y + 8.0
                svg_parts.append(
                    f'<rect x="{bx:.1f}" y="{by:.1f}" width="24" height="20" rx="2.5" '
                    f'fill="{"#fffafa" if with_answers else "#fff"}" stroke="#555" stroke-width="1.1"/>'
                )
                if with_answers:
                    svg_parts.append(
                        f'<text x="{tx:.1f}" y="{by + 14.5:.1f}" text-anchor="middle" '
                        f'font-size="13" font-weight="700" fill="#c62828">{t}</text>'
                    )
            else:
                svg_parts.append(
                    f'<text x="{tx:.1f}" y="{ray_y + 21:.1f}" text-anchor="middle" '
                    f'font-size="12" fill="#222">{t}</text>'
                )

        # 跳格弧线：按次序分层拉高，右跳蓝色、左跳橙色，避免双向跳格互相遮挡
        for j_i, jp in enumerate(jumps):
            x1 = x_of(float(jp["from"]))
            x2 = x_of(float(jp["to"]))
            mid_x = (x1 + x2) / 2.0
            going_right = x2 >= x1
            color = "#2563eb" if going_right else "#d97706"
            marker = f"nr-jarrow-r-{idx}" if going_right else f"nr-jarrow-l-{idx}"
            arc_h = 28.0 + j_i * 26.0
            ctrl_y = max(14.0, ray_y - arc_h)
            svg_parts.append(
                f'<path d="M {x1:.1f} {ray_y - 6:.1f} Q {mid_x:.1f} {ctrl_y:.1f} {x2:.1f} {ray_y - 8:.1f}" '
                f'fill="none" stroke="{color}" stroke-width="1.6" stroke-dasharray="4,2" '
                f'marker-end="url(#{marker})"/>'
            )
            lbl = html.escape(str(jp.get("label", "")))
            if lbl:
                peak_y = (ray_y - 6 + 2 * ctrl_y + ray_y - 8) / 4.0 - 4.0
                svg_parts.append(
                    f'<text x="{mid_x:.1f}" y="{peak_y:.1f}" text-anchor="middle" '
                    f'font-size="11.5" font-weight="700" fill="{color}">{lbl}</text>'
                )

        prompt_html = (
            f'<div class="nr-prompt"><span class="q-num">{idx}.</span> {html.escape(prompt)}</div>'
            if prompt
            else f'<div class="nr-prompt"><span class="q-num">{idx}.</span></div>'
        )
        eq_html = ""
        if eq_prompt or eq_ans:
            ans_span = f'<span class="ans-val">{html.escape(eq_ans)}</span>' if with_answers else ""
            eq_html = (
                f'<div class="nr-eq">{html.escape(eq_prompt or "算式：")}'
                f'<span class="inline-blank" style="min-width:56mm;">{ans_span}</span></div>'
            )

        blocks.append(
            f'<div class="nr-item">'
            f'{prompt_html}'
            f'<svg class="nr-svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" width="100%">{"".join(svg_parts)}</svg>'
            f'{eq_html}'
            f'</div>'
        )
    return f'<div class="nr-list">{"".join(blocks)}</div>'


def _render_section_number_wall(sec: Dict[str, Any], with_answers: bool) -> str:
    """
    沪教版特色：数砖墙（数字金字塔）矢量区块。
    规则：下方相邻两格之和等于上方一格，内置算术合法性校验。
    """
    cols = int(sec.get("columns", 3))
    items: List[Dict[str, Any]] = sec.get("items", [])
    cards: List[str] = []

    for idx, item in enumerate(items, start=1):
        display: List[List[Optional[int]]] = item.get("display", [])
        solution: List[List[int]] = item.get("solution", [])
        if not display or len(display) != len(solution):
            raise ValueError(f"number_wall 第 {idx} 题 display 与 solution 层数不一致。")

        # 自动校验每层算术关系：上格 = 左下 + 右下
        for r in range(len(solution) - 1):
            for c in range(len(solution[r])):
                expected = solution[r + 1][c] + solution[r + 1][c + 1]
                if solution[r][c] != expected:
                    raise ValueError(
                        f"number_wall 第 {idx} 题算术校验失败：第 {r+1} 层第 {c+1} 格为 "
                        f"{solution[r][c]}，但下方之和为 {solution[r+1][c]}+{solution[r+1][c+1]}={expected}"
                    )

        n_rows = len(display)
        bottom_cols = len(display[-1])
        brick_w = 42.0
        brick_h = 26.0
        svg_w = bottom_cols * brick_w + 8.0
        svg_h = n_rows * brick_h + 8.0

        rects: List[str] = []
        for r in range(n_rows):
            row_len = len(display[r])
            offset_x = (svg_w - row_len * brick_w) / 2.0
            y = 4.0 + r * brick_h
            for c in range(row_len):
                x = offset_x + c * brick_w
                disp_val = display[r][c]
                sol_val = solution[r][c]
                is_blank = disp_val is None
                fill = "#fffafa" if (is_blank and with_answers) else ("#ffffff" if is_blank else "#f3f4f6")
                rects.append(
                    f'<rect x="{x:.1f}" y="{y:.1f}" width="{brick_w:.1f}" height="{brick_h:.1f}" '
                    f'fill="{fill}" stroke="#333" stroke-width="1.2"/>'
                )
                if not is_blank:
                    rects.append(
                        f'<text x="{x + brick_w / 2:.1f}" y="{y + brick_h * 0.68:.1f}" '
                        f'text-anchor="middle" font-size="13.5" font-weight="600" fill="#111">{disp_val}</text>'
                    )
                elif with_answers:
                    rects.append(
                        f'<text x="{x + brick_w / 2:.1f}" y="{y + brick_h * 0.68:.1f}" '
                        f'text-anchor="middle" font-size="13.5" font-weight="700" fill="#c62828">{sol_val}</text>'
                    )

        cards.append(
            f'<div class="nw-card">'
            f'<div class="nw-idx">({idx})</div>'
            f'<svg class="nw-svg" viewBox="0 0 {svg_w:.0f} {svg_h:.0f}" style="width:{min(54, bottom_cols * 14.5):.1f}mm;">{"".join(rects)}</svg>'
            f'</div>'
        )
    return f'<div class="nw-grid" style="grid-template-columns:repeat({cols},1fr);">{"".join(cards)}</div>'


def render_section(sec: Dict[str, Any], with_answers: bool) -> str:
    sec_type = sec.get("type", "fill_blank")
    sec_title = sec.get("title", "")
    title_html = (
        f'<div class="sec-title">{html.escape(str(sec_title))}</div>'
        if sec_title
        else ""
    )

    renderers = {
        "calc_grid": _render_section_calc_grid,
        "vertical_calc": _render_section_vertical_calc,
        "pinyin_tianzige": _render_section_pinyin_tianzige,
        "english_lines": _render_section_english_lines,
        "choice": _render_section_choice,
        "fill_blank": _render_section_fill_blank,
        "word_problem": _render_section_word_problem,
        "matching": _render_section_matching,
        "number_ray": _render_section_number_ray,
        "number_wall": _render_section_number_wall,
    }
    if sec_type not in renderers:
        raise ValueError(f"不支持的区块类型: {sec_type}")
    body = renderers[sec_type](sec, with_answers)
    fill_cls = " section-fill" if (sec_type == "calc_grid" and sec.get("fill_page")) else ""
    return f'<div class="section{fill_cls}">{title_html}{body}</div>'


PAGE_SIZES_MM: Dict[str, Tuple[float, float, str]] = {
    "A4": (210.0, 297.0, "A4 portrait"),
    "A4_LANDSCAPE": (297.0, 210.0, "A4 landscape"),
    "A3": (297.0, 420.0, "A3 portrait"),
    "A3_LANDSCAPE": (420.0, 297.0, "A3 landscape"),
    "B5": (176.0, 250.0, "B5 portrait"),
    "B4": (250.0, 353.0, "B4 portrait"),
    "LETTER": (215.9, 279.4, "letter portrait"),
}


def resolve_page_size(page_size: Optional[str]) -> Tuple[float, float, str]:
    """解析纸张规格，未指定时默认使用 A4 竖版。"""
    key = (page_size or "A4").strip().upper().replace(" ", "_").replace("-", "_")
    if key not in PAGE_SIZES_MM:
        raise ValueError(f"不支持的纸张格式: {page_size}，可选: {', '.join(PAGE_SIZES_MM)}")
    return PAGE_SIZES_MM[key]


def render_document_html(
    spec: Dict[str, Any],
    sheets: List[Dict[str, Any]],
    with_answers: bool,
    print_mode: str,
) -> str:
    """将完整试卷列表渲染为精确 HTML（默认 A4 竖版 210mm × 297mm）。"""
    title_prefix = str(spec.get("title", "小学练习卷"))
    subtitle = str(spec.get("subtitle", ""))
    total_score = spec.get("total_score", 100)
    page_w, page_h, css_page_size = resolve_page_size(spec.get("page_size"))
    is_duplex = print_mode == "duplex"

    # 预先展开所有页面以便计算总页数
    expanded_pages: List[Tuple[int, int, int, Dict[str, Any]]] = []
    for s_idx, sheet in enumerate(sheets, start=1):
        pages = sheet.get("pages", [])
        if is_duplex and len(pages) % 2 == 1:
            # 双面模式下若某份页数为奇数，自动补空白背页避免串份
            pages = list(pages) + [{"sections": [], "_blank": True}]
        for p_idx, page in enumerate(pages):
            expanded_pages.append((s_idx, p_idx, len(pages), page))

    total_pages = len(expanded_pages)
    pages_html: List[str] = []

    for global_p_num, (s_idx, p_idx, sheet_page_count, page) in enumerate(
        expanded_pages, start=1
    ):
        if page.get("_blank"):
            pages_html.append('<section class="page page-blank"></section>')
            continue

        is_first_page_of_sheet = p_idx == 0
        if is_duplex and sheet_page_count == 2:
            side_label = "正面" if p_idx == 0 else "背面"
            sheet_tag = f"第 {s_idx} 份 · {side_label}"
        elif sheet_page_count > 1:
            sheet_tag = f"第 {s_idx} 份 · 第 {p_idx + 1} 页"
        else:
            sheet_tag = f"第 {s_idx} 份"

        page_score = page.get("score", total_score)
        score_str = f" / {page_score}" if page_score else ""

        if with_answers:
            header_html = f"""
            <div class="header header-compact">
                <div class="title-inline">{html.escape(title_prefix)}（{sheet_tag}）<span class="badge">参考答案</span></div>
                <div class="meta-inline">按原卷位置一一对应</div>
            </div>
            """
        elif is_first_page_of_sheet:
            header_html = f"""
            <div class="header header-front">
                <div class="title">{html.escape(title_prefix)}（第 {s_idx} 份）</div>
                <div class="meta-row">
                    <span>姓名：<span class="blank blank-name"></span></span>
                    <span>日期：<span class="blank blank-sm"></span>月<span class="blank blank-sm"></span>日</span>
                    <span>用时：<span class="blank blank-sm"></span>分<span class="blank blank-sm"></span>秒</span>
                    <span>得分：<span class="blank blank-score"></span>{html.escape(score_str)}</span>
                </div>
            </div>
            """
        else:
            header_html = f"""
            <div class="header header-back">
                <div class="title-inline">{html.escape(title_prefix)}（{sheet_tag}）</div>
                <div class="meta-inline">
                    <span>用时：<span class="blank blank-sm"></span>分<span class="blank blank-sm"></span>秒</span>
                    <span class="meta-gap">得分：<span class="blank blank-score"></span>{html.escape(score_str)}</span>
                </div>
            </div>
            """

        sections_html = "".join(
            render_section(sec, with_answers) for sec in page.get("sections", [])
        )

        footer_left = (
            "参考答案 · 仅供家长批改核对"
            if with_answers
            else (subtitle or title_prefix)
        )
        footer_right = f"{sheet_tag}（第 {global_p_num} / {total_pages} 页）"

        pages_html.append(
            f"""
            <section class="page">
                {header_html}
                <div class="page-body">{sections_html}</div>
                <div class="footer">
                    <span>{html.escape(footer_left)}</span>
                    <span>{html.escape(footer_right)}</span>
                </div>
            </section>
            """
        )

    doc_title = f"{title_prefix}{' - 参考答案' if with_answers else ''}"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<title>{html.escape(doc_title)}</title>
<style>
  @page {{ size: {css_page_size}; margin: 0; }}
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  html, body {{
    width: {page_w}mm;
    background: #ffffff;
    color: #111111;
    font-family: "Microsoft YaHei", "PingFang SC", "SimHei", sans-serif;
    -webkit-print-color-adjust: exact;
    print-color-adjust: exact;
  }}

  .page {{
    width: {page_w}mm;
    height: {page_h}mm;
    padding: 8.5mm 10mm 7mm 10mm;
    display: flex;
    flex-direction: column;
    page-break-after: always;
    break-after: page;
    overflow: hidden;
  }}
  .page:last-child {{ page-break-after: auto; break-after: auto; }}

  /* 抬头 */
  .header {{
    flex-shrink: 0;
    border-bottom: 0.9pt solid #999999;
    margin-bottom: 2.5mm;
  }}
  .header-front {{ padding-bottom: 2.2mm; }}
  .header-front .title {{
    text-align: center;
    font-size: 13.8pt;
    font-weight: 700;
    letter-spacing: 0.6pt;
    margin-bottom: 2.5mm;
  }}
  .meta-row {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 9.2pt;
    color: #222;
    padding: 0 1mm;
  }}
  .header-back, .header-compact {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    padding-bottom: 1.8mm;
  }}
  .title-inline {{ font-size: 11pt; font-weight: 700; }}
  .meta-inline {{ font-size: 8.8pt; color: #333; }}
  .meta-gap {{ margin-left: 5mm; }}
  .badge {{
    display: inline-block;
    margin-left: 2.5mm;
    padding: 0.3mm 2mm;
    font-size: 8.5pt;
    font-weight: 700;
    color: #b71c1c;
    border: 0.8pt solid #b71c1c;
    border-radius: 1.2mm;
    vertical-align: 0.5pt;
  }}
  .blank {{
    display: inline-block;
    border-bottom: 0.75pt solid #444;
    height: 1em;
    vertical-align: -1.5pt;
  }}
  .blank-name {{ width: 22mm; }}
  .blank-sm {{ width: 8.5mm; margin: 0 0.8mm; }}
  .blank-score {{ width: 12mm; }}

  /* 页面主体与大题标题 */
  .page-body {{
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 3.5mm;
    min-height: 0;
  }}
  .section {{ display: flex; flex-direction: column; }}
  .section-fill {{ flex: 1; min-height: 0; }}
  .sec-title {{
    font-size: 10.6pt;
    font-weight: 700;
    color: #111;
    margin-bottom: 2.2mm;
    padding-left: 2mm;
    border-left: 2.4pt solid #333;
    line-height: 1.3;
  }}
  .q-num {{ font-weight: 600; color: #222; margin-right: 0.8mm; }}
  .ans-val {{
    color: #c62828;
    font-weight: 700;
    font-family: "Segoe UI", "Arial", "Microsoft YaHei", sans-serif;
  }}

  /* 1. 口算网格 */
  .calc-grid {{ display: flex; flex-direction: column; gap: 1.5mm; }}
  .calc-grid-fill {{ flex: 1; justify-content: space-between; gap: 0; }}
  .calc-row {{
    flex: 1;
    display: grid;
    column-gap: 4.8mm;
    align-items: center;
  }}
  .calc-row-group-end {{
    border-bottom: 0.45pt dashed #d8d8d8;
    padding-bottom: 0.5mm;
    margin-bottom: 0.5mm;
  }}
  .calc-cell {{
    display: flex;
    align-items: baseline;
    width: 100%;
    height: 100%;
    padding: 0 2.2mm 0 0.8mm;
    border-right: 0.4pt dotted #e4e4e4;
  }}
  .calc-cell:last-child {{ border-right: none; padding-right: 0.4mm; }}
  .expr {{
    display: inline-flex;
    align-items: baseline;
    white-space: nowrap;
    font-family: "Segoe UI", "Arial", "Microsoft YaHei", sans-serif;
    font-weight: 500;
    font-variant-numeric: tabular-nums;
    line-height: 1;
    flex-shrink: 0;
  }}
  .expr .op {{ padding: 0 1.2mm; }}
  .expr .eq {{ padding: 0 1.1mm 0 1.3mm; }}
  .ans-line {{
    flex: 1;
    min-width: 12mm;
    border-bottom: 0.8pt solid #555;
    height: 5.4mm;
    display: inline-flex;
    align-items: flex-end;
    justify-content: center;
    padding-bottom: 0.35mm;
    transform: translateY(-0.3mm);
  }}
  .ans-box {{
    display: inline-flex;
    align-items: center;
    justify-content: center;
    min-width: 13mm;
    height: 6.2mm;
    border: 0.75pt solid #666;
    border-radius: 1mm;
    margin-left: 0.6mm;
  }}
  .ans-parens {{
    display: inline-flex;
    align-items: baseline;
    font-size: 10.5pt;
    margin-left: 0.5mm;
  }}
  .ans-parens-inner {{
    display: inline-block;
    min-width: 10mm;
    text-align: center;
  }}

  /* 2. 竖式/脱式计算格 */
  .vcalc-grid {{ display: grid; gap: 3.5mm; }}
  .vcalc-card {{
    border: 0.6pt dashed #cccccc;
    border-radius: 1.5mm;
    padding: 2mm 2.8mm;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .vcalc-expr {{
    font-family: "Segoe UI", "Arial", "Microsoft YaHei", sans-serif;
    font-size: 11pt;
    font-weight: 500;
  }}
  .vcalc-ans {{
    font-size: 9.8pt;
    color: #c62828;
    font-weight: 700;
    margin-top: 2mm;
  }}
  .vcalc-steps {{
    font-size: 8.8pt;
    font-weight: 400;
    color: #b71c1c;
    margin-top: 0.8mm;
  }}

  /* 3. 语文拼音四线三格 + 田字格 */
  .py-grid {{
    display: grid;
    row-gap: 4.5mm;
    column-gap: 4mm;
    padding: 1mm 0;
  }}
  .py-word-card {{
    display: flex;
    justify-content: center;
    align-items: flex-end;
    gap: 1mm;
  }}
  .py-char-unit {{
    display: flex;
    flex-direction: column;
    align-items: center;
  }}
  .py-stave {{
    width: 100%;
    height: 6.2mm;
    margin-bottom: 1.1mm;
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
    /* 四线三格背景线 */
    background-image:
      linear-gradient(#c8c8c8, #c8c8c8),
      linear-gradient(#d8d8d8, #d8d8d8),
      linear-gradient(#d8d8d8, #d8d8d8),
      linear-gradient(#c8c8c8, #c8c8c8);
    background-size: 100% 0.45pt, 100% 0.45pt, 100% 0.45pt, 100% 0.45pt;
    background-position: 0 0%, 0 33%, 0 66%, 0 100%;
    background-repeat: no-repeat;
  }}
  .py-text {{
    font-family: "Arial", "Microsoft YaHei", sans-serif;
    font-size: 9.2pt;
    line-height: 1;
    color: #111;
    transform: translateY(-0.4mm);
  }}
  .tzg-box {{
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
  }}
  .tzg-svg {{
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }}
  .tzg-char {{
    position: relative;
    z-index: 1;
    font-family: "KaiTi", "STKaiti", "SimKai", serif;
    font-size: 22pt;
    line-height: 1;
    color: #c62828;
    font-weight: 600;
  }}

  /* 4. 英语四线三格 */
  .en-grid {{
    display: grid;
    column-gap: 7mm;
    row-gap: 4mm;
  }}
  .en-item {{ display: flex; flex-direction: column; gap: 1.2mm; }}
  .en-prompt {{ font-size: 9.8pt; color: #222; }}
  .en-stave {{
    position: relative;
    width: 100%;
    height: 11mm;
  }}
  .en-l1, .en-l2, .en-l3, .en-l4 {{
    position: absolute;
    left: 0; right: 0;
    height: 0;
  }}
  .en-l1 {{ top: 0; border-top: 0.6pt solid #999; }}
  .en-l2 {{ top: 33.3%; border-top: 0.55pt dashed #d89090; }}
  .en-l3 {{ top: 66.6%; border-top: 0.65pt solid #cc6666; }}
  .en-l4 {{ bottom: 0; border-top: 0.6pt solid #999; }}
  .en-ans {{
    position: absolute;
    left: 3mm;
    top: 2.2mm;
    font-family: "Century Gothic", "Avant Garde", "Arial", sans-serif;
    font-size: 13.8pt;
    line-height: 1;
    color: #c62828;
    font-weight: 500;
  }}

  /* 5. 选择题 */
  .choice-list {{ display: flex; flex-direction: column; gap: 2.8mm; }}
  .choice-stem {{ font-size: 10.2pt; line-height: 1.5; margin-bottom: 1.2mm; }}
  .choice-opts {{
    display: grid;
    column-gap: 4mm;
    row-gap: 1mm;
    padding-left: 5mm;
    font-size: 9.8pt;
    line-height: 1.45;
  }}
  .choice-exp {{
    font-size: 8.8pt;
    color: #b71c1c;
    padding-left: 5mm;
    margin-top: 0.8mm;
  }}

  /* 6. 填空/判断 */
  .fb-grid {{
    display: grid;
    column-gap: 6mm;
    row-gap: 2.6mm;
  }}
  .fb-item {{ font-size: 10.2pt; line-height: 1.75; }}
  .fb-judge {{
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 3mm;
  }}
  .judge-box {{ flex-shrink: 0; white-space: nowrap; }}
  .inline-blank {{
    display: inline-flex;
    align-items: flex-end;
    justify-content: center;
    border-bottom: 0.8pt solid #444;
    padding: 0 2mm 0.3mm 2mm;
    line-height: 1.2;
    vertical-align: baseline;
  }}
  .inline-blank-wide {{ min-width: 28mm; }}

  /* 7. 应用题/阅读理解 */
  .passage-box {{
    border: 0.7pt solid #bbbbbb;
    background: #fafafa;
    border-radius: 1.5mm;
    padding: 2.8mm 3.6mm;
    margin-bottom: 2.8mm;
    font-size: 9.8pt;
    line-height: 1.65;
  }}
  .passage-title {{
    text-align: center;
    font-weight: 700;
    font-size: 10.5pt;
    margin-bottom: 1.2mm;
  }}
  .passage-box p {{ text-indent: 2em; margin-bottom: 1mm; }}
  .passage-box p:last-child {{ margin-bottom: 0; }}
  .wp-list {{ display: flex; flex-direction: column; gap: 3.2mm; }}
  .wp-prompt {{ font-size: 10.2pt; line-height: 1.55; margin-bottom: 1.4mm; }}
  .wp-work-area {{
    border: 0.55pt dashed #d2d2d2;
    border-radius: 1.2mm;
    width: 100%;
  }}
  .wp-lines {{ display: flex; flex-direction: column; gap: 6.5mm; padding-top: 5mm; }}
  .wp-write-line {{ border-bottom: 0.75pt solid #666; width: 100%; }}
  .wp-ans-box {{
    border: 0.6pt dashed #e0a0a0;
    background: #fffafa;
    border-radius: 1.2mm;
    padding: 2mm 3mm;
    font-size: 9.6pt;
    line-height: 1.55;
    color: #c62828;
  }}

  /* 8. 连线题 */
  .match-box {{ display: flex; flex-direction: column; gap: 3mm; padding: 1mm 6mm; }}
  .match-row {{
    display: grid;
    grid-template-columns: 1fr auto 36mm auto 1fr;
    align-items: center;
    column-gap: 3mm;
    font-size: 10.2pt;
  }}
  .match-left {{ text-align: right; }}
  .match-right {{ text-align: left; }}
  .match-dot {{ font-size: 7pt; color: #333; }}
  .match-ans {{
    margin-top: 2mm;
    padding-top: 1.5mm;
    border-top: 0.5pt dashed #e0a0a0;
    font-size: 9.2pt;
    color: #c62828;
  }}

  /* 9. 沪教版：数射线 */
  .nr-list {{ display: flex; flex-direction: column; gap: 3mm; }}
  .nr-item {{ display: flex; flex-direction: column; gap: 1mm; }}
  .nr-prompt {{ font-size: 10pt; color: #222; }}
  .nr-svg {{ display: block; height: auto; }}
  .nr-eq {{ font-size: 10pt; color: #222; padding-left: 4mm; margin-top: 0.5mm; }}

  /* 10. 沪教版：数砖墙 */
  .nw-grid {{
    display: grid;
    column-gap: 4mm;
    row-gap: 4mm;
    align-items: center;
    justify-items: center;
    padding: 1mm 0;
  }}
  .nw-card {{
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 1.2mm;
  }}
  .nw-idx {{ font-size: 9pt; color: #555; }}
  .nw-svg {{ display: block; height: auto; }}

  /* 页脚 */
  .footer {{
    flex-shrink: 0;
    margin-top: 2mm;
    padding-top: 1.2mm;
    border-top: 0.5pt solid #dddddd;
    display: flex;
    justify-content: space-between;
    font-size: 7.8pt;
    color: #666666;
  }}
</style>
</head>
<body>
{"".join(pages_html)}
</body>
</html>
"""


def extract_fingerprints(sheets: List[Dict[str, Any]]) -> List[str]:
    """提取所有题目的去重指纹，用于单次批次内重复校验和跨天历史去重。"""
    fps: List[str] = []
    for sheet in sheets:
        for page in sheet.get("pages", []):
            for sec in page.get("sections", []):
                sec_type = sec.get("type", "")
                if sec_type == "matching":
                    left = sec.get("left", [])
                    right = sec.get("right", [])
                    if left or right:
                        fps.append(
                            normalize_fingerprint(
                                f"match:{'|'.join(map(str, left))}::{'|'.join(map(str, right))}"
                            )
                        )
                    continue
                for item in sec.get("items", []):
                    if sec_type == "choice":
                        opts = "|".join(map(str, item.get("options", [])))
                        key_src = f"{item.get('stem', '')}::{opts}"
                    elif sec_type == "number_ray":
                        key_src = f"{item.get('start',0)}-{item.get('end',20)}:{item.get('blanks')}:{item.get('jumps')}:{item.get('answer','')}"
                    elif sec_type == "number_wall":
                        key_src = f"{item.get('display')}:{item.get('solution')}"
                    else:
                        key_src = (
                            item.get("expr")
                            or item.get("stem")
                            or item.get("prompt")
                            or (" ".join(item.get("pinyin", [])) if isinstance(item.get("pinyin"), list) else item.get("pinyin"))
                            or item.get("answer")
                            or ""
                        )
                    if key_src:
                        fps.append(normalize_fingerprint(f"{sec_type}:{key_src}"))
    return fps


def render_from_spec(
    spec: Dict[str, Any],
    out_root: Path,
    print_mode: str,
    date_str: Optional[str] = None,
    sample_only: bool = False,
    ignore_history: bool = False,
    keep_html: bool = False,
) -> Dict[str, Tuple[Path, Path]]:
    """
    核心入口：按规范目录输出样卷与完整份数 PDF，并执行批次内及跨天去重校验。
    目录结构：<out_root>/<学段>/<年级>/<科目>/<YYYY-MM-DD>/题目/ 与 答案/
    """
    stage = str(spec.get("stage", "小学"))
    grade = str(spec.get("grade", "一年级"))
    subject = str(spec.get("subject", "综合"))
    prefix = str(spec.get("prefix") or f"{grade}{subject}_{spec.get('topic', '练习卷')}")
    date_val = date_str or str(spec.get("date") or datetime.date.today().strftime("%Y-%m-%d"))

    all_sheets: List[Dict[str, Any]] = spec.get("sheets", [])
    if not all_sheets:
        raise ValueError("JSON 中 sheets 不能为空。")

    target_sheets = all_sheets[:1] if sample_only else all_sheets
    batch_id = f"{date_val}:{prefix}"

    # 1. 批次内与跨天历史去重检查
    fps = extract_fingerprints(target_sheets)
    seen_local: Dict[str, int] = {}
    local_dups: List[str] = []
    for fp in fps:
        seen_local[fp] = seen_local.get(fp, 0) + 1
        if seen_local[fp] == 2:
            local_dups.append(fp)

    history = WorksheetHistory(out_root)
    cross_day_dups: List[str] = []
    if not ignore_history:
        prev_fps = history.get_previous_fingerprints(
            stage=stage, grade=grade, subject=subject, exclude_batch_id=batch_id
        )
        cross_day_dups = [fp for fp in set(fps) if fp in prev_fps]

    print(
        f"去重巡检：共 {len(fps)} 题 | 本批内重复={len(local_dups)} | "
        f"跨天历史重复={len(cross_day_dups)}"
    )
    if local_dups:
        print(f"  [提示] 本批内重复指纹示例：{local_dups[:5]}")
    if cross_day_dups:
        print(f"  [提示] 跨天历史重复指纹示例：{cross_day_dups[:5]}")

    # 2. 按严格规范构建目录：<工作区>/<学段>/<年级>/<科目>/<YYYY-MM-DD>/{题目,答案}
    base_dir = Path(out_root) / stage / grade / subject / date_val
    worksheet_dir = base_dir / "题目"
    answer_dir = base_dir / "答案"

    browser_exe = find_browser_executable()
    outputs: Dict[str, Tuple[Path, Path]] = {}

    def export_bundle(key: str, bundle_sheets: List[Dict[str, Any]], tag: str) -> None:
        ws_html = render_document_html(spec, bundle_sheets, with_answers=False, print_mode=print_mode)
        ans_html = render_document_html(spec, bundle_sheets, with_answers=True, print_mode=print_mode)
        ws_pdf = worksheet_dir / f"{prefix}_{tag}.pdf"
        ans_pdf = answer_dir / f"{prefix}_{tag}_答案.pdf"
        html_to_pdf(ws_html, ws_pdf, browser_exe)
        html_to_pdf(ans_html, ans_pdf, browser_exe)
        if keep_html:
            (worksheet_dir / f"{prefix}_{tag}.html").write_text(ws_html, encoding="utf-8")
            (answer_dir / f"{prefix}_{tag}_答案.html").write_text(ans_html, encoding="utf-8")
        print(f"已生成试卷：{ws_pdf}")
        print(f"已生成答案：{ans_pdf}")
        outputs[key] = (ws_pdf, ans_pdf)

    # 仅保留两套规范文件：1. 样卷（1 份） 2. 包含样卷的完整份数（1~N 份）
    export_bundle("sample", target_sheets[:1], "样卷_1份")
    if not sample_only and len(target_sheets) > 1:
        export_bundle("full", target_sheets, f"完整{len(target_sheets)}份")

    # 仅在非 sample_only（或单份即完整份）且未忽略历史时提交到历史库
    if not ignore_history and (not sample_only or len(all_sheets) == 1):
        saved = history.commit_batch(
            stage=stage, grade=grade, subject=subject, batch_id=batch_id, fingerprints=fps
        )
        print(f"已更新历史去重库（{history.path}）：本次记录 {saved} 条唯一指纹。")

    return outputs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="通用多学科小学练习卷渲染引擎（JSON -> 规范目录 A4 PDF 试卷 + 答案）"
    )
    parser.add_argument("spec_json", type=str, help="试卷描述 JSON 文件路径")
    parser.add_argument(
        "--out-dir", type=str, default=".", help="工作区根目录（默认当前目录）"
    )
    parser.add_argument(
        "--print-mode",
        choices=("single", "duplex"),
        required=True,
        help="打印方式（必填）：single=单面打印，duplex=双面打印",
    )
    parser.add_argument(
        "--page-size",
        choices=tuple(PAGE_SIZES_MM.keys()),
        default=None,
        help="覆盖纸张格式（未指定时取 JSON 中的 page_size 或默认 A4）",
    )
    parser.add_argument(
        "--date", type=str, default=None, help="日期目录名（YYYY-MM-DD，默认当天）"
    )
    parser.add_argument(
        "--sample-only",
        action="store_true",
        help="仅输出第 1 份样卷（供确认排版与难度）",
    )
    parser.add_argument(
        "--ignore-history",
        action="store_true",
        help="忽略跨天历史去重库（复习旧题时使用）",
    )
    parser.add_argument(
        "--keep-html", action="store_true", help="同时保留中间 HTML 文件便于调试"
    )
    args = parser.parse_args()

    spec_path = Path(args.spec_json)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if args.page_size:
        spec["page_size"] = args.page_size
    render_from_spec(
        spec=spec,
        out_root=Path(args.out_dir),
        print_mode=args.print_mode,
        date_str=args.date,
        sample_only=args.sample_only,
        ignore_history=args.ignore_history,
        keep_html=args.keep_html,
    )


if __name__ == "__main__":
    main()
