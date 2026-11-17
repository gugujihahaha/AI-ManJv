"""End-to-end storyboard generation prototype (v1).

Flow: input validation -> prompt -> DeepSeek -> JSON parsing -> schema checks
-> result/log.  v1 deliberately keeps the checks small; the evaluation set
records where it fails, and v2 revises the weak points.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from app.exp7 import config
from app.exp7.client import ChatClient, ModelCallError
from app.exp7.result import GenerationResult, new_run_id, write_log
from app.schemas import StoryboardCreate


class PipelineError(RuntimeError):
    def __init__(self, message: str, error_type: str = "PIPELINE_ERROR", step: str = "validate") -> None:
        super().__init__(message)
        self.error_type = error_type
        self.step = step


def extract_json(text: str):
    """Accept a bare JSON value, a fenced value, or a value wrapped in prose."""
    cleaned = re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text.strip(), flags=re.IGNORECASE)
    candidates = [cleaned]
    for left, right in (("{", "}"), ("[", "]")):
        start, end = cleaned.find(left), cleaned.rfind(right)
        if start >= 0 and end > start:
            candidates.append(cleaned[start:end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            if "error" in value:
                return value
            for key in ("storyboards", "shots", "data"):
                if key in value:
                    value = value[key]
                    break
        if isinstance(value, list):
            return value
    raise PipelineError("模型没有返回可解析的分镜 JSON", "PARSE_ERROR", "parse")


def validate_items(value) -> list[StoryboardCreate]:
    if not isinstance(value, list):
        raise PipelineError("模型返回结果不是分镜数组", "SCHEMA_ERROR", "validate")
    if len(value) < config.MIN_SHOTS:
        raise PipelineError(f"模型生成的分镜少于 {config.MIN_SHOTS} 个", "TOO_FEW_SHOTS", "validate")
    try:
        items = [StoryboardCreate.model_validate(item) for item in value]
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first.get("loc", ()))
        raise PipelineError(f"分镜字段校验失败：{field} {first.get('msg', '')}", "SCHEMA_ERROR", "validate") from exc
    if [item.sequence for item in items] != list(range(1, len(items) + 1)):
        raise PipelineError("模型生成的分镜序号不连续", "SEQUENCE_ERROR", "validate")
    return items


def _messages(story_text: str, art_style: str, target_duration: int) -> list[dict]:
    return [
        {"role": "system", "content": config.SYSTEM_PROMPT},
        {"role": "user", "content": config.USER_TEMPLATE.format(
            art_style=art_style, target_duration=target_duration, story_text=story_text)},
    ]


def _usage(attempt_logs: list[dict]) -> dict:
    prompt = sum(item.get("usage", {}).get("prompt_tokens", 0) for item in attempt_logs)
    completion = sum(item.get("usage", {}).get("completion_tokens", 0) for item in attempt_logs)
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "calls": len(attempt_logs),
    }


def _finish(status: str, *, run_id: str, story_text: str, art_style: str, target_duration: int,
            sample_id: str, attempt_logs: list[dict], started: float, log_dir,
            store_story: bool, items: list[StoryboardCreate] | None = None,
            error_type: str = "", message: str = "", raw_content: str = "") -> GenerationResult:
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    usage = _usage(attempt_logs)
    meta = {
        "run_id": run_id,
        "sample_id": sample_id,
        "prompt_version": config.PROMPT_VERSION,
        "model": config.MODEL,
        "temperature": config.TEMPERATURE,
        "max_tokens": config.MAX_TOKENS,
        "max_attempts": config.MAX_ATTEMPTS,
        "input_chars": len(story_text),
        "art_style": art_style,
        "target_duration": target_duration,
        "elapsed_ms": elapsed_ms,
        **usage,
    }
    checks: dict = {"structure_ok": status == "success"}
    if items:
        checks.update({
            "shot_count": len(items),
            "total_duration": round(sum(float(item.duration) for item in items), 2),
        })
    result = GenerationResult(
        status=status, items=items or [], error_type=error_type, message=message,
        raw_content=raw_content, meta=meta, checks=checks, run_id=run_id,
    )
    record = {
        "run_id": run_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "sample_id": sample_id,
        "status": status,
        "error_type": error_type,
        "message": message,
        "prompt_version": config.PROMPT_VERSION,
        "model": config.MODEL,
        "parameters": {
            "temperature": config.TEMPERATURE,
            "max_tokens": config.MAX_TOKENS,
            "max_attempts": config.MAX_ATTEMPTS,
            "response_format": config.RESPONSE_FORMAT,
        },
        "input": {
            "chars": len(story_text),
            "art_style": art_style,
            "target_duration": target_duration,
        },
        "story_text": story_text if store_story else "",
        "story_preview": story_text[:60] if not store_story else "",
        "attempts": attempt_logs,
        "result": {
            "shots": [item.model_dump() for item in (items or [])],
            "error_type": error_type,
            "message": message,
        },
        "usage": usage,
        "elapsed_ms": elapsed_ms,
    }
    write_log(log_dir, run_id, record)
    return result


def generate(story_text: str, art_style: str, target_duration: int, *, sample_id: str = "",
             log_dir: str | Path | None = None, store_story: bool = True) -> GenerationResult:
    """Run the full v1 chain and return a structured result instead of raising."""
    started = time.perf_counter()
    run_id = new_run_id()
    text = (story_text or "").strip()
    attempt_logs: list[dict] = []

    if len(text) < config.MIN_INPUT_CHARS:
        return _finish(
            "rejected", run_id=run_id, story_text=text, art_style=art_style,
            target_duration=target_duration, sample_id=sample_id, attempt_logs=attempt_logs,
            started=started, log_dir=log_dir, store_story=store_story,
            error_type="INPUT_TOO_SHORT",
            message=f"剧情文本至少 {config.MIN_INPUT_CHARS} 字，当前 {len(text)} 字。请补充人物、事件和结局后再试。",
        )
    if len(text) > config.MAX_INPUT_CHARS:
        return _finish(
            "rejected", run_id=run_id, story_text=text, art_style=art_style,
            target_duration=target_duration, sample_id=sample_id, attempt_logs=attempt_logs,
            started=started, log_dir=log_dir, store_story=store_story,
            error_type="INPUT_TOO_LONG",
            message=f"剧情文本最多 {config.MAX_INPUT_CHARS} 字，当前 {len(text)} 字。请分段提交。",
        )

    messages = _messages(text, art_style, target_duration)
    client = ChatClient()
    last_error = ("PIPELINE_ERROR", "生成失败", "pipeline")
    raw_content = ""

    for attempt in range(1, config.MAX_ATTEMPTS + 1):
        try:
            response = client.chat(
                messages, temperature=config.TEMPERATURE, max_tokens=config.MAX_TOKENS,
                timeout=config.REQUEST_TIMEOUT, response_format=config.RESPONSE_FORMAT,
            )
        except ModelCallError as exc:
            attempt_logs.append({
                "attempt": attempt, "stage": "model_call",
                "elapsed_ms": 0, "usage": {}, "error": {"type": exc.error_type, "message": str(exc)},
            })
            last_error = (exc.error_type, str(exc), "model_call")
            continue

        content = response["content"]
        raw_content = content
        attempt_logs.append({
            "attempt": attempt, "stage": "model_call",
            "elapsed_ms": response["elapsed_ms"], "usage": response["usage"],
            "model": response["model"], "finish_reason": response["finish_reason"],
            "content": content,
        })
        try:
            value = extract_json(content)
            if isinstance(value, dict) and value.get("error"):
                error_type = str(value.get("error", "MODEL_REJECTED")).upper()
                reason = value.get("reason") or value.get("message") or "模型判断输入不适合生成分镜。"
                return _finish(
                    "rejected", run_id=run_id, story_text=text, art_style=art_style,
                    target_duration=target_duration, sample_id=sample_id, attempt_logs=attempt_logs,
                    started=started, log_dir=log_dir, store_story=store_story,
                    error_type=error_type, message=str(reason), raw_content=raw_content,
                )
            items = validate_items(value)
            return _finish(
                "success", run_id=run_id, story_text=text, art_style=art_style,
                target_duration=target_duration, sample_id=sample_id, attempt_logs=attempt_logs,
                started=started, log_dir=log_dir, store_story=store_story,
                items=items, raw_content=raw_content,
            )
        except PipelineError as exc:
            attempt_logs[-1]["stage"] = exc.step
            attempt_logs[-1]["error"] = {"type": exc.error_type, "message": str(exc), "step": exc.step}
            last_error = (exc.error_type, str(exc), exc.step)

    return _finish(
        "failed", run_id=run_id, story_text=text, art_style=art_style,
        target_duration=target_duration, sample_id=sample_id, attempt_logs=attempt_logs,
        started=started, log_dir=log_dir, store_story=store_story,
        error_type=last_error[0], message=last_error[1], raw_content=raw_content,
    )
