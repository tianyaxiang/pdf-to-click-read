#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10,<3.14"
# dependencies = [
#   "pymupdf>=1.24.0",
# ]
# ///
"""生成两页图文示例 PDF，用于端到端验证 pdf-to-click-read 热区提取与点读网页生成。"""

import sys
from pathlib import Path

import pymupdf as fitz


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("sample-english-reader.pdf")
    doc = fitz.open()

    # Page 1: 英文绘本/课本风格
    p1 = doc.new_page(width=595, height=842)
    p1.draw_rect(fitz.Rect(48, 48, 547, 130), color=(0.15, 0.15, 0.2), fill=(0.96, 0.96, 0.98))
    p1.insert_text((70, 92), "Unit 1: Morning at the Park", fontsize=22, color=(0.1, 0.1, 0.14))
    p1.insert_text((70, 114), "Click any sentence below to listen and practice shadowing.", fontsize=11, color=(0.4, 0.4, 0.45))

    p1.draw_circle(fitz.Point(470, 240), 46, color=(0.95, 0.65, 0.1), fill=(0.99, 0.85, 0.35))
    body1 = (
        "The sun rises early over the quiet green park. "
        "Birds sing cheerful songs from the tall oak trees. "
        "Emma walks her little dog along the winding path and smiles at her neighbors."
    )
    p1.insert_textbox(fitz.Rect(56, 175, 400, 340), body1, fontsize=14, lineheight=1.6)

    p1.draw_rect(fitz.Rect(56, 370, 539, 470), color=(0.82, 0.84, 0.88), fill=(0.98, 0.98, 0.99))
    p1.insert_textbox(
        fitz.Rect(74, 390, 520, 455),
        "Dialogue:\n- Good morning, Emma! Is your puppy ready for a walk?\n- Yes! He loves chasing yellow leaves every morning.",
        fontsize=13,
        lineheight=1.55,
    )
    p1.insert_text((290, 815), "1", fontsize=10, color=(0.5, 0.5, 0.5))

    # Page 2
    p2 = doc.new_page(width=595, height=842)
    p2.insert_text((56, 86), "Unit 1: Key Expressions", fontsize=20, color=(0.1, 0.1, 0.14))
    p2.insert_textbox(
        fitz.Rect(56, 130, 530, 320),
        "1. Practice makes perfect. Read every sentence aloud twice.\n"
        "2. Adjust the playback speed to 0.8x when shadowing new vocabulary.\n"
        "3. Switch to loop mode to repeat difficult phrases effortlessly.",
        fontsize=14,
        lineheight=1.7,
    )
    p2.insert_text((290, 815), "2", fontsize=10, color=(0.5, 0.5, 0.5))

    doc.save(str(out))
    print(f"已生成示例 PDF: {out}")


if __name__ == "__main__":
    main()
