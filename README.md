# PDF to Click-to-Read (`pdf-to-click-read`)

**Drop any English picture book, two-column textbook, or scanned PDF into your AI Agent, say one sentence, and get a professional click-to-read HTML webpage preserving the original book layout.**

- **Zero CLI memorization**: Just talk to your AI Agent in plain language—it handles OCR, layout detection, translation, vocabulary popovers, neural voice synthesis, and validation automatically.
- **Natural neural voice by default (`edge-tts`)**: Pre-synthesizes smooth Microsoft neural audio with millisecond word-level karaoke highlighting, working reliably across desktop, iPad, and mobile.
- **Dedicated reading-app UI**: Collapsible left TOC/page sidebar (`T`), eye-care warm paper / light / dark themes, realistic two-page spread with book-spine shading, floating page arrows, and a clean bottom player dock.
- **Accurate two-column detection**: Built-in recursive XY-Cut column engine handles full-width headers/footers plus two-column body text cleanly on both digital and scanned PDFs.
- **Smart WebP image compression**: Automatically encodes crisp WebP page images (`quality=76`, max dimension `1600px`)—cutting image size by ~55–70% vs. standard JPEG while keeping a separate 200 DPI pass for OCR accuracy.
- **Works on macOS & Windows**: Pure prebuilt wheels—no Poppler or Tesseract required. MIT Licensed.

---

## 3-Step Quick Start

### 1. Install the Skill into your AI Agent

Works with Claude Code, Cursor, Antigravity, Codex, OpenCode, and other Agent Skills-compatible tools:

```bash
npx skills add tianyaxiang/pdf-to-click-read
```

> Make sure [`uv`](https://docs.astral.sh/uv/) is installed once on your machine:
> - **macOS**: `brew install uv`
> - **Windows (PowerShell)**: `winget install astral-sh.uv`

### 2. Send a PDF to your AI Agent with a simple prompt

Copy and adapt any of these prompts:

- **One-step click-to-read webpage (natural neural voice + word highlighting)**:
  > "Turn `~/Downloads/storybook.pdf` into a click-to-read webpage."
- **Bilingual kids' picture book (tap-to-define words + bilingual narration + two-page spread)**:
  > "Convert this English picture-book PDF into an interactive reader with tap-to-define Chinese word popovers, English-then-Chinese narration, and two-page spread view."
- **Two-column or scanned textbook PDF**:
  > "This is a scanned two-column textbook PDF—auto-OCR it and generate a click-to-read webpage keeping the original page images."
- **Preview specific pages first**:
  > "Turn only pages 1–5 of this PDF into a click-to-read webpage."
- **Compact file size for mobile sharing**:
  > "Convert this PDF into a click-to-read webpage and compress the page images further for easy sharing."
- **Instant offline single-file preview (Web Speech API)**:
  > "Convert this PDF into a lightweight offline click-to-read HTML using browser speech."

### 3. Open the HTML file and start reading

Your AI Agent automatically runs column-aware extraction (falling back to RapidOCR / PaddleOCR PP-OCRv4 for scanned pages), adds translations and word definitions on demand, synthesizes natural audio with word timings, validates every hotspot, and hands you a ready-to-open `.html` file:

- **Sentence mode**: Tap any sentence to hear natural speech with **synchronized word-by-word highlighting** both on the original book page and in the bottom caption dock.
- **Word mode**: Switch to "Word" mode in the top bar and tap any English word for pronunciation plus an inline **phonetic & meaning popover**.
- **TOC & reading controls**: Collapsible left outline/page sidebar (`T`) with instant jump & search, warm paper / light / dark themes, two-page book spread (`D`), mobile swipe gestures, speed control (`0.65x–1.45x`), loop shadowing, and continuous read-along.

---

<details>
<summary><strong>Advanced CLI Usage (Optional, for developers)</strong></summary>

```bash
# 1. Default mode: Microsoft neural voice (edge-tts) + word timings + two-column engine
uv run scripts/build_click_read.py book.pdf -o reader.html --title "Unit 1" --spread

# 2. Scanned / picture-book PDF (auto RapidOCR / PaddleOCR PP-OCRv4 + default edge-tts)
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o dist/index.html \
  --ocr auto --spread --external-assets

# 3. Extract reading-order text & vocabulary for automated translation
uv run --with rapidocr-onnxruntime scripts/build_click_read.py book.pdf --extract-text-only extracted.json

# 4. Bilingual narration with translations & word glossary
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --voice en-US-AriaNeural --translations-json translations.json --bilingual --spread --external-assets

# 5. Extra-compact WebP images (quality 60, max 1200px)
uv run scripts/build_click_read.py book.pdf -o reader.html --image-quality 60 --max-image-dim 1200

# 6. Fast offline single-file HTML (browser Web Speech API)
uv run scripts/build_click_read.py book.pdf -o reader.html --tts web

# 7. Self-hosted OpenAI-compatible Kokoro TTS
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets

# 8. Automated quality check
python3 scripts/validate_reader.py reader.html   # Windows: py scripts/validate_reader.py reader.html
```

</details>

## License

MIT License
