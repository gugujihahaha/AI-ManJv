"""Repository functions keep SQL out of API handlers."""

import uuid
from datetime import UTC, datetime, timedelta

from app.database import connection
from app.schemas import ProjectCreate, StoryboardCreate, StoryboardUpdate


def _now() -> str:
    return datetime.now(UTC).isoformat()


def list_projects() -> list[dict]:
    with connection() as db:
        rows = db.execute("""SELECT p.*, COUNT(s.id) AS storyboard_count FROM projects p
            LEFT JOIN storyboards s ON s.project_id = p.id GROUP BY p.id ORDER BY p.updated_at DESC""").fetchall()
    return [dict(row) for row in rows]


def create_project(payload: ProjectCreate) -> dict:
    project_id, now = str(uuid.uuid4()), _now()
    with connection() as db:
        db.execute("""INSERT INTO projects
            (id,title,story_text,art_style,voice,target_duration,status,error_message,created_at,updated_at)
            VALUES (?,?,?,?,?,?,'draft','',?,?)""",
            (project_id, payload.title.strip(), payload.story_text, payload.art_style,
             payload.voice, payload.target_duration, now, now))
    return get_project(project_id)


def get_project(project_id: str) -> dict | None:
    with connection() as db:
        project = db.execute("""SELECT p.*, COUNT(s.id) AS storyboard_count FROM projects p
            LEFT JOIN storyboards s ON s.project_id=p.id WHERE p.id=? GROUP BY p.id""", (project_id,)).fetchone()
        if not project:
            return None
        rows = db.execute("SELECT * FROM storyboards WHERE project_id=? ORDER BY sequence", (project_id,)).fetchall()
    result = dict(project)
    result["storyboards"] = [dict(row) for row in rows]
    return result


def replace_storyboards(project_id: str, items: list[StoryboardCreate]) -> dict:
    now = _now()
    with connection() as db:
        db.execute("DELETE FROM storyboards WHERE project_id=?", (project_id,))
        db.executemany("""INSERT INTO storyboards
            (id,project_id,sequence,scene_description,dialogue,emotion,duration,image_prompt,status,created_at,updated_at)
            VALUES (?,?,?,?,?,?,?,?,'draft',?,?)""",
            [(str(uuid.uuid4()), project_id, i.sequence, i.scene_description, i.dialogue,
              i.emotion, i.duration, i.image_prompt, now, now) for i in items])
        db.execute("UPDATE projects SET status='storyboard_ready',error_message='',updated_at=? WHERE id=?", (now, project_id))
    return get_project(project_id)


def get_storyboard(storyboard_id: str) -> dict | None:
    with connection() as db:
        row = db.execute("SELECT * FROM storyboards WHERE id=?", (storyboard_id,)).fetchone()
    return dict(row) if row else None


def update_storyboard(storyboard_id: str, payload: StoryboardUpdate) -> dict | None:
    changes = payload.model_dump(exclude_none=True)
    if not changes:
        return get_storyboard(storyboard_id)
    changes["updated_at"] = _now()
    assignments = ", ".join(f"{key}=?" for key in changes)
    with connection() as db:
        cursor = db.execute(f"UPDATE storyboards SET {assignments} WHERE id=?", (*changes.values(), storyboard_id))
        if not cursor.rowcount:
            return None
    return get_storyboard(storyboard_id)


def set_project_status(project_id: str, status: str, error_message: str = "") -> None:
    with connection() as db:
        db.execute("UPDATE projects SET status=?,error_message=?,updated_at=? WHERE id=?",
                   (status, error_message, _now(), project_id))


def confirm_storyboards(project_id: str) -> dict | None:
    now = _now()
    with connection() as db:
        count = db.execute("SELECT COUNT(*) FROM storyboards WHERE project_id=?", (project_id,)).fetchone()[0]
        if count < 3:
            return None
        db.execute("UPDATE storyboards SET status='confirmed',updated_at=? WHERE project_id=?", (now, project_id))
        db.execute("UPDATE projects SET status='storyboard_confirmed',updated_at=? WHERE id=?", (now, project_id))
    return get_project(project_id)


def delete_project(project_id: str) -> bool:
    with connection() as db:
        cursor = db.execute("DELETE FROM projects WHERE id=?", (project_id,))
    return bool(cursor.rowcount)


def save_analysis_note(project_id: str, run_id: str, summary: str) -> dict:
    """Insert or update one note per (project_id, run_id).

    The unique key makes a repeated call with the same run_id idempotent, so a
    retried tool call cannot create duplicate notes for one analysis run.
    """
    note_id = str(uuid.uuid4())
    now = _now()
    with connection() as db:
        db.execute("""INSERT INTO analysis_notes
            (id,project_id,run_id,summary,created_at,updated_at)
            VALUES (?,?,?,?,?,?)
            ON CONFLICT(project_id,run_id) DO UPDATE SET
            summary=excluded.summary, updated_at=excluded.updated_at""",
            (note_id, project_id, run_id, summary.strip(), now, now))
        row = db.execute("""SELECT * FROM analysis_notes
            WHERE project_id=? AND run_id=?""", (project_id, run_id)).fetchone()
    return dict(row)


def list_analysis_notes(project_id: str) -> list[dict]:
    with connection() as db:
        rows = db.execute("""SELECT * FROM analysis_notes
            WHERE project_id=? ORDER BY updated_at DESC""", (project_id,)).fetchall()
    return [dict(row) for row in rows]


def count_analysis_notes(project_id: str) -> int:
    with connection() as db:
        return db.execute("SELECT COUNT(*) FROM analysis_notes WHERE project_id=?",
                          (project_id,)).fetchone()[0]


# ==================== 实验8：生成任务 ====================

TERMINAL_TASK_STATUSES = ("succeeded", "failed", "cancelled")


def create_task(project_id: str, mode: str) -> dict:
    task_id, now = str(uuid.uuid4()), _now()
    with connection() as db:
        db.execute("""INSERT INTO generation_tasks
            (id,project_id,mode,status,stage,created_at,updated_at)
            VALUES (?,?,?,'queued','queued',?,?)""", (task_id, project_id, mode, now, now))
    return get_task(task_id)


def get_task(task_id: str) -> dict | None:
    with connection() as db:
        row = db.execute("SELECT * FROM generation_tasks WHERE id=?", (task_id,)).fetchone()
    return dict(row) if row else None


def get_active_task(project_id: str) -> dict | None:
    with connection() as db:
        row = db.execute("""SELECT * FROM generation_tasks
            WHERE project_id=? AND status IN ('queued','running')
            ORDER BY created_at DESC LIMIT 1""", (project_id,)).fetchone()
    return dict(row) if row else None


def list_tasks(project_id: str, limit: int = 20) -> list[dict]:
    with connection() as db:
        rows = db.execute("""SELECT * FROM generation_tasks
            WHERE project_id=? ORDER BY created_at DESC LIMIT ?""", (project_id, limit)).fetchall()
    return [dict(row) for row in rows]


def mark_task_running(task_id: str) -> bool:
    now = _now()
    with connection() as db:
        cursor = db.execute("""UPDATE generation_tasks
            SET status='running',stage='generating',started_at=COALESCE(started_at,?),updated_at=?
            WHERE id=? AND status='queued' AND cancel_requested=0""", (now, now, task_id))
    return bool(cursor.rowcount)


def set_task_stage(task_id: str, stage: str) -> None:
    with connection() as db:
        db.execute("UPDATE generation_tasks SET stage=?,updated_at=? WHERE id=?",
                   (stage, _now(), task_id))


def request_task_cancel(task_id: str) -> dict | None:
    now = _now()
    with connection() as db:
        row = db.execute("SELECT status FROM generation_tasks WHERE id=?", (task_id,)).fetchone()
        if not row:
            return None
        if row["status"] == "queued":
            db.execute("""UPDATE generation_tasks
                SET status='cancelled',stage='cancelled',cancel_requested=1,
                    error_code='USER_CANCELLED',error_message='用户取消了排队中的任务',
                    finished_at=?,updated_at=? WHERE id=? AND status='queued'""",
                (now, now, task_id))
        elif row["status"] == "running":
            db.execute("""UPDATE generation_tasks
                SET cancel_requested=1,stage='cancelling',updated_at=? WHERE id=?""",
                (now, task_id))
    return get_task(task_id)


def finish_task(task_id: str, status: str, stage: str, *, error_code: str = "",
                error_message: str = "", run_id: str = "", storyboard_count: int = 0) -> dict | None:
    now = _now()
    with connection() as db:
        db.execute("""UPDATE generation_tasks
            SET status=?,stage=?,error_code=?,error_message=?,run_id=?,storyboard_count=?,
                finished_at=?,updated_at=? WHERE id=?""",
            (status, stage, error_code, error_message, run_id, storyboard_count, now, now, task_id))
    return get_task(task_id)


def mark_interrupted_tasks() -> int:
    now = _now()
    with connection() as db:
        cursor = db.execute("""UPDATE generation_tasks
            SET status='failed',stage='failed',error_code='SERVER_RESTART',
                error_message='服务重启，任务已中断，请重新生成',finished_at=?,updated_at=?
            WHERE status IN ('queued','running')""", (now, now))
    return int(cursor.rowcount)


def cleanup_tasks(days: int = 30) -> int:
    cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
    with connection() as db:
        cursor = db.execute("""DELETE FROM generation_tasks
            WHERE status IN ('succeeded','failed','cancelled')
              AND COALESCE(finished_at, updated_at) < ?""", (cutoff,))
    return int(cursor.rowcount)


def clear_storyboards(project_id: str) -> dict | None:
    now = _now()
    with connection() as db:
        db.execute("DELETE FROM storyboards WHERE project_id=?", (project_id,))
        db.execute("UPDATE projects SET status='draft',error_message='',updated_at=? WHERE id=?",
                   (now, project_id))
    return get_project(project_id)
