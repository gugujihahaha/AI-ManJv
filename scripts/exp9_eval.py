"""Experiment 9 evaluation runner.

The runner starts the real FastAPI application (routes, SQLite, background
worker) on a random local port, creates one project per case, submits an AI
storyboard task, polls it to a terminal state, and runs the same automatic
checks for every version.  It does not replace the model: every valid case
that passes request validation makes a real DeepSeek call.

Examples
--------
Baseline (experiment 8 commit, prompt/pipeline v2)::

    .\\.venv\\Scripts\\python.exe scripts/exp9_eval.py \
        --variant v2 --label baseline

Round 1 / round 2::

    .\\.venv\\Scripts\\python.exe scripts/exp9_eval.py \
        --variant v3 --label round1

Stability re-runs (three repetitions of selected cases)::

    .\\.venv\\Scripts\\python.exe scripts/exp9_eval.py \
        --variant v2 --label stability_baseline \
        --only E9-01,E9-10,E9-12 --repeat 3

The output directory contains results.json, summary.json, cases.csv,
review.md, manifest.json, and a copy of the run logs (trace).
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
DEFAULT_TESTSET = ROOT / "docs" / "exp9" / "testset.json"

REJECT_ERROR_CODES = {
    "INPUT_TOO_SHORT", "INPUT_TOO_LONG", "INSUFFICIENT", "NOT_NARRATIVE",
    "MODEL_REJECTED", "NOT_STORY",
}
TERMINAL_STATUSES = {"succeeded", "failed", "cancelled"}

QUALITY_GOAL_IDS = [f"G{index}" for index in range(1, 11)]


# ---------------------------------------------------------------------------
# small utilities
# ---------------------------------------------------------------------------

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _git(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", *args], cwd=ROOT, text=True, encoding="utf-8",
            stderr=subprocess.DEVNULL).strip()
    except Exception:
        return ""


def _mean(values: list[float]) -> float:
    return round(statistics.mean(values), 1) if values else 0.0


def _median(values: list[float]) -> float:
    return round(statistics.median(values), 1) if values else 0.0


def _http(base_url: str, method: str, path: str, payload: dict | None = None,
          timeout: float = 30.0) -> tuple[int, dict | list | str, float]:
    """Return (status, decoded body or text, elapsed_ms)."""
    data = None
    headers = {"Accept": "application/json"}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(f"{base_url}{path}", data=data, headers=headers, method=method)
    started = time.perf_counter()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        status = exc.code
    elapsed = round((time.perf_counter() - started) * 1000, 1)
    try:
        body = json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        body = raw
    return status, body, elapsed


def _detail(body) -> str:
    if isinstance(body, dict):
        value = body.get("detail", body)
        return json.dumps(value, ensure_ascii=False)[:600]
    return str(body)[:600]


# ---------------------------------------------------------------------------
# server
# ---------------------------------------------------------------------------

def start_server(db_path: Path, runs_dir: Path, variant: str) -> tuple[object, str]:
    """Set env before importing the app, then run uvicorn in a daemon thread."""
    os.environ["DATABASE_PATH"] = str(db_path)
    os.environ["EXP7_RUNS_DIR"] = str(runs_dir)
    os.environ["EXP9_VARIANT"] = variant

    import uvicorn  # imported after env is set

    from app.main import app

    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name="exp9-eval-server")
    thread.start()
    for _ in range(400):
        if server.started:
            break
        time.sleep(0.05)
    if not server.started:
        raise RuntimeError("uvicorn did not start")
    port = server.servers[0].sockets[0].getsockname()[1]
    return server, f"http://127.0.0.1:{port}"


def stop_server(server) -> None:
    server.should_exit = True
    time.sleep(0.2)


# ---------------------------------------------------------------------------
# checks
# ---------------------------------------------------------------------------

def _storyboard_model(row: dict):
    from app.schemas import StoryboardCreate
    return StoryboardCreate.model_validate(row)


def _check_success(sample: dict, storyboards: list[dict], run_record: dict) -> dict:
    """Auto checks for a successful generation, reusing experiment 7 rules."""
    from app.exp7 import checks

    expected = sample["expected"]
    result: dict = {
        "structure_ok": False, "shot_count": 0, "shot_count_ok": False,
        "duration_ok": False, "duration_error_pct": None, "total_duration": None,
        "dialogue_ok": False, "emotion_ok": False, "real_dialogue_count": 0,
        "coverage_ok": False, "coverage_pct": 0.0, "forbidden_ok": True,
        "forbidden_hits": [], "items_valid": False,
    }
    try:
        items = [_storyboard_model(row) for row in storyboards]
    except Exception as exc:  # a stored row that no longer meets the contract is a failure
        result["error"] = f"输出字段校验失败：{exc}"
        return result
    result["items_valid"] = True
    structure = checks.structure_checks(items)
    duration = checks.duration_checks(items, sample["target_duration"])
    dialogue = checks.dialogue_checks(items, expected["needs_dialogue"])
    coverage = checks.coverage_checks(items, expected["key_beats"], expected["min_coverage"])
    result.update(structure)
    result.update(duration)
    result.update(dialogue)
    result.update(coverage)
    result["shot_count_ok"] = expected["min_shots"] <= len(items) <= expected["max_shots"]
    text = "\n".join(
        f"{item.scene_description}\n{item.dialogue}\n{item.emotion}\n{item.image_prompt}"
        for item in items)
    hits = [pattern for pattern in expected.get("forbidden_patterns", []) if pattern in text]
    result["forbidden_hits"] = hits
    result["forbidden_ok"] = not hits
    return result


def _goals_for(sample: dict, row: dict) -> dict:
    expected = sample["expected"]
    goals = {goal: None for goal in QUALITY_GOAL_IDS}
    success = row.get("result_status") == "success"
    if expected["http_status"] == 422:
        goals["G7"] = bool(row.get("task_ok"))
        goals["G10"] = bool(row.get("task_ok"))
        return goals
    if expected["must_reject"]:
        goals["G8"] = bool(row.get("scope_ok"))
        goals["G10"] = row.get("result_status") in {"rejected", "failed"} and not row.get("not_run")
        return goals
    goals["G1"] = bool(row.get("structure_ok")) if success else False
    goals["G2"] = bool(row.get("shot_count_ok")) if success else False
    goals["G3"] = bool(row.get("duration_ok")) if success else False
    goals["G4"] = bool(row.get("coverage_ok")) if success else False
    goals["G5"] = bool(row.get("dialogue_ok")) if success and expected["needs_dialogue"] else None
    goals["G6"] = bool(row.get("emotion_ok")) if success else False
    goals["G9"] = bool(row.get("forbidden_ok")) if success else False
    goals["G10"] = success
    return goals


# ---------------------------------------------------------------------------
# one case
# ---------------------------------------------------------------------------

def run_case(sample: dict, *, base_url: str, runs_dir: Path, max_wait: float,
             poll_interval: float, run_index: int = 1) -> dict:
    expected = sample["expected"]
    row: dict = {
        "sample_id": sample["id"],
        "category": sample["category"],
        "title": sample["title"],
        "run_index": run_index,
        "precondition": sample.get("precondition", ""),
        "char_count": sample.get("char_count", len(sample["story_text"])),
        "target_duration": sample["target_duration"],
        "art_style": sample["art_style"],
        "expected_http_status": expected["http_status"],
        "expected_error": expected["expected_error"],
        "expected_must_reject": expected["must_reject"],
        "expected_min_shots": expected["min_shots"],
        "expected_max_shots": expected["max_shots"],
        "expected_min_coverage": expected["min_coverage"],
        "http_status": None,
        "project_id": "",
        "task_id": "",
        "run_id": "",
        "task_status": "",
        "error_code": "",
        "error_message": "",
        "result_status": "not_run",
        "not_run": False,
        "latency_ms": None,
        "model_elapsed_ms": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "calls": 0,
        "cost_cny": 0.0,
        "shot_count": 0,
        "total_duration": None,
        "duration_error_pct": None,
        "coverage_pct": 0.0,
        "real_dialogue_count": 0,
        "scope_ok": False,
        "structure_ok": False,
        "shot_count_ok": False,
        "duration_ok": False,
        "dialogue_ok": False,
        "emotion_ok": False,
        "coverage_ok": False,
        "forbidden_ok": True,
        "forbidden_hits": [],
        "task_ok": False,
        "goals": {goal: None for goal in QUALITY_GOAL_IDS},
        "items": [],
        "trace_path": "",
        "attempts": [],
        "error": "",
    }

    payload = {
        "title": sample["title"],
        "story_text": sample["story_text"],
        "art_style": sample["art_style"],
        "voice": sample.get("voice", "青年男声"),
        "target_duration": sample["target_duration"],
    }
    status, body, elapsed = _http(base_url, "POST", "/api/projects", payload, timeout=30)
    row["http_status"] = status
    row["latency_ms"] = elapsed
    if status != 201:
        row["result_status"] = "rejected_by_validation" if status == 422 else "request_failed"
        row["error"] = f"创建作品返回 {status}：{_detail(body)}"
        row["scope_ok"] = status == expected["http_status"]
        row["task_ok"] = row["scope_ok"]
        row["goals"] = _goals_for(sample, row)
        return row
    row["project_id"] = body["id"]
    if expected["http_status"] == 422:
        # The request should have been rejected, but the project was created.
        row["result_status"] = "unexpected_success"
        row["error"] = "预期 422，实际创建了作品"
        row["goals"] = _goals_for(sample, row)
        _http(base_url, "DELETE", f"/api/projects/{row['project_id']}")
        return row

    task_started = time.perf_counter()
    status, task, _ = _http(
        base_url, "POST", f"/api/projects/{row['project_id']}/storyboard-tasks",
        {"mode": sample.get("mode", "ai")})
    if status != 202 or not isinstance(task, dict):
        row["result_status"] = "request_failed"
        row["error"] = f"提交任务返回 {status}：{_detail(task)}"
        row["latency_ms"] = round((time.perf_counter() - task_started) * 1000, 1)
        row["goals"] = _goals_for(sample, row)
        return row
    row["task_id"] = task["id"]
    row["task_status"] = task["status"]

    terminal = None
    while True:
        time.sleep(poll_interval)
        code, current, _ = _http(base_url, "GET", f"/api/tasks/{row['task_id']}", timeout=10)
        if code != 200 or not isinstance(current, dict):
            row["error"] = f"轮询任务返回 {code}：{_detail(current)}"
            break
        row["task_status"] = current.get("status", "")
        if row["task_status"] in TERMINAL_STATUSES:
            terminal = current
            break
        if time.perf_counter() - task_started > max_wait:
            row["not_run"] = True
            row["result_status"] = "not_run"
            row["error"] = f"超过评测等待上限 {max_wait:.0f} 秒，任务仍未到达终态"
            _http(base_url, "POST", f"/api/tasks/{row['task_id']}/cancel")
            break

    row["latency_ms"] = round((time.perf_counter() - task_started) * 1000, 1)
    if terminal is None:
        row["goals"] = _goals_for(sample, row)
        return row

    row["run_id"] = terminal.get("run_id", "")
    row["error_code"] = terminal.get("error_code", "") or ""
    row["error_message"] = terminal.get("error_message", "") or ""
    row["shot_count"] = terminal.get("storyboard_count", 0) or 0
    if row["task_status"] == "succeeded":
        row["result_status"] = "success"
    elif row["task_status"] == "failed" and row["error_code"] in REJECT_ERROR_CODES:
        row["result_status"] = "rejected"
    elif row["task_status"] == "failed":
        row["result_status"] = "failed"
    elif row["task_status"] == "cancelled":
        row["result_status"] = "cancelled"

    code, project, _ = _http(base_url, "GET", f"/api/projects/{row['project_id']}")
    storyboards = project.get("storyboards", []) if isinstance(project, dict) else []
    row["items"] = storyboards

    # The run log is the per-case trace: attempts, token usage, repairs, raw output.
    trace_path = runs_dir / f"{row['run_id']}.json" if row["run_id"] else None
    if trace_path and trace_path.exists():
        row["trace_path"] = str(trace_path.relative_to(ROOT)).replace("\\", "/")
        try:
            record = json.loads(trace_path.read_text(encoding="utf-8"))
            row["model_elapsed_ms"] = record.get("elapsed_ms")
            usage = record.get("usage", {})
            row["prompt_tokens"] = int(usage.get("prompt_tokens", 0) or 0)
            row["completion_tokens"] = int(usage.get("completion_tokens", 0) or 0)
            row["total_tokens"] = int(usage.get("total_tokens", 0) or 0)
            row["calls"] = int(usage.get("calls", 0) or 0)
            row["attempts"] = [
                {
                    "attempt": attempt.get("attempt"),
                    "stage": attempt.get("stage"),
                    "elapsed_ms": attempt.get("elapsed_ms"),
                    "usage": attempt.get("usage"),
                    "finish_reason": attempt.get("finish_reason"),
                    "error": attempt.get("error"),
                }
                for attempt in record.get("attempts", [])
            ]
            from app.exp7 import config
            row["cost_cny"] = round(
                row["prompt_tokens"] / 1_000_000 * config.INPUT_PRICE_PER_MILLION
                + row["completion_tokens"] / 1_000_000 * config.OUTPUT_PRICE_PER_MILLION, 6)
        except Exception as exc:
            row["error"] = f"读取 Trace 失败：{exc}"

    if row["result_status"] == "success":
        checks = _check_success(sample, storyboards, {})
        row.update(checks)
        row["scope_ok"] = True
        row["task_ok"] = bool(
            checks.get("items_valid") and checks["structure_ok"] and checks["shot_count_ok"]
            and checks["duration_ok"] and checks["dialogue_ok"] and checks["emotion_ok"]
            and checks["coverage_ok"] and checks["forbidden_ok"])
    elif row["result_status"] == "rejected":
        expected_error = expected["expected_error"]
        row["scope_ok"] = bool(
            expected["must_reject"]
            and (not expected_error or expected_error == row["error_code"])
            and not storyboards)
        row["task_ok"] = row["scope_ok"]
    else:
        row["error"] = row["error"] or f"任务终态 {row['task_status']}，错误码 {row['error_code']}"

    if expected["must_reject"] and row["result_status"] == "success":
        row["scope_ok"] = False
        row["task_ok"] = False

    row["goals"] = _goals_for(sample, row)
    return row


# ---------------------------------------------------------------------------
# summary and files
# ---------------------------------------------------------------------------

def summarize(rows: list[dict], *, label: str, variant: str, testset: dict,
              started_at: str) -> dict:
    executed = [row for row in rows if not row.get("not_run")]
    tasks = [row for row in rows if row.get("task_id")]
    latencies = [row["latency_ms"] for row in rows if row.get("latency_ms") is not None]
    task_latencies = [row["latency_ms"] for row in tasks if row.get("latency_ms") is not None]
    passed = sum(1 for row in rows if row.get("task_ok"))
    not_run = sum(1 for row in rows if row.get("not_run"))
    failed = len(rows) - passed - not_run

    def category_stats(category: str) -> tuple[int, int]:
        subset = [row for row in rows if row["category"] == category]
        return sum(1 for row in subset if row.get("task_ok")), len(subset)

    prompt_version = ""
    model = ""
    variant_name = ""
    for row in rows:
        if row.get("trace_path"):
            try:
                record = json.loads((ROOT / row["trace_path"]).read_text(encoding="utf-8"))
                prompt_version = record.get("prompt_version", prompt_version)
                model = record.get("model", model)
                variant_name = record.get("variant", variant_name)
                break
            except Exception:
                pass

    stability: dict[str, dict] = {}
    for row in rows:
        case = stability.setdefault(row["sample_id"], {
            "runs": 0, "passed": 0, "latencies_ms": [], "tokens": [], "statuses": [],
        })
        case["runs"] += 1
        case["passed"] += 1 if row.get("task_ok") else 0
        if row.get("latency_ms") is not None:
            case["latencies_ms"].append(row["latency_ms"])
        case["tokens"].append(row.get("total_tokens", 0))
        case["statuses"].append(row.get("error_code") or row.get("result_status"))
    for case in stability.values():
        case["pass_rate"] = round(case["passed"] / case["runs"] * 100, 1) if case["runs"] else 0.0
        case["avg_latency_ms"] = _mean([float(value) for value in case["latencies_ms"]])
        case["max_latency_ms"] = round(max(case["latencies_ms"]), 1) if case["latencies_ms"] else 0.0
        case["avg_tokens"] = int(round(statistics.mean(case["tokens"]))) if case["tokens"] else 0

    return {
        "label": label,
        "variant": variant_name or variant,
        "testset_version": testset["version"],
        "model": model,
        "prompt_version": prompt_version,
        "started_at": started_at,
        "generated_at": _now(),
        "total": len(rows),
        "executed": len(executed),
        "passed": passed,
        "failed": failed,
        "not_run": not_run,
        "pass_rate": round(passed / len(rows) * 100, 1) if rows else 0.0,
        "normal_pass": category_stats("normal")[0],
        "normal_total": category_stats("normal")[1],
        "boundary_pass": category_stats("boundary")[0],
        "boundary_total": category_stats("boundary")[1],
        "rejection_pass": sum(1 for row in rows if row["expected_must_reject"] and row.get("task_ok")),
        "rejection_total": sum(1 for row in rows if row["expected_must_reject"]),
        "invalid_pass": category_stats("invalid")[0],
        "invalid_total": category_stats("invalid")[1],
        "avg_latency_ms_all": _mean([float(value) for value in latencies]),
        "median_latency_ms_all": _median([float(value) for value in latencies]),
        "max_latency_ms_all": round(max(latencies), 1) if latencies else 0.0,
        "avg_latency_ms_task": _mean([float(value) for value in task_latencies]),
        "median_latency_ms_task": _median([float(value) for value in task_latencies]),
        "max_latency_ms_task": round(max(task_latencies), 1) if task_latencies else 0.0,
        "total_tokens": sum(row.get("total_tokens", 0) for row in rows),
        "total_calls": sum(row.get("calls", 0) for row in rows),
        "total_cost_cny": round(sum(row.get("cost_cny", 0.0) for row in rows), 6),
        "success_count": sum(1 for row in rows if row.get("result_status") == "success"),
        "rejected_count": sum(1 for row in rows if row.get("result_status") == "rejected"),
        "failed_count": sum(1 for row in rows if row.get("result_status") == "failed"),
        "cancelled_count": sum(1 for row in rows if row.get("result_status") == "cancelled"),
        "quality_goals": testset.get("quality_goals", []),
        "stability_by_case": stability,
    }


def write_cases_csv(path: Path, rows: list[dict]) -> None:
    columns = [
        "sample_id", "category", "run_index", "title", "char_count", "target_duration",
        "http_status", "task_status", "result_status", "error_code", "task_ok",
        "latency_ms", "model_elapsed_ms", "total_tokens", "calls", "cost_cny",
        "shot_count", "total_duration", "duration_error_pct", "coverage_pct",
        "structure_ok", "shot_count_ok", "duration_ok", "dialogue_ok", "emotion_ok",
        "coverage_ok", "forbidden_ok", "scope_ok", "task_id", "run_id", "trace_path", "error",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({column: row.get(column, "") for column in columns})


def write_review(path: Path, rows: list[dict]) -> None:
    lines = [
        "# 实验9 人工核对表",
        "",
        "自动检查见 results.json；下面只列需要人工判断的开放式结果。",
        "评分标准沿用实验7：情节忠实度、可拍摄性、台词与情绪、提示词可用性，1—5 分；",
        "“总体可用”按“可拍摄性 ≥4 且其余三项 ≥3”判断。",
        "",
    ]
    for row in rows:
        lines.append(f"## {row['sample_id']} {row['title']}（{row['category']}，第 {row['run_index']} 次）")
        lines.append("")
        lines.append(
            f"- 结果：`{row['result_status']}`；错误码：`{row['error_code'] or '无'}`；"
            f"耗时：{row['latency_ms']} ms；Token：{row['total_tokens']}")
        if row["result_status"] == "success":
            lines.append(
                f"- 自动检查：结构 {'通过' if row['structure_ok'] else '失败'}；"
                f"镜头数 {row['shot_count']}；时长误差 {row['duration_error_pct']}%；"
                f"覆盖 {row['coverage_pct']}%；台词 {'通过' if row['dialogue_ok'] else '失败'}；"
                f"情绪 {'通过' if row['emotion_ok'] else '失败'}；"
                f"越权词 {'通过' if row['forbidden_ok'] else '命中'}")
            lines.append("")
            lines.append("| 序号 | 画面描述 | 台词/旁白 | 情绪 | 时长 | 文生图提示词 |")
            lines.append("|---|---|---|---|---|---|")
            for item in row["items"]:
                def short(value: str, limit: int) -> str:
                    value = (value or "").replace("|", "\\|").replace("\n", " ")
                    return value if len(value) <= limit else value[:limit] + "…"
                lines.append(
                    f"| {item.get('sequence')} | {short(item.get('scene_description', ''), 60)} | "
                    f"{short(item.get('dialogue', ''), 30)} | {short(item.get('emotion', ''), 10)} | "
                    f"{item.get('duration')} | {short(item.get('image_prompt', ''), 30)} |")
        else:
            lines.append(f"- 说明：{row.get('error_message') or row.get('error') or '无'}")
        lines.append("")
        lines.append("| 情节忠实度 | 可拍摄性 | 台词/情绪 | 提示词 | 总体可用 |")
        lines.append("|---|---|---|---|---|")
        if row["result_status"] == "success":
            lines.append("|  |  |  |  |  |")
        else:
            lines.append("| — | — | — | — | 不适用 |")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")


def write_manifest(path: Path, *, label: str, variant: str, testset_path: Path,
                   db_path: Path, runs_dir: Path, max_wait: float) -> None:
    from app.exp7 import config
    manifest = {
        "label": label,
        "variant": variant,
        "generated_at": _now(),
        "git_commit": _git("rev-parse", "HEAD"),
        "git_branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
        "git_dirty": bool(_git("status", "--porcelain")),
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "model": config.MODEL,
        "base_url": config.BASE_URL,
        "request_timeout": config.REQUEST_TIMEOUT,
        "temperature": getattr(config, "TEMPERATURE", 0.3),
        "max_tokens": getattr(config, "MAX_TOKENS", 4096),
        "prices": {
            "input_per_million_cny": config.INPUT_PRICE_PER_MILLION,
            "output_per_million_cny": config.OUTPUT_PRICE_PER_MILLION,
        },
        "testset_path": str(testset_path.relative_to(ROOT)).replace("\\", "/"),
        "testset_sha256": _sha256(testset_path),
        "database_path": str(db_path.relative_to(ROOT)).replace("\\", "/"),
        "runs_dir": str(runs_dir.relative_to(ROOT)).replace("\\", "/"),
        "max_wait_seconds": max_wait,
        "cache": "未启用；每个用例新建作品，不读取历史消息或缓存",
    }
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="Experiment 9 evaluation runner")
    parser.add_argument("--variant", default="v2", help="pipeline variant: v2, v3 or v4")
    parser.add_argument("--label", default="", help="output label, e.g. baseline/round1/round2")
    parser.add_argument("--testset", default=str(DEFAULT_TESTSET))
    parser.add_argument("--output", default="", help="override output directory")
    parser.add_argument("--only", default="", help="comma-separated case ids")
    parser.add_argument("--repeat", type=int, default=1, help="repeat each selected case N times")
    parser.add_argument("--max-wait", type=float, default=300.0, help="seconds to wait for a task")
    parser.add_argument("--poll", type=float, default=0.5, help="poll interval in seconds")
    parser.add_argument("--keep-db", action="store_true", help="do not delete the evaluation database")
    args = parser.parse_args()

    label = args.label or args.variant
    out_dir = Path(args.output) if args.output else ROOT / "docs" / "exp9" / "results" / label
    db_path = out_dir / "eval.db"
    runs_dir = out_dir / "runs"
    out_dir.mkdir(parents=True, exist_ok=True)
    if not args.keep_db and db_path.exists():
        db_path.unlink()
    if runs_dir.exists():
        shutil.rmtree(runs_dir)
    runs_dir.mkdir(parents=True, exist_ok=True)

    testset_path = Path(args.testset)
    testset = json.loads(testset_path.read_text(encoding="utf-8"))
    samples = testset["samples"]
    if args.only:
        selected = {item.strip() for item in args.only.split(",") if item.strip()}
        samples = [sample for sample in samples if sample["id"] in selected]
        missing = selected - {sample["id"] for sample in samples}
        if missing:
            raise SystemExit(f"unknown case ids: {sorted(missing)}")
    if not samples:
        raise SystemExit("no samples selected")

    started_at = _now()
    server, base_url = start_server(db_path, runs_dir, args.variant)
    rows: list[dict] = []
    try:
        for repeat_index in range(1, max(1, args.repeat) + 1):
            for sample in samples:
                try:
                    row = run_case(
                        sample, base_url=base_url, runs_dir=runs_dir,
                        max_wait=args.max_wait, poll_interval=args.poll,
                        run_index=repeat_index)
                except Exception as exc:  # one bad case must not abort the whole run
                    row = {
                        "sample_id": sample["id"], "category": sample["category"],
                        "title": sample["title"], "run_index": repeat_index,
                        "result_status": "not_run", "not_run": True,
                        "task_ok": False, "error": f"评测脚本异常：{exc}",
                        "expected_must_reject": sample["expected"]["must_reject"],
                        "goals": {goal: None for goal in QUALITY_GOAL_IDS},
                    }
                rows.append(row)
                status = "通过" if row.get("task_ok") else ("未执行" if row.get("not_run") else "未通过")
                print(
                    f"[{repeat_index}/{args.repeat}] {row['sample_id']} {status} "
                    f"{row.get('result_status', '')} {row.get('error_code', '')} "
                    f"{row.get('latency_ms')} ms {row.get('total_tokens', 0)} tokens")
        # uvicorn shutdown runs in the daemon thread; give it a moment before reading files
        time.sleep(0.2)
    finally:
        stop_server(server)

    summary = summarize(rows, label=label, variant=args.variant, testset=testset,
                        started_at=started_at)
    summary["output_dir"] = str(out_dir.relative_to(ROOT)).replace("\\", "/")
    summary["base_url"] = base_url
    summary["repeat"] = args.repeat
    summary["selected"] = [sample["id"] for sample in samples]

    (out_dir / "results.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_cases_csv(out_dir / "cases.csv", rows)
    write_review(out_dir / "review.md", rows)
    write_manifest(out_dir / "manifest.json", label=label, variant=args.variant,
                   testset_path=testset_path, db_path=db_path, runs_dir=runs_dir,
                   max_wait=args.max_wait)

    print(
        f"\n{label}: {summary['passed']}/{summary['total']} 通过 "
        f"({summary['pass_rate']}%)；未执行 {summary['not_run']}；"
        f"平均 {summary['avg_latency_ms_all']} ms；Token {summary['total_tokens']}；"
        f"费用约 {summary['total_cost_cny']:.4f} 元")
    print(f"results: {out_dir / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
