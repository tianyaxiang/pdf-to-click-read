# PDF to Click-to-Read (`pdf-to-click-read`)

**Drop any English picture book, textbook, or scanned PDF into your AI Agent, say one sentence, and get an interactive click-to-read HTML webpage preserving the original book layout.**

- **Zero CLI memorization**: Just talk to your AI Agent in plain language—it handles OCR, translation, vocabulary popovers, voice synthesis, and validation automatically.
- **Works on macOS & Windows**: Pure prebuilt wheels—no Poppler or Tesseract setup required.
- **MIT Licensed**: Free for personal and commercial use.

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

- **Quick single-file reader**:
  > "Turn `~/Downloads/storybook.pdf` into a click-to-read webpage."
- **Bilingual kids' picture book (tap-to-define words + bilingual audio + two-page spread)**:
  > "Convert this English picture-book PDF into an interactive reader with tap-to-define Chinese word popovers, English-then-Chinese narration, and two-page spread view."
- **Mobile & iPad friendly (pre-generated natural voice audio)**:
  > "Convert this PDF into a click-to-read webpage with pre-generated natural voice audio so it plays reliably on phones and iPads."
- **Scanned / photo PDF**:
  > "This is a scanned textbook PDF—auto-OCR it and generate a click-to-read webpage keeping the original page images."
- **Preview specific pages first**:
  > "Turn only pages 1–5 of this PDF into a click-to-read webpage."

### 3. Open the HTML file and start reading

Your AI Agent automatically detects digital vs. scanned pages (falling back to RapidOCR / PaddleOCR PP-OCRv4 when needed), generates translations and word definitions on demand, validates every hotspot, and hands you a ready-to-open `.html` file:

- **Sentence mode**: Tap any sentence to hear it read aloud with **synchronized word-by-word karaoke highlighting** and optional Chinese translation.
- **Word mode**: Switch to "Word" mode and tap any English word for pronunciation plus an inline **phonetic & meaning popover**.
- **Book controls**: Two-page spread on tablets/desktops (`D`), touch swipe on mobile, speed adjustment (`0.65x–1.45x`), loop-current-sentence shadowing, and continuous read-along.

---

<details>
<summary><strong>Advanced CLI Usage (Optional, for developers)</strong></summary>

```bash
# 1. Digital PDF -> single-file HTML (Web Speech API)
uv run scripts/build_click_read.py book.pdf -o reader.html --title "Unit 1"

# 2. Scanned PDF (auto RapidOCR / PaddleOCR PP-OCRv4)
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o reader.html --ocr auto --spread

# 3. Extract text & English vocabulary for automated translation
uv run --with rapidocr-onnxruntime scripts/build_click_read.py book.pdf --extract-text-only extracted.json

# 4. Pre-synthesized neural MP3s + word timings + bilingual narration (edge-tts)
uv run --with edge-tts scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts edge --voice en-US-AriaNeural \
  --translations-json translations.json --bilingual --spread --external-assets

# 5. Self-hosted OpenAI-compatible Kokoro TTS
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets

# 6. Automated quality check
python3 scripts/validate_reader.py reader.html   # Windows: py scripts/validate_reader.py reader.html
```

</details>

## License

MIT License
