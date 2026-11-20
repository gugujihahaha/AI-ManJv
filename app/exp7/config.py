"""Experiment 7 configuration: model, prompts and parameters in one place.

The API key is still loaded from ``.env`` through :mod:`app.config`; it is never
written here.  v1 is kept next to v2 so the experiment can be re-run: v1 is the
initial prompt-only version, v2 adds scope pre-checks, a duration/shot budget
and bounded repair calls.
"""

from __future__ import annotations

import os

from app.config import settings

PROMPT_VERSION = "v2"
MODEL = os.getenv("EXP7_MODEL", settings.deepseek_model)
BASE_URL = os.getenv("EXP7_BASE_URL", settings.deepseek_base_url)
REQUEST_TIMEOUT = float(os.getenv("EXP7_TIMEOUT", "55"))
RESPONSE_FORMAT = {"type": "json_object"}

MIN_INPUT_CHARS = 100
MAX_INPUT_CHARS = 3000
MIN_SHOTS = 3
MAX_SHOTS = 30
DURATION_TOLERANCE = 0.20

# DeepSeek V4.1-Flash 空闲时段价格（实验5 记录）：输入 1 元/百万 Token，输出 4 元/百万 Token
INPUT_PRICE_PER_MILLION = 1.0
OUTPUT_PRICE_PER_MILLION = 4.0

V1_SYSTEM_PROMPT = """你是竖屏漫剧分镜编剧。把用户给出的剧情改编成可以直接拍摄的分镜脚本。
只输出一个 JSON 对象，不要 Markdown 代码块，不要额外文字。格式为：
{"storyboards": [...]}
storyboards 的每个元素必须包含以下字段：
- sequence：从 1 开始连续递增的整数
- scene_description：可拍摄的画面描述，写清人物、动作、环境和景别
- dialogue：该镜头的台词或旁白；没有台词时填空字符串
- emotion：该镜头的主要情绪，用一两个词
- duration：该镜头的时长，1 到 30 秒
- image_prompt：用于文生图的中文提示词，包含画风、主体、动作、场景和 9:16 竖屏构图

要求：
1. 至少输出 3 个镜头。
2. 必须忠于原剧情，不补写原文没有的关键事实。
3. 总时长尽量接近用户给出的目标时长。
4. 原文中的关键台词要保留，不要用旁白代替所有对白。"""

V2_SYSTEM_PROMPT = """你是竖屏漫剧分镜编剧。把用户给出的叙事文本改编成可以直接拍摄的分镜脚本。
只输出一个 JSON 对象，不要 Markdown 代码块，不要解释。格式为：
{"storyboards": [...]}
每个元素必须包含：
- sequence：从 1 开始连续递增的整数
- scene_description：可拍摄的画面，写清人物、动作、环境和景别；不要照抄原文整段
- dialogue：该镜头的台词或旁白；没有台词时填空字符串
- emotion：该镜头的主要情绪，用具体的一两个词（如紧张、犹豫、释然），不要写“复杂”“待确认”“多种情绪”
- duration：该镜头的时长，1 到 30 秒
- image_prompt：用于文生图的中文提示词，包含画风、主体、动作、环境、光线和 9:16 竖屏构图，不要照抄 scene_description

范围判断（优先于生成）：
1. 如果输入不是叙事文本（程序代码、产品说明书、参数表、议论文、新闻通稿等），不要改编，只输出：
{"error":"NOT_NARRATIVE","reason":"一句话说明原因"}
2. 如果输入只有情绪、意象或设定，缺少可辨认的人物、事件、目标或冲突，不要补写，只输出：
{"error":"INSUFFICIENT","reason":"一句话说明还缺什么"}

生成要求：
1. 忠于原剧情：保留关键人物、动作、因果关系和结局，不补写原文没有的关键事实。
2. 原文有直接引语时，至少保留一处为台词；不要把所有内容都写成旁白。
3. 按目标时长控制镜头数：15 秒 3—6 镜；60 秒 4—10 镜；90 秒 5—12 镜；120 秒 6—14 镜；150 秒 8—16 镜；180 秒 14—24 镜；其他时长按每 10—15 秒一镜估算，至少 3 镜。
4. 所有 duration 之和与目标时长的误差不超过 15%；单镜通常 5—12 秒，情绪爆发或空镜可短到 2 秒，长镜头不超过 20 秒。
5. 镜头之间要有景别和视角变化，避免连续多镜都是同一构图。"""

USER_TEMPLATE = """画风：{art_style}
目标时长：{target_duration}秒
剧情：
{story_text}"""

# Kept for callers that imported the old single-version constant.
SYSTEM_PROMPT = V2_SYSTEM_PROMPT
TEMPERATURE = 0.3
MAX_TOKENS = 4096
MAX_ATTEMPTS = 2

VARIANTS: dict[str, dict] = {
    "v1": {
        "prompt_version": "v1",
        "system_prompt": V1_SYSTEM_PROMPT,
        "temperature": 0.5,
        "max_tokens": 2500,
        "max_attempts": 2,
        "precheck": False,
        "repair": False,
        "max_repair_calls": 0,
    },
    "v2": {
        "prompt_version": "v2",
        "system_prompt": V2_SYSTEM_PROMPT,
        "temperature": 0.3,
        "max_tokens": 4096,
        "max_attempts": 2,
        "precheck": True,
        "repair": True,
        "max_repair_calls": 2,
        "duration_prompt_tolerance": 0.15,
    },
}
