"""No-AI baseline: deterministic punctuation/paragraph splitting.

This is the same offline path the product uses when the model is unavailable.
It is a fair lower bound for the experiment: no model, no token cost, and no
understanding of shots, emotions or dialogue.
"""

from __future__ import annotations

import re
import time
from datetime import datetime

from pydantic import ValidationError

from app.exp7.result import GenerationResult, new_run_id, write_log
from app.schemas import StoryboardCreate

MAX_SCENE_CHARS = 2000


def _split_long_fragments(fragments: list[str]) -> list[str]:
    result: list[str] = []
    for fragment in fragments:
        if len(fragment) <= MAX_SCENE_CHARS:
            result.append(fragment)
            continue
        result.extend(fragment[start:start + MAX_SCENE_CHARS]
                      for start in range(0, len(fragment), MAX_SCENE_CHARS))
    return result


def _merge_short_fragments(fragments: list[str]) -> list[str]:
    """Closing quotes often become a one-character fragment; merge them back."""
    merged: list[str] = []
    carry = ""
    for fragment in fragments:
        fragment = (carry + fragment).strip()
        carry = ""
        if len(fragment) < 2:
            carry = fragment
            continue
        merged.append(fragment)
    if carry:
        if merged:
            merged[-1] += carry
        else:
            merged.append(carry)
    return merged


def demo_storyboards(story_text: str, art_style: str, target_duration: int) -> list[StoryboardCreate]:
    """Deterministic offline path for demos and API outage recovery."""
    fragments = [part.strip() for part in re.split(r"[。！？\n]+", story_text) if part.strip()]
    fragments = _merge_short_fragments(fragments)
    if len(fragments) < 3:
        width = max(1, len(story_text) // 3)
        fragments = [story_text[i:i + width].strip()
                     for i in range(0, len(story_text), width) if story_text[i:i + width].strip()]
    fragments = _split_long_fragments(fragments)
    count = max(3, min(12, len(fragments)))
    duration = max(1, min(30, round(target_duration / count, 1)))
    items: list[StoryboardCreate] = []
    for index, fragment in enumerate(fragments[:count], 1):
        scene = fragment[:MAX_SCENE_CHARS]
        try:
            items.append(StoryboardCreate(
                sequence=index,
                scene_description=scene,
                dialogue=scene,
                emotion="待确认",
                duration=duration,
                image_prompt=f"{art_style}，9:16竖屏构图，{scene}"[:3000],
            ))
        except ValidationError as exc:
            raise RuntimeError(f"离线分镜字段校验失败：{exc}") from exc
    return items


def generate_baseline(story_text: str, art_style: str, target_duration: int, *,
                      sample_id: str = "", log_dir=None, store_story: bool = True) -> GenerationResult:
    started = time.perf_counter()
    run_id = new_run_id()
    text = (story_text or "").strip()
    if not text:
        return GenerationResult(
            status="failed", error_type="INPUT_EMPTY", message="剧情文本为空",
            run_id=run_id, meta={"run_id": run_id, "sample_id": sample_id, "prompt_version": "baseline",
                                 "model": "rule-based", "calls": 0, "total_tokens": 0,
                                 "elapsed_ms": int((time.perf_counter() - started) * 1000)},
        )
    try:
        items = demo_storyboards(text, art_style, target_duration)
    except RuntimeError as exc:
        return GenerationResult(
            status="failed", error_type="BASELINE_ERROR", message=str(exc), run_id=run_id,
            meta={"run_id": run_id, "sample_id": sample_id, "prompt_version": "baseline",
                  "model": "rule-based", "calls": 0, "total_tokens": 0,
                  "elapsed_ms": int((time.perf_counter() - started) * 1000)},
        )
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    meta = {
        "run_id": run_id,
        "sample_id": sample_id,
        "prompt_version": "baseline",
        "model": "rule-based",
        "temperature": None,
        "max_tokens": None,
        "max_attempts": 0,
        "input_chars": len(text),
        "art_style": art_style,
        "target_duration": target_duration,
        "elapsed_ms": elapsed_ms,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "calls": 0,
    }
    checks = {
        "structure_ok": True,
        "shot_count": len(items),
        "total_duration": round(sum(float(item.duration) for item in items), 2),
    }
    record = {
        "run_id": run_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "sample_id": sample_id,
        "status": "success",
        "error_type": "",
        "message": "",
        "prompt_version": "baseline",
        "model": "rule-based",
        "parameters": {},
        "input": {"chars": len(text), "art_style": art_style, "target_duration": target_duration},
        "story_text": text if store_story else "",
        "story_preview": text[:60] if not store_story else "",
        "attempts": [],
        "result": {"shots": [item.model_dump() for item in items], "error_type": "", "message": ""},
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0, "calls": 0},
        "elapsed_ms": elapsed_ms,
    }
    write_log(log_dir, run_id, record)
    return GenerationResult(
        status="success", items=items, meta=meta, checks=checks, run_id=run_id,
    )
