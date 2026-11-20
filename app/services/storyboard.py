"""Storyboard generation adapter for the main web application.

Experiment 7's v2 pipeline is now the single implementation.  The web layer keeps
its original exception contract, so ``POST /api/projects/{id}/storyboards/generate``
still turns a generation failure into HTTP 502 instead of a 500.
"""

from __future__ import annotations

from app.config import settings
from app.exp7 import baseline, pipeline
from app.schemas import StoryboardCreate


class StoryboardGenerationError(RuntimeError):
    pass


def _extract_json(text: str):
    try:
        return pipeline.extract_json(text)
    except pipeline.PipelineError as exc:
        raise StoryboardGenerationError(str(exc)) from exc


def _validate(items) -> list[StoryboardCreate]:
    try:
        return pipeline.validate_items(items)
    except pipeline.PipelineError as exc:
        raise StoryboardGenerationError(str(exc)) from exc


def demo_storyboards(story_text: str, art_style: str, target_duration: int) -> list[StoryboardCreate]:
    """Deterministic offline path shared with the experiment baseline."""
    try:
        return baseline.demo_storyboards(story_text, art_style, target_duration)
    except RuntimeError as exc:
        raise StoryboardGenerationError(str(exc)) from exc


def generate_storyboards(story_text: str, art_style: str, target_duration: int) -> list[StoryboardCreate]:
    """Run the v2 chain and keep only a privacy-safe preview in the web log."""
    try:
        result = pipeline.generate(
            story_text, art_style, target_duration,
            log_dir=settings.exp7_runs_dir, store_story=False, variant="v2",
        )
    except Exception as exc:  # the API boundary must not leak a 500
        raise StoryboardGenerationError(f"分镜生成失败：{exc}") from exc
    if result.status != "success":
        raise StoryboardGenerationError(result.message or result.error_type or "分镜生成失败")
    return result.items
