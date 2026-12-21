---
name: pdf-to-click-read
description: Convert any PDF (textbooks, picture books, English readers, or documents) into an interactive click-to-read HTML webpage that preserves the original page layout with clickable text hotspots, synchronized highlighting, continuous read-along, speed control, and TTS via Web Speech API, edge-tts, or Kokoro TTS. Use when the user asks to turn a PDF into a click-to-read webpage, point-and-read e-book, interactive audio reader, or "PDF 转点读网页".
---

# PDF to Click-to-Read Webpage (`pdf-to-click-read`)

将 PDF 转换为**保留原版排版与插图的热区点读网页**（支持单文件自包含 HTML 或轻量静态目录），点击页面上任意句子或文本块即可精准高亮并朗读。

## 依赖准备

脚本内置 PEP 723 依赖声明，**推荐直接使用 `uv run` 免配置运行**（也支持 Python 3.10–3.13 + `pip install pymupdf`）：

```bash
# 免安装直接运行（推荐）
uv run scripts/build_click_read.py <input.pdf> --output <output.html>
# 使用 --tts edge 时附加 edge-tts：
uv run --with edge-tts scripts/build_click_read.py <input.pdf> --tts edge --output <output.html>
```

## 标准工作流

### 1. 默认模式：生成单文件热区点读网页（Web Speech API，零外部依赖）

```bash
python3 scripts/build_click_read.py <input.pdf> \
  --output <output.html> \
  --title "教材名称" \
  --granularity sentence \
  --lang auto
```

- `--granularity`: `sentence`（默认，按中英文句末标点聚合跨行句子，适合教材/读物）或 `line`（按行切分，适合词卡/绘本对话气泡）。
- `--dpi`: 页面渲染清晰度，默认 `150`（移动端轻量化可用 `120`，高清大屏可用 `200`）。
- `--pages`: 可选页码范围，如 `1-5,8`（不填默认转换全部页面）。
- `--lang`: `auto`（自动识别每句中英文）、`en-US`、`en-GB`、`zh-CN`、`ja-JP` 等。
- `--external-assets`: 当 PDF 页数较多（>15 页）时建议开启，将页面图片与音频导出到同级 `<output>_assets/` 目录，避免单文件过大。

### 2. 高拟真离线音频模式（`edge-tts` 或 Kokoro TTS）

当目标设备为手机微信/iOS Safari 或需要自然人声离线播放时：

```bash
# 使用 Microsoft Edge 神经语音（免费高质量）
python3 scripts/build_click_read.py <input.pdf> \
  --output <output.html> \
  --tts edge \
  --voice en-US-AriaNeural \
  --external-assets

# 对接自建 OpenAI 兼容 Kokoro TTS 服务
python3 scripts/build_click_read.py <input.pdf> \
  --output <output.html> \
  --tts kokoro \
  --kokoro-url https://your-kokoro-host/v1/audio/speech \
  --voice af_heart \
  --external-assets
```

### 3. 扫描件 / 纯图片 PDF 处理流程

若脚本提示某些页面未检测到原生文字层：
1. 先运行 `--export-pages-only <dir>` 导出各页高清 PNG；
2. 使用视觉模型或 OCR 识别每页文本与归一化坐标 `[x0, y0, x1, y1]`（`0~1` 比例），写入 `regions.json`：
   ```json
   [
     {"page": 1, "text": "Hello, world!", "lang": "en-US", "rects": [[0.12, 0.24, 0.45, 0.29]]}
   ]
   ```
3. 重新运行脚本并传入 `--regions-json regions.json`，即可生成完全一致的原版热区点读网页。

## 交付与验收清单

- 生成后检查控制台输出的页数、热区总数与文件体积；
- 如文件大于 25 MB，提示用户改用 `--external-assets` 或适当降低 `--dpi 120`；
- 将最终 HTML 文件路径汇报给用户，并说明快捷键：`Space` 播放/暂停、`←/→` 翻页、`R` 重读当前句。
