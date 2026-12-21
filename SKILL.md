---
name: pdf-to-click-read
description: Turn any digital or scanned PDF (picture books, textbooks, English readers) into a click-to-read interactive HTML webpage with zero technical effort from the user. Works on both macOS and Windows via PyMuPDF + RapidOCR (PaddleOCR PP-OCRv4), supporting tap-to-read sentences, tap-to-define English words, bilingual narration, and two-page spread view. Use whenever the user sends a PDF and asks to make a click-to-read webpage, point-and-read e-book, interactive picture book, or "把 PDF 做成点读网页".
---

# PDF 转点读网页（AI 全自动傻瓜化执行指南）

## 核心原则（Agent 必须遵守）

- **零门槛托管**：绝不要求用户自己敲命令、装依赖或手写 JSON 配置文件。用户只需提供 PDF（以及自然语言偏好），其余一切由你自动完成。
- **跨平台自适应**：自动适配当前系统（macOS 或 Windows）。优先使用 `uv run`（自动管理隔离环境）；若无 `uv`，回退到 `python3`（macOS）或 `py`（Windows）。
- **说人话交付**：回复只给文件路径、网页亮点和极简操作说明（双击即可打开），不要用命令行细节打扰用户。

## 全自动执行流程

收到用户的 PDF 文件路径后，按以下步骤静默完成：

### 1. 判断用户意图并自动选择默认配置
- **输出位置**：默认放在原 PDF 同目录下，命名为 `<原文件名>-点读版.html`（页数 >15 页或含离线音频时自动加 `--external-assets`，保持打开流畅）。
- **页面布局**：绘本、教材或用户提到「iPad / 双页 / 翻书」时，自动加 `--spread`。
- **热区粒度**：绘本对话、单词卡或按行排版加 `--granularity line`；一般教材/读物默认 `sentence`。
- **发声引擎**：
  - 默认用 `--tts web`（秒出单文件 HTML，双击就能读）；
  - 若用户提到「手机/微信打开」「真人/好听的声音」「逐词卡拉 OK 高亮」「离线音频」，自动改用 `uv run --with edge-tts ... --tts edge`（搭配 `--external-assets`）。

### 2. 处理扫描件 / 绘本图片 PDF
- 直接运行转换脚本时带 `--ocr auto`；若探测到任何页面缺少原生文字层（扫描件/绘本），**立即自动附加 `--with rapidocr-onnxruntime`** 重跑（内置 PaddleOCR PP-OCRv4，macOS 与 Windows 均自动免配置生效，绝不让用户装 Poppler 或 Tesseract）。

### 3. 自动补全双语翻译与点词词典（当用户需要中文意思 / 双语朗读时）
当 PDF 为英文内容，且用户提到「点单词看中文」「中文翻译」「双语朗读」「儿童绘本」时，**由你自动翻译，禁止让用户手写 JSON**：
1. 先运行提取命令拿到全书句子与生词清单：
   ```bash
   uv run --with rapidocr-onnxruntime scripts/build_click_read.py "<PDF路径>" --extract-text-only "<临时目录>/extracted.json"
   ```
2. 读取 `extracted.json`，直接为你提取的句子撰写自然准确的中文译文，为主要英文单词生成音标与简明中文释义，写入 `<临时目录>/translations.json`：
   ```json
   {
     "glossary": { "morning": { "phonetic": "/ˈmɔːrnɪŋ/", "meaning": "n. 早晨" } },
     "sentences": { "Good morning!": "早上好！" }
   }
   ```
3. 生成最终点读网页时传入 `--translations-json "<临时目录>/translations.json"`（若使用 `--tts edge` 且用户需要双语朗读，同步加 `--bilingual`）。

### 4. 生成并自动质检
```bash
uv run [--with rapidocr-onnxruntime] [--with edge-tts] scripts/build_click_read.py "<PDF路径>" -o "<输出.html>" --title "<书名>" [自动选定的参数]
python3 scripts/validate_reader.py "<输出.html>"   # Windows 用 py scripts/validate_reader.py "<输出.html>"
```
确认校验输出 `PASSED (0 错误)` 后再交付；如开启了临时目录，顺手清理临时 `extracted.json` / `translations.json`。

### 5. 通俗交付话术
只告诉用户三件事：
1. 生成好的点读网页路径（可直接双击浏览器打开）；
2. 包含的功能（共几页、已自动支持点句/点词查中文/双语朗读/双页翻书等）；
3. 3 个顺手操作：点击文字朗读、右上角切「点句 / 点词」与「双页」、空格键播放/方向键翻页。
