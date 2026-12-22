#!/usr/bin/env python3
"""
pdf-to-click-read v2.0 自动化质量校验器：
校验生成的点读网页内嵌 Schema、图片资产、句/词坐标边界、音频资源与时间戳单调性。
"""

from __future__ import annotations

import json
import re
import sys
import urllib.parse
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def validate_html(html_path: Path) -> int:
    if not html_path.exists():
        print(f"[FAIL] 文件不存在: {html_path}")
        return 1

    text = html_path.read_text(encoding="utf-8")
    m = re.search(r'<script id="book-data" type="application/json">(.*?)</script>', text, re.S)
    if not m:
        print("[FAIL] 缺少内嵌 <script id='book-data'> 数据块")
        return 1

    data = json.loads(m.group(1).replace("<\\/", "</"))
    errors: list[str] = []
    warnings: list[str] = []

    pages = data.get("pages", [])
    if not pages:
        errors.append("pages 为空")

    base_dir = html_path.parent
    total_regions = 0
    total_words = 0

    for p in pages:
        pno = p.get("page")
        img = p.get("image", "")
        if not img:
            errors.append(f"第 {pno} 页缺少底图 image")
        elif not img.startswith("data:image/"):
            rel_img = urllib.parse.unquote(img)
            if not (base_dir / rel_img).exists():
                errors.append(f"第 {pno} 页外置图片不存在: {img}")

        regions = p.get("regions", [])
        if not regions:
            warnings.append(f"第 {pno} 页无任何热区（可能为纯插图页或扫描件未开启 OCR）")

        for r in regions:
            total_regions += 1
            rid = r.get("id", "?")
            if not str(r.get("text", "")).strip():
                errors.append(f"{rid} 文本为空")
            rects = r.get("rects") or []
            if not rects:
                errors.append(f"{rid} 缺少 rects 坐标")
            for rc in rects:
                if len(rc) != 4 or not all(0.0 <= float(v) <= 1.0 for v in rc) or rc[2] <= rc[0] or rc[3] <= rc[1]:
                    errors.append(f"{rid} 句框坐标非法: {rc}")

            words = r.get("words") or []
            total_words += len(words)
            prev_start = -1
            for w in words:
                wrc = w.get("rect")
                if not wrc or len(wrc) != 4 or not all(0.0 <= float(v) <= 1.0 for v in wrc) or wrc[2] <= wrc[0] or wrc[3] <= wrc[1]:
                    errors.append(f"{rid} 词框坐标非法: {w}")
                if "startMs" in w:
                    if w["startMs"] < prev_start:
                        warnings.append(f"{rid} 词时间戳非单调递增: {w}")
                    prev_start = w["startMs"]

            for audio_key in ("audio", "audioZh"):
                aud = r.get(audio_key)
                if aud and not str(aud).startswith("data:audio/"):
                    rel_aud = urllib.parse.unquote(str(aud))
                    if not (base_dir / rel_aud).exists():
                        errors.append(f"{rid} 外置音频不存在: {aud}")

    print(
        f"校验目标: {html_path.name} | Schema v{data.get('schemaVersion', '1.0')} | "
        f"页数 {len(pages)} | 句热区 {total_regions} | 词热区 {total_words}"
    )
    for w in warnings:
        print(f"  [WARN] {w}")
    for e in errors:
        print(f"  [FAIL] {e}")

    if errors:
        print(f"结果: FAILED ({len(errors)} 错误, {len(warnings)} 警告)")
        return 1
    print(f"结果: PASSED (0 错误, {len(warnings)} 警告)")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("用法: python3 scripts/validate_reader.py <output.html>")
        sys.exit(2)
    sys.exit(validate_html(Path(sys.argv[1])))
