import json
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
from app import repository
from app.services import production as p
pid=json.loads(Path('storage/final_validation/last_bus_project.json').read_text(encoding='utf-8'))['id'];project=repository.get_project(pid);data=p.status(pid);path=p.folder(pid)
out=Path('storage/last_bus_film/video-check');out.mkdir(exist_ok=True)
canvas=Image.new('RGB',(1200,1620),'#172739');d=ImageDraw.Draw(canvas)
for i,shot in enumerate(project['storyboards']):
 row=data['shots'][shot['id']]
 if row.get('motion'):
  dest=out/f'shot-{i+1}-middle.png';p.command(['-ss','2.5','-i',path/row['motion'],'-frames:v','1',dest]);im=Image.open(dest)
 else:im=Image.open(path/row['image'])
 im.thumbnail((290,490));x=i%4*300;y=i//4*540;canvas.paste(im,(x,y+35));d.text((x+10,y+3),str(i+1),font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',22),fill='white')
canvas.save(out/'contact.png');print('Video mid-frame overview ready')
