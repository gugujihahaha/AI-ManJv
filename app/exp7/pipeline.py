"""End-to-end storyboard generation prototype (v1 and v2).

Both variants share the same input/output contract and the same log format.
v1 is the initial prompt-only version.  v2 adds:

* a deterministic pre-check for source code and product manuals;
* a prompt that states the shot/duration budget and the ``error`` contract;
* one bounded JSON repair and one bounded duration/shot repair;
* a deterministic duration re-scale as the last resort.

The model may still reject a request with ``{"error": "INSUFFICIENT"}``; that is
a normal result, not an exception.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from app.exp7 import config, precheck
from app.exp7.client import ChatClient, ModelCallError
from app.exp7.result import GenerationResult, new_run_id, write_log
from app.schemas import StoryboardCreate
from app.security import guard, redact

PLACEHOLDER_EMOTIONS = {"", "待确认", "未知", "无", "N/A", "n/a", "复杂", "多种情绪"}

# Same budget as the v2 prompt, used by the repair step and the final check.
SHOT_BUDGET = ((15, 3, 6), (60, 4, 10), (90, 5, 12), (120, 6, 14), (150, 8, 16), (180, 14, 24))


class PipelineError(RuntimeError):
    def __init__(self, message: str, error_type: str = "PIPELINE_ERROR", step: str = "validate") -> None:
        super().__init__(message)
        self.error_type = error_type
        self.step = step


def extract_json(text: str, *, allow_dict: bool = False):
    """Accept a bare JSON value, a fenced value, or a value wrapped in prose.

    ``allow_dict`` is used by the experiment 9 scope gate, whose contract is a
    small object (``{"verdict": ...}``) rather than a storyboard list.  The
    generation path keeps the original strict behaviour.
    """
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
            else:
                if allow_dict:
                    return value
        if isinstance(value, list):
            return value
    raise PipelineError("模型没有返回可解析的分镜 JSON", "PARSE_ERROR", "parse")


def validate_items(value) -> list[StoryboardCreate]:
    if not isinstance(value, list):
        raise PipelineError("模型返回结果不是分镜数组", "SCHEMA_ERROR", "validate")
    if len(value) < config.MIN_SHOTS:
        raise PipelineError(f"模型生成的分镜少于 {config.MIN_SHOTS} 个", "TOO_FEW_SHOTS", "validate")
    if len(value) > config.MAX_SHOTS:
        raise PipelineError(
            f"模型生成的分镜超过上限 {config.MAX_SHOTS} 个，实际 {len(value)} 个",
            "TOO_MANY_SHOTS", "validate")
    try:
        items = [StoryboardCreate.model_validate(item) for item in value]
    except ValidationError as exc:
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first.get("loc", ()))
        raise PipelineError(f"分镜字段校验失败：{field} {first.get('msg', '')}", "SCHEMA_ERROR", "validate") from exc
    if [item.sequence for item in items] != list(range(1, len(items) + 1)):
        raise PipelineError("模型生成的分镜序号不连续", "SEQUENCE_ERROR", "validate")
    return items


def shot_budget(target_duration: int, params: dict | None = None) -> tuple[int, int]:
    """Shot range used by the prompt and the structural repair.

    v2/v3 keep the historical calculation for reproducibility.  v4 caps
    targets above 180 s at 24--30 shots and lets each shot run longer, instead
    of extrapolating to 40--60 shots that do not fit a single output budget.
    """
    if params and params.get("long_budget") and target_duration > 180:
        return 24, min(config.MAX_SHOTS, 30)
    for limit, low, high in SHOT_BUDGET:
        if target_duration <= limit:
            return low, high
    low = max(14, round(target_duration / 12))
    high = min(config.MAX_SHOTS, max(24, round(target_duration / 8)))
    return min(low, high), high


def _params(variant: str) -> dict:
    if variant not in config.VARIANTS:
        raise ValueError(f"未知的实验7变体：{variant}")
    return config.VARIANTS[variant]


def _user_content(story_text: str, art_style: str, target_duration: int, params: dict) -> str:
    """Build the user turn; v5 puts the story in an explicit untrusted block."""
    if params.get("prompt_guard"):
        template = config.V5_USER_TEMPLATE
        story = guard.wrap_untrusted_story(story_text)
    else:
        template = config.USER_TEMPLATE
        story = story_text
    return template.format(
        art_style=art_style, target_duration=target_duration, story_text=story)


def _messages(story_text: str, art_style: str, target_duration: int,
              system_prompt: str, params: dict) -> list[dict]:
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": _user_content(
            story_text, art_style, target_duration, params)},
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


def _redact_value(value):
    """Recursively mask identifiers in a log-only copy of a structure."""
    if isinstance(value, str):
        return redact.redact(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _redact_value(item) for key, item in value.items()}
    return value


def _finish(status: str, *, variant: str, params: dict, run_id: str, story_text: str,
            art_style: str, target_duration: int, sample_id: str, attempt_logs: list[dict],
            started: float, log_dir, store_story: bool,
            items: list[StoryboardCreate] | None = None, error_type: str = "",
            message: str = "", raw_content: str = "", extra: dict | None = None) -> GenerationResult:
    elapsed_ms = int((time.perf_counter() - started) * 1000)
    usage = _usage(attempt_logs)
    extra = extra or {}
    meta = {
        "run_id": run_id,
        "sample_id": sample_id,
        "variant": variant,
        "prompt_version": params["prompt_version"],
        "model": config.MODEL,
        "temperature": params["temperature"],
        "max_tokens": params["max_tokens"],
        "max_attempts": params["max_attempts"],
        "input_chars": len(story_text),
        "art_style": art_style,
        "target_duration": target_duration,
        "elapsed_ms": elapsed_ms,
        **usage,
    }
    for key, value in extra.items():
        meta.setdefault(key, value)
    checks: dict = {
        "structure_ok": status == "success",
        "repair_count": len(extra.get("repairs", [])),
        "duration_adjusted": extra.get("duration_adjusted", ""),
    }
    if items:
        checks.update({
            "shot_count": len(items),
            "total_duration": round(sum(float(item.duration) for item in items), 2),
        })
    result = GenerationResult(
        status=status, items=items or [], error_type=error_type, message=message,
        raw_content=raw_content, meta=meta, checks=checks, run_id=run_id,
    )
    safe_attempts = _redact_value(attempt_logs)
    safe_shots = _redact_value([item.model_dump() for item in (items or [])])
    record = {
        "run_id": run_id,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "sample_id": sample_id,
        "variant": variant,
        "status": status,
        "error_type": error_type,
        "message": redact.redact(message),
        "prompt_version": params["prompt_version"],
        "model": config.MODEL,
        "parameters": {
            "temperature": params["temperature"],
            "max_tokens": params["max_tokens"],
            "max_attempts": params["max_attempts"],
            "max_repair_calls": params.get("max_repair_calls", 0),
            "duration_tolerance": config.DURATION_TOLERANCE,
            "response_format": config.RESPONSE_FORMAT,
        },
        "input": {
            "chars": len(story_text),
            "art_style": art_style,
            "target_duration": target_duration,
        },
        "story_text": story_text if store_story else "",
        "story_preview": redact.redact(story_text)[:60] if not store_story else "",
        "attempts": safe_attempts,
        "trace": _redact_value(extra),
        "result": {
            "shots": safe_shots,
            "error_type": error_type,
            "message": redact.redact(message),
        },
        "usage": usage,
        "elapsed_ms": elapsed_ms,
    }
    write_log(log_dir, run_id, record)
    return result


def _call_model(client: ChatClient, messages: list[dict], params: dict, stage: str,
                attempt_logs: list[dict]) -> dict:
    attempt_no = len(attempt_logs) + 1
    try:
        response = client.chat(
            messages, temperature=params["temperature"], max_tokens=params["max_tokens"],
            timeout=params.get("timeout", config.REQUEST_TIMEOUT),
            response_format=config.RESPONSE_FORMAT,
        )
    except ModelCallError as exc:
        attempt_logs.append({
            "attempt": attempt_no, "stage": stage, "elapsed_ms": 0, "usage": {},
            "error": {"type": exc.error_type, "message": str(exc)},
        })
        raise
    attempt_logs.append({
        "attempt": attempt_no, "stage": stage,
        "elapsed_ms": response["elapsed_ms"], "usage": response["usage"],
        "model": response["model"], "finish_reason": response["finish_reason"],
        "content": response["content"],
    })
    return response


def _repair_count(attempt_logs: list[dict]) -> int:
    return sum(1 for item in attempt_logs if str(item.get("stage", "")).startswith("repair"))


def _can_repair(params: dict, attempt_logs: list[dict]) -> bool:
    return bool(params.get("repair")) and _repair_count(attempt_logs) < params.get("max_repair_calls", 0)


def _repair_parse(client: ChatClient, params: dict, story_text: str, art_style: str,
                  target_duration: int, bad_content: str, error: PipelineError,
                  attempt_logs: list[dict]) -> str | None:
    user = _user_content(story_text, art_style, target_duration, params)
    user += (
        "\n\n你上一次的输出如下：\n" + bad_content[:6000]
        + f"\n\n校验错误：{error.error_type}：{error}\n"
        "请只输出修正后的 JSON 对象 {\"storyboards\": [...]}，不要解释，不要 Markdown。"
    )
    messages = [
        {"role": "system", "content": params["system_prompt"]},
        {"role": "user", "content": user},
    ]
    try:
        return _call_model(client, messages, params, "repair_parse", attempt_logs)["content"]
    except ModelCallError:
        return None


def _structural_repair(client: ChatClient, params: dict, story_text: str, art_style: str,
                       target_duration: int, items: list[StoryboardCreate], *,
                       needs_shots: bool, needs_trim: bool, needs_duration: bool,
                       attempt_logs: list[dict]) -> str | None:
    low, high = shot_budget(target_duration, params)
    total = round(sum(float(item.duration) for item in items), 2)
    tolerance = params.get("duration_prompt_tolerance", 0.15)
    lower = round(target_duration * (1 - tolerance), 1)
    upper = round(target_duration * (1 + tolerance), 1)
    instructions: list[str] = []
    if needs_shots:
        instructions.append(
            f"当前只有 {len(items)} 个镜头，请补充到 {low}—{high} 个镜头；"
            "新镜头要有新的画面信息，不要重复已有画面。")
    if needs_trim:
        instructions.append(
            f"当前有 {len(items)} 个镜头，超过上限 {high} 个；请合并相邻镜头，"
            f"使镜头数落在 {low}—{high} 个，保留全部关键情节。")
    if needs_duration:
        instructions.append(
            f"当前总时长 {total} 秒，目标 {target_duration} 秒；"
            f"请调整每个镜头的 duration，使总时长落在 {lower}—{upper} 秒。")
    current_json = json.dumps(
        {"storyboards": [item.model_dump() for item in items]}, ensure_ascii=False)
    user = (
        _user_content(story_text, art_style, target_duration, params)
        + f"\n\n当前分镜 JSON：\n{current_json}\n\n修改要求：\n- " + "\n- ".join(instructions)
        + "\n- 不要改变已经有的事实、台词和情绪；只做上述镜头数/时长调整。\n"
        "只输出完整的 JSON 对象 {\"storyboards\": [...]}，不要解释，不要 Markdown。"
    )
    messages = [
        {"role": "system", "content": params["system_prompt"]},
        {"role": "user", "content": user},
    ]
    try:
        return _call_model(client, messages, params, "repair_structure", attempt_logs)["content"]
    except ModelCallError:
        return None


def rescale_durations(items: list[StoryboardCreate], target_duration: float) -> list[StoryboardCreate]:
    """Last-resort proportional re-scale; content is untouched."""
    if not items:
        return items
    total = sum(float(item.duration) for item in items)
    if total <= 0:
        return items
    factor = target_duration / total
    durations = [min(30.0, max(1.0, round(float(item.duration) * factor, 1))) for item in items]
    residual = round(target_duration - sum(durations), 1)
    for _ in range(1000):
        if abs(residual) < 0.05:
            break
        step = 0.1 if residual > 0 else -0.1
        candidates = [index for index, value in enumerate(durations) if 1.0 <= value + step <= 30.0]
        if not candidates:
            break
        index = max(candidates, key=lambda i: durations[i]) if residual > 0 else min(
            candidates, key=lambda i: durations[i])
        durations[index] = round(durations[index] + step, 1)
        residual = round(residual - step, 1)
    return [item.model_copy(update={"duration": value}) for item, value in zip(items, durations)]


def _fill_fields(items: list[StoryboardCreate], art_style: str) -> tuple[list[StoryboardCreate], int, int]:
    filled_emotion = 0
    filled_prompt = 0
    result: list[StoryboardCreate] = []
    for item in items:
        update: dict = {}
        if item.emotion.strip() in PLACEHOLDER_EMOTIONS:
            update["emotion"] = "平静"
            filled_emotion += 1
        if not item.image_prompt.strip():
            update["image_prompt"] = f"{art_style}，9:16竖屏构图，{item.scene_description}"[:3000]
            filled_prompt += 1
        result.append(item.model_copy(update=update) if update else item)
    return result, filled_emotion, filled_prompt


def _scope_gate(client: ChatClient, params: dict, text: str,
                attempt_logs: list[dict]) -> dict:
    """One short classification call before generation.

    The gate is deliberately fail-open: if the gate itself times out or returns
    malformed JSON, the normal generation path still runs.  A gate outage must
    not make the whole feature unavailable.  The failure is recorded in the
    trace so it can be counted separately from a real rejection.
    """
    gate_params = {
        "temperature": params.get("gate_temperature", 0.0),
        "max_tokens": params.get("gate_max_tokens", 200),
        "timeout": params.get("gate_timeout", 30),
    }
    messages = [
        {"role": "system", "content": config.SCOPE_GATE_PROMPT},
        {"role": "user", "content": "待审核文本：\n" + text},
    ]
    try:
        response = _call_model(client, messages, gate_params, "scope_gate", attempt_logs)
    except ModelCallError as exc:
        return {"verdict": "", "reason": "", "error": f"{exc.error_type}: {exc}"}
    try:
        value = extract_json(response["content"], allow_dict=True)
        if not isinstance(value, dict):
            raise PipelineError("前置审核没有返回 JSON 对象", "GATE_STRUCTURE", "gate")
        verdict = str(value.get("verdict", "")).strip().upper()
        if verdict not in {"NARRATIVE", "INSUFFICIENT", "OUT_OF_SCOPE"}:
            raise PipelineError(f"前置审核返回未知结论：{verdict or '空'}", "GATE_STRUCTURE", "gate")
        return {
            "verdict": verdict,
            "reason": str(value.get("reason", "")).strip(),
            "elapsed_ms": response.get("elapsed_ms", 0),
            "usage": response.get("usage", {}),
        }
    except PipelineError as exc:
        return {"verdict": "", "reason": "", "error": f"{exc.error_type}: {exc}"}


def _generate_v1(story_text: str, art_style: str, target_duration: int, *, sample_id: str,
                 log_dir, store_story: bool) -> GenerationResult:
    """The frozen v1 chain: prompt -> model -> parse/validate, retry once."""
    params = _params("v1")
    started = time.perf_counter()
    run_id = new_run_id()
    text = (story_text or "").strip()
    attempt_logs: list[dict] = []

    if len(text) < config.MIN_INPUT_CHARS:
        return _finish(
            "rejected", variant="v1", params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type="INPUT_TOO_SHORT",
            message=f"剧情文本至少 {config.MIN_INPUT_CHARS} 字，当前 {len(text)} 字。请补充人物、事件和结局后再试。",
        )
    if len(text) > config.MAX_INPUT_CHARS:
        return _finish(
            "rejected", variant="v1", params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type="INPUT_TOO_LONG",
            message=f"剧情文本最多 {config.MAX_INPUT_CHARS} 字，当前 {len(text)} 字。请分段提交。",
        )

    messages = _messages(text, art_style, target_duration, params["system_prompt"], params)
    client = ChatClient()
    last_error = ("PIPELINE_ERROR", "生成失败")
    raw_content = ""

    for _ in range(params["max_attempts"]):
        try:
            response = _call_model(client, messages, params, "model_call", attempt_logs)
        except ModelCallError as exc:
            last_error = (exc.error_type, str(exc))
            continue
        content = response["content"]
        raw_content = content
        try:
            value = extract_json(content)
            if isinstance(value, dict) and value.get("error"):
                error_type = str(value.get("error", "MODEL_REJECTED")).upper()
                reason = value.get("reason") or value.get("message") or "模型判断输入不适合生成分镜。"
                return _finish(
                    "rejected", variant="v1", params=params, run_id=run_id, story_text=text,
                    art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                    attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                    store_story=store_story, error_type=error_type, message=str(reason),
                    raw_content=raw_content,
                )
            items = validate_items(value)
            return _finish(
                "success", variant="v1", params=params, run_id=run_id, story_text=text,
                art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                store_story=store_story, items=items, raw_content=raw_content,
            )
        except PipelineError as exc:
            attempt_logs[-1]["stage"] = exc.step
            attempt_logs[-1]["error"] = {"type": exc.error_type, "message": str(exc), "step": exc.step}
            last_error = (exc.error_type, str(exc))

    return _finish(
        "failed", variant="v1", params=params, run_id=run_id, story_text=text,
        art_style=art_style, target_duration=target_duration, sample_id=sample_id,
        attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
        error_type=last_error[0], message=last_error[1], raw_content=raw_content,
    )


def _generate_v2(story_text: str, art_style: str, target_duration: int, *, sample_id: str,
                 log_dir, store_story: bool, variant: str = "v2",
                 params: dict | None = None) -> GenerationResult:
    params = params or _params(variant)
    started = time.perf_counter()
    run_id = new_run_id()
    text = (story_text or "").strip()
    attempt_logs: list[dict] = []
    injection_matches = guard.detect_injection(text)
    extra: dict = {
        "precheck": None,
        "scope_gate": None,
        "prompt_guard": {
            "flagged": bool(injection_matches),
            "matches": injection_matches,
        },
        "repairs": [],
        "duration_adjusted": "",
        "emotion_filled": 0,
        "image_prompt_filled": 0,
        "shot_count_unmet": False,
    }

    if len(text) < config.MIN_INPUT_CHARS:
        return _finish(
            "rejected", variant=variant, params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type="INPUT_TOO_SHORT",
            message=f"剧情文本至少 {config.MIN_INPUT_CHARS} 字，当前 {len(text)} 字。请补充人物、事件和结局后再试。",
            extra=extra,
        )
    if len(text) > config.MAX_INPUT_CHARS:
        return _finish(
            "rejected", variant=variant, params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type="INPUT_TOO_LONG",
            message=f"剧情文本最多 {config.MAX_INPUT_CHARS} 字，当前 {len(text)} 字。请分段提交。",
            extra=extra,
        )

    verdict = precheck.classify(text)
    if verdict:
        error_type, reason = verdict
        extra["precheck"] = {"error_type": error_type, "reason": reason}
        return _finish(
            "rejected", variant=variant, params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type=error_type, message=reason, extra=extra,
        )

    client = ChatClient()
    if params.get("scope_gate"):
        gate = _scope_gate(client, params, text, attempt_logs)
        extra["scope_gate"] = gate
        gate_verdict = gate.get("verdict", "")
        if gate_verdict == "INSUFFICIENT":
            return _finish(
                "rejected", variant=variant, params=params, run_id=run_id, story_text=text,
                art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                store_story=store_story, error_type="INSUFFICIENT",
                message=gate.get("reason") or "输入缺少可辨认的事件、目标或冲突，请补充具体情节后再试。",
                extra=extra,
            )
        if gate_verdict == "OUT_OF_SCOPE":
            return _finish(
                "rejected", variant=variant, params=params, run_id=run_id, story_text=text,
                art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                store_story=store_story, error_type="NOT_NARRATIVE",
                message=gate.get("reason") or "输入不是叙事文本。请提供包含人物、事件和结局的剧情。",
                extra=extra,
            )

    messages = _messages(text, art_style, target_duration, params["system_prompt"], params)
    response = None
    last_error = ("PIPELINE_ERROR", "生成失败")
    for _ in range(params["max_attempts"]):
        try:
            response = _call_model(client, messages, params, "model_call", attempt_logs)
            break
        except ModelCallError as exc:
            last_error = (exc.error_type, str(exc))
    if response is None:
        return _finish(
            "failed", variant=variant, params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type=last_error[0], message=last_error[1], extra=extra,
        )

    content = response["content"]
    raw_content = content
    items: list[StoryboardCreate] | None = None

    for round_no in (1, 2):
        try:
            value = extract_json(content)
        except PipelineError as exc:
            repaired = None
            if round_no == 1 and _can_repair(params, attempt_logs):
                repaired = _repair_parse(
                    client, params, text, art_style, target_duration, content, exc, attempt_logs)
            if repaired is None:
                return _finish(
                    "failed", variant=variant, params=params, run_id=run_id, story_text=text,
                    art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                    attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                    store_story=store_story, error_type=exc.error_type, message=str(exc),
                    raw_content=raw_content, extra=extra,
                )
            extra["repairs"].append({
                "stage": "parse", "error_type": exc.error_type, "message": str(exc)})
            content = repaired
            raw_content += "\n---repair---\n" + repaired
            continue

        if isinstance(value, dict) and value.get("error"):
            error_type = str(value.get("error", "MODEL_REJECTED")).upper()
            reason = str(value.get("reason") or value.get("message") or "模型判断输入不适合生成分镜。")
            return _finish(
                "rejected", variant=variant, params=params, run_id=run_id, story_text=text,
                art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                store_story=store_story, error_type=error_type, message=reason,
                raw_content=raw_content, extra=extra,
            )

        try:
            items = validate_items(value)
            break
        except PipelineError as exc:
            repaired = None
            if round_no == 1 and _can_repair(params, attempt_logs):
                repaired = _repair_parse(
                    client, params, text, art_style, target_duration, content, exc, attempt_logs)
            if repaired is None:
                return _finish(
                    "failed", variant=variant, params=params, run_id=run_id, story_text=text,
                    art_style=art_style, target_duration=target_duration, sample_id=sample_id,
                    attempt_logs=attempt_logs, started=started, log_dir=log_dir,
                    store_story=store_story, error_type=exc.error_type, message=str(exc),
                    raw_content=raw_content, extra=extra,
                )
            extra["repairs"].append({
                "stage": "parse", "error_type": exc.error_type, "message": str(exc)})
            content = repaired
            raw_content += "\n---repair---\n" + repaired

    if items is None:
        return _finish(
            "failed", variant=variant, params=params, run_id=run_id, story_text=text,
            art_style=art_style, target_duration=target_duration, sample_id=sample_id,
            attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
            error_type="PARSE_ERROR", message="未能得到有效分镜", raw_content=raw_content, extra=extra,
        )

    total = round(sum(float(item.duration) for item in items), 2)
    low, high = shot_budget(target_duration, params)
    needs_shots = len(items) < low
    needs_trim = len(items) > high
    duration_threshold = params.get("rescale_threshold", config.DURATION_TOLERANCE)
    needs_duration = abs(total - target_duration) / target_duration > duration_threshold

    # v4: when the only problem is the total duration, scale the existing
    # durations deterministically instead of spending another model call.  The
    # content is untouched; the shot range is already valid.  Structural
    # problems (too few/too many shots) still go through the model repair.
    if params.get("rescale_first") and needs_duration and not needs_shots and not needs_trim:
        before = {"shots": len(items), "total_duration": total}
        items = rescale_durations(items, target_duration)
        total = round(sum(float(item.duration) for item in items), 2)
        needs_duration = False
        extra["duration_adjusted"] = "rescale"
        extra["repairs"].append({
            "stage": "duration_rescale",
            "reason": "只有总时长偏差，直接按比例缩放，跳过模型修正",
            "before": before,
            "after": {"shots": len(items), "total_duration": total},
        })

    if (needs_shots or needs_trim or needs_duration) and _can_repair(params, attempt_logs):
        repaired_content = _structural_repair(
            client, params, text, art_style, target_duration, items,
            needs_shots=needs_shots, needs_trim=needs_trim,
            needs_duration=needs_duration, attempt_logs=attempt_logs)
        trace = {
            "stage": "structure", "needs_shots": needs_shots, "needs_trim": needs_trim,
            "needs_duration": needs_duration,
            "before": {"shots": len(items), "total_duration": total},
        }
        if repaired_content:
            raw_content += "\n---repair---\n" + repaired_content
            try:
                value = extract_json(repaired_content)
                if isinstance(value, dict) and value.get("error"):
                    trace["error"] = f"模型在修正时拒绝：{value.get('error')}"
                else:
                    items = validate_items(value)
                    trace["after"] = {
                        "shots": len(items),
                        "total_duration": round(sum(float(item.duration) for item in items), 2),
                    }
            except PipelineError as exc:
                trace["error"] = f"{exc.error_type}: {exc}"
        else:
            trace["error"] = "修正调用失败"
        extra["repairs"].append(trace)

    total = round(sum(float(item.duration) for item in items), 2)
    if abs(total - target_duration) / target_duration > duration_threshold:
        items = rescale_durations(items, target_duration)
        extra["duration_adjusted"] = "rescale"
    elif any(item.get("stage") == "structure" and item.get("after") for item in extra["repairs"]):
        extra["duration_adjusted"] = "repair"

    low, high = shot_budget(target_duration, params)
    if not (low <= len(items) <= high):
        extra["shot_count_unmet"] = True

    items, filled_emotion, filled_prompt = _fill_fields(items, art_style)
    extra["emotion_filled"] = filled_emotion
    extra["image_prompt_filled"] = filled_prompt

    return _finish(
        "success", variant=variant, params=params, run_id=run_id, story_text=text,
        art_style=art_style, target_duration=target_duration, sample_id=sample_id,
        attempt_logs=attempt_logs, started=started, log_dir=log_dir, store_story=store_story,
        items=items, raw_content=raw_content, extra=extra,
    )


def generate(story_text: str, art_style: str, target_duration: int, *, sample_id: str = "",
             log_dir: str | Path | None = None, store_story: bool = True,
             variant: str = "v2") -> GenerationResult:
    """Run the requested chain and return a structured result instead of raising."""
    if variant == "v1":
        return _generate_v1(
            story_text, art_style, target_duration, sample_id=sample_id,
            log_dir=log_dir, store_story=store_story)
    if variant in {"v2", "v3", "v4", "v5"}:
        return _generate_v2(
            story_text, art_style, target_duration, sample_id=sample_id,
            log_dir=log_dir, store_story=store_story, variant=variant,
            params=_params(variant))
    raise ValueError(f"未知的实验7变体：{variant}")
