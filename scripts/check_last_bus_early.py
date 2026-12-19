import json
from pathlib import Path
from app import repository
from app.services import production as p,happywan
pid=json.loads(Path('storage/final_validation/last_bus_project.json').read_text(encoding='utf-8'))['id'];project=repository.get_project(pid);data=p.status(pid)
out=Path('storage/last_bus_film/early-check');out.mkdir(exist_ok=True)
for shot in project['storyboards'][:2]:
 row=data['shots'][shot['id']];task=row.get('happywan',{})
 if task.get('status')=='SUCCEEDED':
  clip=out/f"shot-{shot['sequence']}.mp4"
  if not clip.exists():clip.write_bytes(happywan.download_video(task['video_url']))
  for sec in [0,2,4]:p.command(['-ss',sec,'-i',clip,'-frames:v','1',out/f"shot-{shot['sequence']}-{sec}.png"])
  print('Inspected',shot['sequence'],flush=True)
