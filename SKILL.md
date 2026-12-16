---
name: k12-worksheet-skill
description: >-
  Generate printable worksheets (A4 by default; supports A3/B4/B5/Letter/Landscape)
  and matching answer key PDFs for elementary and K12 subjects (Math, Chinese,
  English, Science, etc.) with zero-duplicate generation, 2D anti-similarity
  layout, cross-day history deduplication, and standardized filing. Defaults to
  Shanghai 5-4 curriculum (沪教版数学、牛津上海版英语、统编版语文). Use when the user asks to
  出题, 生成练习卷/试卷/口算题卡/看拼音写词语/英语四线三格/数射线/数砖墙, or create printable
  practice sheets. Do NOT use for answering or explaining a single homework
  question without generating a printable worksheet.
---

# 多学科练习卷生成 Skill（`k12-worksheet-skill`）

将**内容出题**与**高清多纸张 PDF 渲染（默认 A4）**解耦，默认适配**上海五四学制**（小学 1–5 年级、初中 6–9 年级；若用户指定其他地区/教材则以用户为准）。

## 快速路由表（按需查阅，勿一次性全读）

| 场景 / 科目 | 优先查阅规范 | 参考示例 | 执行脚本 |
| :--- | :--- | :--- | :--- |
| 上海学制 / 特色题型（默认） | [shanghai.md](./references/shanghai.md) | [shanghai_math_g1_sample.json](./examples/shanghai_math_g1_sample.json) | 见下方路径 A/B |
| 数学纯口算（6 种内置算法） | [math.md](./references/math.md) | — | [math_generator.py](./scripts/math_generator.py) |
| 数学综合 / 沪教特色（数射线/数砖墙） | [math.md](./references/math.md) + [json_schema.md](./references/json_schema.md) | [comprehensive_sample.json](./examples/comprehensive_sample.json) | [render_worksheet.py](./scripts/render_worksheet.py) |
| 语文（拼音田字格/组词/默写/阅读） | [chinese.md](./references/chinese.md) + [json_schema.md](./references/json_schema.md) | [chinese_pinyin_sample.json](./examples/chinese_pinyin_sample.json) | [render_worksheet.py](./scripts/render_worksheet.py) |
| 英语（棍棒体四线三格/选择/连线） | [english.md](./references/english.md) + [json_schema.md](./references/json_schema.md) | [english_words_sample.json](./examples/english_words_sample.json) | [render_worksheet.py](./scripts/render_worksheet.py) |
| 科学 / 道法 / 综合复习卷 | [general.md](./references/general.md) + [json_schema.md](./references/json_schema.md) | [comprehensive_sample.json](./examples/comprehensive_sample.json) | [render_worksheet.py](./scripts/render_worksheet.py) |

> `math_generator.py` 内置 `--mode`：`addsub20`、`addsub20_chain`、`addsub100`、`addsub100_chain`、`muldiv_table`、`mixed_muldiv_addsub`。

---

## 强制执行流程

### 1. 智能补问缺失项（仅问未说明的关键项）
- **【必问】打印方式**：未明确时必须先向用户确认（可使用交互式提问工具或直接文字询问）：
  - **单面打印**（`--print-mode single`）：每份独立成页，每页带完整抬头。
  - **双面打印**（`--print-mode duplex`）：每份正反偶数页，正面完整抬头、背面精简抬头。
- **【默认项（无需追问）】**：纸张格式默认 **A4 竖版**（仅在用户明确指定 B5/A3/横版等其他规格时传入 `--page-size A4_LANDSCAPE|B5|B4|A3|A3_LANDSCAPE|LETTER` 或在 JSON 中设置 `page_size`）；地区默认 **上海五四学制**。
- **【按需】补问项**：学段/年级/科目（上海六年级属 `初中`）、单元或素材（生字表/单词表/错题本）、份数/题量/难度、是否允许复习旧题（默认开启跨天去重，复习旧题传 `--ignore-history`）。

### 2. 先出 1 份样卷（`--sample-only`）
以下 `<skill_dir>` 指本 `SKILL.md` 所在目录，均使用 `python -B` 避免产生 `__pycache__`（`--sample-only` 仅生成预览样卷，不会写入 `.worksheet_history.json`）：

- **路径 A（纯数学口算）**：
  ```powershell
  python -B "<skill_dir>/scripts/math_generator.py" `
    --mode addsub20_chain --stage 小学 --grade 一年级 --subject 数学 `
    --sheets 5 --print-mode duplex --sample-only --out-dir "."
  ```
- **路径 B（语文 / 英语 / 综合 / 上海特色题）**：
  1. 若工作区存在 `.worksheet_history.json` 且非复习模式，先避开已有历史指纹。
  2. 将完整 JSON 写入临时目录（如对话 scratch 目录或系统临时目录，勿污染工作区），逐题核对答案（算术题一律用 Python 验算）、确保同批 0 重复且相似题不相邻。
  3. 导出样卷（可加 `--strict-dedup` 强校验 0 重复，并留意控制台 `去重巡检` 输出）：
     ```powershell
     python -B "<skill_dir>/scripts/render_worksheet.py" `
       "<tmp/spec.json>" --out-dir "." --print-mode duplex --sample-only --strict-dedup
     ```

### 3. 交付前目视核查（必做）
用 PDF/文件查看工具打开生成的**样卷 PDF**与**样卷答案 PDF**，确认：页数准确无多余空白页、无溢出/重叠、低年级书写留白充足、原卷不自泄答案、答案 100% 对应且无误（细则见 [general.md](./references/general.md)）。核查无误后再交用户确认。

### 4. 确认后出完整份数
去掉 `--sample-only`，沿用相同日期与种子/JSON 生成完整 N 份（确保第 1 份与样卷完全一致），并自动更新 `.worksheet_history.json`。

---

## 强制归档与命名规范

脚本已自动按以下结构输出，严禁偏离或残留中间分段文件：

```text
<工作区>/
├── .worksheet_history.json                          # 跨天历史去重库（自动维护）
└── <学段>/<年级>/<科目>/<YYYY-MM-DD>/
    ├── 题目/
    │   ├── {前缀}_样卷_1份.pdf                       # 1. 样卷（1 份）
    │   └── {前缀}_完整{N}份.pdf                      # 2. 包含样卷的完整份数试卷（1~N 份）
    └── 答案/
        ├── {前缀}_样卷_1份_答案.pdf                  # 1. 样卷答案
        └── {前缀}_完整{N}份_答案.pdf                 # 2. 完整份数试卷答案
```
