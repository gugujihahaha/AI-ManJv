import json
from pathlib import Path
from app.config import settings
from app import repository
from app.services import production, happywan
pid=json.loads(Path('storage/final_validation/demo_project.json').read_text(encoding='utf-8'))['id']
project=repository.get_project(pid)
shot=project['storyboards'][2]
data=production.status(pid); row=data['shots'][shot['id']]
existing=row.get('happywan',{})
if existing.get('task_id'):
    result=happywan.query(existing['task_id']);row['happywan']=result;production.save(pid,data)
    print(json.dumps({k:v for k,v in result.items() if k!='video_url'},ensure_ascii=True))
elif existing.get('status') in ('SUBMITTING','SUBMISSION_UNKNOWN'):
    print('Submission uncertain; inspect provider console before resubmitting.')
else:
    row['happywan']={'status':'SUBMITTING'};production.save(pid,data)
    try:
        result=happywan.submit(project,shot,production.folder(pid)/row['image'])
        row['happywan']=result;production.save(pid,data)
        print(json.dumps({k:v for k,v in result.items() if k!='video_url'},ensure_ascii=True))
    except Exception as exc:
        row['happywan']={'status':'SUBMISSION_UNKNOWN'};production.save(pid,data)
        print(type(exc).__name__+': '+str(exc))
