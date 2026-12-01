"""Experiment 8: persistent storyboard-generation tasks.

The web layer creates a task and polls it.  The model call runs in a daemon
worker thread, so the HTTP request returns immediately and the page can show a
truthful "processing" state without inventing a percentage.  Task rows live in
SQLite: a refresh can re-attach to the active task, and a server restart marks
unfinished tasks as interrupted instead of leaving the page stuck.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import threading

from app import repository
from app.config import settings
from app.exp7 import baseline, config as exp7_config, pipeline
from app.exp7.result import GenerationResult, new_run_id

logger = logging.getLogger("manjv.tasks")

# Two workers are enough for this single-user application; the semaphore also
# bounds the number of concurrent model calls when two projects are interleaved.
_TASK_SLOTS = threading.BoundedSemaphore(2)
_SUBMIT_LOCK = threading.Lock()
_ACTIVE_STATUSES = ("queued", "running")
_RETRYABLE_STATUSES = ("failed", "cancelled")


class TaskServiceError(RuntimeError):
    def __init__(self, message: str, code: str = "TASK_ERROR", status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def submit_generation(project_id: str, mode: str = "ai") -> dict:
    """Create a queued task and start its worker.  Duplicate submissions are rejected."""
    project = repository.get_project(project_id)
    if not project:
        raise TaskServiceError("作品不存在", "PROJECT_NOT_FOUND", 404)
    if project["status"] == "storyboard_confirmed":
        raise TaskServiceError("分镜已经确认，不能整体覆盖", "PROJECT_LOCKED", 409)
    # The in-process lock closes the check-then-insert race; the partial unique
    # index in SQLite closes it again if a second process ever shares the file.
    with _SUBMIT_LOCK:
        active = repository.get_active_task(project_id)
        if active:
            raise TaskServiceError(
                f"已有生成任务正在进行（{active['id'][:8]}），请等待或取消后再试",
                "TASK_CONFLICT", 409,
            )
        try:
            task = repository.create_task(project_id, mode)
        except sqlite3.IntegrityError as exc:
            active = repository.get_active_task(project_id)
            shown = active["id"][:8] if active else "未知"
            raise TaskServiceError(
                f"已有生成任务正在进行（{shown}），请等待或取消后再试",
                "TASK_CONFLICT", 409,
            ) from exc
    thread = threading.Thread(
        target=_run_task, args=(task["id"],), daemon=True,
        name=f"exp8-task-{task['id'][:8]}",
    )
    thread.start()
    return task


def cancel_task(task_id: str) -> dict:
    task = repository.get_task(task_id)
    if not task:
        raise TaskServiceError("任务不存在", "TASK_NOT_FOUND", 404)
    if task["status"] not in _ACTIVE_STATUSES:
        return task
    return repository.request_task_cancel(task_id) or task


def retry_task(task_id: str) -> dict:
    task = repository.get_task(task_id)
    if not task:
        raise TaskServiceError("任务不存在", "TASK_NOT_FOUND", 404)
    if task["status"] not in _RETRYABLE_STATUSES:
        raise TaskServiceError("只有失败或已取消的任务可以重试", "TASK_NOT_RETRYABLE", 409)
    return submit_generation(task["project_id"], task["mode"])


def list_project_tasks(project_id: str) -> list[dict]:
    if not repository.get_project(project_id):
        raise TaskServiceError("作品不存在", "PROJECT_NOT_FOUND", 404)
    return repository.list_tasks(project_id)


def startup_recovery() -> tuple[int, int]:
    """Mark tasks left by the previous process and remove old terminal rows."""
    interrupted = repository.mark_interrupted_tasks()
    removed = repository.cleanup_tasks(30)
    if interrupted or removed:
        logger.info("任务恢复：中断 %d 个，清理 %d 个过期记录", interrupted, removed)
    return interrupted, removed


def _generate(project: dict, task: dict) -> GenerationResult:
    if task["mode"] == "demo":
        try:
            items = baseline.demo_storyboards(
                project["story_text"], project["art_style"], project["target_duration"])
        except RuntimeError as exc:
            return GenerationResult(
                status="failed", error_type="DEMO_ERROR", message=str(exc),
                run_id=new_run_id(),
            )
        return GenerationResult(status="success", items=items, run_id=new_run_id())
    variant = os.getenv("EXP9_VARIANT", exp7_config.DEFAULT_VARIANT)
    return pipeline.generate(
        project["story_text"], project["art_style"], project["target_duration"],
        sample_id=task["id"][:8], log_dir=settings.exp7_runs_dir,
        store_story=False, variant=variant,
    )


def _run_task(task_id: str) -> None:
    """Worker body: cooperative cancellation, late-result discard, one DB write."""
    with _TASK_SLOTS:
        task = repository.get_task(task_id)
        if not task:
            return
        if task["cancel_requested"] or task["status"] != "queued":
            repository.finish_task(
                task_id, "cancelled", "cancelled", error_code="USER_CANCELLED",
                error_message="任务在开始前已被取消")
            return
        if not repository.mark_task_running(task_id):
            return

        project = repository.get_project(task["project_id"])
        if not project:
            repository.finish_task(
                task_id, "failed", "failed", error_code="PROJECT_NOT_FOUND",
                error_message="作品已被删除")
            return

        try:
            result = _generate(project, task)

            # The user may have cancelled while the model call was in flight.
            # The HTTP request cannot be aborted here, so the late result is
            # discarded instead of being written to the project.
            current = repository.get_task(task_id) or {}
            if current.get("cancel_requested") or current.get("status") == "cancelled":
                repository.finish_task(
                    task_id, "cancelled", "cancelled", error_code="USER_CANCELLED",
                    error_message="用户取消，模型返回的迟到结果未写入",
                    run_id=result.run_id)
                return

            if result.status != "success":
                repository.finish_task(
                    task_id, "failed", "failed",
                    error_code=result.error_type or "GENERATION_FAILED",
                    error_message=result.message or "分镜生成失败",
                    run_id=result.run_id)
                return

            if not result.items:
                repository.finish_task(
                    task_id, "failed", "failed", error_code="EMPTY_RESULT",
                    error_message="模型没有返回分镜", run_id=result.run_id)
                return

            repository.set_task_stage(task_id, "saving")
            repository.replace_storyboards(project["id"], result.items)
            repository.finish_task(
                task_id, "succeeded", "done", run_id=result.run_id,
                storyboard_count=len(result.items))
        except Exception as exc:  # the task boundary must never kill the worker silently
            logger.exception("生成任务失败：%s", task_id)
            repository.finish_task(
                task_id, "failed", "failed", error_code="INTERNAL_ERROR",
                error_message=f"任务执行失败：{exc}")
