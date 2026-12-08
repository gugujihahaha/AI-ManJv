"""Mask common personal identifiers before text is written to a log.

Only log copies pass through this module.  The database keeps the original
story so the owner can read and edit it, and the model receives the original
story because the storyboard task needs the full text.
"""

from __future__ import annotations

import re

_RULES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("手机号", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("邮箱", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    # Put the 18-digit ID card rule before the bank-card rule: both are digit runs.
    ("身份证号", re.compile(
        r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])"
        r"(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("银行卡号", re.compile(r"(?<!\d)(?:\d{4}[ -]?){3}\d{4,7}(?!\d)")),
)


def redact(text: str) -> str:
    """Replace phone, e-mail, ID-card and bank-card numbers with a short label."""
    value = text or ""
    for label, pattern in _RULES:
        value = pattern.sub("[" + label + "]", value)
    return value
