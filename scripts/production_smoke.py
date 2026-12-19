"""Real local media smoke test, no paid image requests."""
import json
import uuid
from pathlib import Path
from PIL import Image
from app.services import production as p

pid=str(uuid.uuid4()); path=p.folder(pid)
shots=[]; data={'shots':{}}
for i,color in enumerate(['#345080','#795080','#39705c']):
    sid=str(uuid.uuid4()); shot={'id':sid,'sequence':i+1,'dialogue':f'这是第 {i+1} 个镜头。','scene_description':'媒体合成测试卡，不是 AI 画面','duration':1}
    Image.new('RGB',(720,1280),color).save(path/f'{sid}.png')
    duration=p.audio(shot,'青年男声',path/f'{sid}.wav',True)
    data['shots'][sid]={'image':f'{sid}.png','audio':f'{sid}.wav','duration':duration}
    shots.append(shot)
project={'id':pid,'title':'媒体链路测试','storyboards':shots}
duration=p.render(project,data,path,True)
print(json.dumps({'path':str(path),'duration':duration,'mp4_bytes':(path/'movie.mp4').stat().st_size,'draft':(path/'jianying.zip').exists()}))

# Exercise the actual video-input branch without any external provider.
import shutil
first=shots[0]['id']
shutil.copyfile(path/f'{first}.mp4',path/f'{first}-motion.mp4')
data['shots'][first]['motion']=f'{first}-motion.mp4'
p.render(project,data,path,False)
print('video-input composition passed')
