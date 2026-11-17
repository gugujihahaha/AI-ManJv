# 实验7：分镜生成原型

本目录保存“剧情文本 → 结构化分镜脚本”的固定测试集、运行记录和评测结果。原型代码在 `app/exp7/`，命令行入口为 `python -m app.exp7.cli`。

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

## 3. 运行命令

```powershell
# 基线：无 AI 的按标点/段落拆分
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant baseline --output docs/exp7/results/baseline

# v1 初版
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant v1 --output docs/exp7/results/v1

# v2 修订版
.\.venv\Scripts\python.exe -m app.exp7.cli eval --variant v2 --output docs/exp7/results/v2

# 单条生成（按测试集编号）
.\.venv\Scripts\python.exe -m app.exp7.cli generate --sample E7-08
```

每次运行会写：

- `docs/exp7/results/<variant>/runs/<run_id>.json`：本次输入、Prompt 版本、模型参数、每次模型返回、错误、Token、耗时。
- `docs/exp7/results/<variant>/results.json`：12 条样例的自动检查与分镜结果。
- `docs/exp7/results/<variant>/summary.json`：汇总指标。
- `docs/exp7/results/<variant>/review.md`：人工核对表。
- `docs/exp7/results/<variant>/report.html`：评测汇总页面。

## 4. 人工评分标准

每条样例按 1—5 分评四项：

| 维度 | 1 分 | 3 分 | 5 分 |
|---|---|---|---|
| 情节忠实度 | 大量编造或漏掉关键情节 | 主要情节在，但有明显改动 | 关键情节完整，未编造关键事实 |
| 可拍摄性 | 段落直接当镜头，无法拍 | 部分镜头有主体和动作 | 每格有明确主体、动作、景别，可直接拍 |
| 台词与情绪 | 无台词或情绪空泛 | 有台词，情绪较笼统 | 关键台词保留，情绪具体且贴合 |
| 提示词可用性 | 空或与画面无关 | 可用但缺风格/构图 | 风格、主体、动作、构图齐全 |

“总体可用”填“是/否”：可拍摄性 ≥4 且其余三项 ≥3 记为“是”。

## 5. 配置与密钥

- 模型、Prompt、temperature、max_tokens、超时、重试次数、时长容差集中在 `app/exp7/config.py`。
- API 密钥只从 `.env` 的 `DEEPSEEK_API_KEY` 读取，不写入代码、配置或运行日志；`.env` 已在 `.gitignore` 中。
- 估算费用按 DeepSeek V4.1-Flash 空闲时段价格：输入 1 元/百万 Token，输出 4 元/百万 Token。

## 6. 与基础软件的连接点

原型与“漫剧工厂”的生成接口使用同一份输出契约（`app/schemas.py` 的 `StoryboardCreate`）。v2 将 `app/services/storyboard.py` 的 `generate_storyboards` 接到本目录的 pipeline 上；Web 端仍通过 `POST /api/projects/{id}/storyboards/generate` 调用，不需要改前端。
