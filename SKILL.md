---
name: pdf-to-click-read
description: Cross-platform (macOS & Windows) skill to convert digital or scanned PDF textbooks, picture books, and readers into interactive click-to-read HTML webpages using PyMuPDF + RapidOCR (PaddleOCR PP-OCRv4), with word-level tap-to-define popovers, synchronized word-by-word highlighting, bilingual narration, spread view, and Web Speech / edge-tts / Kokoro TTS. Use when the user asks to turn a PDF into a click-to-read webpage, interactive picture book, point-and-read e-book, or "PDF 转点读网页".
---

# PDF to Click-to-Read Webpage v2.0 (`pdf-to-click-read`)

跨平台支持 **macOS 与 Windows**（纯 Python Wheel，无需安装 Poppler 或 Tesseract），采用 **PyMuPDF + RapidOCR（PaddleOCR PP-OCRv4）** 双路管线，将电子 PDF 或扫描件绘本转为词/句双层热区互动点读网页。

## 环境准备（macOS & Windows 通用）

内置 PEP 723 依赖声明，**推荐直接用 `uv run`**（macOS: `brew install uv`；Windows PowerShell: `winget install astral-sh.uv`）：

```bash
# 电子 PDF（默认 Web Speech API 单文件 HTML）
uv run scripts/build_click_read.py book.pdf -o reader.html --title "书名"

# 扫描件 / 绘本 PDF（自动回退 RapidOCR PP-OCRv4，无需系统 OCR 软件）
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o reader.html --ocr auto
```

## 进阶能力工作流

### 1. 词级点读查词 + 双语朗读（`--translations-json`）

如需点单词弹中文释义或「先英后中」双语朗读，先生成 `translations.json`：

```json
{
  "glossary": {
    "morning": { "phonetic": "/ˈmɔːrnɪŋ/", "meaning": "n. 早晨" }
  },
  "sentences": {
    "Good morning, Emma!": "早上好，艾玛！"
  }
}
```

然后传入 `--translations-json translations.json`（搭配 `--spread` 可在宽屏/平板默认开启双页跨页翻书）。

### 2. 高拟真离线音频 + 逐词卡拉 OK 时间轴高亮

```bash
# Microsoft Edge 神经语音（自动提取 WordBoundary 毫秒时间轴，支持 --bilingual 双语音频）
uv run --with edge-tts scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts edge --voice en-US-AriaNeural --translations-json translations.json --bilingual --external-assets

# 自建 OpenAI 兼容 Kokoro TTS 服务
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets
```

### 3. 自动化质量校验（交付前必跑）

```bash
python3 scripts/validate_reader.py reader.html   # Windows 可用 py scripts/validate_reader.py reader.html
```

校验 Schema、图片/音频资源完整性、所有句框与词框坐标范围及时间戳单调性；确认 `PASSED (0 错误)` 后汇报输出路径与操作说明（点句/点词切换、`Space` 播放、`←/→` 翻页、`D` 双页切换、`H` 热区框、`R` 重读）。
