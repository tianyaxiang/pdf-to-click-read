# PDF 转点读网页（`pdf-to-click-read`）

**把任意英语绘本、双栏教材或扫描件 PDF 扔给 AI，说一句话，自动变成专业点读软件级互动 HTML 网页。**

- **完全不用懂代码、不用敲命令**：装好 Skill 后，直接用大白话跟 AI 对话就行。
- **默认自然人声 + 逐词高亮**：默认内置微软神经语音（`edge-tts`），自带毫秒级逐词时间轴，手机、iPad 和电脑都能稳稳出声。
- **专业点读软件界面**：护眼暖纸 / 纯净浅灰 / 暗夜三主题、左侧可伸缩章节/页面目录栏、仿真双页精装书脊、悬浮翻页键与底部点读播放舱。
- **精准识别左右双栏**：内置递归 XY-Cut 分栏引擎，电子版与扫描件双栏教材都能按「先左栏后右栏」准确排序，不串行、不乱序。
- **内置高压缩 WebP 底图**：自动将页面压缩为高清 WebP（默认体积比传统 JPEG 减少约 55%–70%，且不牺牲扫描件 OCR 识别精度），网页更轻、打开更快。
- **macOS & Windows 通用**：纯预编译依赖自动运行，无需折腾 Poppler 或 Tesseract，MIT 免费开源。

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

- **一键生成专业点读网页（默认自然人声 + 逐词高亮）**：
  > 「帮我把这个 PDF 做成点读网页：`~/Downloads/绘本.pdf`」
- **儿童英语绘本（点词看中文 + 双语朗读 + 双页翻书）**：
  > 「把这本英语绘本 PDF 做成点读网页，要能点单词看中文意思、支持先读英文再读中文，并默认双页翻书」
- **双栏教材 / 扫描版 PDF**：
  > 「这是一个扫描版双栏教材 PDF，帮我自动识别文字并做成原图点读网页」
- **只转其中几页试看**：
  > 「帮我先把这个 PDF 的第 1 到 5 页做成点读网页看看效果」
- **发微信 / 极致小体积**：
  > 「把这个 PDF 做成点读网页，图片帮我压缩小一点，方便发到微信里直接看」
- **纯离线快速预览（不联网合成音频）**：
  > 「用浏览器自带语音快速把这个 PDF 转成单个离线点读 HTML」

### 第 3 步：双击打开网页，享受专业点读体验

AI 会在后台自动完成「识别文字与左右分栏（扫描件自动高精度 OCR）→ 自动翻译中文与生词词典 → 合成微软自然语音与逐词时间轴 → 质量检查」，最后直接给你一个 `.html` 文件，**双击即可在浏览器打开使用**：

- **点句朗读**：点击页面任意句子，原书词框与底部字幕同步**逐词高亮跳动**，底部柔和展示中文译文。
- **点词查义**：顶部一键切换「点词查义」，点击任意英文单词立即发音，词旁弹出**音标 + 中文释义卡片**。
- **目录与跟读**：支持左侧可伸缩章节/页面目录快速跳页（`T` 键展开/收起，支持页数搜索）、护眼三主题、仿真双页精装翻书、手机滑动翻页、`0.65x–1.45x` 变速、单句复读与整本连读。

---

<details>
<summary><strong>高级用法与命令行参数（可选，开发者参考）</strong></summary>

如果你希望脱离 AI 直接在终端批量调用脚本，可使用以下命令：

```bash
# 1. 默认模式：微软神经语音（edge-tts）+ 逐词时间轴 + 左右双栏智能识别
uv run scripts/build_click_read.py book.pdf -o reader.html --title "英语教材 Unit 1" --spread

# 2. 扫描件 / 绘本 PDF（自动启用 RapidOCR / PaddleOCR PP-OCRv4 + 默认 edge-tts）
uv run --with rapidocr-onnxruntime scripts/build_click_read.py scanned.pdf -o dist/index.html \
  --ocr auto --spread --external-assets

# 3. 搭配中文译文词典 + 双语音频（先读英文再读中文）
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --voice en-US-AriaNeural --translations-json translations.json --bilingual --spread --external-assets

# 4. 极致轻量压缩（WebP 质量 60 + 限制最长边 1200px，适合长绘本或微信分享）
uv run scripts/build_click_read.py book.pdf -o reader.html --image-quality 60 --max-image-dim 1200

# 5. 极速纯离线单文件（切换为浏览器 Web Speech API，不联网）
uv run scripts/build_click_read.py book.pdf -o reader.html --tts web

# 6. 对接自建 OpenAI 兼容 Kokoro TTS 服务
uv run scripts/build_click_read.py book.pdf -o dist/index.html \
  --tts kokoro --kokoro-url http://127.0.0.1:8880/v1/audio/speech --voice af_heart --external-assets

# 7. 自动化质量校验
python3 scripts/validate_reader.py reader.html   # Windows 用 py scripts/validate_reader.py reader.html
```

**技术架构**：PyMuPDF（原生矢量词/句坐标提取 + 高清渲染）+ 递归 XY-Cut 左右分栏引擎 + RapidOCR（PaddleOCR PP-OCRv4 ONNX 扫描件识别）+ 默认 `edge-tts`（`WordBoundary` 毫秒级时间轴）/ Web Speech / Kokoro 三引擎 TTS。

</details>

## 开源协议

MIT License
