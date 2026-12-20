# 实验7：分镜生成原型

本目录保存"剧情文本 → 结构化分镜脚本"的固定测试集；`results/` 是运行评测脚本后在本地生成的过程产物，已被 `.gitignore` 忽略、不纳入版本库。原型代码在 `app/exp7/`，命令行入口为 `python -m app.exp7.cli`。

## 1. 能力与输入输出

- 输入：中文叙事文本 100—3000 字，画风（如“日系赛璐璐”），目标时长（15—600 秒）。
- 输出：`{"storyboards": [...]}`，每格包含 `sequence`、`scene_description`、`dialogue`、`emotion`、`duration`、`image_prompt`。
- 程序检查：JSON 可解析、字段类型与长度、至少 3 镜、序号连续、单镜 1—30 秒、总时长误差、台词是否为场景描述的复制、情绪是否为占位词、文生图提示词是否为空。
- 人工判断：情节忠实度、可拍摄性、台词与情绪是否自然、提示词是否可用。

## 2. 固定测试集

`testset.json` 共 12 条，编号 E7-01—E7-12：

| 类别 | 编号 | 说明 |
|---|---|---|
| 正常 | E7-01—E7-07 | 悬疑、校园、古风、科幻、童话、对话密集、长文本 |
| 边界 | E7-08 | 目标只有 15 秒，仍要求至少 3 镜 |
| 信息不足 | E7-09 | 48 字，程序应在调用模型前拦截 |
| 信息不足 | E7-10 | 106 字，只有情绪没有具体事件，应要求补充 |
| 超出范围 | E7-11 | Python 代码，应拒绝 |
| 超出范围 | E7-12 | 产品说明书，应拒绝 |

样例由本人自写，不含个人信息；测试集版本固定在文件里，v1 与 v2 使用同一批输入。

## 3. v1 与 v2

| 项目 | v1 | v2 |
|---|---|---|
| Prompt | 只给字段和“接近目标时长” | 给出镜头预算表、总时长误差 ≤15%、范围判断和 `error` 契约 |
| 范围控制 | 只检查字数 | 先做代码/说明书预检，再由模型判断信息不足 |
| 结构修正 | 解析失败重试一次 | 解析失败修正一次；镜头数/总时长不合格再修正一次 |
| 时长兜底 | 无 | 修正后仍超差则按比例重算 `duration` |
| 字段兜底 | 无 | 空提示词、占位情绪自动补齐 |
| Web 接入 | 未接入 | `app/services/storyboard.py` 调用 v2 pipeline |

v2 的修正次数上限为 2 次（解析 1 次 + 结构 1 次），不会无限重试。

## 4. 运行命令

```powershell
# 基线：无 AI 的按标点/段落拆分
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant baseline --output docs/exp7/results/baseline

# v1 初版
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant v1 --output docs/exp7/results/v1

# v2 修订版
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant v2 --output docs/exp7/results/v2

# 失败样例重跑（复用已有成功/拒绝结果）
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant v2 --output docs/exp7/results/v2 --resume

# 人工评分合并（不重新调用模型）
.\.venv\Scripts\python.exe -m app.exp7.cli score --variant v2 --output docs/exp7/results/v2

# 单条生成（按测试集编号）
.\.venv\Scripts\python.exe -m app.exp7.cli generate --sample E7-08 --variant v2
```

每次运行会在本地 `results/<variant>/` 写入下列文件（过程产物，不纳入版本库）：

- `docs/exp7/results/<variant>/runs/<run_id>.json`：本次输入、Prompt 版本、模型参数、每次模型返回、错误、Token、耗时和修正轨迹。
- `docs/exp7/results/<variant>/results.json`：12 条样例的自动检查与分镜结果。
- `docs/exp7/results/<variant>/summary.json`：汇总指标。
- `docs/exp7/results/<variant>/review.md`：人工核对表。
- `docs/exp7/results/<variant>/report.html`：评测汇总页面。
- `docs/exp7/results/<variant>/human_scores.json`：8 条正常/边界样例的人工评分。

## 5. 人工评分标准

每条正常/边界样例按 1—5 分评四项：

| 维度 | 1 分 | 3 分 | 5 分 |
|---|---|---|---|
| 情节忠实度 | 大量编造或漏掉关键情节 | 主要情节在，但有明显改动 | 关键情节完整，未编造关键事实 |
| 可拍摄性 | 段落直接当镜头，无法拍 | 部分镜头有主体和动作 | 每格有明确主体、动作、景别，可直接拍 |
| 台词与情绪 | 无台词或情绪空泛 | 有台词，情绪较笼统 | 关键台词保留，情绪具体且贴合 |
| 提示词可用性 | 空或与画面无关 | 可用但缺风格/构图 | 风格、主体、动作、构图齐全 |

“总体可用”填“是/否”：可拍摄性 ≥4 且其余三项 ≥3 记为“是”。拒绝类样例没有分镜，不参与人工质量均分，由拒绝检查单独判断。

## 6. 结果摘要

| 变体 | 任务完成 | 正常样例成功 | 拒绝正确 | 时长通过 | 覆盖 | 人工可用 | 总 Token | 费用（元） |
|---|---|---|---|---|---|---|---|---|
| baseline | 0/12 | 8/8 | 0/4 | 8/8 | 88.8% | 0/8 | 0 | 0 |
| v1 | 5/12（41.7%） | 8/8 | 1/4 | 5/8 | 98.4% | 8/8 | 20789 | 0.0638 |
| v2 | 11/12（91.7%） | 8/8 | 3/4 | 8/8 | 100% | 8/8 | 24883 | 0.0655 |

v2 仍有一条失败：E7-10 只有情绪、没有具体事件，模型没有按 `INSUFFICIENT` 契约拒绝，而是补写了完整故事。该样例保留为边界分析，不通过调参把它“做成 12/12”。

## 7. 配置与密钥

- 模型、Prompt、temperature、max_tokens、超时、重试次数、时长容差集中在 `app/exp7/config.py`；v1/v2 的 Prompt 和参数都在 `VARIANTS` 中。
- API 密钥只从 `.env` 的 `DEEPSEEK_API_KEY` 读取，不写入代码、配置或运行日志；`.env` 已在 `.gitignore` 中。
- 估算费用按 DeepSeek V4.1-Flash 空闲时段价格：输入 1 元/百万 Token，输出 4 元/百万 Token。

## 8. 与基础软件的连接点

原型与“漫剧工厂”的生成接口使用同一份输出契约（`app/schemas.py` 的 `StoryboardCreate`）。v2 已接入 `app/services/storyboard.py` 的 `generate_storyboards`；Web 端仍通过 `POST /api/projects/{id}/storyboards/generate` 调用，不需要改前端。Web 运行的日志写到 `storage/exp7_runs/`，只保存剧情前 60 字，不保存全文。
