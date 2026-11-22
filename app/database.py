"""Small SQLite persistence layer for the single-user MVP."""

import sqlite3
from contextlib import contextmanager
from typing import Iterator

from app.config import settings


SCHEMA = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    story_text TEXT NOT NULL,
    art_style TEXT NOT NULL,
    voice TEXT NOT NULL,
    target_duration INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft',
    error_message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS storyboards (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL,
    scene_description TEXT NOT NULL,
    dialogue TEXT NOT NULL DEFAULT '',
    emotion TEXT NOT NULL DEFAULT '平静',
    duration REAL NOT NULL DEFAULT 3,
    image_prompt TEXT NOT NULL DEFAULT '',
    image_path TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(project_id, sequence)
);
CREATE INDEX IF NOT EXISTS idx_storyboards_project_sequence
ON storyboards(project_id, sequence);
CREATE TABLE IF NOT EXISTS generation_tasks (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    mode TEXT NOT NULL DEFAULT 'ai',
    status TEXT NOT NULL DEFAULT 'queued',
    stage TEXT NOT NULL DEFAULT 'queued',
    error_code TEXT NOT NULL DEFAULT '',
    error_message TEXT NOT NULL DEFAULT '',
    run_id TEXT NOT NULL DEFAULT '',
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    storyboard_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    started_at TEXT,
    finished_at TEXT,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_generation_tasks_project
ON generation_tasks(project_id, created_at);
CREATE INDEX IF NOT EXISTS idx_generation_tasks_status
ON generation_tasks(status, updated_at);
-- One project may have at most one queued/running task.  The partial unique
-- index is the last line of defence when two requests pass the application
-- check at the same time.
CREATE UNIQUE INDEX IF NOT EXISTS idx_generation_tasks_one_active
ON generation_tasks(project_id) WHERE status IN ('queued', 'running');
CREATE TABLE IF NOT EXISTS analysis_notes (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    run_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(project_id, run_id)
);
CREATE INDEX IF NOT EXISTS idx_analysis_notes_project
ON analysis_notes(project_id, updated_at);
"""


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    settings.database_path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(settings.database_path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def initialize_database() -> None:
    with connection() as db:
        db.executescript(SCHEMA)
