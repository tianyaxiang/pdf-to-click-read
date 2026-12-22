#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = [
#   "pymupdf>=1.24.0",
#   "edge-tts>=6.1.0",
#   "pillow>=10.0.0",
# ]
# ///
"""
pdf-to-click-read v2.2:
将任意 PDF（电子教材 / 扫描绘本 / 双栏读物）转换为专业互动点读 HTML 网页。

核心能力：
1. PyMuPDF + RapidOCR (PaddleOCR PP-OCRv4) 双路解析，支持 macOS & Windows 零系统依赖；
2. 递归 XY-Cut 垂直沟槽分栏引擎：精准识别通栏 + 左右双栏 / 多栏 / 跨页扫描版面，杜绝左右栏混读；
3. 默认使用 Microsoft Edge 神经语音（edge-tts）预合成自然人声 MP3 + 毫秒级逐词高亮时间轴，
   同时支持 --tts web（免联网单文件）与 --tts kokoro（自建 OpenAI 兼容语音服务）。
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import io
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

try:
    import pymupdf as fitz
except ImportError:
    print("错误：未检测到 PyMuPDF。请运行 uv run 或 pip install pymupdf。", file=sys.stderr)
    sys.exit(1)

SENTENCE_SPLIT_RE = re.compile(
    r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bProf)(?<!\be\.g)(?<!\bi\.e)(?<!^\d)(?<!^\d\d)"
    r"(?:(?<!\d)\.(?!\d)|[!?;。！？；])"
    r"[\"'”’）)\]]*"
    r"(?:\s+|(?=[\u4e00-\u9fff]))"
)
SENTENCE_END_RE = re.compile(
    r"(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bDr)(?<!\bProf)(?<!^\d)(?<!^\d\d)"
    r"(?:(?<!\d)\.|[!?;。！？；])[\"'”’）)\]]*$"
)
WORD_TOKEN_RE = re.compile(r"[A-Za-z]+(?:['’-][A-Za-z]+)*|\d+(?:\.\d+)?[A-Za-z]*|[\u4e00-\u9fff]+")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
JP_RE = re.compile(r"[\u3040-\u30ff]")
KR_RE = re.compile(r"[\uac00-\ud7af]")
PURE_PAGE_NUM_RE = re.compile(r"^[\-\s–—]*\d{1,4}[\-\s–—]*$")


def detect_lang(text: str, default_lang: str = "auto") -> str:
    if default_lang and default_lang.lower() != "auto":
        return default_lang
    if JP_RE.search(text):
        return "ja-JP"
    if KR_RE.search(text):
        return "ko-KR"
    cjk_count = len(CJK_RE.findall(text))
    latin_count = sum(1 for ch in text if "a" <= ch.lower() <= "z")
    if cjk_count > 0 and cjk_count >= latin_count * 0.25:
        return "zh-CN"
    return "en-US"


def parse_page_range(spec: str | None, total_pages: int) -> list[int]:
    if not spec or not spec.strip():
        return list(range(total_pages))
    selected: set[int] = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a_str, b_str = part.split("-", 1)
            a = max(1, int(a_str.strip()))
            b = min(total_pages, int(b_str.strip()))
            for p in range(a, b + 1):
                selected.add(p - 1)
        else:
            p = int(part)
            if 1 <= p <= total_pages:
                selected.add(p - 1)
    return sorted(selected)


def clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_rect(bbox: tuple[float, float, float, float], w: float, h: float, pad: bool = True) -> list[float]:
    x0, y0, x1, y1 = bbox
    pad_x = w * 0.0018 if pad else 0.0
    pad_y = h * 0.0022 if pad else 0.0
    nx0 = max(0.0, min(1.0, (x0 - pad_x) / w))
    ny0 = max(0.0, min(1.0, (y0 - pad_y) / h))
    nx1 = max(0.0, min(1.0, (x1 + pad_x) / w))
    ny1 = max(0.0, min(1.0, (y1 + pad_y) / h))
    if nx1 <= nx0:
        nx1 = min(1.0, nx0 + 0.004)
    if ny1 <= ny0:
        ny1 = min(1.0, ny0 + 0.004)
    return [round(nx0, 4), round(ny0, 4), round(nx1, 4), round(ny1, 4)]


def is_noise_line(text: str, bbox: tuple[float, float, float, float], page_h: float) -> bool:
    if not text:
        return True
    if PURE_PAGE_NUM_RE.match(text):
        y_center = (bbox[1] + bbox[3]) / 2.0
        if y_center < page_h * 0.08 or y_center > page_h * 0.92:
            return True
    if not re.search(r"[\w\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
        return True
    return False


def join_fragments(prev: str, nxt: str) -> str:
    if not prev:
        return nxt
    if prev.endswith("-") and nxt and nxt[0].islower():
        return prev[:-1] + nxt
    if CJK_RE.search(prev[-1]) or CJK_RE.search(nxt[0]):
        return prev + nxt
    return prev + " " + nxt


def estimate_word_boxes_in_rect(text: str, rect: list[float]) -> list[dict[str, Any]]:
    x0, y0, x1, y1 = rect
    width = x1 - x0
    total_len = max(1, len(text))
    words: list[dict[str, Any]] = []
    for m in WORD_TOKEN_RE.finditer(text):
        token = m.group(0)
        wx0 = x0 + width * (m.start() / total_len)
        wx1 = x0 + width * (m.end() / total_len)
        words.append(
            {
                "text": token,
                "clean": re.sub(r"^[^A-Za-z0-9\u4e00-\u9fff]+|[^A-Za-z0-9\u4e00-\u9fff]+$", "", token).lower(),
                "rect": [round(wx0, 4), round(y0, 4), round(max(wx0 + 0.004, wx1), 4), round(y1, 4)],
            }
        )
    return words


def split_line_into_sentences(text: str, bbox: tuple[float, float, float, float]) -> list[tuple[str, tuple[float, float, float, float]]]:
    parts: list[str] = []
    last = 0
    for m in SENTENCE_SPLIT_RE.finditer(text):
        end_pos = m.end()
        seg = text[last:end_pos].strip()
        if seg:
            parts.append(seg)
        last = end_pos
    tail = text[last:].strip()
    if tail:
        parts.append(tail)

    if len(parts) <= 1:
        return [(text, bbox)]
    x0, y0, x1, y1 = bbox
    total_len = sum(len(p) for p in parts) or 1
    out = []
    cursor = x0
    width = x1 - x0
    for idx, part in enumerate(parts):
        seg_w = width * (len(part) / total_len)
        seg_x1 = x1 if idx == len(parts) - 1 else cursor + seg_w
        out.append((part, (cursor, y0, seg_x1, y1)))
        cursor = seg_x1
    return out


def match_native_words(
    page_words: list[dict[str, Any]],
    seg_rect: list[float],
    seg_text: str,
) -> list[dict[str, Any]]:
    sx0, sy0, sx1, sy1 = seg_rect
    matched: list[dict[str, Any]] = []
    for pw in page_words:
        wx0, wy0, wx1, wy1 = pw["rect"]
        cx = (wx0 + wx1) / 2.0
        cy = (wy0 + wy1) / 2.0
        if sx0 - 0.008 <= cx <= sx1 + 0.008 and sy0 - 0.006 <= cy <= sy1 + 0.006:
            matched.append({"text": pw["text"], "clean": pw["clean"], "rect": pw["rect"]})
    if matched:
        return matched
    return estimate_word_boxes_in_rect(seg_text, seg_rect)


# =====================================================================
# 左右双栏 / 多栏版面识别与阅读顺序引擎（递归 XY-Cut + 通栏剥离）
# =====================================================================

def merge_same_line_fragments(lines: list[dict[str, Any]], page_w: float) -> list[dict[str, Any]]:
    """
    合并同一栏内同一水平线上的紧邻碎片（OCR 或 PDF 局部 span 切碎），
    但绝不跨越分栏空白沟槽合并（水平间距阈值严格限制在 1.6 倍字高以内且不超过页宽 4%）。
    """
    if len(lines) <= 1:
        return lines
    ordered = sorted(lines, key=lambda it: (it["bbox"][1], it["bbox"][0]))
    merged: list[dict[str, Any]] = []

    for item in ordered:
        b = item["bbox"]
        h = max(6.0, b[3] - b[1])
        placed = False
        # 仅尝试与垂直高度高度重合且紧邻在左侧的条目合并
        best_idx = -1
        best_gap = 1e9
        for idx in range(len(merged) - 1, max(-1, len(merged) - 12), -1):
            mb = merged[idx]["bbox"]
            mh = max(6.0, mb[3] - mb[1])
            v_overlap = min(b[3], mb[3]) - max(b[1], mb[1])
            if v_overlap < min(h, mh) * 0.55:
                continue
            h_gap = b[0] - mb[2]
            max_join_gap = min(max(h, mh) * 1.65, page_w * 0.04)
            if -min(h, mh) * 0.3 <= h_gap <= max_join_gap and h_gap < best_gap:
                best_gap = h_gap
                best_idx = idx
        if best_idx >= 0:
            prev = merged[best_idx]
            pb = prev["bbox"]
            prev["text"] = join_fragments(prev["text"], item["text"])
            prev["bbox"] = (min(pb[0], b[0]), min(pb[1], b[1]), max(pb[2], b[2]), max(pb[3], b[3]))
            prev["size"] = (prev["size"] + item["size"]) / 2.0
            placed = True
        if not placed:
            merged.append(dict(item))
    return merged


def find_vertical_gutter(
    lines: list[dict[str, Any]],
    region_x0: float,
    region_x1: float,
    page_w: float,
) -> float | None:
    """
    在当前水平带内使用水平投影寻找最宽的垂直空白分栏沟槽（Column Gutter）。
    仅当沟槽位于 [22%, 78%] 宽度区间内、宽度 >= 页宽 2.2%，且左右两侧均有文本行时判定为双栏。
    """
    if len(lines) < 2:
        return None
    span_w = region_x1 - region_x0
    if span_w < page_w * 0.42:
        return None

    # 收集并合并所有行在 X 轴的覆盖区间
    intervals = sorted((it["bbox"][0], it["bbox"][2]) for it in lines)
    covered: list[list[float]] = []
    for x0, x1 in intervals:
        if not covered or x0 > covered[-1][1]:
            covered.append([x0, x1])
        else:
            covered[-1][1] = max(covered[-1][1], x1)

    if len(covered) < 2:
        return None

    min_gutter = max(page_w * 0.022, 12.0)
    search_left = region_x0 + span_w * 0.22
    search_right = region_x0 + span_w * 0.78
    mid = (region_x0 + region_x1) / 2.0

    best_cut: float | None = None
    best_score = -1.0

    for i in range(len(covered) - 1):
        g_left = covered[i][1]
        g_right = covered[i + 1][0]
        g_width = g_right - g_left
        if g_width < min_gutter:
            continue
        cut_x = (g_left + g_right) / 2.0
        if not (search_left <= cut_x <= search_right):
            continue
        left_count = sum(1 for it in lines if (it["bbox"][0] + it["bbox"][2]) / 2.0 < cut_x)
        right_count = len(lines) - left_count
        if left_count == 0 or right_count == 0:
            continue
        # 优先宽沟槽且靠近中轴（对标准双栏和跨页扫描页极其精准）
        center_bonus = 1.0 - abs(cut_x - mid) / (span_w * 0.6)
        score = g_width * (0.65 + 0.35 * max(0.0, center_bonus))
        if score > best_score:
            best_score = score
            best_cut = cut_x

    return best_cut


def split_into_column_groups(
    lines: list[dict[str, Any]],
    page_w: float,
    depth: int = 0,
) -> list[list[dict[str, Any]]]:
    """
    递归分栏（XY-Cut）：
    1. 先把跨越中轴的宽通栏元素（如页顶通栏标题、页底通栏注释）作为分割锚点，将页面切成上下若干独立区段；
    2. 在每个非通栏区段内检测垂直空白沟槽，递归切分左栏与右栏，严格保证「先读完左栏、再读右栏」。
    """
    if len(lines) <= 1 or depth > 3:
        return [sorted(lines, key=lambda it: (it["bbox"][1], it["bbox"][0]))] if lines else []

    x_min = min(it["bbox"][0] for it in lines)
    x_max = max(it["bbox"][2] for it in lines)
    span_w = x_max - x_min

    # 先尝试在当前区段整体找垂直沟槽（无跨栏通栏干扰时最直接）
    cut_x = find_vertical_gutter(lines, x_min, x_max, page_w)
    if cut_x is not None:
        left_lines = [it for it in lines if (it["bbox"][0] + it["bbox"][2]) / 2.0 < cut_x]
        right_lines = [it for it in lines if (it["bbox"][0] + it["bbox"][2]) / 2.0 >= cut_x]
        return split_into_column_groups(left_lines, page_w, depth + 1) + split_into_column_groups(right_lines, page_w, depth + 1)

    # 若整体存在通栏元素遮挡了中轴（例如“顶部通栏标题/副标题 + 下方双栏正文 + 底部通栏”），
    # 先用不跨中轴的候选行反推真实双栏沟槽，再精准剥离跨沟槽的通栏行及其折行尾句
    mid = (x_min + x_max) / 2.0
    by_y = sorted(lines, key=lambda it: (it["bbox"][1], it["bbox"][0]))
    non_cross = [
        it for it in by_y
        if not (it["bbox"][0] < mid - span_w * 0.03 and it["bbox"][2] > mid + span_w * 0.03)
    ]
    probe_cut = (
        find_vertical_gutter(non_cross, x_min, x_max, page_w)
        if len(non_cross) >= 2
        else None
    )

    wide_thresh = max(span_w * 0.58, page_w * 0.52)

    def has_side_peer(idx: int) -> bool:
        b = by_y[idx]["bbox"]
        h = max(8.0, b[3] - b[1])
        for j, other in enumerate(by_y):
            if j == idx:
                continue
            ob = other["bbox"]
            oh = max(8.0, ob[3] - ob[1])
            v_ov = min(b[3], ob[3]) - max(b[1], ob[1])
            if v_ov >= min(h, oh) * 0.45 and (ob[0] > b[2] + 8.0 or ob[2] < b[0] - 8.0):
                return True
        return False

    spanner_flags = [False] * len(by_y)
    if probe_cut is not None:
        for i, it in enumerate(by_y):
            b = it["bbox"]
            if b[0] < probe_cut - 2.0 and b[2] > probe_cut + 2.0:
                spanner_flags[i] = True
    else:
        for i, it in enumerate(by_y):
            b = it["bbox"]
            if (b[2] - b[0]) >= wide_thresh and b[0] < mid - span_w * 0.06 and b[2] > mid + span_w * 0.06:
                spanner_flags[i] = True

    # 折行尾句归并保护：紧贴在通栏行下方、左对齐一致且无右侧并排行时，归属同一通栏段落
    for i in range(1, len(by_y)):
        if spanner_flags[i] or not spanner_flags[i - 1]:
            continue
        pb = by_y[i - 1]["bbox"]
        cb = by_y[i]["bbox"]
        line_h = max(pb[3] - pb[1], cb[3] - cb[1], 10.0)
        v_gap = cb[1] - pb[3]
        same_left = abs(cb[0] - pb[0]) <= max(20.0, page_w * 0.035)
        if -line_h * 0.3 <= v_gap <= line_h * 1.25 and same_left and not has_side_peer(i):
            spanner_flags[i] = True

    if any(spanner_flags) and not all(spanner_flags):
        segments: list[tuple[bool, list[dict[str, Any]]]] = []
        for it, fw in zip(by_y, spanner_flags):
            if not segments or segments[-1][0] != fw:
                segments.append((fw, [it]))
            else:
                segments[-1][1].append(it)
        if len(segments) > 1:
            result: list[list[dict[str, Any]]] = []
            for fw, seg_lines in segments:
                if fw:
                    result.append(sorted(seg_lines, key=lambda it: (it["bbox"][1], it["bbox"][0])))
                else:
                    result.extend(split_into_column_groups(seg_lines, page_w, depth + 1))
            return result

    # 再尝试按较大垂直空白带切分上下区段（应对不同栏布局的上下分节），并合并沟槽一致的相邻双栏带
    if len(by_y) >= 4:
        avg_h = sum(max(8.0, it["bbox"][3] - it["bbox"][1]) for it in by_y) / len(by_y)
        y_intervals = sorted((it["bbox"][1], it["bbox"][3]) for it in by_y)
        y_cov: list[list[float]] = []
        for y0, y1 in y_intervals:
            if not y_cov or y0 > y_cov[-1][1]:
                y_cov.append([y0, y1])
            else:
                y_cov[-1][1] = max(y_cov[-1][1], y1)

        cuts = []
        for i in range(len(y_cov) - 1):
            if y_cov[i + 1][0] - y_cov[i][1] >= avg_h * 1.35:
                cuts.append((y_cov[i][1] + y_cov[i + 1][0]) / 2.0)
        if cuts:
            bands: list[list[dict[str, Any]]] = []
            prev_c = -1e9
            for c in cuts + [1e9]:
                band = [it for it in by_y if prev_c <= (it["bbox"][1] + it["bbox"][3]) / 2.0 < c]
                if band:
                    bands.append(band)
                prev_c = c
            if len(bands) > 1:
                band_cuts = [
                    find_vertical_gutter(
                        b,
                        min(x["bbox"][0] for x in b),
                        max(x["bbox"][2] for x in b),
                        page_w,
                    )
                    for b in bands
                ]
                if any(c is not None for c in band_cuts):
                    merged_bands: list[list[dict[str, Any]]] = []
                    merged_cuts: list[float | None] = []
                    for b, bc in zip(bands, band_cuts):
                        if (
                            merged_bands
                            and bc is not None
                            and merged_cuts[-1] is not None
                            and abs(bc - merged_cuts[-1]) <= page_w * 0.05
                        ):
                            merged_bands[-1].extend(b)
                        else:
                            merged_bands.append(list(b))
                            merged_cuts.append(bc)
                    if len(merged_bands) > 1 or merged_cuts[0] is not None:
                        out: list[list[dict[str, Any]]] = []
                        for b in merged_bands:
                            out.extend(split_into_column_groups(b, page_w, depth + 1))
                        return out

    return [by_y]


def group_column_lines_to_regions(
    col_lines: list[dict[str, Any]],
    page_words: list[dict[str, Any]] | None,
    w: float,
    h: float,
    granularity: str,
    default_lang: str,
) -> list[dict[str, Any]]:
    """在单个逻辑栏内部按阅读顺序聚合句子或行热区（绝不跨栏合并）。"""
    ordered = sorted(col_lines, key=lambda it: (it["bbox"][1], it["bbox"][0]))
    regions: list[dict[str, Any]] = []

    if granularity == "line":
        for item in ordered:
            txt = item["text"]
            rect = normalize_rect(item["bbox"], w, h)
            words = (
                match_native_words(page_words, rect, txt)
                if page_words
                else estimate_word_boxes_in_rect(txt, rect)
            )
            regions.append(
                {
                    "text": txt,
                    "lang": detect_lang(txt, default_lang),
                    "rects": [rect],
                    "words": words,
                    "translation": "",
                }
            )
        return regions

    buf_text = ""
    buf_rects: list[list[float]] = []
    buf_words: list[dict[str, Any]] = []
    prev_bbox: tuple[float, float, float, float] | None = None
    prev_size: float | None = None

    def flush_buf() -> None:
        nonlocal buf_text, buf_rects, buf_words
        if buf_text.strip() and buf_rects:
            regions.append(
                {
                    "text": buf_text.strip(),
                    "lang": detect_lang(buf_text.strip(), default_lang),
                    "rects": buf_rects,
                    "words": buf_words,
                    "translation": "",
                }
            )
        buf_text = ""
        buf_rects = []
        buf_words = []

    for item in ordered:
        txt = item["text"]
        bbox = item["bbox"]
        size = item["size"]

        if prev_bbox is not None and buf_text:
            line_h = max(prev_bbox[3] - prev_bbox[1], bbox[3] - bbox[1], 10.0)
            v_gap = bbox[1] - prev_bbox[3]
            size_jump = prev_size is not None and abs(size - prev_size) / max(prev_size, 1.0) > 0.22
            new_bullet = bool(re.match(r"^(?:[-•·*]\s+|\d{1,2}[\.\)]\s+)", txt))
            # 水平防错合并保护：两行在水平方向完全无重叠时绝不合并
            no_h_overlap = bbox[0] > prev_bbox[2] or bbox[2] < prev_bbox[0]
            if (
                v_gap > line_h * 1.4
                or v_gap < -line_h * 0.5
                or size_jump
                or new_bullet
                or no_h_overlap
                or buf_text.endswith(":")
            ):
                flush_buf()

        segments = split_line_into_sentences(txt, bbox)
        for seg_text, seg_bbox in segments:
            seg_rect = normalize_rect(seg_bbox, w, h)
            buf_text = join_fragments(buf_text, seg_text)
            buf_rects.append(seg_rect)
            seg_words = (
                match_native_words(page_words, seg_rect, seg_text)
                if page_words
                else estimate_word_boxes_in_rect(seg_text, seg_rect)
            )
            buf_words.extend(seg_words)
            if SENTENCE_END_RE.search(seg_text):
                flush_buf()

        prev_bbox = bbox
        prev_size = size

    flush_buf()
    return regions


def group_lines_to_regions(
    all_lines: list[dict[str, Any]],
    page_words: list[dict[str, Any]] | None,
    w: float,
    h: float,
    granularity: str,
    default_lang: str,
) -> list[dict[str, Any]]:
    if not all_lines:
        return []
    merged_lines = merge_same_line_fragments(all_lines, w)
    column_groups = split_into_column_groups(merged_lines, w)
    regions: list[dict[str, Any]] = []
    for col in column_groups:
        regions.extend(group_column_lines_to_regions(col, page_words, w, h, granularity, default_lang))
    return regions


def extract_native_page_regions(
    page: fitz.Page,
    granularity: str,
    default_lang: str,
) -> list[dict[str, Any]]:
    w = float(page.rect.width)
    h = float(page.rect.height)
    raw = page.get_text("dict")

    raw_words = page.get_text("words")
    page_words: list[dict[str, Any]] = []
    for rw in raw_words:
        wx0, wy0, wx1, wy1, wtxt = float(rw[0]), float(rw[1]), float(rw[2]), float(rw[3]), str(rw[4]).strip()
        if not wtxt:
            continue
        rect = normalize_rect((wx0, wy0, wx1, wy1), w, h, pad=False)
        clean = re.sub(r"^[^A-Za-z0-9\u4e00-\u9fff]+|[^A-Za-z0-9\u4e00-\u9fff]+$", "", wtxt).lower()
        page_words.append({"text": wtxt, "clean": clean, "rect": rect})

    all_lines: list[dict[str, Any]] = []
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            txt = clean_text("".join(s.get("text", "") for s in spans))
            bbox = tuple(line["bbox"])
            if is_noise_line(txt, bbox, h):
                continue
            avg_size = sum(float(s.get("size", 12)) for s in spans) / max(1, len(spans))
            all_lines.append({"text": txt, "bbox": bbox, "size": avg_size})

    if not all_lines:
        return []
    return group_lines_to_regions(all_lines, page_words, w, h, granularity, default_lang)


class OCREngine:
    """统一封装 RapidOCR（PaddleOCR PP-OCRv4 ONNX 轻量版）与完整 PaddleOCR。"""

    def __init__(self, backend: str = "rapidocr") -> None:
        self.backend = backend
        self._engine: Any = None
        self._mode: str = ""

    def _ensure_init(self) -> None:
        if self._engine is not None:
            return
        if self.backend in ("rapidocr", "auto"):
            try:
                from rapidocr_onnxruntime import RapidOCR  # type: ignore
                self._engine = RapidOCR()
                self._mode = "rapidocr_onnxruntime"
                return
            except ImportError:
                pass
            try:
                from rapidocr import RapidOCR  # type: ignore
                self._engine = RapidOCR()
                self._mode = "rapidocr"
                return
            except ImportError:
                pass
        if self.backend in ("paddle", "auto"):
            try:
                from paddleocr import PaddleOCR  # type: ignore
                self._engine = PaddleOCR(use_angle_cls=True, lang="ch", show_log=False)
                self._mode = "paddleocr"
                return
            except ImportError:
                pass
        raise RuntimeError(
            "未安装 OCR 引擎。推荐附加 rapidocr-onnxruntime（内置 PaddleOCR PP-OCRv4）：\n"
            "  uv run --with rapidocr-onnxruntime scripts/build_click_read.py ..."
        )

    def recognize_lines(self, img_bytes: bytes, img_w: int, img_h: int) -> list[dict[str, Any]]:
        self._ensure_init()
        lines: list[dict[str, Any]] = []

        if self._mode == "rapidocr_onnxruntime":
            res, _ = self._engine(img_bytes)
            if not res:
                return []
            for box, text, score in res:
                if score is not None and float(score) < 0.45:
                    continue
                txt = clean_text(str(text))
                xs = [float(pt[0]) for pt in box]
                ys = [float(pt[1]) for pt in box]
                bbox = (min(xs), min(ys), max(xs), max(ys))
                if is_noise_line(txt, bbox, float(img_h)):
                    continue
                lines.append({"text": txt, "bbox": bbox, "size": max(8.0, bbox[3] - bbox[1])})
        elif self._mode == "rapidocr":
            out = self._engine(img_bytes)
            boxes = getattr(out, "boxes", None)
            txts = getattr(out, "txts", None)
            scores = getattr(out, "scores", None)
            if boxes is not None and txts is not None:
                for idx, (box, text) in enumerate(zip(boxes, txts)):
                    sc = float(scores[idx]) if scores is not None and idx < len(scores) else 1.0
                    if sc < 0.45:
                        continue
                    txt = clean_text(str(text))
                    xs = [float(pt[0]) for pt in box]
                    ys = [float(pt[1]) for pt in box]
                    bbox = (min(xs), min(ys), max(xs), max(ys))
                    if is_noise_line(txt, bbox, float(img_h)):
                        continue
                    lines.append({"text": txt, "bbox": bbox, "size": max(8.0, bbox[3] - bbox[1])})
        elif self._mode == "paddleocr":
            import tempfile
            with tempfile.TemporaryDirectory() as td:
                tmp_png = Path(td) / "page.png"
                tmp_png.write_bytes(img_bytes)
                res = self._engine.ocr(str(tmp_png), cls=True)
            for page_res in res or []:
                for item in page_res or []:
                    box, (text, score) = item
                    if float(score) < 0.45:
                        continue
                    txt = clean_text(str(text))
                    xs = [float(pt[0]) for pt in box]
                    ys = [float(pt[1]) for pt in box]
                    bbox = (min(xs), min(ys), max(xs), max(ys))
                    if is_noise_line(txt, bbox, float(img_h)):
                        continue
                    lines.append({"text": txt, "bbox": bbox, "size": max(8.0, bbox[3] - bbox[1])})

        return lines


def render_page_image(
    page: fitz.Page,
    dpi: int,
    fmt: str,
    quality: int = 76,
    max_dim: int = 1600,
) -> tuple[bytes, str, str, int, int]:
    zoom = dpi / 72.0
    if max_dim > 0:
        max_side = max(float(page.rect.width), float(page.rect.height), 1.0)
        zoom = min(zoom, max_dim / max_side)
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    pw, ph = int(pix.width), int(pix.height)
    q = max(35, min(95, int(quality)))
    target = fmt.lower()

    try:
        from PIL import Image  # type: ignore

        img = Image.frombytes("RGB", (pw, ph), pix.samples)
        buf = io.BytesIO()
        if target == "webp":
            img.save(buf, format="WEBP", quality=q, method=6)
            return buf.getvalue(), "image/webp", "webp", pw, ph
        if target in ("jpg", "jpeg"):
            img.save(buf, format="JPEG", quality=q, optimize=True, progressive=True)
            return buf.getvalue(), "image/jpeg", "jpg", pw, ph
        img.save(buf, format="PNG", optimize=True)
        return buf.getvalue(), "image/png", "png", pw, ph
    except Exception:
        # 未安装 Pillow 时平滑回退到 PyMuPDF 原生 JPEG / PNG
        if target in ("webp", "jpg", "jpeg"):
            return pix.tobytes("jpeg", jpg_quality=q), "image/jpeg", "jpg", pw, ph
        return pix.tobytes("png"), "image/png", "png", pw, ph


def load_external_regions(json_path: Path, page_sizes: dict[int, tuple[float, float]]) -> dict[int, list[dict[str, Any]]]:
    data = json.loads(json_path.read_text(encoding="utf-8"))
    by_page: dict[int, list[dict[str, Any]]] = {}
    for item in data:
        pno = int(item.get("page", 1))
        text = clean_text(str(item.get("text", "")))
        if not text:
            continue
        raw_rects = item.get("rects") or ([item["bbox"]] if item.get("bbox") else [])
        if not raw_rects:
            continue
        pw, ph = page_sizes.get(pno, (1.0, 1.0))
        norm_rects = []
        for r in raw_rects:
            x0, y0, x1, y1 = [float(v) for v in r]
            if max(x0, y0, x1, y1) > 1.05 and pw > 1.0 and ph > 1.0:
                x0, x1 = x0 / pw, x1 / pw
                y0, y1 = y0 / ph, y1 / ph
            norm_rects.append([round(max(0.0, min(1.0, x0)), 4), round(max(0.0, min(1.0, y0)), 4), round(max(0.0, min(1.0, x1)), 4), round(max(0.0, min(1.0, y1)), 4)])

        words = item.get("words") or estimate_word_boxes_in_rect(text, norm_rects[0])
        by_page.setdefault(pno, []).append(
            {
                "text": text,
                "lang": str(item.get("lang") or detect_lang(text, "auto")),
                "rects": norm_rects,
                "words": words,
                "translation": str(item.get("translation", "")).strip(),
            }
        )
    return by_page


def apply_translations_and_glossary(
    flat_regions: list[dict[str, Any]],
    trans_path: Path,
) -> dict[str, dict[str, str]]:
    payload = json.loads(trans_path.read_text(encoding="utf-8"))
    glossary: dict[str, dict[str, str]] = {}
    if isinstance(payload, dict):
        raw_gloss = payload.get("glossary", {})
        if isinstance(raw_gloss, dict):
            for k, v in raw_gloss.items():
                key = k.strip().lower()
                if isinstance(v, str):
                    glossary[key] = {"meaning": v, "phonetic": ""}
                elif isinstance(v, dict):
                    glossary[key] = {
                        "meaning": str(v.get("meaning", "")).strip(),
                        "phonetic": str(v.get("phonetic", "")).strip(),
                    }
        by_id = payload.get("by_id", {})
        by_text = payload.get("sentences", {})
        for reg in flat_regions:
            if reg["id"] in by_id:
                reg["translation"] = str(by_id[reg["id"]]).strip()
            elif reg["text"] in by_text:
                reg["translation"] = str(by_text[reg["text"]]).strip()
    return glossary


def attach_word_timings(region: dict[str, Any], boundaries: list[dict[str, Any]]) -> None:
    words = region.get("words") or []
    if not words or not boundaries:
        return
    b_idx = 0
    for w in words:
        target = w.get("clean") or w["text"].lower()
        found = None
        for j in range(b_idx, min(len(boundaries), b_idx + 4)):
            b_clean = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", boundaries[j]["text"].lower())
            if b_clean and (b_clean == target or target.startswith(b_clean) or b_clean.startswith(target)):
                found = boundaries[j]
                b_idx = j + 1
                break
        if found:
            w["startMs"] = found["startMs"]
            w["endMs"] = found["endMs"]


async def synthesize_edge_tts_with_timings(
    items: list[dict[str, Any]],
    voice_override: str | None,
    zh_voice: str,
    bilingual: bool,
) -> tuple[list[tuple[bytes | None, list[dict[str, Any]]]], list[bytes | None]]:
    try:
        import edge_tts  # type: ignore
    except ImportError:
        print("错误：未检测到 edge-tts，请运行 uv run 或 pip install edge-tts。", file=sys.stderr)
        sys.exit(1)

    sem = asyncio.Semaphore(4)

    async def synth_text(text: str, lang: str, forced_voice: str | None) -> tuple[bytes | None, list[dict[str, Any]]]:
        voice = forced_voice
        if not voice:
            l = lang.lower()
            if l.startswith("zh"):
                voice = zh_voice
            elif l.startswith("ja"):
                voice = "ja-JP-NanamiNeural"
            elif l.startswith("ko"):
                voice = "ko-KR-SunHiNeural"
            else:
                voice = "en-US-AriaNeural"
        async with sem:
            last_err: Exception | None = None
            for attempt in range(3):
                try:
                    try:
                        comm = edge_tts.Communicate(text, voice=voice, boundary="WordBoundary")
                    except TypeError:
                        comm = edge_tts.Communicate(text, voice=voice)
                    chunks: list[bytes] = []
                    boundaries: list[dict[str, Any]] = []
                    async for chunk in comm.stream():
                        ctype = chunk.get("type")
                        if ctype == "audio":
                            chunks.append(chunk["data"])
                        elif ctype == "WordBoundary":
                            start_ms = int(chunk.get("offset", 0) / 10000)
                            dur_ms = int(chunk.get("duration", 0) / 10000)
                            boundaries.append(
                                {
                                    "text": str(chunk.get("text", "")),
                                    "startMs": start_ms,
                                    "endMs": start_ms + max(60, dur_ms),
                                }
                            )
                    if chunks:
                        return b"".join(chunks), boundaries
                except Exception as exc:
                    last_err = exc
                    await asyncio.sleep(0.6 * (attempt + 1))
            print(f"  [警告] edge-tts 合成失败，该句将自动回退浏览器发音: {text[:32]}... ({last_err})")
            return None, []

    primary_results = await asyncio.gather(
        *(synth_text(it["text"], it.get("lang", "en-US"), voice_override) for it in items)
    )

    trans_results: list[bytes | None] = [None] * len(items)
    if bilingual:
        async def synth_trans(idx: int, it: dict[str, Any]) -> None:
            tr = it.get("translation", "").strip()
            if not tr:
                return
            audio_bytes, _ = await synth_text(tr, "zh-CN", zh_voice)
            trans_results[idx] = audio_bytes

        await asyncio.gather(*(synth_trans(i, it) for i, it in enumerate(items)))

    return primary_results, trans_results


def synthesize_kokoro_tts(
    items: list[dict[str, Any]],
    endpoint: str,
    voice_override: str | None,
    zh_voice: str,
    api_key: str | None,
    bilingual: bool,
) -> tuple[list[bytes], list[bytes | None]]:
    def call_one(text: str, voice: str) -> bytes:
        payload = json.dumps(
            {"model": "kokoro", "input": text, "voice": voice, "response_format": "mp3"}
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            return resp.read()

    primary: list[bytes] = []
    trans: list[bytes | None] = []
    for idx, it in enumerate(items, 1):
        voice = voice_override or (zh_voice if it.get("lang", "").lower().startswith("zh") else "af_heart")
        primary.append(call_one(it["text"], voice))
        if bilingual and it.get("translation", "").strip():
            trans.append(call_one(it["translation"].strip(), zh_voice))
        else:
            trans.append(None)
        if idx % 10 == 0 or idx == len(items):
            print(f"  [Kokoro TTS] 已合成 {idx}/{len(items)}")
    return primary, trans


def sanitize_dir_stem(stem: str) -> str:
    """清洗跨平台目录名（去除 Windows 非法字符及首尾空格/尾随点号），避免创建目录失败。"""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", stem).strip(" .")
    return cleaned or "book"


def ensure_dir(path: Path) -> Path:
    """跨平台安全建目录（自动展开 ~、递归创建父目录，并检测同名文件冲突）。"""
    target = path.expanduser()
    if target.exists() and not target.is_dir():
        raise RuntimeError(f"无法创建目录，同名文件已存在: {target}")
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise RuntimeError(f"创建目录失败 ({target}): {exc}") from exc
    return target


def to_asset_url(*parts: str) -> str:
    """将相对资产路径片段转为浏览器安全的 POSIX URL（防止空格、#、% 等导致音频/图片 404）。"""
    return "/".join(urllib.parse.quote(str(p), safe="") for p in parts if p)


def save_audio_asset(audio_bytes: bytes, file_name: str, assets_dir: Path | None, rel_prefix: str) -> str:
    if assets_dir is not None:
        audio_dir = ensure_dir(assets_dir / "audio")
        (audio_dir / file_name).write_bytes(audio_bytes)
        return to_asset_url(rel_prefix, "audio", file_name)
    return "data:audio/mpeg;base64," + base64.b64encode(audio_bytes).decode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser(description="pdf-to-click-read v2.2：跨平台专业点读网页生成器")
    parser.add_argument("pdf", type=Path, help="输入 PDF 文件路径")
    parser.add_argument("-o", "--output", type=Path, default=None, help="输出 HTML 文件路径")
    parser.add_argument("--title", type=str, default=None, help="网页显示书名")
    parser.add_argument("--granularity", choices=["sentence", "line"], default="sentence", help="热区聚合粒度")
    parser.add_argument("--dpi", type=int, default=144, help="页面渲染清晰度 DPI（默认 144）")
    parser.add_argument("--image-format", choices=["webp", "jpeg", "png"], default="webp", help="底图压缩格式（默认 webp）")
    parser.add_argument("--image-quality", type=int, default=76, help="底图压缩质量 35-95（默认 76，越小体积越小）")
    parser.add_argument("--max-image-dim", type=int, default=1600, help="底图最长边像素上限（默认 1600，0 为不限制）")
    parser.add_argument("--pages", type=str, default=None, help="页码范围，如 1-5,8")
    parser.add_argument("--lang", type=str, default="auto", help="默认朗读语言（auto / en-US / zh-CN 等）")
    parser.add_argument("--ocr", choices=["auto", "always", "off"], default="auto", help="扫描件自动 OCR 策略")
    parser.add_argument("--ocr-engine", choices=["auto", "rapidocr", "paddle"], default="auto", help="OCR 后端引擎")
    parser.add_argument(
        "--tts",
        choices=["edge", "web", "kokoro"],
        default="edge",
        help="TTS 发声引擎（默认 edge 微软神经语音，可选 web 或 kokoro）",
    )
    parser.add_argument("--voice", type=str, default=None, help="主朗读音色")
    parser.add_argument("--zh-voice", type=str, default="zh-CN-XiaoxiaoNeural", help="中文/译文朗读音色")
    parser.add_argument("--bilingual", action="store_true", help="启用双语音频合成（搭配 translations-json）")
    parser.add_argument("--kokoro-url", type=str, default=None, help="Kokoro OpenAI 兼容接口 URL")
    parser.add_argument("--kokoro-api-key", type=str, default=None, help="Kokoro API Key（可选）")
    parser.add_argument("--regions-json", type=Path, default=None, help="外部 OCR/视觉模型热区 JSON")
    parser.add_argument("--translations-json", type=Path, default=None, help="整句翻译与词典释义 JSON")
    parser.add_argument("--spread", action="store_true", help="宽屏默认双页跨页翻书")
    parser.add_argument("--external-assets", action="store_true", help="将图片与音频输出到同级 *_assets 目录")
    parser.add_argument("--export-pages-only", type=Path, default=None, help="仅导出各页 PNG")
    parser.add_argument("--extract-text-only", type=Path, default=None, help="仅提取句子与英文词清单到 JSON")
    args = parser.parse_args()

    pdf_path = args.pdf.expanduser()
    if not pdf_path.exists():
        print(f"错误：找不到输入文件 {pdf_path}", file=sys.stderr)
        sys.exit(1)

    doc = fitz.open(str(pdf_path))
    page_indices = parse_page_range(args.pages, len(doc))
    if not page_indices:
        print("错误：未选中任何有效页码", file=sys.stderr)
        sys.exit(1)

    if args.export_pages_only:
        export_dir = ensure_dir(args.export_pages_only.resolve())
        for p_idx in page_indices:
            img_bytes, _, _, _, _ = render_page_image(doc[p_idx], args.dpi, "png", max_dim=0)
            (export_dir / f"page-{p_idx + 1:03d}.png").write_bytes(img_bytes)
        print(f"已导出 {len(page_indices)} 页 PNG 至 {export_dir}")
        return

    if args.extract_text_only:
        ocr_engine_tmp = OCREngine(args.ocr_engine)
        sentences_out: list[dict[str, Any]] = []
        unique_words: list[str] = []
        seen_words: set[str] = set()
        gid = 1
        for p_idx in page_indices:
            page = doc[p_idx]
            pno = p_idx + 1
            regs = [] if args.ocr == "always" else extract_native_page_regions(page, args.granularity, args.lang)
            if not regs and args.ocr in ("auto", "always"):
                ocr_png, _, _, ow, oh = render_page_image(page, max(args.dpi, 200), "png", max_dim=0)
                try:
                    ocr_lines = ocr_engine_tmp.recognize_lines(ocr_png, ow, oh)
                    regs = group_lines_to_regions(ocr_lines, None, float(ow), float(oh), args.granularity, args.lang)
                except RuntimeError as e:
                    print(f"  [提示] 第 {pno} 页需要 OCR：{e}")
            for r in regs:
                sentences_out.append({"id": f"r{gid}", "page": pno, "lang": r["lang"], "text": r["text"]})
                gid += 1
                for w in r.get("words") or []:
                    cw = w.get("clean", "")
                    if cw and re.match(r"^[a-z]{2,}$", cw) and cw not in seen_words:
                        seen_words.add(cw)
                        unique_words.append(cw)
        extract_path = args.extract_text_only.expanduser().resolve()
        ensure_dir(extract_path.parent)
        extract_path.write_text(
            json.dumps({"sentences": sentences_out, "english_words": unique_words}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已提取 {len(sentences_out)} 个句子与 {len(unique_words)} 个不重复英文词 -> {extract_path}")
        return

    raw_output = args.output.expanduser() if args.output else pdf_path.with_name(f"{pdf_path.stem}-点读版.html")
    output_html = raw_output.resolve()
    ensure_dir(output_html.parent)
    title = args.title or pdf_path.stem

    assets_dir: Path | None = None
    assets_rel_prefix = ""
    if args.external_assets:
        safe_assets_name = f"{sanitize_dir_stem(output_html.stem)}_assets"
        assets_dir = ensure_dir(output_html.parent / safe_assets_name)
        assets_rel_prefix = safe_assets_name

    page_sizes = {p_idx + 1: (float(doc[p_idx].rect.width), float(doc[p_idx].rect.height)) for p_idx in page_indices}
    external_regions = load_external_regions(args.regions_json.expanduser(), page_sizes) if args.regions_json else None
    ocr_engine = OCREngine(args.ocr_engine)

    pages_payload: list[dict[str, Any]] = []
    flat_regions: list[dict[str, Any]] = []
    ocr_pages: list[int] = []
    empty_pages: list[int] = []

    total_img_bytes = 0
    actual_img_ext = args.image_format
    global_id = 1
    for p_idx in page_indices:
        page = doc[p_idx]
        pno = p_idx + 1
        img_bytes, mime, ext, img_w, img_h = render_page_image(
            page,
            args.dpi,
            args.image_format,
            quality=args.image_quality,
            max_dim=args.max_image_dim,
        )
        total_img_bytes += len(img_bytes)
        actual_img_ext = ext

        if assets_dir is not None:
            img_name = f"page-{pno:03d}.{ext}"
            (assets_dir / img_name).write_bytes(img_bytes)
            img_src = to_asset_url(assets_rel_prefix, img_name)
        else:
            img_src = f"data:{mime};base64," + base64.b64encode(img_bytes).decode("ascii")

        source_mode = "native"
        if external_regions is not None:
            regions = external_regions.get(pno, [])
            source_mode = "external"
        else:
            regions = [] if args.ocr == "always" else extract_native_page_regions(page, args.granularity, args.lang)
            if not regions and args.ocr in ("auto", "always"):
                ocr_png, _, _, ocr_w, ocr_h = render_page_image(page, max(args.dpi, 200), "png", max_dim=0)
                try:
                    ocr_lines = ocr_engine.recognize_lines(ocr_png, ocr_w, ocr_h)
                    regions = group_lines_to_regions(ocr_lines, None, float(ocr_w), float(ocr_h), args.granularity, args.lang)
                    if regions:
                        ocr_pages.append(pno)
                        source_mode = f"ocr:{ocr_engine._mode}"
                except RuntimeError as e:
                    if args.ocr == "always":
                        print(f"错误：{e}", file=sys.stderr)
                        sys.exit(1)
                    print(f"  [提示] 第 {pno} 页无原生文本层且未安装 OCR 引擎：{e}")

        if not regions:
            empty_pages.append(pno)

        for r in regions:
            r["id"] = f"r{global_id}"
            r["page"] = pno
            r["audio"] = None
            r["audioZh"] = None
            global_id += 1
            flat_regions.append(r)

        pages_payload.append(
            {
                "page": pno,
                "width": round(float(page.rect.width), 2),
                "height": round(float(page.rect.height), 2),
                "image": img_src,
                "source": source_mode,
                "regions": regions,
            }
        )

    glossary: dict[str, dict[str, str]] = {}
    if args.translations_json:
        glossary = apply_translations_and_glossary(flat_regions, args.translations_json.expanduser())

    # TTS 音频合成（默认 edge-tts，带逐词毫秒级时间轴）
    synthesized_count = 0
    if args.tts != "web" and flat_regions:
        print(f"正在通过 {args.tts} 合成 {len(flat_regions)} 条热区音频...")
        if args.tts == "edge":
            if sys.platform == "win32" and hasattr(asyncio, "WindowsSelectorEventLoopPolicy"):
                asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
            if assets_dir is not None:
                ensure_dir(assets_dir / "audio")
            primary_res, trans_res = asyncio.run(
                synthesize_edge_tts_with_timings(flat_regions, args.voice, args.zh_voice, args.bilingual)
            )
            for reg, (audio_bytes, boundaries), zh_bytes in zip(flat_regions, primary_res, trans_res):
                if audio_bytes:
                    reg["audio"] = save_audio_asset(audio_bytes, f"{reg['id']}.mp3", assets_dir, assets_rel_prefix)
                    attach_word_timings(reg, boundaries)
                    synthesized_count += 1
                if zh_bytes:
                    reg["audioZh"] = save_audio_asset(zh_bytes, f"{reg['id']}-zh.mp3", assets_dir, assets_rel_prefix)
        else:
            if not args.kokoro_url:
                print("错误：使用 --tts kokoro 必须提供 --kokoro-url", file=sys.stderr)
                sys.exit(1)
            zh_k_voice = args.zh_voice if args.zh_voice.startswith("z") else "zf_xiaobei"
            primary_bytes, trans_bytes = synthesize_kokoro_tts(
                flat_regions, args.kokoro_url, args.voice, zh_k_voice, args.kokoro_api_key, args.bilingual
            )
            for reg, audio_bytes, zh_bytes in zip(flat_regions, primary_bytes, trans_bytes):
                reg["audio"] = save_audio_asset(audio_bytes, f"{reg['id']}.mp3", assets_dir, assets_rel_prefix)
                synthesized_count += 1
                if zh_bytes:
                    reg["audioZh"] = save_audio_asset(zh_bytes, f"{reg['id']}-zh.mp3", assets_dir, assets_rel_prefix)

    total_words = sum(len(r.get("words") or []) for r in flat_regions)
    has_translations = any(bool(r.get("translation")) for r in flat_regions)

    template_path = Path(__file__).resolve().parent.parent / "templates" / "reader.html"
    template_html = template_path.read_text(encoding="utf-8")

    # 提取 PDF 内置目录书签（若仅导出部分页码，则仅保留落在所选页范围内的条目）
    page_to_idx = {p_idx + 1: idx for idx, p_idx in enumerate(page_indices)}
    toc_items: list[dict[str, Any]] = []
    try:
        for entry in doc.get_toc(simple=True) or []:
            if len(entry) < 3:
                continue
            lvl, heading, pnum = int(entry[0]), clean_text(str(entry[1])), int(entry[2])
            if heading and pnum in page_to_idx:
                toc_items.append(
                    {
                        "level": max(1, min(4, lvl)),
                        "title": heading,
                        "page": pnum,
                        "pageIndex": page_to_idx[pnum],
                    }
                )
    except Exception:
        toc_items = []

    book_data = {
        "schemaVersion": "2.3",
        "title": title,
        "ttsMode": args.tts,
        "granularity": args.granularity,
        "defaultSpread": bool(args.spread),
        "hasTranslations": has_translations,
        "pageCount": len(pages_payload),
        "regionCount": len(flat_regions),
        "wordCount": total_words,
        "toc": toc_items,
        "glossary": glossary,
        "pages": pages_payload,
    }
    safe_json = json.dumps(book_data, ensure_ascii=False).replace("</", "<\\/")

    final_html = (
        template_html
        .replace("__BOOK_TITLE__", html.escape(title))
        .replace("__BOOK_DATA_JSON__", safe_json)
    )
    output_html.write_text(final_html, encoding="utf-8")

    size_kb = output_html.stat().st_size / 1024.0
    img_total_kb = total_img_bytes / 1024.0
    img_avg_kb = img_total_kb / max(1, len(pages_payload))
    print(f"生成完成: {output_html} ({size_kb:.1f} KB)")
    print(
        f"  页数: {len(pages_payload)} | 句热区: {len(flat_regions)} | 词热区: {total_words} | "
        f"TTS: {args.tts} (已合成 {synthesized_count}/{len(flat_regions)})"
    )
    print(
        f"  底图压缩: {actual_img_ext} (q={args.image_quality}, max={args.max_image_dim}px) | "
        f"图片总计 {img_total_kb:.1f} KB (均 {img_avg_kb:.1f} KB/页)"
    )
    if ocr_pages:
        print(f"  OCR 自动识别页: {ocr_pages} (引擎: {ocr_engine._mode})")
    if empty_pages:
        print(f"  未检测到文字页: {empty_pages}")


if __name__ == "__main__":
    main()
