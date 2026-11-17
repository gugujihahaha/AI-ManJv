"""Experiment 7 configuration: model, prompt and parameters in one place.

The API key is still loaded from ``.env`` through :mod:`app.config`; it is never
written here.  Changing the model, prompt or sampling parameters for a new
prototype version only requires editing this module.
"""

from __future__ import annotations

import os

from app.config import settings

PROMPT_VERSION = "v1"
MODEL = os.getenv("EXP7_MODEL", settings.deepseek_model)
BASE_URL = os.getenv("EXP7_BASE_URL", settings.deepseek_base_url)
TEMPERATURE = float(os.getenv("EXP7_TEMPERATURE", "0.5"))
MAX_TOKENS = int(os.getenv("EXP7_MAX_TOKENS", "2500"))
REQUEST_TIMEOUT = float(os.getenv("EXP7_TIMEOUT", "55"))
MAX_ATTEMPTS = int(os.getenv("EXP7_MAX_ATTEMPTS", "2"))
RESPONSE_FORMAT = {"type": "json_object"}

MIN_INPUT_CHARS = 100
MAX_INPUT_CHARS = 3000
MIN_SHOTS = 3
MAX_SHOTS = 30
DURATION_TOLERANCE = 0.20

# DeepSeek V4.1-Flash 空闲时段价格（实验5 记录）：输入 1 元/百万 Token，输出 4 元/百万 Token
INPUT_PRICE_PER_MILLION = 1.0
OUTPUT_PRICE_PER_MILLION = 4.0

SYSTEM_PROMPT = """你是竖屏漫剧分镜编剧。把用户给出的剧情改编成可以直接拍摄的分镜脚本。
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

USER_TEMPLATE = """画风：{art_style}
目标时长：{target_duration}秒
剧情：
{story_text}"""
