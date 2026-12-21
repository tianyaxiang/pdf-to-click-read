# PDF 转点读网页（`pdf-to-click-read`）

**把任意英语绘本、课本或扫描件 PDF 扔给 AI，说一句话，自动变成保留原书画面的互动点读网页。**

- **完全不用懂代码、不用敲命令**：装好 Skill 后，直接用自然语言跟 AI 说话就行。
- **macOS & Windows 通用**：纯 Python 自动运行，不需要折腾 Poppler 或 Tesseract。
- **MIT 免费开源**：个人学习、家庭启蒙或商业项目均可自由使用。

---

## 3 步零门槛上手

### 第 1 步：把 Skill 装进你的 AI 助手

在终端执行一条命令安装（支持 Claude Code、Cursor、Antigravity、Codex、OpenCode 等）：

```bash
npx skills add tianyaxiang/pdf-to-click-read
```

> 电脑里建议提前装一个轻量运行器 `uv`（装一次就够了）：
> - **macOS**：`brew install uv`
> - **Windows (PowerShell)**：`winget install astral-sh.uv`

### 第 2 步：把 PDF 发给 AI，说一句大白话

直接拖入或指定你的 PDF 文件路径，像下面这样对 AI 说即可（**直接复制就能用**）：

- **最简用法（快速生成单文件）**：
  > 「帮我把这个 PDF 做成点读网页：`~/Downloads/绘本.pdf`」
- **儿童英语绘本（点词看中文 + 双语朗读 + 平板双页翻书）**：
  > 「把这本英语绘本 PDF 做成点读网页，要能点单词看中文意思、支持先读英文再读中文，并默认双页翻书」
- **发到手机 / 微信里也能稳稳出声（真人感语音）**：
  > 「把这个 PDF 转成点读网页，帮我用自然人声合成离线音频，方便发到手机和 iPad 上看」
- **拍照 / 扫描件 PDF**：
  > 「这是一个扫描版教材 PDF，帮我自动识别文字并做成原图点读网页」
- **只转其中几页试看**：
  > 「帮我先把这个 PDF 的第 1 到 5 页做成点读网页看看效果」

### 第 3 步：打开生成的网页开始点读

AI 会在后台自动完成「识别文字（扫描件自动高精度 OCR）→ 自动翻译中文与生词词典 → 合成语音 → 质量检查」，最后直接给你一个 `.html` 文件，**双击即可在浏览器打开使用**：

- **点句模式**：点页面任意句子即高亮整句，朗读时**逐词卡拉 OK 同步跳动高亮**，底部显示原文与中文译文。
- **点词模式**：点右上角切到「点词」，点任意英文单词立即发音，词旁弹出**音标 + 中文释义卡片**。
- **翻书与跟读**：支持 iPad/电脑**双页跨页翻书**、手机触控左右滑动翻页、`0.65x–1.45x` 变速、单句复读与整本连读。

---

<details>
<summary><strong>高级用法与命令行参数（可选，开发者参考）</strong></summary>

如果你希望脱离 AI 直接在终端批量调用脚本，可使用以下命令：

```bash
# 1. 电子 PDF -> 单文件点读 HTML（Web Speech API）
uv run scripts/build_click_read.py book.pdf -o reader.html --title "英语教材 Unit 1"

# 2. 扫描件 / 绘本 PDF（自动启用 RapidOCR / PaddleOCR PP-OCRv4）
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o reader.html --ocr auto --spread

# 3. 预合成微软神经语音 MP3 + 逐词时间戳 + 双语音频
uv run --with edge-tts scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts edge --voice en-US-AriaNeural \
  --translations-json translations.json --bilingual --spread --external-assets

# 4. 对接自建 OpenAI 兼容 Kokoro TTS 服务
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets

# 5. 自动化质量校验
python3 scripts/validate_reader.py reader.html   # Windows 用 py scripts/validate_reader.py reader.html
```

**技术架构**：PyMuPDF（原生矢量词/句坐标提取 + 高清渲染）+ RapidOCR（PaddleOCR PP-OCRv4 ONNX 扫描件识别）+ Web Speech / `edge-tts` / Kokoro 三引擎 TTS。

</details>

## 开源协议

MIT License
