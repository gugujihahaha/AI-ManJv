"""Budget-capped last-bus production. Every paid submission is durably recorded once."""
import json
import time
from pathlib import Path
from app import repository
from app.services import production as p, happywan

ROOT=Path('storage/last_bus_film');ROOT.mkdir(exist_ok=True)
PID=json.loads(Path('storage/final_validation/last_bus_project.json').read_text(encoding='utf-8'))['id']

def prepare():
    project=repository.get_project(PID)
    if project['status']!='storyboard_confirmed':project=repository.confirm_storyboards(PID)
    files=json.loads((ROOT/'artwork.json').read_text(encoding='utf-8'))
    data=p.status(PID)
    for shot in project['storyboards']:
        sid=shot['id']; row=data['shots'].get(sid,{})
        if not row.get('image'):
            p.upload(project,sid,Path(files[str(shot['sequence'])]).read_bytes())
            data=p.status(PID)
    return project

def run():
    project=prepare();plans=json.loads(Path('docs/stories/最后一班公交/分镜草案.json').read_text(encoding='utf-8'))['motion_plans']
    data=p.status(PID)
    budgetfile=ROOT/'budget.json'
    budget=json.loads(budgetfile.read_text(encoding='utf-8')) if budgetfile.exists() else {'authorized_cny':20,'max_submissions':12,'estimated_unit_cny':1.5,'submissions':{}}
    for shot,plan in zip(project['storyboards'],plans):
        sid=shot['id'];row=data['shots'][sid]
        if sid in budget['submissions']:continue
        if len(budget['submissions'])>=12:break
        # Keep at most two remote tasks active to reduce provider concurrency errors.
        for wait_cycle in range(90):
            active=[r for r in data['shots'].values() if r.get('happywan',{}).get('task_id') and r['happywan'].get('status') in ['PENDING','RUNNING','UNKNOWN']]
            if len(active)<2:break
            for running in active:
                try:running['happywan']=happywan.query(running['happywan']['task_id'])
                except Exception:pass
            p.save(PID,data)
            if sum(r.get('happywan',{}).get('status') in ['PENDING','RUNNING','UNKNOWN'] for r in active)>=2:
                print('Waiting for remote slots; no new submission',flush=True);time.sleep(15)
        else:
            print('Remote wait timeout; no further submissions',flush=True);break
        budget['submissions'][sid]={'sequence':shot['sequence'],'state':'SUBMITTING','estimate_cny':1.5}
        budgetfile.write_text(json.dumps(budget,indent=2),encoding='utf-8')
        row['happywan']={'status':'SUBMITTING'};p.save(PID,data)
        try:
            payload=happywan.payload(project,{**shot,'motion_plan':plan},p.folder(PID)/row['image'])
            result=happywan.request('/services/aigc/video-generation/video-synthesis',payload)
            task=result.get('output',{}).get('task_id')
            if not task:raise RuntimeError('Missing task ID')
            row['happywan']={'task_id':task,'status':'PENDING','resolution':'480P','duration':5}
            budget['submissions'][sid].update(state='PENDING',task_id=task)
        except Exception as exc:
            row['happywan']={'status':'SUBMISSION_UNKNOWN'}
            budget['submissions'][sid]['state']='SUBMISSION_UNKNOWN'
            print('Submission halted:',shot['sequence'],str(exc),flush=True)
            p.save(PID,data);budgetfile.write_text(json.dumps(budget,indent=2),encoding='utf-8');break
        p.save(PID,data);budgetfile.write_text(json.dumps(budget,indent=2),encoding='utf-8')
        print('Submitted shot',shot['sequence'],'total reserved estimate',len(budget['submissions'])*1.5,flush=True)
        time.sleep(1)
    # A separate invocation can resume polling without ever resubmitting recorded shots.
    for cycle in range(90):
        pending=0
        for shot in project['storyboards']:
            row=data['shots'][shot['id']];task=row.get('happywan',{})
            if not task.get('task_id') or row.get('motion'):continue
            if task.get('status') in ['FAILED','CANCELED']:continue
            try:
                result=happywan.query(task['task_id']);row['happywan']=result;p.save(PID,data)
                if result['status']=='SUCCEEDED':
                    content=happywan.download_video(result['video_url'])
                    data=p.upload_motion(project,shot['id'],content)
                    print('Imported shot',shot['sequence'],flush=True)
                elif result['status'] not in ['FAILED','CANCELED']:pending+=1
                else: print('Provider failure shot',shot['sequence'],result.get('error_code'),flush=True)
            except Exception as exc:
                pending+=1;print('Query/import pending for shot',shot['sequence'],type(exc).__name__,flush=True)
        p.save(PID,data)
        ready=sum(bool(r.get('motion')) for r in data['shots'].values())
        print('Progress',ready,'/ 12; pending',pending,flush=True)
        if not pending:break
        time.sleep(15)
    # Incomplete paid tasks do not cause another submission. Compose with existing stills if necessary.
    p.worker(project,data,None,False,False)
    (ROOT/'result.json').write_text(json.dumps({'project_id':PID,'production':data,'budget':budget},ensure_ascii=False,indent=2),encoding='utf-8')
    print('Final',data['status'],data.get('duration'),data.get('error',''),flush=True)
    print('Folder:',p.folder(PID),flush=True)

if __name__=='__main__':run()
