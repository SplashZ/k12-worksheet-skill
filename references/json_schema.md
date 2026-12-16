# 通用试卷 JSON Schema 与 10 种内置版式区块

`scripts/render_worksheet.py` 接受如下结构的 UTF-8 JSON 文件：

```json
{
  "stage": "小学",
  "grade": "一年级",
  "subject": "语文",
  "topic": "看拼音写词语",
  "prefix": "一年级语文_看拼音写词语",
  "title": "小学一年级语文看拼音写词语专项练习",
  "subtitle": "统编版一年级上册 · 拼音与生字巩固",
  "total_score": 100,
  "date": "2026-12-16",
  "sheets": [
    {
      "pages": [
        {
          "score": 100,
          "sections": [ ... ]
        }
      ]
    }
  ]
}
```

## 顶层字段
- `stage`：学段目录名（如 `小学`、`初中`）
- `grade`：年级目录名（如 `一年级`..`六年级`）
- `subject`：科目目录名（如 `数学`、`语文`、`英语`、`科学`）
- `prefix`：输出文件名前缀（生成 `{prefix}_样卷_1份.pdf` 与 `{prefix}_完整{N}份.pdf`）
- `title` / `subtitle`：试卷抬头主标题与页脚副标题
- `total_score`：默认满分（可被单页 `page.score` 覆盖；传 `0` 则不显示 `/ 满分`）
- `page_size`：纸张格式（可选，**默认 `"A4"`** 竖版；支持 `A4`、`A4_LANDSCAPE`、`A3`、`A3_LANDSCAPE`、`B5`、`B4`、`LETTER`）
- `sheets`：份数数组；每份含 `pages` 数组。**双面模式（`duplex`）下**建议每份提供 2 页（正面+背面），若为奇数页引擎会自动补空白背页避免打印串份。

---

## 10 种内置区块（`section.type`）

### 1. `calc_grid`（口算网格）
```json
{
  "type": "calc_grid",
  "title": "一、直接写出得数（每题 1 分）",
  "columns": 4,
  "group_rows": 5,
  "answer_style": "underline",
  "fill_page": true,
  "font_size_pt": 10.8,
  "items": [
    { "expr": "15 - 8 + 6 =", "answer": "13" }
  ]
}
```
- `answer_style`：`underline`（底部横线，默认）| `box`（方框）| `parens`（括号）
- `fill_page`：整页仅口算卡时设为 `true`，自动均匀撑满整张 A4 高度。

### 2. `vertical_calc`（竖式 / 脱式大留白计算格）
```json
{
  "type": "vertical_calc",
  "title": "二、列竖式计算（每题 4 分）",
  "columns": 3,
  "box_height_mm": 36,
  "items": [
    { "expr": "38 + 47 =", "answer": "85", "steps": "个位 8+7=15 进 1，十位 3+4+1=8" }
  ]
}
```

### 3. `pinyin_tianzige`（语文：拼音四线三格 + 虚线十字田字格）
```json
{
  "type": "pinyin_tianzige",
  "title": "一、看拼音，写词语",
  "columns": 4,
  "grid_size_mm": 12.5,
  "items": [
    { "pinyin": ["chūn", "tiān"], "answer": "春天" }
  ]
}
```
- 低年级（1–2 年级）建议 `grid_size_mm: 12.5`~`13`，高年级可用 `10.5`~`11.5`。
- 4 字成语可减少 `columns` 至 `2` 或 `3` 避免挤行。

### 4. `english_lines`（英语四线三格抄写/默写）
```json
{
  "type": "english_lines",
  "title": "一、看中文写英文单词（注意占格规范）",
  "columns": 2,
  "items": [
    { "prompt": "苹果", "answer": "apple" }
  ]
}
```

### 5. `choice`（选择题）
```json
{
  "type": "choice",
  "title": "二、选择题（将正确答案的序号填在括号里）",
  "option_columns": 4,
  "items": [
    {
      "stem": "下列加点字读音完全正确的一项是（ ）",
      "options": ["A. 成长（cháng）", "B. 快乐（lè）", "C. 种子（zhòng）", "D. 音乐（lè）"],
      "answer": "B",
      "explanation": "“快乐”中“乐”读 lè。"
    }
  ]
}
```
- 选项文字较长时设 `option_columns: 2` 或 `1`。

### 6. `fill_blank`（填空 / 默写 / 判断）
```json
{
  "type": "fill_blank",
  "title": "三、按课文内容填空",
  "columns": 1,
  "style": "underline",
  "items": [
    { "prompt": "床前明月光，________。举头望明月，________。", "answer": ["疑是地上霜", "低头思故乡"] }
  ]
}
```
- 文本中连续 3 个及以上 `_`（如 `____`）或空括号（如 `( )` / `（ ）`）自动渲染为规整作答线/括号，答案版按数组顺序红字回填。
- `style` 支持 `"underline"`（默认下划线）、`"parens"`（括号填空）与 `"judge"`（右侧渲染 `（   ）` 判断框，答案填 `"√"` 或 `"×"`）。

### 7. `word_problem`（应用题 / 简答 / 阅读理解）
```json
{
  "type": "word_problem",
  "title": "四、解决问题",
  "work_height_mm": 26,
  "items": [
    { "prompt": "小明有 15 颗糖，分给小红 6 颗，又买来 8 颗，现在有多少颗？", "answer": "15 - 6 + 8 = 17（颗） 答：现在有 17 颗。" }
  ]
}
```
- 阅读理解可在 section 上加 `"passage_title"` 与 `"passage"`（支持多行段落），并给每个小题设置 `"answer_lines": 2`（渲染手写横线，而非虚线计算框）。

### 8. `matching`（连线题）
```json
{
  "type": "matching",
  "title": "五、连一连",
  "left": ["春眠不觉晓", "白毛浮绿水", "锄禾日当午"],
  "right": ["汗滴禾下土", "处处闻啼鸟", "红掌拨清波"],
  "answer_pairs": ["春眠不觉晓—处处闻啼鸟", "白毛浮绿水—红掌拨清波", "锄禾日当午—汗滴禾下土"]
}
```

### 9. `number_ray`（沪教版特色：数射线）
```json
{
  "type": "number_ray",
  "title": "一、数射线练习",
  "items": [
    {
      "prompt": "在方框里填上合适的数。",
      "start": 0,
      "end": 20,
      "step": 1,
      "blanks": [4, 9, 13, 18]
    },
    {
      "prompt": "看数射线跳格，写出算式并计算。",
      "start": 0,
      "end": 20,
      "step": 1,
      "jumps": [
        { "from": 5, "to": 13, "label": "+8" },
        { "from": 13, "to": 7, "label": "-6" }
      ],
      "equation_prompt": "算式：",
      "answer": "5 + 8 - 6 = 7"
    }
  ]
}
```

### 10. `number_wall`（沪教版特色：数砖墙 / 数字金字塔）
```json
{
  "type": "number_wall",
  "title": "二、数砖墙（下面相邻两个数相加等于上面一格的数）",
  "columns": 3,
  "items": [
    {
      "display": [[null], [11, null], [5, 6, 4]],
      "solution": [[21], [11, 10], [5, 6, 4]]
    }
  ]
}
```
- 渲染引擎自动校验每一层满足 `solution[r][c] == solution[r+1][c] + solution[r+1][c+1]`，杜绝人工算错。
