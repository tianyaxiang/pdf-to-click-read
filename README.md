# pdf-to-click-read

**Cross-platform (macOS & Windows) MIT-licensed Agent Skill** that turns digital or scanned PDF textbooks, picture books, and English readers into interactive click-to-read HTML webpages—powered by **PyMuPDF + RapidOCR (PaddleOCR PP-OCRv4)** with zero system dependencies (no Poppler or Tesseract needed).

## Highlights (v2.0)

- **Hybrid Dual-Path Parsing (PyMuPDF + RapidOCR PP-OCRv4)**:
  - **Digital PDFs**: Extracts native vector word & sentence coordinates directly via PyMuPDF with 100% accuracy in milliseconds.
  - **Scanned / Picture-Book PDFs**: Automatically falls back to **RapidOCR (`rapidocr-onnxruntime`, PaddleOCR PP-OCRv4 ONNX)** for high-accuracy detection on colorful illustrations, stylized fonts, and mixed Chinese/English text—only ~14 MB with prebuilt wheels for both macOS and Windows.
- **Word-Level + Sentence-Level Interaction**:
  - **Tap Sentence**: Reads the full sentence with multi-line highlight and **synchronized word-by-word karaoke highlighting** (via `edge-tts` `WordBoundary` millisecond timings or Web Speech `onboundary`).
  - **Tap Word**: Taps any word to hear pronunciation and pop up an inline **Chinese meaning & phonetic card** (via `--translations-json`).
- **Two-Page Spread & Bilingual Mode**:
  - Toggle single-page or side-by-side **two-page book spread** (`D`), with swipe gestures on phones & iPads.
  - Supports **Original / Original + Chinese / Chinese-only** bilingual narration and subtitle display.
- **Three TTS Backends**:
  - `web` (default): Zero-dependency single-file HTML via browser Web Speech API.
  - `edge`: Pre-synthesized neural MP3s with millisecond word timings via `edge-tts`.
  - `kokoro`: Self-hosted OpenAI-compatible **Kokoro TTS** (`/v1/audio/speech`).
- **Built-in Quality Validator**: `scripts/validate_reader.py` checks schema integrity, asset files, word/sentence bounding boxes, and timestamp monotonicity.
- **MIT License**: Free for both personal and commercial use.

## Quick Start (macOS & Windows)

Install [`uv`](https://docs.astral.sh/uv/) (macOS: `brew install uv` · Windows PowerShell: `winget install astral-sh.uv`), then run with zero manual venv setup:

### 1. Digital PDF → Single-file Interactive HTML

```bash
uv run scripts/build_click_read.py textbook.pdf -o textbook-reader.html --title "Unit 1"
```

### 2. Scanned Picture-Book PDF (Auto RapidOCR PP-OCRv4)

```bash
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o book-reader.html --ocr auto --spread
```

### 3. Bilingual Word Popovers + Synchronized Word-by-Word Audio (`edge-tts`)

```bash
uv run --with edge-tts scripts/build_click_read.py textbook.pdf -o dist/index.html \
  --tts edge --voice en-US-AriaNeural \
  --translations-json translations.json --bilingual --spread --external-assets
```

### 4. Self-hosted Kokoro TTS

```bash
uv run scripts/build_click_read.py textbook.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets
```

### 5. Automated Validation

```bash
# macOS / Linux
python3 scripts/validate_reader.py textbook-reader.html
# Windows PowerShell
py scripts/validate_reader.py textbook-reader.html
```

## `translations.json` Format

```json
{
  "glossary": {
    "morning": { "phonetic": "/ˈmɔːrnɪŋ/", "meaning": "n. 早晨，上午" },
    "park": { "phonetic": "/pɑːrk/", "meaning": "n. 公园" }
  },
  "sentences": {
    "The sun rises early over the quiet green park.": "太阳早早升起在宁静的绿色公园上空。"
  }
}
```

## Install as an Agent Skill

```bash
npx skills add tianyaxiang/pdf-to-click-read
```

## License

MIT License
