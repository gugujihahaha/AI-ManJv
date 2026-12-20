# AI-ManJv 漫剧工厂（AI 漫剧创作系统）

输入剧情文本，由 AI 拆分结构化分镜；创作者逐格修改并人工确认冻结后，再进入画面、配音、动作素材与竖屏成片合成阶段。

## 功能概览

| 模块 | 说明 |
|---|---|
| 作品与分镜 | 作品创建、删除；AI 分镜任务提交、查询、取消与重试；分镜逐格编辑、单格修改，确认后冻结 |
| 分镜流水线 | 字数/范围预检、镜头预算表、结构修正与时长兜底；解析失败有限次修正，不无限重试 |
| 素材制作 | 可选外部图片服务、本机离线中文配音、逐镜动作视频导入；后台逐镜处理，失败可续做、单格重跑 |
| 成片导出 | 720×1280、25fps、H.264/AAC MP4，可下载成片、SRT 字幕、图片/音频与 JSON 时间线素材包，以及剪映草稿 |
| 辅助能力 | 文字场景卡动态分镜预演、本地知识库 RAG 问答、分镜分析 Agent 与运行时 Harness |
| 安全防护 | 提示注入隔离、日志脱敏、请求体大小限制、安全响应头与安全用例校验 |

## 技术栈

- Python 3.13 + FastAPI（后端接口）
- SQLite（本地存储作品、剧情文本、分镜描述与素材路径）
- 原生 HTML + JavaScript（创作工作台页面，无前端框架）
- DeepSeek API（剧情分镜文本）+ 可配置图片 API（画面）+ Windows 离线中文配音 + FFmpeg（合成）

## 项目结构

```
AI-ManJv/
├── app/
│   ├── main.py            # FastAPI 入口、请求体限制、安全头与日志中间件
│   ├── config.py          # 配置项，密钥从 .env 读取，不通过接口下发
│   ├── database.py        # SQLite 初始化
│   ├── repository.py      # 数据读写
│   ├── schemas.py        # 请求/响应模型
│   ├── api/
│   │   ├── projects.py    # 作品、分镜任务、分镜生成/编辑/确认接口
│   │   └── production.py # 制作面板、素材上传、动作视频、HappyWan 接口
│   ├── services/         # 分镜、任务调度、连续性、动态预演、成片、HappyWan 服务
│   ├── agent/             # 分镜分析 Agent：工具、白名单、预算、人工确认
│   ├── exp7/              # 分镜原型流水线与命令行评测入口
│   ├── security/         # 注入隔离、日志脱敏、安全校验
│   ├── rag.py / rag_cli.py / rag_eval.py / rag_rebuild.py  # 知识库与检索问答
│   ├── static/            # 工作台页面（index.html / styles.css / app.js）
│   └── agent_cli.py       # Agent 命令行入口
├── scripts/               # 评测脚本、测试集构建、媒体冒烟与成片构建脚本
├── tests/                 # 代码回归测试（74 项）
├── docs/
│   ├── stories/           # 主展示故事《最后一班公交》正文、导演方案与分镜草案
│   ├── rag/kb/            # 本地知识库与分块索引 knowledge_chunks.json
│   ├── agent/samples/     # Agent 正常/边界/工具探测用例样例
│   ├── design/            # 原型设计图
│   ├── evidence/          # 调研材料汇总、统计与截图清单
│   ├── exp7/ exp9/ exp10/ # 评测说明、固定测试集与配置快照
│   ├── 项目方案.md
│   ├── 需求说明V1.md
│   └── final_acceptance.md
├── .env.example           # 环境变量模板（真实密钥放 .env，不提交）
├── .gitignore
├── requirements.txt       # 依赖版本锁定
└── README.md
```

> 以下为本地运行产物，已在 `.gitignore` 中忽略、不纳入版本库：`storage/`（数据库、生成素材、运行日志）、各实验目录的 `results/` 与 `screenshots/`、`__pycache__/`、`.venv/`、`node_modules/`。

## 快速开始

```powershell
# 1. 创建并激活虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. 安装依赖
pip install -r requirements.txt

# 3. 复制环境变量模板并按需填写密钥
Copy-Item .env.example .env

# 4. 启动服务（绑定本机回环地址）
uvicorn app.main:app --host 127.0.0.1 --port 8000

# 5. 浏览器打开工作台
#    http://127.0.0.1:8000/    接口文档 http://127.0.0.1:8000/docs
```

## 配置说明

| 环境变量 | 说明 | 默认/占位 |
|---|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek 文本分镜密钥 | 空，需自行填写 |
| `DEEPSEEK_BASE_URL` | DeepSeek 接口地址 | `https://api.deepseek.com` |
| `DEEPSEEK_MODEL` | 分镜模型 | `deepseek-chat` |
| `IMAGE_API_KEY` | 兼容 OpenAI Images 的图片服务密钥 | 空，需自行填写 |
| `IMAGE_BASE_URL` / `IMAGE_MODEL` / `IMAGE_SIZE` | 图片服务地址、模型与尺寸 | 见 `.env.example` |
| `TTS_BACKEND` | 配音后端：`windows` 本机离线语音；`edge` 为微软 Edge TTS | `windows` |
| `DASHSCOPE_API_KEY` | 阿里云 HappyWan 动作视频密钥（可选） | 空 |
| `HAPPYWAN_BASE_URL` | HappyWan 工作空间地址 | 见 `.env.example` |
| `DATABASE_PATH` | 数据库路径 | `storage/manjv.db` |
| `FFMPEG_PATH` / `SUBTITLE_FONT` | FFmpeg 可执行文件路径、字幕字体 | 留空走系统默认 |

## 测试与评测

```powershell
# 代码回归测试（74 项，覆盖工作流、接口、安全、RAG、Agent 与成片链路）
python -m unittest discover -s tests -q

# 本地媒体冒烟检查：纯色测试卡与静音，不调用付费服务
python -m scripts.production_smoke
```

- 实验评测使用固定测试集：实验 7 共 12 条分镜样例（`docs/exp7/testset.json`），实验 9 共 18 条可靠性样例（`docs/exp9/testset.json`）。
- 评测脚本位于 `scripts/`，运行后把逐例记录写入本地 `docs/<实验>/results/`；该目录是过程产物，不随仓库提交。
- 代码回归测试与固定 AI 评测是两套独立验证，不合并计数。

## 主要制作流程

1. 创建作品，点击 AI 智能拆镜；逐格修改并保存，确认并锁定分镜。
2. 配置兼容 OpenAI Images 的图片服务（见 `.env.example`）后重启服务。DeepSeek 只负责文字，不提供图片生成。
3. 点击"继续制作"；也可逐格上传 PNG/JPEG/WebP，再继续制作。
4. 默认使用 Windows 本机中文语音生成 WAV，无需发送台词（需安装中文语音包）；如需 Edge TTS，显式配置 `TTS_BACKEND=edge`，该模式会把台词发送给微软服务。
5. 后台逐镜处理，保留图片与配音；失败后点继续制作只补齐缺少素材。重跑单格仅替换该格图片，保留其他图片与配音，再重新合成。
6. 页面可回放 720×1280、25fps、H.264/AAC MP4，下载成片、SRT、独立图片/音频与 JSON 时间线素材包，以及剪映草稿。

镜头时长取建议时长与配音时长的较大值，防止截断台词。支持慢缩放运镜及可选原创正弦氛围音（非 AI 作曲）。单镜台词过长时会明确报错，需在确认前拆分；当前支持"男主：""女主："前缀与项目音色，不含自动角色识别。

## 辅助能力

### 动态分镜预演

分镜逐格保存、人工确认后，可点击"播放 / 导出动态分镜"。新页面按镜头时长播放、上一镜/下一镜、字幕、可选浏览器朗读，并可下载独立 HTML；下载的 HTML 可直接打开，文字播放不需要服务器，浏览器朗读依赖本机语音能力。此入口仅为文字场景卡预演，完整制作请使用确认后的"画面、配音与成片"面板。

### 动作视频输入

确认后的制作面板支持逐镜导入 MP4/WebM（最大 80MB）。视频先由 FFmpeg 校验并标准化，再参与字幕、配音与成片合成。动作片段不足镜头时长时定格末帧，不循环播放；单格重跑或替换图片会解除旧动作片段关联。素材包及 JSON 时间线保留动作视频；当前剪映草稿仍使用静态画面轨道，尚未同步动作视频。

### HappyWan 首帧动作视频

在 `.env` 配置 `DASHSCOPE_API_KEY` 与 `.env.example` 中的工作空间地址后，于已确认镜头的制作面板点击"AI 动作"。默认只提交 480P、5 秒、无模型音频的单镜请求，页面显示费用确认；参考图以 Base64 发给阿里云，点击"查询 AI 动作任务"查询原任务，不会重新生成。成功后下载视频，再通过同镜头的视频输入框导入并继续合成；当前尚未实现结果自动下载。任务 ID 保存在制作 manifest 中；提交超时标记为 `SUBMISSION_UNKNOWN` 并阻止重复提交，需到供应商控制台核对，不自动重试付费请求。

官方文档：https://help.aliyun.com/en/model-studio/happywan-video-generation-api-reference

## 边界与说明

- 本应用面向**本机单用户**，绑定 `127.0.0.1`，无登录鉴权，不要直接暴露到公网；请单进程启动，不要设置多个 uvicorn workers。
- 图片生成、动作视频为可选外部服务，需自行配置密钥并实测；图片 API 与视频 API 通常分别计费，不复用 DeepSeek 文本接口。
- 剪映草稿由 pyJianYingDraft 0.3.1 程序生成，图片、配音、字幕为独立轨道；草稿引用本机素材绝对路径，请勿移动素材，不同剪映版本仍需在剪映中打开核对兼容性。跨机迁移使用独立素材包与 JSON 时间线。
- 服务重启会识别中断任务，已完成素材可续做；图片服务最多重试一次，可能产生两次请求费用，项目不预估供应商账单。
- API 密钥只从 `.env` 读取，不写入代码、配置或运行日志；`.env` 已在 `.gitignore` 中。

## 主展示故事

主案例为《最后一班公交》，故事、角色连续性设定与 12 镜 90 秒人工分镜见 [故事与导演方案](docs/stories/最后一班公交/故事与导演方案.md) 与 [分镜动作草案](docs/stories/最后一班公交/分镜与动作草案.md)。运行 `python -m scripts.prepare_last_bus_story` 可建立待确认作品，不产生模型调用费用，也不会自动冻结分镜。

## 仓库地址

- GitHub：https://github.com/gugujihahaha/AI-ManJv
- Gitee：https://gitee.com/tianshigirlggj/ai-man-jv
