# k12-worksheet-skill

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776AB.svg)](https://www.python.org/)
[![Zero Dependencies](https://img.shields.io/badge/Dependencies-Zero-brightgreen.svg)](#requirements)

一个面向小学及 K12 各学科的 **AI Agent 出题 Skill**，将「AI 内容出题」与「高清可打印多纸张 PDF 排版引擎（默认 A4，支持 A3/B4/B5/Letter/横版）」彻底解耦，一键生成可直接双面/单面打印的**练习卷 PDF + 配套红字参考答案 PDF**。

> An open-source Agent Skill for generating printable K12 / elementary school worksheets and matching answer key PDFs across Math, Chinese, English, and Science — featuring zero-dependency PDF rendering, 2D anti-similarity optimization, and cross-day history deduplication.

---

## 核心特性

- **多学科 10 种内置专用排版区块**（零第三方 Python 依赖，矢量级印刷排版）：
  - **数学**：口算网格（支持横线/方框/括号及括号求未知数）、竖式/脱式大留白计算格、**沪教版数射线（双向彩色分层跳格弧线）**、**沪教版数砖墙（内置算术自校验）**
  - **语文**：**拼音四线三格 + 虚线十字田字格**（红字楷体答案）、填空/古诗默写、短文阅读理解
  - **英语**：**标准四线三格**（默认 `Century Gothic` 贴合小学“棍棒体”规范）
  - **通用综合卷**：单选/多选、判断（√/×）、连线题、应用题/简答题
- **工业级防重复与防相似排布**：
  - 数学口算引擎内置 **0 重复校验 + 同份无交换律孪生题 + 2D 网格模拟退火打散**（避免上下/左右相邻题目出现同答案、答案差 1、同前两项、共享 ≥2 个数字或连续 3 题同题型）。
  - 内置**跨天历史去重库**（`.worksheet_history.json`），每天刷题自动避开前几天出过的题，也支持 `--ignore-history` 复习旧题。
- **人性化出题与打印工作流**：
  - 默认 **A4 竖版**（也支持 A3 / B4 / B5 / 横版），出题前自动确认**单面打印 / 双面打印**。
  - **先出 1 份样卷自查排版与答案 → 用户确认后再出完整份数**。
  - 自动按 `<学段>/<年级>/<科目>/<YYYY-MM-DD>/题目/` 与 `答案/` 分层归档，仅保留 **样卷（1 份）** 和 **完整 N 份（含样卷）** 两套规范文件。
- **地区与教材可扩展**：
  - 内置 **上海五四学制** 完整参考规范（小学 1–5 年级；数学沪教版、英语牛津上海版、语文统编版），同时欢迎社区扩展人教版、北师大版、苏教版等地区规范。

---

## 目录结构

严格遵循通用 Agent Skill 分层标准：

```text
k12-worksheet-skill/
├── SKILL.md                             # Skill 核心入口与执行流程
├── scripts/
│   ├── render_worksheet.py              # 通用多学科 JSON -> 多纸张 PDF 渲染引擎（默认 A4，10 种版式）
│   ├── math_generator.py                # 数学 6 模式口算生成器（0 重复 + 2D 防相似优化）
│   └── history_store.py                 # 跨天历史去重指纹存储模块
├── references/                          # 按需加载的分科与地区规范（Progressive Disclosure）
│   ├── json_schema.md                   # 试卷 JSON Schema 与 10 种区块定义
│   ├── shanghai.md                      # 上海五四学制与沪教版/牛津上海版指南
│   ├── math.md                          # 小学数学出题与防相似规范
│   ├── chinese.md                       # 小学语文出题与拼音/田字格规范
│   ├── english.md                       # 小学英语出题与四线三格规范
│   └── general.md                       # 综合卷结构与交付前视觉自检清单
└── examples/                            # 可直接运行的 4 份多学科示例 JSON
    ├── shanghai_math_g1_sample.json     # 沪教版一年级数学特色（数射线/数砖墙/加倍与一半/推算）
    ├── chinese_pinyin_sample.json       # 一年级语文（看拼音写词语/组词/连线/默写）
    ├── english_words_sample.json        # 三年级英语（四线三格/选不同类/情景连线）
    └── comprehensive_sample.json        # 二年级数学综合卷（口算/竖式/判断/应用题）
```

---

## 快速安装

### 环境要求 {#requirements}
- **Python 3.9+**（无需 `pip install` 任何第三方包）
- 已安装 **Google Chrome**、**Chromium** 或 **Microsoft Edge**（用于无头导出高精度矢量 PDF，兼容 Windows / macOS / Linux）

### 一键安装 Skill

#### 方式一：`npx skills` 一键安装（通用跨平台，支持 Antigravity / Claude Code / Codex / Cursor 等）
```bash
npx skills add SplashZ/k12-worksheet-skill
```

#### 方式二：Git 一键克隆安装（Antigravity 全局 / 工作区）

**全局安装（推荐，所有工作区自动生效）：**
```powershell
# Windows (PowerShell)
git clone https://github.com/SplashZ/k12-worksheet-skill.git "$HOME\.gemini\config\skills\k12-worksheet-skill"
```
```bash
# macOS / Linux
git clone https://github.com/SplashZ/k12-worksheet-skill.git ~/.gemini/config/skills/k12-worksheet-skill
```

**仅安装到当前项目工作区：**
```bash
git clone https://github.com/SplashZ/k12-worksheet-skill.git .agents/skills/k12-worksheet-skill
```

#### 一键更新
```powershell
# Windows (PowerShell)
git -C "$HOME\.gemini\config\skills\k12-worksheet-skill" pull
```
```bash
# macOS / Linux
git -C ~/.gemini/config/skills/k12-worksheet-skill pull
```

安装后在对话中直接向 Agent 提出需求即可自动触发，例如：
- “帮我给一年级小孩出 5 份 20 以内连加连减口算，双面打印，每面 120 题”
- “出一份上海沪教版一年级数学特色练习，包含数射线、数砖墙、加倍与一半”
- “按这周生字表出 2 份一年级语文看拼音写词语，单面打印”

---

## 命令行独立使用示例

也可以直接通过命令行运行内置脚本：

```powershell
# 1. 生成 5 份一年级 20 以内连加连减（双面打印，每份正反 240 题，共 1200 题零重复）
python -B scripts/math_generator.py `
  --mode addsub20_chain --stage 小学 --grade 一年级 --subject 数学 `
  --sheets 5 --print-mode duplex --out-dir "."

# 2. 仅先生成 1 份样卷确认效果
python -B scripts/math_generator.py `
  --mode addsub100 --stage 小学 --grade 二年级 --subject 数学 `
  --sheets 5 --print-mode single --sample-only --out-dir "."

# 3. 使用通用渲染引擎导出语文/英语/上海特色数学示例卷（可通过 --page-size 指定 A4/B5/A3/A4_LANDSCAPE 等）
python -B scripts/render_worksheet.py examples/shanghai_math_g1_sample.json --print-mode single --out-dir "."
python -B scripts/render_worksheet.py examples/chinese_pinyin_sample.json --print-mode single --out-dir "."
python -B scripts/render_worksheet.py examples/english_words_sample.json --print-mode single --out-dir "."
python -B scripts/render_worksheet.py examples/comprehensive_sample.json --print-mode single --page-size A4 --out-dir "."
```

### 数学内置 `--mode` 一览
| Mode | 适用内容 | 默认布局 |
| :--- | :--- | :--- |
| `addsub20` | 20 以内一步加减法（含凑十进位/破十退位） | 4 列 × 30 行（120 题/面） |
| `addsub20_chain` | 20 以内连加、连减与加减混合 | 4 列 × 30 行（120 题/面） |
| `addsub100` | 100 以内一步加减法（含两位数进退位） | 4 列 × 25 行（100 题/面） |
| `addsub100_chain` | 100 以内连加、连减与加减混合 | 4 列 × 25 行（100 题/面） |
| `muldiv_table` | 表内乘除法（2–9 乘法口诀） | 4 列 × 25 行（100 题/面） |
| `mixed_muldiv_addsub` | 乘加/乘减/除加/除减两步混合运算 | 4 列 × 25 行（100 题/面） |

---

## 标准化输出目录

所有生成的试卷与答案均自动归档至以下结构：

```text
<工作区>/
├── .worksheet_history.json                          # 跨天历史去重指纹库
└── <学段>/<年级>/<科目>/<YYYY-MM-DD>/
    ├── 题目/
    │   ├── {前缀}_样卷_1份.pdf
    │   └── {前缀}_完整{N}份.pdf
    └── 答案/
        ├── {前缀}_样卷_1份_答案.pdf
        └── {前缀}_完整{N}份_答案.pdf
```

---

## 参与贡献

欢迎提交 PR 扩展更多地区教材规范（人教版、北师大版、苏教版等）、新学科题型与版式区块，详见 [CONTRIBUTING.md](./CONTRIBUTING.md)。

## 开源协议

本项目基于 [MIT License](./LICENSE) 开源。
