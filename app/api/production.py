"""Media production API."""
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from app import repository
from app.services import production

router=APIRouter(prefix='/api',tags=['成片制作'])
class ProductionRequest(BaseModel):
    shot_id: str | None = None
    muted: bool = False
    bgm: bool = False

def project(pid):
    value=repository.get_project(pid)
    if not value: raise HTTPException(404,'作品不存在')
    return value

@router.get('/projects/{pid}/production')
def get_status(pid: str):
    project(pid)
    return production.status(pid)

@router.post('/projects/{pid}/production')
def produce(pid: str, body: ProductionRequest):
    try: return production.start(project(pid),**body.model_dump())
    except ValueError as exc: raise HTTPException(409,str(exc)) from exc

@router.put('/projects/{pid}/media/{sid}')
async def upload(pid: str,sid: str,request: Request):
    value=project(pid); data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>12*1024*1024: raise HTTPException(413,'图片不得超过 12 MB')
    try: return production.upload(value,sid,bytes(data))
    except (ValueError,OSError) as exc: raise HTTPException(400,str(exc)) from exc

@router.get('/projects/{pid}/media/{name}')
def media(pid: str,name: str):
    project(pid)
    from pathlib import Path
    if Path(name).name!=name or '/' in name or '\\' in name: raise HTTPException(404)
    manifest=production.status(pid)
    allowed={r[k] for r in manifest['shots'].values() for k in ('image','audio','motion') if k in r}
    if manifest['status']=='succeeded': allowed.update({'movie.mp4','editable.zip','subtitles.srt','timeline.json','jianying.zip'})
    path=production.folder(pid)/name
    if name not in allowed or not path.is_file(): raise HTTPException(404,'素材尚未就绪')
    return FileResponse(path,filename=name if path.suffix in {'.zip','.json','.srt'} else None)


@router.put('/projects/{pid}/motion/{sid}')
async def motion_upload(pid: str,sid: str,request: Request):
    value=project(pid); data=bytearray()
    async for chunk in request.stream():
        data.extend(chunk)
        if len(data)>80*1024*1024: raise HTTPException(413,'视频不得超过80MB')
    try: return production.upload_motion(value,sid,bytes(data))
    except (ValueError,RuntimeError,OSError) as exc: raise HTTPException(400,str(exc)) from exc

class HappyWanRequest(BaseModel):
    accept_estimated_cost: bool = False

@router.post('/projects/{pid}/happywan/{sid}')
def happywan_submit(pid: str,sid: str,body: HappyWanRequest):
    from app.services import happywan
    value=project(pid)
    if value['status']!='storyboard_confirmed': raise HTTPException(409,'请先确认分镜')
    if not body.accept_estimated_cost: raise HTTPException(400,'需明确接受单镜480P/5秒预计输出费用1.5元，实际以供应商账单为准')
    with production._LOCK:
        data=production.status(pid)
        if data['status']=='running': raise HTTPException(409,'正在制作')
        shot=next((s for s in value['storyboards'] if s['id']==sid),None)
        row=data['shots'].get(sid,{})
        if not shot or not row.get('image'): raise HTTPException(409,'请先生成或上传该镜头参考图')
        if row.get('happywan',{}).get('status') not in (None,'FAILED','CANCELED'):
            raise HTTPException(409,'已有视频任务，请先查询；避免重复计费')
        row['happywan']={'status':'SUBMITTING'}; data['shots'][sid]=row; production.save(pid,data)
        try:
            row['happywan']=happywan.submit(value,shot,production.folder(pid)/row['image'])
        except (ValueError,RuntimeError) as exc:
            row['happywan']={'status':'SUBMISSION_UNKNOWN'}; production.save(pid,data)
            raise HTTPException(502,str(exc)) from exc
        production.save(pid,data)
        return row['happywan']

@router.get('/projects/{pid}/happywan/{sid}')
def happywan_query(pid: str,sid: str):
    from app.services import happywan
    project(pid)
    with production._LOCK:
        data=production.status(pid); row=data['shots'].get(sid,{})
        task=row.get('happywan',{}).get('task_id')
        if not task: raise HTTPException(409,'没有可查询任务；若提交超时请在供应商控制台确认')
        try: result=happywan.query(task)
        except (ValueError,RuntimeError) as exc: raise HTTPException(502,str(exc)) from exc
        row['happywan']=result; production.save(pid,data)
        return result

@router.post('/projects/{pid}/happywan/{sid}/import')
def happywan_import(pid: str,sid: str):
    from app.services import happywan
    value=project(pid)
    data=production.status(pid); row=data['shots'].get(sid,{})
    task=row.get('happywan',{})
    if task.get('status')!='SUCCEEDED' or not task.get('video_url'):
        raise HTTPException(409,'请先查询并确认视频生成成功')
    try:
        content=happywan.download_video(task['video_url'])
        return production.upload_motion(value,sid,content)
    except (ValueError,RuntimeError,OSError) as exc:
        raise HTTPException(502,'视频下载或导入失败，请重试导入；不需要重新生成') from exc
