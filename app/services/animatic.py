"""Portable storyboard animatic; all story content is rendered as text."""
import json


def render_animatic(project: dict) -> str:
    data = json.dumps({"title": project["title"], "shots": project["storyboards"]}, ensure_ascii=False, default=str).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return TEMPLATE.replace("__DATA__", data)


TEMPLATE = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>漫剧分镜预演</title>
<style>body{margin:0;background:#10121d;color:#fff;font:18px system-ui;text-align:center}main{max-width:540px;margin:auto;padding:20px}#stage{min-height:55vh;border-radius:22px;background:linear-gradient(145deg,#303650,#624d64);display:flex;flex-direction:column;justify-content:center;padding:30px}#scene{font-size:25px;white-space:pre-wrap;line-height:1.8}#dialogue{background:#10121dcc;padding:20px;white-space:pre-wrap;line-height:1.6}button,a{display:inline-block;padding:12px;margin:5px;border:0;border-radius:9px;cursor:pointer}small{color:#bbc0d0}progress{width:100%}</style>
<main><h1 id="title"></h1><small>动态分镜预演 · 文字场景卡，尚未生成 AI 画面或视频</small><p id="counter"></p><section id="stage"><small id="emotion"></small><p id="scene"></p><p id="dialogue"></p></section><progress id="progress"></progress><p><button id="prev">上一镜</button><button id="play">播放</button><button id="next">下一镜</button><button id="download">下载作品 HTML</button></p><label><input id="voice" type="checkbox">浏览器朗读（声音取决于本机，可能无法离线使用）</label><p id="notice"></p></main>
<script id="project-data" type="application/json">__DATA__</script>
<script>
const project=JSON.parse(document.getElementById('project-data').textContent);let index=0,playing=false,timer=null;
const el=id=>document.getElementById(id);
el('title').textContent=project.title;
function stop(){playing=false;clearTimeout(timer);if('speechSynthesis'in window)speechSynthesis.cancel();el('play').textContent='播放'}
function show(){const shot=project.shots[index];el('scene').textContent=shot.scene_description;el('dialogue').textContent=shot.dialogue||'（无对白）';el('emotion').textContent=shot.emotion;el('counter').textContent=`镜头 ${index+1} / ${project.shots.length} · ${shot.duration} 秒`;el('progress').max=project.shots.length;el('progress').value=index+1;el('prev').disabled=index===0;el('next').disabled=index===project.shots.length-1;}
function run(){show();el('play').textContent='暂停';const shot=project.shots[index];if(el('voice').checked&&'speechSynthesis'in window){speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(shot.dialogue||shot.scene_description);u.lang='zh-CN';u.onerror=()=>el('notice').textContent='本机朗读不可用，字幕仍可播放';speechSynthesis.speak(u)}timer=setTimeout(()=>{if(index<project.shots.length-1){index++;run()}else{stop();el('notice').textContent='播放结束'}},shot.duration*1000)}
el('play').onclick=()=>{if(playing)stop();else{if(index===project.shots.length-1)index=0;playing=true;el('notice').textContent='';run()}};
for(const [id,step]of [['prev',-1],['next',1]])el(id).onclick=()=>{stop();index=Math.max(0,Math.min(project.shots.length-1,index+step));show()};
el('download').onclick=()=>{const blob=new Blob(['<!doctype html>'+document.documentElement.outerHTML],{type:'text/html;charset=utf-8'});const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download='manjv-animatic.html';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)};
window.addEventListener('pagehide',stop);show();
</script></html>'''
