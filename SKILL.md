---
name: pdf-to-click-read
description: 把任意电子版或扫描件 PDF（英语绘本、双栏教材、填空练习、扫描课本）一键转成专业互动点读 HTML 网页，零技术门槛。支持 macOS/Windows，兼容 WorkBuddy、豆包、Claude Code、Cursor、Antigravity 与 Codex；内置 PyMuPDF + RapidOCR、默认微软自然语音(edge-tts)逐词高亮、精准左右双栏与填空识别、WebP底图压缩及左侧可伸缩目录。Use whenever the user asks to turn a PDF into a click-to-read webpage, interactive picture book, or "把 PDF 做成点读网页".
license: MIT
compatibility: "Cross-platform (macOS & Windows). Works with WorkBuddy, Doubao, Claude Code, Cursor, Antigravity, Codex, and OpenCode. Uses uv (recommended) or Python 3.10+."
metadata:
  author: tianyaxiang
  version: "2.4.0"
---

# PDF 转点读网页（AI 全自动傻瓜化执行指南）

## 核心原则（Agent 必须遵守）

- **零门槛托管**：绝不要求用户自己敲命令、装依赖或手写 JSON 配置文件。用户只需提供 PDF（以及自然语言偏好），其余一切由你自动完成。
- **跨客户端路径与运行器自适应（兼容 WorkBuddy / 豆包 / Claude Code / Cursor / Antigravity / Codex）**：
  1. **定位技能目录**：先确定本 `SKILL.md` 所在的绝对目录 `<SKILL_DIR>`，所有脚本均通过 `"<SKILL_DIR>/scripts/build_click_read.py"` 绝对路径调用，绝不假设当前工作目录在 Skill 内。
  2. **自动选择 Python 运行器**：
     - **优先 `uv run`**（自动隔离环境并安装 `pymupdf`、`edge-tts`、`pillow`）；若遇到沙箱或目录权限拦截 `uv` 缓存创建（`Permission denied` / `Operation not permitted`），自动将 `UV_CACHE_DIR` 指向可写临时目录（macOS/Linux: `/tmp/uv-cache`，Windows: `%TEMP%\uv-cache`）重跑。
     - **无 `uv` 自动回退**（常见于 WorkBuddy / 豆包桌面端或云端沙箱）：直接使用 `python3`（macOS/Linux）或 `py` / `python`（Windows）；若缺少依赖先静默执行 `python3 -m pip install -q -r "<SKILL_DIR>/requirements.txt"`（扫描件按需补装 `rapidocr-onnxruntime`），再运行脚本。
  3. **断网/受限沙箱自动降级**：默认使用 `edge-tts` 微软神经语音；若当前环境无法连接外网，脚本会在连续 2 次网络错误后自动熔断并无缝切换为浏览器内置发音（`web`），绝不卡死中断。
- **说人话交付**：回复只给文件路径、网页亮点和极简操作说明（双击即可打开），不要用命令行细节打扰用户。

## 全自动执行流程

收到用户的 PDF 文件路径后，按以下步骤静默完成：

### 1. 判断用户意图并自动选择默认配置
- **输出位置**：默认放在原 PDF 同目录下，命名为 `<原文件名>-点读版.html`（页数 >8 页或开启离线音频且文件较大时，自动加 `--external-assets` 把图片和音频外置到同级文件夹，打开秒开流畅）。
- **发声引擎（默认 `edge-tts`）**：
  - 默认预合成微软自然人声 MP3 与毫秒级逐词时间戳（手机、iPad、微信和电脑全兼容，开箱即享原书+字幕双端逐词同步高亮）；
  - 仅当用户明确要求「纯离线 / 无网络 / 秒出单个 HTML 文件」时，改传 `--tts web`。
- **页面布局与版面识别**：
  - 内置递归 XY-Cut 左右双栏引擎与矢量/像素级填空横线识别，自动按「顶部通栏 → 完整左栏 → 完整右栏 → 底部通栏」排序，且自动桥接填空题、过滤上标序号；
  - 绘本、教材或用户提到「iPad / 双页 / 翻书」时，自动加 `--spread`。
- **热区粒度**：绘本对话、单词卡或按行排版加 `--granularity line`；一般教材/读物默认 `sentence`。
- **底图自动压缩**：默认启用 WebP 深度压缩（`quality=76`、最长边 `≤1600px`，体积比传统 JPEG 缩小约 55%–70%，且不影响 200 DPI 独立 OCR 精度）；若用户提到「文件再小一点 / 方便发微信 / 极致压缩」，自动加 `--image-quality 60 --max-image-dim 1200`。

### 2. 处理扫描件 / 绘本图片 PDF
- 默认 `--ocr auto`；若探测到任意页面缺少原生文字层（纯图片扫描件/绘本），**立即自动附加 OCR 依赖重跑**（`uv` 模式加 `--with rapidocr-onnxruntime`，纯 Python 模式先 `pip install -q rapidocr-onnxruntime`），内置 PaddleOCR PP-OCRv4，macOS 与 Windows 均自动免配置生效，绝不让用户装 Poppler 或 Tesseract。

### 3. 自动补全双语翻译与点词词典（当用户需要中文意思 / 双语朗读时）
当 PDF 为英文内容，且用户提到「点单词看中文」「中文翻译」「双语朗读」「儿童绘本」时，**由你自动翻译，禁止让用户手写 JSON**：
1. 先提取全书按正确阅读顺序排列的句子与生词清单：
   ```bash
   uv run [--with rapidocr-onnxruntime] "<SKILL_DIR>/scripts/build_click_read.py" "<PDF路径>" --extract-text-only "<临时目录>/extracted.json"
   ```
2. 读取 `extracted.json`，直接为句子撰写自然准确的中文译文，为主要英文单词生成音标与简明中文释义，写入 `<临时目录>/translations.json`：
   ```json
   {
     "glossary": { "morning": { "phonetic": "/ˈmɔːrnɪŋ/", "meaning": "n. 早晨" } },
     "sentences": { "Good morning!": "早上好！" }
   }
   ```
3. 生成最终点读网页时传入 `--translations-json "<临时目录>/translations.json"`（若用户要求先读英文再读中文，同步加 `--bilingual`）。

### 4. 生成并自动质检
```bash
uv run [--with rapidocr-onnxruntime] "<SKILL_DIR>/scripts/build_click_read.py" "<PDF路径>" -o "<输出.html>" --title "<书名>" [自动选定的参数]
python3 "<SKILL_DIR>/scripts/validate_reader.py" "<输出.html>"   # Windows 用 py 或 python
```
确认校验输出 `PASSED (0 错误)` 后再交付；顺手清理临时 `extracted.json` / `translations.json`。

### 5. 通俗交付话术
只告诉用户三件事：
1. 生成好的点读网页路径（双击直接用浏览器打开；若用了外置资源，提醒保留旁边的 `*_assets` 文件夹）；
2. 包含的功能（共几页、已用微软自然语音合成并带逐词跟读高亮、支持左右双栏与填空识别、已配点词查中文/双语朗读/双页翻书等）；
3. 3 个顺手操作：点击句子听朗读、左侧可伸缩目录栏快速跳页/切章节（快捷键 `T`）、顶部切换「点句朗读 / 点词查义」与护眼主题，键盘支持空格播放与方向键翻页。
