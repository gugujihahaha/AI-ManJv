"""Resumable media production, with one manifest per confirmed project."""
from __future__ import annotations
import asyncio
import base64
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
import urllib.request
import uuid
import zipfile
from app import repository
from app.config import settings

_LOCK = threading.RLock()
_ACTIVE: set[str] = set()
ROOT = settings.database_path.parent / 'productions'


def folder(pid):
    uuid.UUID(pid)
    path = ROOT / pid
    path.mkdir(parents=True, exist_ok=True)
    return path


def save(pid, data):
    with _LOCK:
        path = folder(pid) / 'manifest.json'
        tmp = path.with_suffix('.tmp')
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
        tmp.replace(path)


def status(pid):
    with _LOCK:
        path = folder(pid) / 'manifest.json'
        data = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {'status':'idle','shots':{},'error':''}
        if data['status'] == 'running' and pid not in _ACTIVE:
            data.update(status='failed', error='服务重启中断，可继续制作；已有素材保留')
            save(pid, data)
        data['image_configured'] = bool(os.getenv('IMAGE_API_KEY') and os.getenv('IMAGE_MODEL'))
        return data


def ffmpeg():
    import imageio_ffmpeg
    return os.getenv('FFMPEG_PATH') or shutil.which('ffmpeg') or imageio_ffmpeg.get_ffmpeg_exe()


def command(args):
    # Render to a new file so a previous browser preview cannot lock the output.
    args=list(args); target=Path(args[-1]); temporary=target.with_name(target.stem+'-'+uuid.uuid4().hex[:8]+target.suffix)
    args[-1]=temporary
    try:
        result = subprocess.run([ffmpeg(), '-hide_banner', '-loglevel', 'error', '-y', *map(str,args)], capture_output=True, timeout=600)
        if result.returncode:
            raise RuntimeError('媒体处理失败：' + result.stderr.decode('utf-8', errors='replace')[-1000:])
        for attempt in range(20):
            try:
                temporary.replace(target); break
            except PermissionError:
                if attempt==19: raise RuntimeError('输出文件正在被播放器占用，请关闭外部播放器后重试') from None
                time.sleep(0.2)
    finally:
        temporary.unlink(missing_ok=True)


def image_bytes(data):
    from PIL import Image, ImageOps
    if len(data)>12*1024*1024: raise ValueError('图片不得超过 12 MB')
    with Image.open(io.BytesIO(data)) as im:
        if im.width*im.height > 25_000_000: raise ValueError('图片像素过大')
        im = ImageOps.fit(im.convert('RGB'), (720,1280))
        buf=io.BytesIO(); im.save(buf,format='PNG'); return buf.getvalue()


def generate_image(project, shot):
    key=os.getenv('IMAGE_API_KEY',''); model=os.getenv('IMAGE_MODEL','')
    if not key or not model: raise RuntimeError('请配置 IMAGE_API_KEY、IMAGE_MODEL、IMAGE_BASE_URL，或上传本地图片后继续')
    from app.services.continuity import image_prompt
    prompt=image_prompt(project,shot)
    payload=json.dumps({'model':model,'prompt':prompt,'n':1,'size':os.getenv('IMAGE_SIZE','1024x1536'),'response_format':'b64_json'}).encode()
    request=urllib.request.Request(os.getenv('IMAGE_BASE_URL','https://api.openai.com/v1').rstrip('/')+'/images/generations',data=payload,headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=180) as r: result=json.load(r)
            item=result['data'][0]
            if item.get('b64_json'): return image_bytes(base64.b64decode(item['b64_json']))
            # Fetch only HTTPS public image URLs, without forwarding credentials.
            from urllib.parse import urlparse
            import ipaddress, socket
            url=item['url']; parsed=urlparse(url)
            if parsed.scheme!='https' or not parsed.hostname: raise ValueError('图片地址必须为 HTTPS')
            for entry in socket.getaddrinfo(parsed.hostname,443):
                if not ipaddress.ip_address(entry[4][0]).is_global: raise ValueError('拒绝非公网图片地址')
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self,*args,**kwargs): raise ValueError('图片地址不允许跳转')
            with urllib.request.build_opener(NoRedirect()).open(url,timeout=60) as r: return image_bytes(r.read(12*1024*1024+1))
        except Exception:
            if attempt: raise RuntimeError('图像服务调用失败，请检查接口、模型与额度；已有素材已保留') from None
            time.sleep(1)


async def edge_voice(text, voice, path):
    import edge_tts
    await asyncio.wait_for(edge_tts.Communicate(text,voice).save(str(path)),timeout=75)


def audio(shot, voice, path, muted):
    text=shot['dialogue'].strip()
    if muted or not text:
        duration=shot['duration']; command(['-f','lavfi','-i','anullsrc=r=24000:cl=mono','-t',duration,path]); return duration
    choices={'青年男声':'zh-CN-YunxiNeural','青年女声':'zh-CN-XiaoxiaoNeural','温柔女声':'zh-CN-XiaoxiaoNeural','沉稳男声':'zh-CN-YunjianNeural'}
    # A speaker prefix can choose a voice: 女主：... / 男主：...
    name=choices.get(voice,'zh-CN-XiaoxiaoNeural')
    if text.startswith(('男主：','男：')): name='zh-CN-YunxiNeural'
    if text.startswith(('女主：','女：')): name='zh-CN-XiaoxiaoNeural'
    if os.getenv('TTS_BACKEND','windows') == 'windows':
        windows_voice(text, voice, shot['emotion'], path)
        import wave
        with wave.open(str(path)) as wav: return max(shot['duration'],wav.getnframes()/wav.getframerate()+0.25)
    tmp=path.with_suffix('.mp3')
    try:
        asyncio.run(edge_voice(text,name,tmp))
        command(['-i',tmp,'-ac','1','-ar','24000',path])
    except Exception:
        raise RuntimeError('在线配音失败，可重试或显式选择静音降级') from None
    finally:
        tmp.unlink(missing_ok=True)
    import wave
    with wave.open(str(path)) as wav: return max(shot['duration'],wav.getnframes()/wav.getframerate()+0.25)


def subtitle_card(text,path):
    from PIL import Image, ImageDraw, ImageFont
    im=Image.new('RGBA',(720,1280)); draw=ImageDraw.Draw(im)
    font_path=os.getenv('SUBTITLE_FONT',str(Path(os.getenv('WINDIR','C:/Windows'))/'Fonts'/'msyh.ttc'))
    font=ImageFont.truetype(font_path,32)
    lines=[]; line=''
    for char in text:
        if char in '，。！？；：、）》】…' and line and draw.textlength(line+char,font=font)>620:
            line+=char
            continue
        if char=='\n' or draw.textlength(line+char,font=font)>620:
            lines.append(line); line='' if char=='\n' else char
        else: line+=char
    if line: lines.append(line)
    # Full text is retained in SRT and timeline; paginate subtitles in future versions.
    if len(lines)>9: raise RuntimeError('单镜台词过长，请在确认前拆分镜头（最多约 170 字）')
    y=1200-len(lines)*44
    if lines: draw.rounded_rectangle((20,y-16,700,1230),radius=12,fill=(0,0,0,180))
    for line in lines:
        draw.text((360,y),line,font=font,anchor='mt',fill='white',stroke_width=1,stroke_fill='black'); y+=44
    im.save(path)


def stamp(seconds):
    ms=round(seconds*1000); return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'


def render(project, manifest, path, bgm=False):
    timeline=[]; cursor=0; srt=[]
    for shot in project['storyboards']:
        sid=shot['id']; row=manifest['shots'][sid]; duration=row['duration']
        import re
        caption=re.sub(r'^(?:男主|女主|男|女)：','',shot['dialogue'])
        subtitle_card(caption,path/f'{sid}-subtitle.png')
        frames=round(duration*25)
        clip=row.get('motion')
        inputs=['-i',path/clip] if clip else ['-loop','1','-i',path/row['image']]
        stretch=1.0
        if clip:
            probe=subprocess.run([ffmpeg(),'-hide_banner','-i',str(path/clip)],capture_output=True,timeout=20)
            import re
            match=re.search(r'Duration: (\d+):(\d+):(\d+(?:\.\d+)?)',probe.stderr.decode(errors='replace'))
            if match:
                source_duration=int(match[1])*3600+int(match[2])*60+float(match[3])
                if source_duration>0:stretch=min(2.0,max(1.0,duration/source_duration))
        visual=f'setpts={stretch}*(PTS-STARTPTS),scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=25,tpad=stop_mode=clone:stop_duration={duration}' if clip else f"scale=1440:2560,zoompan=z='min(zoom+0.00025,1.08)':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={frames}:s=720x1280:fps=25"
        command([*inputs,'-loop','1','-i',path/f'{sid}-subtitle.png','-i',path/row['audio'],
                 '-filter_complex',f'[0:v]{visual}[v];[v][1:v]overlay=0:0[out]',
                 '-map','[out]','-map','2:a','-af','apad','-t',duration,'-c:v','libx264','-preset','ultrafast','-pix_fmt','yuv420p','-c:a','aac',path/f'{sid}.mp4'])
        timeline.append({'id':sid,'start':cursor,'duration':duration,'image':row['image'],'motion':row.get('motion'),'audio':row['audio'],'text':shot['dialogue'],'scene':shot['scene_description']})
        if shot['dialogue']: srt.append(f"{len(srt)+1}\n{stamp(cursor)} --> {stamp(cursor+duration)}\n{shot['dialogue']}\n")
        cursor+=duration
    (path/'concat.txt').write_text('\n'.join(f"file '{r['id']}.mp4'" for r in timeline),encoding='utf-8')
    command(['-f','concat','-safe','0','-i',path/'concat.txt','-c','copy','-movflags','+faststart',path/'joined.mp4'])
    if bgm:
        command(['-f','lavfi','-i',f'sine=frequency=220:duration={cursor}','-af','volume=0.025',path/'bgm.wav'])
        # Original quiet ambient tones; no third-party music assets.
        command(['-i',path/'joined.mp4','-f','lavfi','-i',f'sine=frequency=220:duration={cursor}', '-filter_complex','[1:a]volume=0.025[m];[0:a][m]amix=inputs=2:duration=first[a]','-map','0:v','-map','[a]','-c:v','copy','-c:a','aac','-movflags','+faststart',path/'movie.mp4'])
    else: shutil.copyfile(path/'joined.mp4',path/'movie.mp4')
    (path/'subtitles.srt').write_text('\n'.join(srt),encoding='utf-8-sig')
    (path/'timeline.json').write_text(json.dumps({'title':project['title'],'width':720,'height':1280,'duration':cursor,'background_audio':'bgm.wav' if bgm else None,'shots':timeline},ensure_ascii=False,indent=2),encoding='utf-8')
    with zipfile.ZipFile(path/'editable.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name in ['timeline.json','subtitles.srt']+[r[k] for r in timeline for k in ['image','audio']]: z.write(path/name,name)
        for r in timeline:
            if r.get('motion'): z.write(path/r['motion'],r['motion'])
        if bgm: z.write(path/'bgm.wav','bgm.wav')
        z.writestr('README.txt','素材和 JSON 时间线可继续编辑。图片、音频和字幕独立保存。此包不是剪映原生草稿。')
    export_jianying(project,timeline,path,bgm)
    return cursor


def start(project, *, shot_id=None, muted=False, bgm=False):
    pid=project['id']
    with _LOCK:
        if pid in _ACTIVE: raise ValueError('制作任务正在进行')
        if project['status']!='storyboard_confirmed': raise ValueError('请先确认分镜')
        if shot_id and shot_id not in {s['id'] for s in project['storyboards']}: raise ValueError('分镜不存在')
        data=status(pid); data.update(status='running',error='',stage='queued'); save(pid,data); _ACTIVE.add(pid)
    threading.Thread(target=worker,args=(project,data,shot_id,muted,bgm),daemon=True).start()
    return data


def worker(project, data, shot_id, muted, bgm):
    pid=project['id']; path=folder(pid); started=time.perf_counter()
    try:
        for shot in project['storyboards']:
            sid=shot['id']; row=data['shots'].setdefault(sid,{})
            data['stage']=f"镜头 {shot['sequence']} / {len(project['storyboards'])}：画面"; save(pid,data)
            image=path/f'{sid}.png'; sound=path/f'{sid}.wav'
            if not image.exists() or sid==shot_id:
                content=generate_image(project,shot)
                image.with_suffix('.tmp').write_bytes(content); image.with_suffix('.tmp').replace(image)
                row['image_source']='ai'
                row.pop('motion',None)
            row['image']=image.name; save(pid,data)
            data['stage']=f"镜头 {shot['sequence']}：配音"; save(pid,data)
            if not sound.exists() or row.get('muted')!=muted:
                duration=audio(shot,project['voice'],sound,muted)
                row.update(audio=sound.name,duration=duration,muted=muted)
            save(pid,data)
        data['stage']='合成视频与导出素材包'; save(pid,data)
        duration=render(project,data,path,bgm)
        data.update(status='succeeded',stage='done',duration=duration,video='movie.mp4',editable='editable.zip')
    except Exception as exc:
        data.update(status='failed',error=str(exc),failed_shot=locals().get('sid',''))
    finally:
        with _LOCK:
            data['elapsed_seconds']=round(time.perf_counter()-started,3)
            save(pid,data); _ACTIVE.discard(pid)


def upload(project, sid, content):
    with _LOCK:
        pid=project['id']
        if pid in _ACTIVE: raise ValueError('制作中不能替换素材')
        if project['status']!='storyboard_confirmed': raise ValueError('请先确认分镜')
        if sid not in {s['id'] for s in project['storyboards']}: raise ValueError('分镜不存在')
        data=status(pid); path=folder(pid)/f'{sid}.png'; path.write_bytes(image_bytes(content))
        data['shots'].setdefault(sid,{}).pop('motion',None)
        data['shots'][sid].update(image=path.name,image_source='upload')
        data.update(status='idle',video=None,editable=None); save(pid,data)
        return data


def export_jianying(project, timeline, path, bgm=False):
    """Keep image, voice and captions on separate native draft tracks."""
    import pyJianYingDraft as draft
    script=draft.ScriptFile(720,1280,25,False)
    video=script.append_track(draft.TrackSpec(draft.TrackType.video,'画面'))
    voice=script.append_track(draft.TrackSpec(draft.TrackType.audio,'配音'))
    captions=script.append_track(draft.TrackSpec(draft.TrackType.text,'字幕'))
    for row in timeline:
        start_us=round(row['start']*1_000_000)
        tr=draft.Timerange(start_us,round((row['start']+row['duration'])*1_000_000)-start_us)
        segment=draft.VideoSegment(str((path/row['image']).resolve()),tr) # still image draft fallback; motion retained in material package
        segment.add_keyframe(draft.KeyframeProperty.scale_x,0,1.0)
        segment.add_keyframe(draft.KeyframeProperty.scale_x,tr.duration,1.08)
        segment.add_keyframe(draft.KeyframeProperty.scale_y,0,1.0)
        segment.add_keyframe(draft.KeyframeProperty.scale_y,tr.duration,1.08)
        script.add_segment(segment,video)
        import wave
        with wave.open(str(path/row['audio'])) as wav: length=round(wav.getnframes()/wav.getframerate()*1_000_000)
        material=draft.AudioMaterial(str((path/row['audio']).resolve()))
        script.add_segment(draft.AudioSegment(material,draft.Timerange(tr.start,min(material.duration,tr.duration))),voice)
        if row['text']:
            script.add_segment(draft.TextSegment(row['text'],tr,clip_settings=draft.ClipSettings(transform_y=-0.75)),captions)
    if bgm:
        music=script.append_track(draft.TrackSpec(draft.TrackType.audio,'氛围音'))
        script.add_segment(draft.AudioSegment(str((path/'bgm.wav').resolve()),draft.Timerange(0,min(draft.AudioMaterial(str((path/'bgm.wav').resolve())).duration,round(sum(r['duration'] for r in timeline)*1_000_000)))),music)
    target=path/'jianying'; target.mkdir(exist_ok=True)
    script.dump(str(target/'draft_content.json'))
    from pyJianYingDraft import assets
    shutil.copyfile(assets.get_asset_path('DRAFT_META_TEMPLATE'),target/'draft_meta_info.json')
    (target/'README.txt').write_text('本机草稿引用当前项目 storage 中的绝对素材路径。请勿移动或删除素材。剪映版本兼容性需用本机剪映验证；跨机请使用素材包。',encoding='utf-8')
    with zipfile.ZipFile(path/'jianying.zip','w',zipfile.ZIP_DEFLATED) as z:
        for file in target.iterdir(): z.write(file,'ManJv/'+file.name)
        for row in timeline:
            for key in ('image','audio'): z.write(path/row[key],'ManJv/assets/'+row[key])
        if bgm: z.write(path/'bgm.wav','ManJv/assets/bgm.wav')
        z.writestr('ManJv/relink.py', RELINK_SCRIPT)



def windows_voice(text, voice_name, emotion, path):
    """Use installed Windows OneCore Chinese voices without network requests."""
    import comtypes
    import comtypes.client
    import winreg
    comtypes.CoInitialize()
    stream=None
    try:
        registry=r'SOFTWARE\Microsoft\Speech_OneCore\Voices\Tokens'
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,registry) as key:
            names=[]
            for i in range(winreg.QueryInfoKey(key)[0]): names.append(winreg.EnumKey(key,i))
        names=[n for n in names if 'zhCN' in n]
        if not names: raise RuntimeError('本机未安装中文语音，请在 Windows 语言设置安装中文语音包')
        male='男' in voice_name or text.startswith(('男主：','男：'))
        preferred='Kangkang' if male else 'Huihui'
        selected=next((n for n in names if preferred in n),names[0])
        speaker=comtypes.client.CreateObject('SAPI.SpVoice')
        token=comtypes.client.CreateObject('SAPI.SpObjectToken')
        token.SetId('HKEY_LOCAL_MACHINE\\'+registry+'\\'+selected)
        speaker.Voice=token
        speaker.Rate=1 if any(w in emotion for w in ['激动','紧张','愤怒']) else -1 if any(w in emotion for w in ['悲','低落']) else 0
        stream=comtypes.client.CreateObject('SAPI.SpFileStream')
        stream.Open(str(path.resolve()),3)
        speaker.AudioOutputStream=stream
        # XML must be escaped; SAPI flag 16 treats input as plain text.
        import re
        spoken=re.sub(r'^(?:男主|女主|男|女)：','',text)
        speaker.Speak(spoken,16)
    finally:
        if stream is not None: stream.Close()
        comtypes.CoUninitialize()


RELINK_SCRIPT = r"""# Run after extracting this draft folder, before opening it in Jianying.
import json
from pathlib import Path
root=Path(__file__).resolve().parent
path=root/'draft_content.json'
data=json.loads(path.read_text(encoding='utf-8'))
def fix(value):
    if isinstance(value,dict): return {k:fix(v) for k,v in value.items()}
    if isinstance(value,list): return [fix(v) for v in value]
    if isinstance(value,str):
        candidate=root/'assets'/Path(value.replace('\\','/')).name
        if candidate.is_file(): return str(candidate.resolve())
    return value
path.write_text(json.dumps(fix(data),ensure_ascii=False),encoding='utf-8')
print('Material paths updated:',root)
"""



def upload_motion(project, sid, content):
    """Normalize an imported provider video before allowing it into the timeline."""
    with _LOCK:
        pid=project['id']
        if pid in _ACTIVE: raise ValueError('制作中不能替换素材')
        if project['status']!='storyboard_confirmed': raise ValueError('请先确认分镜')
        if sid not in {s['id'] for s in project['storyboards']}: raise ValueError('分镜不存在')
        if len(content)>80*1024*1024: raise ValueError('视频不得超过80MB')
        data=status(pid); row=data['shots'].get(sid)
        if not row or not row.get('image'): raise ValueError('请先准备该镜头的参考画面')
        path=folder(pid); source=path/(uuid.uuid4().hex+'.upload')
        source.write_bytes(content)
        try:
            command(['-i',source,'-map','0:v:0','-an','-t','30','-vf','scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=25','-c:v','libx264','-preset','fast','-pix_fmt','yuv420p',path/f'{sid}-motion.mp4'])
        finally: source.unlink(missing_ok=True)
        row['motion']=f'{sid}-motion.mp4'
        data.update(status='idle',video=None,editable=None)
        save(pid,data); return data
