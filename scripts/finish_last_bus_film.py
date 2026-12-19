"""Original low-volume score and title/end cards for the local story film."""
import json
from pathlib import Path
import wave
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from app.services.production import folder,command

pid=json.loads(Path('storage/final_validation/last_bus_project.json').read_text(encoding='utf-8'))['id']
p=folder(pid)
from app import repository
from app.services import production
project=repository.get_project(pid);manifest=production.status(pid)
father=project['storyboards'][6];row=manifest['shots'][father['id']]
production.windows_voice(father['dialogue'],'青年男声',father['emotion'],p/row['audio'])
production.render(project,manifest,p,False)
timeline=json.loads((p/'timeline.json').read_text(encoding='utf-8'));length=timeline['duration']+6
for name,title,sub in [('title','最后一班公交','有些抵达，是为了再次出发'),('end','我也该出发了','THE LAST BUS')]:
 im=Image.new('RGB',(720,1280),'#102739');d=ImageDraw.Draw(im)
 d.text((360,530),title,font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',54),anchor='mm',fill='#F5E7CF')
 d.text((360,620),sub,font=ImageFont.truetype('C:/Windows/Fonts/msyh.ttc',26),anchor='mm',fill='#A8C0CC');im.save(p/f'{name}.png')
 command(['-loop','1','-i',p/f'{name}.png','-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t','3','-r','25','-c:v','libx264','-preset','fast','-pix_fmt','yuv420p','-c:a','aac',p/f'{name}.mp4'])
rate=22050;samples=np.zeros(int(length*rate),dtype=np.float32)
chords=[(220,261.63,329.63),(174.61,220,261.63),(130.81,164.81,196),(196,246.94,293.66)]
for beat in range(int(length/2)):
 start=int(beat*2*rate);duration=min(3,len(samples)/rate-beat*2)
 if duration<=0:break
 t=np.arange(int(duration*rate))/rate;env=np.minimum(t/0.025,1)*np.exp(-1.5*t)
 tone=sum(np.sin(2*np.pi*f*t)+0.18*np.sin(4*np.pi*f*t) for f in chords[(beat//2)%4])/3
 end=min(len(samples),start+len(t));samples[start:end]+=tone[:end-start]*env[:end-start]*0.07
samples[:rate*2]*=np.linspace(0,1,rate*2);samples[-rate*3:]*=np.linspace(1,0,rate*3)
with wave.open(str(p/'original-score.wav'),'wb') as w:w.setnchannels(1);w.setsampwidth(2);w.setframerate(rate);w.writeframes((np.clip(samples,-1,1)*32767).astype('<i2').tobytes())
command(['-i',p/'title.mp4','-i',p/'movie.mp4','-i',p/'end.mp4','-i',p/'original-score.wav','-filter_complex','[0:v]setsar=1[v0];[1:v]setsar=1[v1];[2:v]setsar=1[v2];[0:a]aresample=48000,aformat=channel_layouts=stereo[a0];[1:a]aresample=48000,aformat=channel_layouts=stereo[a1];[2:a]aresample=48000,aformat=channel_layouts=stereo[a2];[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a];[3:a]aresample=48000,aformat=channel_layouts=stereo[m];[a][m]amix=inputs=2:duration=first:normalize=0[out]','-map','[v]','-map','[out]','-c:v','libx264','-preset','fast','-crf','23','-pix_fmt','yuv420p','-c:a','aac','-movflags','+faststart',p/'最后一班公交-成片.mp4'])
print('Final:',p/'最后一班公交-成片.mp4',flush=True)
