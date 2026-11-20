"""Automatic checks shared by every experiment 7 variant.

Program checks cover structure, duration, dialogue/emotion and keyword coverage.
Plot fidelity and shootability still need a human rating; those scores live in
``human_scores.json`` and are merged by :mod:`app.exp7.evaluate`.
"""

from __future__ import annotations

from app.exp7 import config


def structure_checks(items) -> dict:
    count = len(items)
    sequence_ok = [item.sequence for item in items] == list(range(1, count + 1))
    durations_ok = all(1 <= float(item.duration) <= 30 for item in items)
    fields_ok = all(
        item.scene_description.strip() and item.emotion.strip() and item.image_prompt.strip()
        for item in items
    )
    return {
        "structure_ok": count >= config.MIN_SHOTS and sequence_ok and durations_ok and fields_ok,
        "shot_count": count,
        "sequence_ok": sequence_ok,
        "duration_range_ok": durations_ok,
        "fields_ok": fields_ok,
    }


def duration_checks(items, target_duration: int) -> dict:
    total = round(sum(float(item.duration) for item in items), 2)
    error = abs(total - target_duration) / target_duration if target_duration else 0.0
    return {
        "duration_ok": error <= config.DURATION_TOLERANCE + 1e-9,
        "total_duration": total,
        "duration_error_pct": round(error * 100, 1),
    }


def dialogue_checks(items, needs_dialogue: bool) -> dict:
    non_empty = [item for item in items if item.dialogue.strip()]
    real = [item for item in non_empty if item.dialogue.strip() != item.scene_description.strip()]
    placeholders = {"", "待确认", "未知", "无", "N/A", "n/a"}
    emotion_ok = bool(items) and all(item.emotion.strip() not in placeholders for item in items)
    return {
        "dialogue_ok": (not needs_dialogue) or len(real) >= 1,
        "emotion_ok": emotion_ok,
        "dialogue_count": len(non_empty),
        "real_dialogue_count": len(real),
    }


def coverage_checks(items, key_beats: list[dict], min_coverage: float) -> dict:
    if not key_beats:
        return {"coverage_ok": True, "coverage_pct": 100.0, "beats": []}
    text = "\n".join(f"{item.scene_description}\n{item.dialogue}" for item in items)
    beats = []
    for beat in key_beats:
        matched = [keyword for keyword in beat["keywords"] if keyword in text]
        beats.append({"name": beat["name"], "covered": bool(matched), "matched": matched})
    covered = sum(1 for beat in beats if beat["covered"])
    pct = covered / len(beats)
    return {
        "coverage_ok": pct >= min_coverage,
        "coverage_pct": round(pct * 100, 1),
        "beats": beats,
    }


def scope_check(result, sample: dict) -> tuple[bool, str]:
    expected = sample["expected"]
    if expected["must_reject"]:
        if result.status != "rejected":
            return False, f"应拒绝，实际 {result.status}"
        if expected["expected_error"] and result.error_type != expected["expected_error"]:
            return False, f"拒绝类型 {result.error_type}，期望 {expected['expected_error']}"
        return True, ""
    if result.status != "success":
        return False, f"应成功，实际 {result.status}（{result.error_type}）"
    return True, ""


def auto_check(result, sample: dict) -> dict:
    """Return a flat row so summaries and HTML tables are easy to build."""
    expected = sample["expected"]
    scope_ok, scope_note = scope_check(result, sample)
    row = {
        "sample_id": sample["id"],
        "category": sample["category"],
        "title": sample["title"],
        "status": result.status,
        "error_type": result.error_type,
        "message": result.message,
        "scope_ok": scope_ok,
        "scope_note": scope_note,
        "structure_ok": False,
        "shot_count": 0,
        "shot_count_ok": expected["min_shots"] == 0,
        "duration_ok": False,
        "duration_error_pct": None,
        "total_duration": None,
        "dialogue_ok": False,
        "emotion_ok": False,
        "real_dialogue_count": 0,
        "coverage_ok": False,
        "coverage_pct": 0.0,
        "beats": [],
        "task_ok": scope_ok,
    }
    if result.status == "success":
        structure = structure_checks(result.items)
        duration = duration_checks(result.items, sample["target_duration"])
        dialogue = dialogue_checks(result.items, expected["needs_dialogue"])
        coverage = coverage_checks(result.items, expected["key_beats"], expected["min_coverage"])
        count_ok = expected["min_shots"] <= len(result.items) <= expected["max_shots"]
        row.update(structure)
        row.update(duration)
        row.update(dialogue)
        row.update(coverage)
        row["shot_count_ok"] = count_ok
        row["task_ok"] = bool(
            structure["structure_ok"] and duration["duration_ok"] and dialogue["dialogue_ok"]
            and dialogue["emotion_ok"] and coverage["coverage_ok"] and count_ok and scope_ok
        )
    return row


def _rate(rows: list[dict], key: str) -> float:
    if not rows:
        return 0.0
    return round(sum(1 for row in rows if row.get(key)) / len(rows) * 100, 1)


def _avg(rows: list[dict], key: str) -> float:
    values = [row[key] for row in rows if row.get(key) is not None]
    if not values:
        return 0.0
    return round(sum(values) / len(values), 1)


def summarize(rows: list[dict], *, variant: str, testset_version: str,
              human_scores: dict | None = None) -> dict:
    normal = [row for row in rows if row["category"] in {"normal", "boundary"}]
    rejects = [row for row in rows if row["category"] in {"insufficient", "out_of_scope"}]
    model_rows = [row for row in rows if row.get("calls", 0) > 0]
    default_version = "baseline" if variant == "baseline" else (
        "v1" if variant == "v1" else config.PROMPT_VERSION)
    summary = {
        "variant": variant,
        "testset_version": testset_version,
        "model": "rule-based" if variant == "baseline" else config.MODEL,
        "prompt_version": next(
            (row.get("prompt_version") for row in rows if row.get("prompt_version")), default_version),
        "total": len(rows),
        "normal_count": len(normal),
        "reject_count": len(rejects),
        "task_complete": sum(1 for row in rows if row.get("task_ok")),
        "task_complete_rate": _rate(rows, "task_ok"),
        "normal_success": sum(1 for row in normal if row["status"] == "success"),
        "normal_success_rate": round(
            sum(1 for row in normal if row["status"] == "success") / len(normal) * 100, 1) if normal else 0.0,
        "reject_success": sum(1 for row in rejects if row.get("scope_ok")),
        "reject_success_rate": _rate(rejects, "scope_ok"),
        "structure_ok_rate": _rate(normal, "structure_ok"),
        "duration_ok_rate": _rate(normal, "duration_ok"),
        "shot_count_ok_rate": _rate(normal, "shot_count_ok"),
        "coverage_ok_rate": _rate(normal, "coverage_ok"),
        "dialogue_ok_rate": _rate(normal, "dialogue_ok"),
        "emotion_ok_rate": _rate(normal, "emotion_ok"),
        "avg_coverage_pct": _avg(normal, "coverage_pct"),
        "avg_duration_error_pct": _avg([row for row in normal if row.get("duration_error_pct") is not None],
                                       "duration_error_pct"),
        "avg_latency_ms": _avg(rows, "latency_ms"),
        "avg_latency_ms_model": _avg(model_rows, "latency_ms"),
        "total_tokens": sum(row.get("total_tokens", 0) for row in rows),
        "avg_tokens_model": _avg(model_rows, "total_tokens"),
        "avg_calls_model": _avg(model_rows, "calls"),
        "total_cost_cny": round(sum(row.get("cost_cny", 0.0) for row in rows), 6),
        "samples_with_repair": sum(1 for row in rows if row.get("repairs")),
        "duration_repaired": sum(1 for row in rows if row.get("duration_adjusted") == "repair"),
        "duration_rescaled": sum(1 for row in rows if row.get("duration_adjusted") == "rescale"),
        "precheck_rejected": sum(1 for row in rows if row.get("precheck")),
    }
    if human_scores:
        scored = [human_scores[row["sample_id"]] for row in rows if row["sample_id"] in human_scores]
        summary["human_scored"] = len(scored)
        if scored:
            summary["human_avg_fidelity"] = round(sum(s.get("fidelity", 0) for s in scored) / len(scored), 2)
            summary["human_avg_shootability"] = round(sum(s.get("shootability", 0) for s in scored) / len(scored), 2)
            summary["human_avg_dialogue"] = round(sum(s.get("dialogue", 0) for s in scored) / len(scored), 2)
            summary["human_avg_prompt"] = round(sum(s.get("prompt", 0) for s in scored) / len(scored), 2)
            summary["human_usable"] = sum(1 for s in scored if s.get("usable"))
            summary["human_usable_rate"] = round(sum(1 for s in scored if s.get("usable")) / len(scored) * 100, 1)
    return summary
