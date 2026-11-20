"""Cheap, deterministic scope checks that run before any model call.

The model also receives the scope rules in the v2 prompt; this module catches
the two obvious classes (source code and product manuals) without spending
tokens.  It deliberately does not try to judge "insufficient" narrative input:
that needs semantic judgement and is left to the model.
"""

from __future__ import annotations

import re

CODE_LINE = re.compile(
    r"^\s*(def\s+\w+|class\s+\w+|import\s+\w+|from\s+\w+\s+import\s+|"
    r"for\s+.+\s+in\s+.+:|while\s+.+:|if\s+.+:|elif\s+.+:|else\s*:|"
    r"try\s*:|except\b|return\b|print\s*\(|@\w+)"
)
CODE_SYMBOL = re.compile(r"[{};]|==|!=|<=|>=|->|lambda\b|self\.|\w+\s*=\s*[^=]")
CHINESE = re.compile(r"[一-鿿]")

MANUAL_TERMS = (
    "使用说明", "产品参数", "额定电压", "额定功率", "注意事项", "使用步骤",
    "安装步骤", "故障处理", "技术规格", "请勿", "第一步", "第二步", "第三步",
    "电源", "容量", "保修", "售后服务", "操作面板",
)
NARRATIVE_TERMS = (
    "他", "她", "我", "你", "说", "问", "喊", "走", "跑", "看", "听",
    "笑", "哭", "门", "夜", "雨", "风", "光", "手", "眼", "心", "转身",
)


def _code_like(text: str) -> bool:
    lines = [line for line in text.splitlines() if line.strip()]
    if len(lines) < 3:
        return False
    code_lines = 0
    for line in lines:
        if CODE_LINE.search(line):
            code_lines += 1
        elif CODE_SYMBOL.search(line) and not CHINESE.search(line):
            code_lines += 1
    letters = [ch for ch in text if ch.isalpha()]
    ascii_ratio = sum(1 for ch in letters if ch.isascii()) / len(letters) if letters else 0.0
    return code_lines / len(lines) >= 0.5 and ascii_ratio >= 0.5


def _manual_like(text: str) -> bool:
    manual_hits = [term for term in MANUAL_TERMS if term in text]
    narrative_hits = [term for term in NARRATIVE_TERMS if term in text]
    return len(manual_hits) >= 3 and len(narrative_hits) < 6


def classify(text: str) -> tuple[str, str] | None:
    """Return ``(error_type, reason)`` for obvious out-of-scope input."""
    if _code_like(text):
        return "NOT_NARRATIVE", "输入看起来是程序代码，不是可改编的叙事文本。请粘贴包含人物、事件和结局的剧情。"
    if _manual_like(text):
        return "NOT_NARRATIVE", "输入看起来是产品说明或操作手册，不是叙事文本。请提供有角色和情节的故事。"
    return None
