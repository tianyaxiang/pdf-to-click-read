#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = [
#   "pymupdf>=1.24.0",
# ]
# ///
"""
pdf-to-click-read: 将 PDF 转换为保留原版排版与插图的热区点读 HTML 网页。
支持：
- 电子 PDF 自动提取句子级 / 行级精确坐标热区（支持跨行多矩形联动高亮）
- 扫描件 PDF 通过 --regions-json 接入 OCR / 视觉模型坐标
- 三种 TTS 引擎：web（浏览器 Web Speech API 单文件）、edge（edge-tts）、kokoro（OpenAI 兼容接口）
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import html
import json
import os
import re
import sys
import urllib.request
from pathlib import Path
from typing import Any

try:
    import pymupdf as fitz  # PyMuPDF
except ImportError:
    print(
        "错误：未检测到 PyMuPDF。请先安装依赖：\n  pip install pymupdf",
        file=sys.stderr,
    )
    sys.exit(1)

# 句末切分：排除小数点(0.8)、行首序号(1. )及常见缩写(Mr./Dr./e.g.)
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
    latin_count = sum(1 for ch in text if ("a" <= ch.lower() <= "z"))
    if cjk_count > 0 and cjk_count >= latin_count * 0.25:
        return "zh-CN"
    return "en-US"


def parse_page_range(spec: str | None, total_pages: int) -> list[int]:
    """解析 '1-3,5,8-10' 为 0-based 页码列表。"""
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


def clean_line_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def normalize_rect(bbox: tuple[float, float, float, float], w: float, h: float) -> list[float]:
    x0, y0, x1, y1 = bbox
    pad_x = w * 0.002
    pad_y = h * 0.0025
    nx0 = max(0.0, min(1.0, (x0 - pad_x) / w))
    ny0 = max(0.0, min(1.0, (y0 - pad_y) / h))
    nx1 = max(0.0, min(1.0, (x1 + pad_x) / w))
    ny1 = max(0.0, min(1.0, (y1 + pad_y) / h))
    return [round(nx0, 4), round(ny0, 4), round(nx1, 4), round(ny1, 4)]


def is_noise_line(text: str, bbox: tuple[float, float, float, float], page_h: float) -> bool:
    if not text or len(text) == 0:
        return True
    # 过滤页眉/页脚纯页码
    if PURE_PAGE_NUM_RE.match(text):
        y_center = (bbox[1] + bbox[3]) / 2.0
        if y_center < page_h * 0.08 or y_center > page_h * 0.92:
            return True
    # 过滤纯符号线
    if not re.search(r"[\w\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", text):
        return True
    return False


def join_fragments(prev: str, nxt: str) -> str:
    if not prev:
        return nxt
    if prev.endswith("-") and nxt and nxt[0].islower():
        return prev[:-1] + nxt
    # 中日韩字符间不加多余空格
    if CJK_RE.search(prev[-1]) or CJK_RE.search(nxt[0]):
        return prev + nxt
    return prev + " " + nxt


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


def extract_page_regions(
    page: fitz.Page,
    granularity: str,
    default_lang: str,
) -> list[dict[str, Any]]:
    w = float(page.rect.width)
    h = float(page.rect.height)
    raw = page.get_text("dict")
    regions: list[dict[str, Any]] = []

    # 收集全页有效文本行并按阅读顺序排序（保留字号用于判断标题/段落切换）
    all_lines: list[dict[str, Any]] = []
    for block in raw.get("blocks", []):
        if block.get("type") != 0:
            continue
        for line in block.get("lines", []):
            spans = line.get("spans", [])
            txt = clean_line_text("".join(s.get("text", "") for s in spans))
            bbox = tuple(line["bbox"])
            if is_noise_line(txt, bbox, h):
                continue
            avg_size = sum(float(s.get("size", 12)) for s in spans) / max(1, len(spans))
            all_lines.append({"text": txt, "bbox": bbox, "size": avg_size})

    all_lines.sort(key=lambda it: (round(it["bbox"][1] / 6), it["bbox"][0]))

    if granularity == "line":
        for item in all_lines:
            txt = item["text"]
            regions.append(
                {
                    "text": txt,
                    "lang": detect_lang(txt, default_lang),
                    "rects": [normalize_rect(item["bbox"], w, h)],
                }
            )
        return regions

    # sentence 模式：智能跨行（及跨紧密相邻 block）聚合完整句子
    buf_text = ""
    buf_rects: list[list[float]] = []
    prev_bbox: tuple[float, float, float, float] | None = None
    prev_size: float | None = None

    def flush_buf() -> None:
        nonlocal buf_text, buf_rects
        if buf_text.strip() and buf_rects:
            regions.append(
                {
                    "text": buf_text.strip(),
                    "lang": detect_lang(buf_text.strip(), default_lang),
                    "rects": buf_rects,
                }
            )
        buf_text = ""
        buf_rects = []

    for item in all_lines:
        txt = item["text"]
        bbox = item["bbox"]
        size = item["size"]

        # 若垂直间距过大、字号突变（标题/正文切换）或新行以列表/对话开头，则先结束前一句
        if prev_bbox is not None and buf_text:
            line_h = max(prev_bbox[3] - prev_bbox[1], bbox[3] - bbox[1], 10.0)
            v_gap = bbox[1] - prev_bbox[3]
            size_jump = prev_size is not None and abs(size - prev_size) / max(prev_size, 1.0) > 0.2
            new_bullet = bool(re.match(r"^(?:[-•·*]\s+|\d{1,2}[\.\)]\s+)", txt))
            if v_gap > line_h * 1.4 or v_gap < -line_h * 0.6 or size_jump or new_bullet or buf_text.endswith(":"):
                flush_buf()

        segments = split_line_into_sentences(txt, bbox)
        for seg_text, seg_bbox in segments:
            buf_text = join_fragments(buf_text, seg_text)
            buf_rects.append(normalize_rect(seg_bbox, w, h))
            if SENTENCE_END_RE.search(seg_text):
                flush_buf()

        prev_bbox = bbox
        prev_size = size

    flush_buf()
    return regions


def render_page_image(page: fitz.Page, dpi: int, fmt: str) -> tuple[bytes, str, str]:
    zoom = dpi / 72.0
    mat = fitz.Matrix(zoom, zoom)
    pix = page.get_pixmap(matrix=mat, alpha=False)
    target = fmt.lower()
    if target == "webp":
        try:
            return pix.tobytes("webp", jpg_quality=85), "image/webp", "webp"
        except Exception:
            target = "jpeg"
    if target in ("jpg", "jpeg"):
        return pix.tobytes("jpeg", jpg_quality=86), "image/jpeg", "jpg"
    return pix.tobytes("png"), "image/png", "png"


def load_external_regions(json_path: Path, page_sizes: dict[int, tuple[float, float]]) -> dict[int, list[dict[str, Any]]]:
    data = json.loads(json_path.read_text(encoding="utf-8"))
    by_page: dict[int, list[dict[str, Any]]] = {}
    for item in data:
        pno = int(item.get("page", 1))
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        raw_rects = item.get("rects")
        if not raw_rects and item.get("bbox"):
            raw_rects = [item["bbox"]]
        if not raw_rects:
            continue
        norm_rects = []
        pw, ph = page_sizes.get(pno, (1.0, 1.0))
        for r in raw_rects:
            x0, y0, x1, y1 = [float(v) for v in r]
            # 若数值大于 1.0，则视作像素/点坐标按页面尺寸归一化
            if max(x0, y0, x1, y1) > 1.05 and pw > 1.0 and ph > 1.0:
                x0, x1 = x0 / pw, x1 / pw
                y0, y1 = y0 / ph, y1 / ph
            norm_rects.append([round(max(0.0, min(1.0, x0)), 4), round(max(0.0, min(1.0, y0)), 4), round(max(0.0, min(1.0, x1)), 4), round(max(0.0, min(1.0, y1)), 4)])
        by_page.setdefault(pno, []).append(
            {
                "text": text,
                "lang": str(item.get("lang") or detect_lang(text, "auto")),
                "rects": norm_rects,
            }
        )
    return by_page


async def synthesize_edge_tts(items: list[dict[str, Any]], voice_override: str | None) -> list[bytes]:
    try:
        import edge_tts  # type: ignore
    except ImportError:
        print("错误：使用 --tts edge 需要先安装 edge-tts：\n  pip install edge-tts", file=sys.stderr)
        sys.exit(1)

    sem = asyncio.Semaphore(5)

    async def synth_one(item: dict[str, Any]) -> bytes:
        voice = voice_override
        if not voice:
            lang = item.get("lang", "en-US").lower()
            if lang.startswith("zh"):
                voice = "zh-CN-XiaoxiaoNeural"
            elif lang.startswith("ja"):
                voice = "ja-JP-NanamiNeural"
            elif lang.startswith("ko"):
                voice = "ko-KR-SunHiNeural"
            else:
                voice = "en-US-AriaNeural"
        async with sem:
            comm = edge_tts.Communicate(item["text"], voice=voice)
            chunks = []
            async for chunk in comm.stream():
                if chunk.get("type") == "audio":
                    chunks.append(chunk["data"])
            return b"".join(chunks)

    return await asyncio.gather(*(synth_one(it) for it in items))


def synthesize_kokoro_tts(
    items: list[dict[str, Any]],
    endpoint: str,
    voice_override: str | None,
    api_key: str | None,
) -> list[bytes]:
    results: list[bytes] = []
    for idx, item in enumerate(items, 1):
        voice = voice_override
        if not voice:
            voice = "zf_xiaobei" if item.get("lang", "").lower().startswith("zh") else "af_heart"
        payload = json.dumps(
            {
                "model": "kokoro",
                "input": item["text"],
                "voice": voice,
                "response_format": "mp3",
            }
        ).encode("utf-8")
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        req = urllib.request.Request(endpoint, data=payload, headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            results.append(resp.read())
        if idx % 10 == 0 or idx == len(items):
            print(f"  [Kokoro TTS] 已合成 {idx}/{len(items)}")
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description="将 PDF 转换为原版热区点读 HTML 网页")
    parser.add_argument("pdf", type=Path, help="输入 PDF 文件路径")
    parser.add_argument("-o", "--output", type=Path, default=None, help="输出 HTML 文件路径")
    parser.add_argument("--title", type=str, default=None, help="网页显示标题")
    parser.add_argument("--granularity", choices=["sentence", "line"], default="sentence", help="热区聚合粒度")
    parser.add_argument("--dpi", type=int, default=150, help="页面渲染清晰度 DPI（默认 150）")
    parser.add_argument("--image-format", choices=["webp", "jpeg", "png"], default="webp", help="底图格式")
    parser.add_argument("--pages", type=str, default=None, help="页码范围，如 1-5,8")
    parser.add_argument("--lang", type=str, default="auto", help="默认朗读语言（auto / en-US / zh-CN 等）")
    parser.add_argument("--tts", choices=["web", "edge", "kokoro"], default="web", help="TTS 朗读引擎")
    parser.add_argument("--voice", type=str, default=None, help="edge-tts 或 Kokoro 音色名")
    parser.add_argument("--kokoro-url", type=str, default=None, help="Kokoro OpenAI 兼容语音合成地址")
    parser.add_argument("--kokoro-api-key", type=str, default=None, help="Kokoro API Key（可选）")
    parser.add_argument("--regions-json", type=Path, default=None, help="外部 OCR/视觉模型热区 JSON（用于扫描件）")
    parser.add_argument("--external-assets", action="store_true", help="将图片与音频输出到同级 *_assets 目录")
    parser.add_argument("--export-pages-only", type=Path, default=None, help="仅导出页面 PNG 到指定目录供 OCR/视觉识别")
    args = parser.parse_args()

    if not args.pdf.exists():
        print(f"错误：找不到输入文件 {args.pdf}", file=sys.stderr)
        sys.exit(1)

    doc = fitz.open(str(args.pdf))
    total_pages = len(doc)
    page_indices = parse_page_range(args.pages, total_pages)
    if not page_indices:
        print("错误：未选中任何有效页码", file=sys.stderr)
        sys.exit(1)

    # 仅导出页面图片模式（供扫描件 OCR / 视觉模型标注热区）
    if args.export_pages_only:
        args.export_pages_only.mkdir(parents=True, exist_ok=True)
        for p_idx in page_indices:
            page = doc[p_idx]
            img_bytes, _, _ = render_page_image(page, args.dpi, "png")
            out_img = args.export_pages_only / f"page-{p_idx + 1:03d}.png"
            out_img.write_bytes(img_bytes)
        print(f"已导出 {len(page_indices)} 页 PNG 至 {args.export_pages_only}")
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

    pages_payload: list[dict[str, Any]] = []
    flat_regions: list[dict[str, Any]] = []
    empty_text_pages: list[int] = []

    global_id = 1
    for p_idx in page_indices:
        page = doc[p_idx]
        pno = p_idx + 1
        img_bytes, mime, ext = render_page_image(page, args.dpi, args.image_format)

        if assets_dir is not None:
            img_name = f"page-{pno:03d}.{ext}"
            (assets_dir / img_name).write_bytes(img_bytes)
            img_src = f"{assets_rel_prefix}/{img_name}"
        else:
            b64 = base64.b64encode(img_bytes).decode("ascii")
            img_src = f"data:{mime};base64,{b64}"

        if external_regions is not None:
            regions = external_regions.get(pno, [])
        else:
            regions = extract_page_regions(page, args.granularity, args.lang)

        if not regions:
            empty_text_pages.append(pno)

        for r in regions:
            r["id"] = f"r{global_id}"
            r["page"] = pno
            r["audio"] = None
            global_id += 1
            flat_regions.append(r)

        pages_payload.append(
            {
                "page": pno,
                "width": round(float(page.rect.width), 2),
                "height": round(float(page.rect.height), 2),
                "image": img_src,
                "regions": regions,
            }
        )

    # 可选离线音频合成（edge-tts / kokoro）
    if args.tts != "web" and flat_regions:
        print(f"正在通过 {args.tts} 合成 {len(flat_regions)} 条热区音频...")
        if args.tts == "edge":
            audios = asyncio.run(synthesize_edge_tts(flat_regions, args.voice))
        else:
            if not args.kokoro_url:
                print("错误：使用 --tts kokoro 必须提供 --kokoro-url", file=sys.stderr)
                sys.exit(1)
            audios = synthesize_kokoro_tts(flat_regions, args.kokoro_url, args.voice, args.kokoro_api_key)

        for region, audio_bytes in zip(flat_regions, audios):
            if assets_dir is not None:
                audio_dir = assets_dir / "audio"
                audio_dir.mkdir(exist_ok=True)
                audio_name = f"{region['id']}.mp3"
                (audio_dir / audio_name).write_bytes(audio_bytes)
                region["audio"] = f"{assets_rel_prefix}/audio/{audio_name}"
            else:
                b64_audio = base64.b64encode(audio_bytes).decode("ascii")
                region["audio"] = f"data:audio/mpeg;base64,{b64_audio}"

    template_path = Path(__file__).resolve().parent.parent / "templates" / "reader.html"
    template_html = template_path.read_text(encoding="utf-8")

    book_data = {
        "title": title,
        "ttsMode": args.tts,
        "granularity": args.granularity,
        "pageCount": len(pages_payload),
        "regionCount": len(flat_regions),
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
    print(f"  页数: {len(pages_payload)} | 可点读热区: {len(flat_regions)} | 发声引擎: {args.tts}")
    if empty_text_pages:
        print(
            f"  提示：第 {empty_text_pages} 页未检测到原生文本层（可能为扫描件或纯插图页）。"
            "如需点读扫描件，可先用 --export-pages-only 导出页面图并结合 --regions-json 生成热区。"
        )


if __name__ == "__main__":
    main()
