#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = [
#   "pymupdf>=1.24.0",
# ]
# ///
"""
pdf-to-click-read v2.0:
将任意 PDF（电子教材 / 扫描绘本 / 英文读物）转换为原版热区点读 HTML 网页。

三层智能解析管线：
1. 电子 PDF 原生矢量层（PyMuPDF）：零错字提取句级 + 词级精确坐标；
2. 扫描件 / 绘本图片页自动 OCR（RapidOCR / PaddleOCR PP-OCRv4 ONNX）：复杂彩色背景与中英混排高精度识别；
3. 外部坐标与双语释义注入（--regions-json / --translations-json）：支持视觉大模型校对、整句翻译与词典释义。

三合一 TTS + 逐词同步高亮：
- web（默认零依赖单文件，支持 Web Speech onboundary 逐词高亮）
- edge（edge-tts 预合成 MP3 + 毫秒级 WordBoundary 时间轴，支持中英双语音频）
- kokoro（OpenAI 兼容 Kokoro TTS 服务，支持中英双语音频）
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

# Windows 控制台默认可能为 GBK，强制切换 UTF-8 避免打印中文或符号报错
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

try:
    import pymupdf as fitz
except ImportError:
    print("错误：未检测到 PyMuPDF。请运行 pip install pymupdf 或使用 uv run 运行。", file=sys.stderr)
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
    """当 OCR 仅提供行框时，按字符位置比例派生精准词级热区框。"""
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
    """将 PyMuPDF 原生词框精确归属到所属句子片段。"""
    sx0, sy0, sx1, sy1 = seg_rect
    matched: list[dict[str, Any]] = []
    for pw in page_words:
        wx0, wy0, wx1, wy1 = pw["rect"]
        cx = (wx0 + wx1) / 2.0
        cy = (wy0 + wy1) / 2.0
        if sx0 - 0.008 <= cx <= sx1 + 0.008 and sy0 - 0.006 <= cy <= sy1 + 0.006:
            matched.append(
                {
                    "text": pw["text"],
                    "clean": pw["clean"],
                    "rect": pw["rect"],
                }
            )
    if matched:
        return matched
    return estimate_word_boxes_in_rect(seg_text, seg_rect)


def group_lines_to_regions(
    all_lines: list[dict[str, Any]],
    page_words: list[dict[str, Any]] | None,
    w: float,
    h: float,
    granularity: str,
    default_lang: str,
) -> list[dict[str, Any]]:
    all_lines.sort(key=lambda it: (round(it["bbox"][1] / 6), it["bbox"][0]))
    regions: list[dict[str, Any]] = []

    if granularity == "line":
        for item in all_lines:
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

    for item in all_lines:
        txt = item["text"]
        bbox = item["bbox"]
        size = item["size"]

        if prev_bbox is not None and buf_text:
            line_h = max(prev_bbox[3] - prev_bbox[1], bbox[3] - bbox[1], 10.0)
            v_gap = bbox[1] - prev_bbox[3]
            size_jump = prev_size is not None and abs(size - prev_size) / max(prev_size, 1.0) > 0.22
            new_bullet = bool(re.match(r"^(?:[-•·*]\s+|\d{1,2}[\.\)]\s+)", txt))
            if v_gap > line_h * 1.4 or v_gap < -line_h * 0.6 or size_jump or new_bullet or buf_text.endswith(":"):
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


def extract_native_page_regions(
    page: fitz.Page,
    granularity: str,
    default_lang: str,
) -> list[dict[str, Any]]:
    w = float(page.rect.width)
    h = float(page.rect.height)
    raw = page.get_text("dict")

    # 提取原生词级坐标（100% 精确，支持英文逐词点读与高亮）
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
            "未安装 OCR 引擎。推荐安装轻量版 RapidOCR（内置 PaddleOCR PP-OCRv4 模型）：\n"
            "  uv run --with rapidocr-onnxruntime scripts/build_click_read.py ...\n"
            "  或 pip install rapidocr-onnxruntime"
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
            # 使用 TemporaryDirectory 避免 Windows 上 NamedTemporaryFile 句柄占用导致无法读取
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


def render_page_image(page: fitz.Page, dpi: int, fmt: str) -> tuple[bytes, str, str, int, int]:
    zoom = dpi / 72.0
    pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
    pw, ph = int(pix.width), int(pix.height)
    target = fmt.lower()
    if target == "webp":
        try:
            return pix.tobytes("webp", jpg_quality=85), "image/webp", "webp", pw, ph
        except Exception:
            target = "jpeg"
    if target in ("jpg", "jpeg"):
        return pix.tobytes("jpeg", jpg_quality=86), "image/jpeg", "jpg", pw, ph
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

        raw_words = item.get("words")
        if raw_words:
            words = raw_words
        else:
            words = estimate_word_boxes_in_rect(text, norm_rects[0])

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
    """加载可选的 translations.json，注入整句翻译与词级中文释义词典。"""
    payload = json.loads(trans_path.read_text(encoding="utf-8"))
    glossary: dict[str, dict[str, str]] = {}

    if isinstance(payload, dict):
        # 词典: { "glossary": { "morning": { "phonetic": "...", "meaning": "早晨" } } }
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

        # 句译: 支持按 id（"r1"）或按原文精确匹配（"sentences"）
        by_id = payload.get("by_id", {})
        by_text = payload.get("sentences", {})
        for reg in flat_regions:
            if reg["id"] in by_id:
                reg["translation"] = str(by_id[reg["id"]]).strip()
            elif reg["text"] in by_text:
                reg["translation"] = str(by_text[reg["text"]]).strip()

    return glossary


def attach_word_timings(region: dict[str, Any], boundaries: list[dict[str, Any]]) -> None:
    """将 edge-tts WordBoundary 毫秒级时间轴精准对齐到 region['words']。"""
    words = region.get("words") or []
    if not words or not boundaries:
        return
    b_idx = 0
    for w in words:
        target = w.get("clean") or w["text"].lower()
        found = None
        # 在当前位置附近小窗口内模糊匹配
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
) -> tuple[list[tuple[bytes, list[dict[str, Any]]]], list[bytes | None]]:
    try:
        import edge_tts  # type: ignore
    except ImportError:
        print("错误：使用 --tts edge 需要 edge-tts（uv run --with edge-tts ... 或 pip install edge-tts）", file=sys.stderr)
        sys.exit(1)

    sem = asyncio.Semaphore(5)

    async def synth_text(text: str, lang: str, forced_voice: str | None) -> tuple[bytes, list[dict[str, Any]]]:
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
            return b"".join(chunks), boundaries

    primary_tasks = [synth_text(it["text"], it.get("lang", "en-US"), voice_override) for it in items]
    primary_results = await asyncio.gather(*primary_tasks)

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


def save_audio_asset(audio_bytes: bytes, file_name: str, assets_dir: Path | None, rel_prefix: str) -> str:
    if assets_dir is not None:
        audio_dir = assets_dir / "audio"
        audio_dir.mkdir(exist_ok=True)
        (audio_dir / file_name).write_bytes(audio_bytes)
        return f"{rel_prefix}/audio/{file_name}"
    return "data:audio/mpeg;base64," + base64.b64encode(audio_bytes).decode("ascii")


def main() -> None:
    parser = argparse.ArgumentParser(description="pdf-to-click-read v2.0：PDF 转词/句双层原版热区点读网页")
    parser.add_argument("pdf", type=Path, help="输入 PDF 文件路径")
    parser.add_argument("-o", "--output", type=Path, default=None, help="输出 HTML 文件路径")
    parser.add_argument("--title", type=str, default=None, help="网页显示书名")
    parser.add_argument("--granularity", choices=["sentence", "line"], default="sentence", help="热区聚合粒度")
    parser.add_argument("--dpi", type=int, default=150, help="页面渲染清晰度 DPI（默认 150）")
    parser.add_argument("--image-format", choices=["webp", "jpeg", "png"], default="webp", help="底图格式")
    parser.add_argument("--pages", type=str, default=None, help="页码范围，如 1-5,8")
    parser.add_argument("--lang", type=str, default="auto", help="默认朗读语言（auto / en-US / zh-CN 等）")
    parser.add_argument(
        "--ocr",
        choices=["auto", "always", "off"],
        default="auto",
        help="OCR 策略：auto（无文本层自动回退 RapidOCR/PaddleOCR）、always（强制 OCR）、off（禁用）",
    )
    parser.add_argument(
        "--ocr-engine",
        choices=["auto", "rapidocr", "paddle"],
        default="auto",
        help="OCR 后端引擎（默认 auto：优先轻量 RapidOCR PP-OCRv4，其次完整 PaddleOCR）",
    )
    parser.add_argument("--tts", choices=["web", "edge", "kokoro"], default="web", help="TTS 朗读引擎")
    parser.add_argument("--voice", type=str, default=None, help="主朗读音色")
    parser.add_argument("--zh-voice", type=str, default="zh-CN-XiaoxiaoNeural", help="中文/译文朗读音色")
    parser.add_argument("--bilingual", action="store_true", help="启用双语音频合成（搭配 translations-json）")
    parser.add_argument("--kokoro-url", type=str, default=None, help="Kokoro OpenAI 兼容接口 URL")
    parser.add_argument("--kokoro-api-key", type=str, default=None, help="Kokoro API Key（可选）")
    parser.add_argument("--regions-json", type=Path, default=None, help="外部 OCR/视觉模型热区 JSON")
    parser.add_argument("--translations-json", type=Path, default=None, help="整句翻译与词典释义 JSON")
    parser.add_argument("--spread", action="store_true", help="桌面/横屏默认开启双页跨页翻书视图")
    parser.add_argument("--external-assets", action="store_true", help="将图片与音频输出到同级 *_assets 目录")
    parser.add_argument("--export-pages-only", type=Path, default=None, help="仅导出各页 PNG 到指定目录")
    parser.add_argument("--extract-text-only", type=Path, default=None, help="仅提取句子与去重英文词清单到 JSON（供 AI 自动翻译生成 translations.json）")
    args = parser.parse_args()

    if not args.pdf.exists():
        print(f"错误：找不到输入文件 {args.pdf}", file=sys.stderr)
        sys.exit(1)

    doc = fitz.open(str(args.pdf))
    page_indices = parse_page_range(args.pages, len(doc))
    if not page_indices:
        print("错误：未选中任何有效页码", file=sys.stderr)
        sys.exit(1)

    if args.export_pages_only:
        args.export_pages_only.mkdir(parents=True, exist_ok=True)
        for p_idx in page_indices:
            img_bytes, _, _, _, _ = render_page_image(doc[p_idx], args.dpi, "png")
            (args.export_pages_only / f"page-{p_idx + 1:03d}.png").write_bytes(img_bytes)
        print(f"已导出 {len(page_indices)} 页 PNG 至 {args.export_pages_only}")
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
                ocr_png, _, _, ow, oh = render_page_image(page, max(args.dpi, 200), "png")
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
        args.extract_text_only.parent.mkdir(parents=True, exist_ok=True)
        args.extract_text_only.write_text(
            json.dumps({"sentences": sentences_out, "english_words": unique_words}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已提取 {len(sentences_out)} 个句子与 {len(unique_words)} 个不重复英文词 -> {args.extract_text_only}")
        return

    output_html = args.output or args.pdf.with_name(f"{args.pdf.stem}-reader.html")
    output_html.parent.mkdir(parents=True, exist_ok=True)
    title = args.title or args.pdf.stem

    assets_dir: Path | None = None
    assets_rel_prefix = ""
    if args.external_assets:
        assets_dir = output_html.with_name(f"{output_html.stem}_assets")
        assets_dir.mkdir(parents=True, exist_ok=True)
        assets_rel_prefix = assets_dir.name

    page_sizes = {p_idx + 1: (float(doc[p_idx].rect.width), float(doc[p_idx].rect.height)) for p_idx in page_indices}
    external_regions = load_external_regions(args.regions_json, page_sizes) if args.regions_json else None
    ocr_engine = OCREngine(args.ocr_engine)

    pages_payload: list[dict[str, Any]] = []
    flat_regions: list[dict[str, Any]] = []
    ocr_pages: list[int] = []
    empty_pages: list[int] = []

    global_id = 1
    for p_idx in page_indices:
        page = doc[p_idx]
        pno = p_idx + 1
        img_bytes, mime, ext, img_w, img_h = render_page_image(page, args.dpi, args.image_format)

        if assets_dir is not None:
            img_name = f"page-{pno:03d}.{ext}"
            (assets_dir / img_name).write_bytes(img_bytes)
            img_src = f"{assets_rel_prefix}/{img_name}"
        else:
            img_src = f"data:{mime};base64," + base64.b64encode(img_bytes).decode("ascii")

        source_mode = "native"
        if external_regions is not None:
            regions = external_regions.get(pno, [])
            source_mode = "external"
        else:
            regions = [] if args.ocr == "always" else extract_native_page_regions(page, args.granularity, args.lang)
            if not regions and args.ocr in ("auto", "always"):
                # 使用高分辨率 PNG 供 RapidOCR / PaddleOCR 识别
                ocr_png, _, _, ocr_w, ocr_h = render_page_image(page, max(args.dpi, 200), "png")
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
        glossary = apply_translations_and_glossary(flat_regions, args.translations_json)

    # TTS 离线音频合成
    if args.tts != "web" and flat_regions:
        print(f"正在通过 {args.tts} 合成 {len(flat_regions)} 条热区音频...")
        if args.tts == "edge":
            primary_res, trans_res = asyncio.run(
                synthesize_edge_tts_with_timings(flat_regions, args.voice, args.zh_voice, args.bilingual)
            )
            for reg, (audio_bytes, boundaries), zh_bytes in zip(flat_regions, primary_res, trans_res):
                reg["audio"] = save_audio_asset(audio_bytes, f"{reg['id']}.mp3", assets_dir, assets_rel_prefix)
                attach_word_timings(reg, boundaries)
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
                if zh_bytes:
                    reg["audioZh"] = save_audio_asset(zh_bytes, f"{reg['id']}-zh.mp3", assets_dir, assets_rel_prefix)

    total_words = sum(len(r.get("words") or []) for r in flat_regions)
    has_translations = any(bool(r.get("translation")) for r in flat_regions)

    template_path = Path(__file__).resolve().parent.parent / "templates" / "reader.html"
    template_html = template_path.read_text(encoding="utf-8")

    book_data = {
        "schemaVersion": "2.0",
        "title": title,
        "ttsMode": args.tts,
        "granularity": args.granularity,
        "defaultSpread": bool(args.spread),
        "hasTranslations": has_translations,
        "pageCount": len(pages_payload),
        "regionCount": len(flat_regions),
        "wordCount": total_words,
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
    print(f"生成完成: {output_html} ({size_kb:.1f} KB)")
    print(
        f"  页数: {len(pages_payload)} | 句/块热区: {len(flat_regions)} | 词级热区: {total_words} | TTS: {args.tts}"
    )
    if ocr_pages:
        print(f"  OCR 自动识别页: {ocr_pages} (引擎: {ocr_engine._mode})")
    if empty_pages:
        print(f"  未检测到文字页: {empty_pages}（可能为纯插图/空白页）")


if __name__ == "__main__":
    main()
