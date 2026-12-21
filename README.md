# pdf-to-click-read

Convert any PDF (textbooks, English readers, picture books, or study materials) into an **interactive click-to-read HTML webpage** that preserves the exact original page layout with clickable text hotspots, synchronized highlighting, continuous read-along, and multi-engine TTS.

## Features

- **Original Layout Preserved**: Renders each PDF page as crisp high-DPI images and overlays responsive percentage-based clickable hotspots (`0–100%`) that stay pixel-aligned across desktop, iPad, and mobile screens.
- **Smart Sentence & Line Grouping**:
  - `sentence` mode merges multi-line sentences across bounding boxes (supports multi-rect highlighting for wrapped lines).
  - `line` mode keeps individual lines clickable—ideal for flashcards, dialogues, and picture books.
- **Three TTS Backends**:
  - `web` (default): Zero-dependency **single-file HTML** powered by the browser's Web Speech API with automatic per-sentence language detection (`en-US`, `zh-CN`, etc.).
  - `edge`: Pre-generates natural neural voices via `edge-tts`.
  - `kokoro`: Connects to any OpenAI-compatible **Kokoro TTS** endpoint (`/v1/audio/speech`).
- **Scanned PDF Support**: Accepts an external `--regions-json` file (from OCR or a vision model) so image-only scanned PDFs work identically to native-text PDFs.
- **Built-in Reader Controls**: Click-to-read, continuous page/book read-along, loop-current-sentence for shadowing practice, speed control (`0.6x–1.5x`), hotspot visibility toggle, subtitle bar, and keyboard shortcuts (`Space`, `←/→`, `R`).

## Installation

### As an Agent Skill

```bash
npx skills add tianyaxiang/pdf-to-click-read
```

Or install Python dependencies directly:

```bash
pip install -r requirements.txt
```

## Quick Start

### 1. Single-file HTML (Web Speech API)

```bash
python3 scripts/build_click_read.py textbook.pdf \
  --output textbook-reader.html \
  --title "English Unit 1"
```

### 2. Pre-synthesized Neural Audio (`edge-tts`)

```bash
pip install edge-tts
python3 scripts/build_click_read.py textbook.pdf \
  --output dist/index.html \
  --tts edge \
  --voice en-US-AriaNeural \
  --external-assets
```

### 3. Self-hosted Kokoro TTS

```bash
python3 scripts/build_click_read.py textbook.pdf \
  --output dist/index.html \
  --tts kokoro \
  --kokoro-url http://127.0.0.1:8880/v1/audio/speech \
  --voice af_heart \
  --external-assets
```

### 4. Scanned PDFs with Custom Regions JSON

```bash
python3 scripts/build_click_read.py scanned.pdf \
  --regions-json regions.json \
  --output scanned-reader.html
```

Example `regions.json` (normalized `0..1` coordinates):

```json
[
  {
    "page": 1,
    "text": "Good morning, everyone!",
    "lang": "en-US",
    "rects": [[0.10, 0.22, 0.55, 0.27]]
  }
]
```

## CLI Options

| Flag | Default | Description |
| :--- | :--- | :--- |
| `--output, -o` | `<stem>-reader.html` | Output HTML path |
| `--title` | PDF filename | Webpage display title |
| `--granularity` | `sentence` | `sentence` or `line` hotspot grouping |
| `--dpi` | `150` | Page rendering DPI |
| `--image-format` | `webp` | `webp`, `jpeg`, or `png` |
| `--pages` | all | Page selection, e.g. `1-5,8` |
| `--lang` | `auto` | Default speech language (`auto`, `en-US`, `zh-CN`, etc.) |
| `--tts` | `web` | `web`, `edge`, or `kokoro` |
| `--voice` | auto | Voice name for `edge` or `kokoro` |
| `--kokoro-url` | — | OpenAI-compatible TTS endpoint URL |
| `--regions-json` | — | Custom hotspot JSON for scanned PDFs |
| `--external-assets` | `false` | Export images/audio to sibling `<stem>_assets/` directory |
| `--export-pages-only` | — | Export rendered page PNGs to a folder for external OCR/VLM |

## License

MIT
