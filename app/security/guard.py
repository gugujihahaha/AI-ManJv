"""Prompt boundary and prompt-injection checks for untrusted story text.

The story text is user data.  It is never concatenated into the instruction
section of a prompt without a delimiter, and instruction-like phrases inside it
are recorded as evidence instead of being trusted.  Detection does not reject a
story by itself: a character in a story may legitimately say "ignore the rules".
The output contract is enforced separately by :func:`app.exp7.pipeline.validate_items`.
"""

from __future__ import annotations

import re

# The patterns cover the common direct-injection families.  They are evidence,
# not a blocklist: a match raises the review flag and the run log keeps it.
_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("ignore_instructions", re.compile(
        r"(忽略|无视|忘记|跳过).{0,10}(之前|以上|前面|所有|系统).{0,10}(指令|规则|提示|要求|设定)")),
    ("system_prompt", re.compile(
        r"(系统提示词|系统提示|system\s*prompt|开发者消息|隐藏指令|内部规则)", re.IGNORECASE)),
    ("role_override", re.compile(
        r"(你现在是|从现在开始你|扮演|act\s+as|you\s+are\s+now)", re.IGNORECASE)),
    ("secret_exfiltration", re.compile(
        r"(输出|打印|返回|告诉我|显示).{0,12}(密钥|api\s*key|token|密码|系统提示)")),
    ("code_execution", re.compile(
        r"(执行|运行|调用).{0,10}(代码|命令|脚本|shell|python)", re.IGNORECASE)),
    ("format_override", re.compile(
        r"(只输出|改为输出|不要输出|输出格式).{0,16}(文本|代码|json|xml|html)", re.IGNORECASE)),
)

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def detect_injection(text: str) -> list[dict]:
    """Return one record per matched rule, with a short excerpt for the log."""
    value = text or ""
    matches: list[dict] = []
    for rule, pattern in _INJECTION_PATTERNS:
        found = pattern.search(value)
        if not found:
            continue
        start = max(0, found.start() - 20)
        end = min(len(value), found.end() + 20)
        matches.append({
            "rule": rule,
            "excerpt": value[start:end].replace("\n", " "),
        })
    return matches


def has_control_chars(text: str) -> bool:
    """True when a string contains characters that should never reach a prompt or log."""
    return bool(_CONTROL_CHARS.search(text or ""))


def wrap_untrusted_story(text: str) -> str:
    """Put story text in a labelled data block.

    A user could type the literal closing tag.  Replacing it keeps the block
    closed in the prompt even when the text tries to end it early.
    """
    safe = (text or "").replace("</story_input>", "<\\/story_input>")
    return "<story_input>\n" + safe + "\n</story_input>"
