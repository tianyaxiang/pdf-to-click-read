# pdf-to-click-read · PDF 转原版热区点读网页

将任意 PDF（英语教材、儿童绘本、分级读物或学习资料）一键转换为**保留原版排版与插图的交互式点读网页**：点击页面上任意句子或区块即可高亮发声，支持单文件 HTML 直接分享或配合离线音频部署。

## 核心特性

- **原版排版 100% 保留**：将 PDF 每页渲染为高清底图，按百分比坐标（`0–100%`）在原图文字上方精准叠加透明点读热区，PC、iPad 与手机端自适应缩放绝不偏移。
- **智能句子/行级热区聚合**：
  - `sentence` 模式（默认）：按中英文句末标点自动合并跨行句子，支持多行联动高亮，点读更符合自然语流。
  - `line` 模式：按单行独立切分，适合单词卡、绘本气泡对话框与标题。
- **三种 TTS 朗读引擎**：
  - `web`（默认）：基于浏览器内置 Web Speech API，生成**零依赖单文件 HTML**，自动识别每句中英文并匹配对应音色。
  - `edge`：调用 `edge-tts` 预先合成微软神经语音 MP3，在手机微信 / iOS Safari 中稳定发声。
  - `kokoro`：直连 OpenAI 兼容的 **Kokoro TTS** 服务（`/v1/audio/speech`），高速离线合成自然人声。
- **兼容扫描件 PDF**：支持通过 `--regions-json` 接入 OCR 或视觉大模型识别出的热区坐标，纯图片扫描教材同样可生成原版点读网页。
- **完整点读交互体验**：支持单句点读、本页/全书连读、单句循环跟读、`0.6x–1.5x` 语速调节、热区边框显隐开关、底部实时字幕条与快捷键（`Space` 播放/暂停、`←/→` 翻页、`R` 重读）。

## 安装方式

### 作为 Agent Skill 安装

```bash
npx skills add tianyaxiang/pdf-to-click-read
```

### 安装 Python 依赖

```bash
pip install -r requirements.txt
# 若需要使用 --tts edge 预合成高质量 MP3：
pip install edge-tts
```

## 快速上手

### 1. 默认模式：生成单文件点读 HTML（Web Speech API）

```bash
python3 scripts/build_click_read.py textbook.pdf \
  --output textbook-reader.html \
  --title "英语教材 Unit 1"
```

生成后直接双击 `textbook-reader.html` 即可在浏览器打开点读。

### 2. 预合成高质量语音（`edge-tts`）

```bash
python3 scripts/build_click_read.py textbook.pdf \
  --output dist/index.html \
  --tts edge \
  --voice en-US-AriaNeural \
  --external-assets
```

### 3. 对接自建 Kokoro TTS

```bash
python3 scripts/build_click_read.py textbook.pdf \
  --output dist/index.html \
  --tts kokoro \
  --kokoro-url http://127.0.0.1:8880/v1/audio/speech \
  --voice af_heart \
  --external-assets
```

### 4. 扫描件 PDF（传入自定义坐标 JSON）

```bash
python3 scripts/build_click_read.py scanned.pdf \
  --regions-json regions.json \
  --output scanned-reader.html
```

`regions.json` 格式示例（坐标为相对页面宽高的 `0~1` 比例）：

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

## 常用命令行参数

| 参数 | 默认值 | 说明 |
| :--- | :--- | :--- |
| `--output, -o` | `<文件名>-reader.html` | 输出 HTML 路径 |
| `--title` | PDF 文件名 | 网页顶部显示的书名 |
| `--granularity` | `sentence` | 热区粒度：`sentence`（句子级）或 `line`（行级） |
| `--dpi` | `150` | 页面渲染清晰度（页数多可调为 `120`） |
| `--image-format` | `webp` | 底图格式：`webp` / `jpeg` / `png` |
| `--pages` | 全部 | 指定页码范围，如 `1-5,8` |
| `--lang` | `auto` | 默认朗读语言（`auto` 自动识别中英文，或 `en-US`、`zh-CN`） |
| `--tts` | `web` | 发声引擎：`web` / `edge` / `kokoro` |
| `--voice` | 自动 | 指定 `edge` 或 `kokoro` 的音色名称 |
| `--kokoro-url` | — | Kokoro TTS 的 `/v1/audio/speech` 接口地址 |
| `--regions-json` | — | 外部 OCR/视觉模型导出的热区 JSON（用于扫描件） |
| `--external-assets` | `false` | 将图片和音频导出到同级 `<名称>_assets/` 目录 |
| `--export-pages-only` | — | 仅导出各页 PNG 图片，供外部 OCR/视觉模型识别 |

## 开源协议

MIT License
