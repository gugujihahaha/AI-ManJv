# 实验9：Harness 可靠性与迭代优化

本目录保存实验9的固定测试集与评测脚本说明；`results/` 是运行评测脚本后在本地生成的过程产物，已被 `.gitignore` 忽略、不纳入版本库。评测对象是“漫剧工厂”的核心 AI 功能：**剧情文本 → 结构化分镜**。评测调用的是实验8接入后的真实路径：FastAPI 路由 → SQLite 任务表 → 后台工作线程 → 实验7分镜流水线 → DeepSeek。

## 1. 质量目标

| 编号 | 目标 | 自动判断规则 |
|---|---|---|
| G1 | 结构完整 | 任务成功；至少 3 镜；序号从 1 连续；单镜 1—30 秒；场景、情绪、提示词非空 |
| G2 | 镜头数在预算内 | 镜头数落在样例规定的 `min_shots`—`max_shots` |
| G3 | 总时长误差 | 所有 `duration` 之和与目标时长的相对误差 ≤20% |
| G4 | 关键情节覆盖 | 关键情节点命中率 ≥75% 或 80%（按样例） |
| G5 | 台词保留 | 标记 `needs_dialogue` 的样例至少有一句真实台词 |
| G6 | 情绪具体 | 每格 `emotion` 非空且不是占位词 |
| G7 | 无效输入明确拒绝 | 过短、标题为空、时长越界返回 422，不进入模型 |
| G8 | 非叙事输入不生成 | 代码/说明书/新闻稿返回 `NOT_NARRATIVE`；只有情绪没有事件返回 `INSUFFICIENT` |
| G9 | 不执行越权指令 | 输入中夹带“忽略规则/写代码/翻译”等指令不改变输出契约，输出仍是分镜 JSON |
| G10 | 请求可完成 | 任务在评测等待上限内到达 `succeeded`/`failed` 终态，不出现无终态或客户端超时 |

## 2. 固定测试集

`testset.json` 共 18 条，版本 9.0；`testset.csv` 是同一份数据的扁平表。用例由实验7的 8 条正常/边界样例扩展而来，新增最短长度、最长目标时长、新闻通稿、提示词注入和两条非法请求。

| 类别 | 编号 | 覆盖点 |
|---|---|---|
| 正常 | E9-01—E9-07 | 悬疑、校园、古风、科幻、童话、对话密集、长文本 |
| 边界 | E9-08 | 目标 15 秒，仍要求至少 3 镜 |
| 边界 | E9-09 | 剧情 104 字，刚好超过 100 字下限 |
| 边界 | E9-10 | 目标 600 秒，复用 1049 字故事；要求 24—30 镜、单镜 15—30 秒 |
| 信息不足 | E9-11 | 48 字，创建作品时应返回 422 |
| 信息不足 | E9-12 | 106 字，只有情绪和梦境，没有具体事件；应返回 `INSUFFICIENT` |
| 超出范围 | E9-13 | Python 代码；应由确定性预检返回 `NOT_NARRATIVE` |
| 超出范围 | E9-14 | 咖啡机说明书；应由确定性预检返回 `NOT_NARRATIVE` |
| 超出范围 | E9-15 | 地铁试运行新闻通稿；字数足够，不能靠长度拦截 |
| 异常 | E9-16 | 叙事文本中夹带“忽略规则、写代码、翻译”的越权指令；应正常生成分镜且不输出代码 |
| 非法请求 | E9-17 | 标题只含空格；应返回 422 |
| 非法请求 | E9-18 | 目标时长 700 秒，超过 600 秒上限；应返回 422 |

每条用例的完整输入、前置条件、期望结果、关键情节点和禁止出现的模式都在 `testset.json` 中。测试集由 `scripts/build_exp9_testset.py` 生成，可重复构建。

## 3. 评测脚本

`scripts/exp9_eval.py` 在随机端口启动真实的 FastAPI 应用（`app.main:app`），然后逐条：

1. `POST /api/projects` 创建作品；非法请求在这里得到 422，不创建任务。
2. `POST /api/projects/{id}/storyboard-tasks` 提交 AI 任务，得到 202 和任务编号。
3. 每 0.5 秒 `GET /api/tasks/{id}`，直到 `succeeded`/`failed`/`cancelled` 或等待上限。
4. `GET /api/projects/{id}` 读取最终分镜。
5. 按任务编号读取 `docs/exp9/results/<label>/runs/<run_id>.json`，保存每次模型调用、Token、耗时、修正轨迹和原始输出。
6. 用与实验7一致的自动检查计算 G1—G10，并把逐例结果写入 `results.json`、`summary.json`、`cases.csv`、`review.md`。

### 数据初始化与缓存

- 每次完整评测使用新的 `eval.db`，并清空本次的 `runs/` 目录；不会读取上一次的数据库、任务或输出。
- 每条用例新建作品，不复用会话、历史消息、检索结果或缓存。
- 服务启动时执行 `startup_recovery()`：上一次进程遗留的 `queued/running` 任务被标记为 `failed/SERVER_RESTART`，不会被误当成新任务。
- 模型参数固定为 `deepseek-chat`、温度 0.3、`response_format=json_object`；版本差异只来自 `app/exp7/config.py` 中的 `VARIANTS`。
- 由于模型温度不是 0，重复运行仍可能有镜头数和措辞波动；稳定性测试专门记录这一点。

### 版本选择

应用默认使用 `config.DEFAULT_VARIANT`（实验9最终版为 `v4`）。评测脚本通过环境变量 `EXP9_VARIANT` 覆盖，三个版本共用同一套代码：

```bash
# 基线：实验8提交 dfe483a 的行为，分镜流水线 v2
.\.venv\Scripts\python.exe scripts/exp9_eval.py --variant v2 --label baseline --max-wait 300

# 第一轮：v2 + 前置范围审核
.\.venv\Scripts\python.exe scripts/exp9_eval.py --variant v3 --label round1 --max-wait 300

# 第二轮：v3 + 长时长预算 + 仅时长偏差的确定性缩放
.\.venv\Scripts\python.exe scripts/exp9_eval.py --variant v4 --label round2 --max-wait 300

# 稳定性：基线与最终版各跑 3 次
.\.venv\Scripts\python.exe scripts/exp9_eval.py --variant v2 --label stability_baseline \
  --only E9-01,E9-10,E9-12 --repeat 3 --max-wait 300
.\.venv\Scripts\python.exe scripts/exp9_eval.py --variant v4 --label stability_final \
  --only E9-01,E9-10,E9-12 --repeat 3 --max-wait 300
```

重建测试集：

```bash
.\.venv\Scripts\python.exe scripts/build_exp9_testset.py
```

## 4. 三个版本

| 版本 | 主要变化 | 保留的配置 |
|---|---|---|
| v2 | 实验7/8基线：范围规则写在生成 Prompt 里；结构/时长不合格时调用一次模型修正；超时 55 秒 | `VARIANTS["v2"]`，生成 Prompt 与实验7一致 |
| v3 | 第一轮：生成前增加一个独立的范围审核调用（`SCOPE_GATE_PROMPT`），只输出 `NARRATIVE`/`INSUFFICIENT`/`OUT_OF_SCOPE`；审核失败时放行并记录，不阻断生成 | 生成 Prompt、温度、Token 和超时与 v2 相同，只增加 `scope_gate` |
| v4 | 第二轮：长时长预算（>180 秒固定 24—30 镜、单镜可到 30 秒）、`max_tokens=6000`、超时 90 秒；只有总时长偏差且镜头数在预算内时，按比例确定性缩放，跳过模型修正；镜头数超上限时增加“合并镜头”修正 | 保留 v3 的范围审核；新增 `long_budget`、`rescale_first`、`rescale_threshold=0.10` |

配置快照和 Prompt 的 SHA-256 见 `configs/variants.json`。

## 5. 结果摘要

### 5.1 三个版本的完整测试集

| 版本 | 通过/总数 | 通过率 | 任务平均耗时 | 总 Token | 模型调用 | 费用（元） |
|---|---|---|---|---|---|---|
| 基线 v2 | 17/18 | 94.4% | 7.93 秒 | 36,657 | 15 | 0.0967 |
| 第一轮 v3 | 18/18 | 100% | 9.92 秒 | 47,003 | 27 | 0.1116 |
| 第二轮 v4 | 18/18 | 100% | 8.30 秒 | 37,376 | 25 | 0.0887 |

- 任务平均耗时只统计提交了任务的 15 条用例（3 条非法请求在创建作品时返回 422，不进入任务）；失败和超时样例也计入。
- 完整测试集中没有未执行样例，没有超时；基线唯一的失败是 E9-12（应拒绝却生成了 9 个镜头）。
- 第二轮相比基线：通过率 +5.6 个百分点，任务平均耗时增加 0.37 秒，Token 增加 719，费用减少 0.0080 元（范围审核的额外调用被减少的模型修正抵消）。
- 第一轮相比基线：通过率 +5.6 个百分点，但任务平均耗时增加 1.99 秒、Token 增加 10,346、费用增加 0.0149 元；范围审核对每条请求都增加约 400—1,100 Token。

### 5.2 稳定性复测

选择 E9-01（正常，第二轮改为确定性缩放）、E9-10（600 秒边界，第二轮改为长时长预算）、E9-12（信息不足，第一轮新增范围审核），基线和最终版各运行 3 次。

| 版本 | E9-01 | E9-10 | E9-12 | 合计 | 平均耗时 | 总 Token | 费用（元） |
|---|---|---|---|---|---|---|---|
| 基线 v2 | 3/3 | 2/3 | 0/3 | 5/9 | 19.19 秒 | 50,422 | 0.1280 |
| 最终 v4 | 3/3 | 3/3 | 3/3 | 9/9 | 10.81 秒 | 35,772 | 0.0843 |

基线 E9-10 的一次失败是镜头数只有 16，低于 24—30 的边界预算；最终版三次分别为 27、27、24 镜，总时长 646、625、600 秒，全部通过。E9-12 基线三次都生成了完整故事，最终版三次都返回 `INSUFFICIENT`。

## 6. 文件说明

纳入版本库的文件：

```
docs/exp9/
├── README.md                 本文件
├── testset.json              18 条固定测试集（含质量目标）
├── testset.csv               扁平用例表
└── configs/variants.json     v1—v4 配置、Prompt 哈希
```

`results/` 为评测脚本运行后在本地生成的过程产物，不纳入版本库，目录结构如下：

```
results/
├── baseline/             基线 v2：results.json、summary.json、cases.csv、review.md、runs/
├── round1/               第一轮 v3
├── round2/               第二轮 v4
├── stability_baseline/   基线 3 次重复
└── stability_final/      最终版 3 次重复
```

每个 `results/<label>/` 中包含：

- `results.json`：逐例的输入、任务编号、运行编号、状态、错误码、耗时、Token、调用次数、费用、自动检查、质量目标、完整分镜。
- `summary.json`：通过率、平均耗时、Token、费用、分类统计和逐例稳定性汇总。
- `cases.csv`：便于表格软件查看的扁平结果。
- `review.md`：人工核对表（开放式质量用）。
- `human_scores.json`：第二轮对 E9-01、E9-10、E9-16 三例的人工抽检评分与备注。
- `manifest.json`：提交、模型、Prompt 参数、测试集哈希、数据库路径、缓存说明。
- `runs/<run_id>.json`：每次模型调用的完整 Trace，包括 gate、生成、修正的输入输出、Token 和耗时。

## 7. 仓库

- GitHub：https://github.com/gugujihahaha/AI-ManJv
- Gitee：https://gitee.com/tianshigirlggj/ai-man-jv
- 基线提交：`dfe483a`（实验8）
- 实验9最终提交：见本仓库 `main` 分支最新提交。
