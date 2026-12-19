"""Project workflow endpoints."""

from fastapi import APIRouter, HTTPException, Response, status

from app import repository
from app.schemas import (CreateTaskRequest, GenerateStoryboardsRequest, ManualStoryboardsRequest,
                         ProjectCreate, ProjectDetail, ProjectSummary, Storyboard, StoryboardUpdate,
                         TaskOut)
from app.services import tasks as task_service
from app.services.storyboard import StoryboardGenerationError, demo_storyboards, generate_storyboards
from app.services.tasks import TaskServiceError


router = APIRouter(prefix="/api", tags=["漫剧项目"])


def _project_or_404(project_id: str) -> dict:
    project = repository.get_project(project_id)
    if not project:
        raise HTTPException(status_code=404, detail="作品不存在")
    return project


def _reject_active_task(project_id: str) -> None:
    """Edits made while a generation runs would be overwritten by its late result."""
    active = repository.get_active_task(project_id)
    if active:
        raise HTTPException(
            status_code=409,
            detail=f"生成任务正在进行（{active['id'][:8]}），请等待完成或先取消",
        )


@router.get("/projects", response_model=list[ProjectSummary])
def projects() -> list[dict]:
    return repository.list_projects()


@router.post("/projects", response_model=ProjectDetail, status_code=status.HTTP_201_CREATED)
def create_project(payload: ProjectCreate) -> dict:
    return repository.create_project(payload)


@router.get("/projects/{project_id}", response_model=ProjectDetail)
def project_detail(project_id: str) -> dict:
    return _project_or_404(project_id)


@router.delete("/projects/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: str) -> Response:
    from app.services.production import status as production_status
    _project_or_404(project_id)
    if production_status(project_id)['status'] == 'running':
        raise HTTPException(status_code=409, detail='制作过程中不能删除作品')
    if not repository.delete_project(project_id):
        raise HTTPException(status_code=404, detail="作品不存在")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/projects/{project_id}/storyboard-tasks", response_model=TaskOut,
             status_code=status.HTTP_202_ACCEPTED)
def create_storyboard_task(project_id: str, payload: CreateTaskRequest) -> dict:
    try:
        return task_service.submit_generation(project_id, payload.mode)
    except TaskServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/projects/{project_id}/tasks", response_model=list[TaskOut])
def project_tasks(project_id: str) -> list[dict]:
    try:
        return task_service.list_project_tasks(project_id)
    except TaskServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.get("/tasks/{task_id}", response_model=TaskOut)
def task_detail(task_id: str) -> dict:
    task = repository.get_task(task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.post("/tasks/{task_id}/cancel", response_model=TaskOut)
def cancel_task(task_id: str) -> dict:
    try:
        return task_service.cancel_task(task_id)
    except TaskServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.post("/tasks/{task_id}/retry", response_model=TaskOut,
             status_code=status.HTTP_202_ACCEPTED)
def retry_task(task_id: str) -> dict:
    try:
        return task_service.retry_task(task_id)
    except TaskServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc


@router.delete("/projects/{project_id}/storyboards", response_model=ProjectDetail)
def discard_storyboards(project_id: str) -> dict:
    project = _project_or_404(project_id)
    if project["status"] == "storyboard_confirmed":
        raise HTTPException(status_code=409, detail="分镜已经确认，不能放弃")
    _reject_active_task(project_id)
    repository.clear_storyboards(project_id)
    return _project_or_404(project_id)


@router.post("/projects/{project_id}/storyboards/generate", response_model=ProjectDetail)
def generate(project_id: str, payload: GenerateStoryboardsRequest) -> dict:
    project = _project_or_404(project_id)
    if project["status"] == "storyboard_confirmed":
        raise HTTPException(status_code=409, detail="分镜已经确认，不能整体覆盖")
    if repository.get_active_task(project_id):
        raise HTTPException(status_code=409, detail="已有生成任务正在进行，请等待或取消后再试")
    repository.set_project_status(project_id, "storyboard_generating")
    try:
        items = (demo_storyboards if payload.mode == "demo" else generate_storyboards)(
            project["story_text"], project["art_style"], project["target_duration"])
        return repository.replace_storyboards(project_id, items)
    except StoryboardGenerationError as exc:
        repository.set_project_status(project_id, "storyboard_failed", str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.put("/projects/{project_id}/storyboards/manual", response_model=ProjectDetail)
def manual_storyboards(project_id: str, payload: ManualStoryboardsRequest) -> dict:
    project = _project_or_404(project_id)
    if project["status"] == "storyboard_confirmed":
        raise HTTPException(status_code=409, detail="分镜已经确认，不能整体覆盖")
    _reject_active_task(project_id)
    return repository.replace_storyboards(project_id, payload.storyboards)


@router.patch("/storyboards/{storyboard_id}", response_model=Storyboard)
def edit_storyboard(storyboard_id: str, payload: StoryboardUpdate) -> dict:
    existing = repository.get_storyboard(storyboard_id)
    if not existing:
        raise HTTPException(status_code=404, detail="分镜不存在")
    project = _project_or_404(existing["project_id"])
    if project["status"] == "storyboard_confirmed":
        raise HTTPException(status_code=409, detail="已确认分镜不可再编辑")
    _reject_active_task(project["id"])
    return repository.update_storyboard(storyboard_id, payload)


@router.post("/projects/{project_id}/storyboards/confirm", response_model=ProjectDetail)
def confirm(project_id: str) -> dict:
    _project_or_404(project_id)
    _reject_active_task(project_id)
    project = repository.confirm_storyboards(project_id)
    if not project:
        raise HTTPException(status_code=409, detail="至少需要 3 个分镜才能确认")
    return project

@router.get("/projects/{project_id}/animatic", response_class=Response)
def animatic(project_id: str) -> Response:
    from app.services.animatic import render_animatic
    project = _project_or_404(project_id)
    if project["status"] != "storyboard_confirmed":
        raise HTTPException(status_code=409, detail="请先检查并确认分镜，再播放作品")
    return Response(render_animatic(project), media_type="text/html")
