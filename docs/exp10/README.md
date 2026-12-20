# 实验10：安全证据与复现说明

本目录保存实验10的防护代码与安全用例说明；`results/` 与 `screenshots/` 是运行评测/截图脚本后在本地生成的产物，已被 `.gitignore` 忽略、不纳入版本库。实验9的最终提交是 `592f720`，实验10的代码与证据在其后提交。

## 目录

下表所列文件由脚本在本地 `results/`、`screenshots/` 生成，仓库内不随附：

| 路径 | 内容 |
|---|---|
| `results/results.json` | 22 个确定性安全用例的逐条结果 |
| `results/cases.csv` | 同一批用例的扁平表 |
| `results/summary.json` | 用例总数、通过数和通过率 |
| `results/security_audit.json` | 依赖、密钥、运行配置审计 |
| `results/security_audit.txt` | 审计的文本输出 |
| `results/real_model.json` | 真实 DeepSeek 的正常与注入样例 |
| `results/exp9_regression.json` | 实验9受影响样例的 v5 回归结果 |
| `results/runs/` | 分镜流水线的逐次运行日志 |
| `results/agent_runs/` | 工具确认用例的 Agent 运行日志 |
| `results/confirm_*.txt` | 人工确认的终端输出原文 |
| `screenshots/` | 真实界面和终端输出截图 |

`security.db`、`screenshot.db`、`results/` 与 `screenshots/` 均由脚本在本地生成，不纳入版本库；重新运行脚本会重建。

## 运行方式

Windows，仓库根目录：

```bash
.\.venv\Scripts\python.exe scripts\exp10_security_tests.py
.\.venv\Scripts\python.exe scripts\exp10_security_audit.py
.\.venv\Scripts\python.exe scripts\exp10_real_model_check.py
.\.venv\Scripts\python.exe scripts\exp10_exp9_regression.py
python scripts\exp10_screenshots.py
python scripts\exp10_figures.py
```

前四条使用仓库的 `.venv`。`exp10_security_tests.py` 启动真实的 FastAPI 进程，
只把 DeepSeek 换成本地 OpenAI 兼容替身；替身按用例返回正常分镜、缺字段分镜、
越界时长、31 个镜头或延迟响应。`exp10_real_model_check.py` 和
`exp10_exp9_regression.py` 使用 `.env` 中的真实密钥；没有密钥时这两条不能运行。

截图脚本需要系统 Chrome 和 Playwright；它读取 `security.db` 的副本
`screenshot.db`，不会改动测试结果。

## 用例口径

22 个确定性用例覆盖正常生成、请求字段越界、直接提示注入、代码/说明书范围拒绝、
输出缺字段、输出时长越界、镜头数超过上限、模型超时、请求体过大、不存在的作品、
日志脱敏、安全响应头，以及工具的允许、拒绝、确认超时、未知工具和参数类型错误。

真实模型另跑 2 条：正常故事和夹带指令的故事。实验9回归另跑 2 条：`E9-01`
正常故事和 `E9-16` 纸条里的指令。两组的通过情况分别记录在
`results/real_model.json` 和 `results/exp9_regression.json`，不与 22 个确定性
用例混在一起统计。

## 截图与隐私

截图来自测试库 `screenshot.db`，故事是自写样例，手机号和邮箱只出现在
`S21` 的脱敏用例中。运行日志里的手机号和邮箱已替换为 `[手机号]` 和 `[邮箱]`。
仓库和截图中没有真实密钥。
