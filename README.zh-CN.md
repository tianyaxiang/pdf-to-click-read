# pdf-to-click-read · 跨平台 PDF 转互动点读网页（v2.0）

**同时支持 macOS 与 Windows**、采用 **MIT 开源协议（可自由商用）** 的 Agent Skill。底层采用 **PyMuPDF + RapidOCR（PaddleOCR PP-OCRv4 ONNX）** 双路智能管线，无需安装 Poppler 或 Tesseract，一键将电子教材、扫描绘本或英文分级读物转为保留原版排版的高级点读网页。

## v2.0 核心特性

- **PyMuPDF + RapidOCR（PP-OCRv4）双路智能解析**：
  - **电子 PDF 零误差直出**：优先读取原生矢量层，毫秒级精准提取**句级 + 词级**双层坐标，100% 零 OCR 错字。
  - **扫描件 / 绘本自动 OCR**：遇到纯图片页自动回退至轻量级 **RapidOCR（内置 PaddleOCR PP-OCRv4 模型，仅 ~14 MB）**，对彩色插画背景、艺术字与中英混排具备极高识别率；macOS 与 Windows 均有原生预编译包，彻底告别系统依赖折腾。
- **点句 + 点词双模式 & 逐词同步高亮**：
  - **点句模式**：点击任意句子联动高亮全句，朗读过程中**逐词卡拉 OK 高亮**在原书对应单词上精准跳动（支持 `edge-tts` `WordBoundary` 毫秒级时间轴及 Web Speech `onboundary`）。
  - **点词模式**：点击原书任意英文单词，立即发音并在词旁弹出**音标 + 中文释义浮窗**，可一键重读或切换「读整句」。
- **平板双页跨页翻书 & 中英双语朗读**：
  - 宽屏与 iPad 横屏支持一键切换**左右双页跨页翻书**（快捷键 `D`），手机端自动单页并支持触控左右滑动翻页。
  - 配合 `--translations-json` 支持**仅原文 / 原文+译文双语连读 / 仅译文**三种朗读模式与底部实时双语字幕。
- **三种 TTS 引擎自由切换**：
  - `web`（默认）：浏览器内置 Web Speech API，零依赖生成**单文件 HTML**，双击即读。
  - `edge`：`edge-tts` 预合成微软神经语音 MP3，自动附带逐词时间戳并支持双语音频打包。
  - `kokoro`：对接自建 OpenAI 兼容 **Kokoro TTS** 服务，稳定可控。
- **自动化质检脚本**：内置 `scripts/validate_reader.py`，自动检查 Schema、图片/音频完整性、所有句/词坐标边界及时间戳单调性。

## 快速开始（macOS & Windows 通用）

先安装轻量运行工具 [`uv`](https://docs.astral.sh/uv/)（**macOS**：`brew install uv`；**Windows PowerShell**：`winget install astral-sh.uv`），即可零配置运行：

### 1. 电子 PDF → 单文件互动点读 HTML

```bash
uv run scripts/build_click_read.py textbook.pdf -o textbook-reader.html --title "英语教材 Unit 1"
```

### 2. 扫描件 / 绘本 PDF（自动启用 RapidOCR PP-OCRv4 + 双页跨页）

```bash
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o book-reader.html --ocr auto --spread
```

### 3. 点词查义 + 中英双语 + 逐词卡拉 OK 时间轴（`edge-tts`）

```bash
uv run --with edge-tts scripts/build_click_read.py textbook.pdf -o dist/index.html \
  --tts edge --voice en-US-AriaNeural \
  --translations-json translations.json --bilingual --spread --external-assets
```

### 4. 对接自建 Kokoro TTS

```bash
uv run scripts/build_click_read.py textbook.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets
```

### 5. 运行自动化质检

```bash
# macOS / Linux
python3 scripts/validate_reader.py textbook-reader.html
# Windows PowerShell
py scripts/validate_reader.py textbook-reader.html
```

## `translations.json` 格式示例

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

## 作为 Agent Skill 安装

```bash
npx skills add tianyaxiang/pdf-to-click-read
```

## 开源协议

MIT License（支持个人与商业项目自由使用与二次开发）
