"""Shared result type and run-log helpers for the experiment 7 prototype."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from app.schemas import StoryboardCreate


@dataclass
class GenerationResult:
    """One end-to-end generation attempt, including failure information."""

    status: str  # success | rejected | failed
    items: list[StoryboardCreate] = field(default_factory=list)
    error_type: str = ""
    message: str = ""
    raw_content: str = ""
    meta: dict = field(default_factory=dict)
    checks: dict = field(default_factory=dict)
    run_id: str = ""


def new_run_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]


def write_log(log_dir: str | Path | None, run_id: str, record: dict) -> Path | None:
    """Write one JSON run record.  The API key is never part of the record."""
    if not log_dir:
        return None
    path = Path(log_dir)
    path.mkdir(parents=True, exist_ok=True)
    target = path / f"{run_id}.json"
    target.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return target
