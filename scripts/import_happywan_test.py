import json
from pathlib import Path
from app import repository
from app.services import production,happywan
pid=json.loads(Path('storage/final_validation/demo_project.json').read_text(encoding='utf-8'))['id']
p=repository.get_project(pid);sid=p['storyboards'][2]['id'];data=production.status(pid)
content=happywan.download_video(data['shots'][sid]['happywan']['video_url'])
result=production.upload_motion(p,sid,content)
print('Imported bytes:',len(content))
production.worker(p,result,None,False,True)
print('Composition:',result['status'],result.get('error',''))
path=production.folder(pid)
for sec in [0,2,4]: production.command(['-ss',sec,'-i',path/f'{sid}-motion.mp4','-frames:v','1',path/f'motion-check-{sec}.png'])
print('Output folder:',str(path))
