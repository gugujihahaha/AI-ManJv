"""Reproduce a demo from saved real model output and imported AI artwork."""
import json
from pathlib import Path
from app.database import initialize_database
from app import repository
from app.schemas import ProjectCreate, StoryboardCreate
from app.services import production as p

source=Path('storage/final_validation')
record=json.loads((source/'20261213-112156-6f71.json').read_text(encoding='utf-8'))
art=source/'art'
files=['exec-1c483665-c1ac-4f25-a7ff-16d5d56490b5.png','exec-859b881a-f9e6-4f3d-926d-36f459563ea1.png','exec-9dd90b52-a91d-417e-afd1-015c8e7bef87.png','exec-21e494f3-8ea8-4f97-a256-6a99ef8b6683.png','exec-9c69bdac-57f7-4349-8dc6-cff0250eb5b8.png']
narration=['拳台边的计时器跳到最后一分钟。汗水顺着陈野的下巴滴在帆布上。','他听见自己的呼吸像一只破旧的风箱。对手从左侧逼近，拳头带着风声扫过来。','陈野没有后退。他侧身，低头，发力，一记直拳打在对手的护具上。','裁判的哨声响起，台下有人站起来鼓掌。陈野摘下护齿，抬头看向观众席最后一排。','那里放着一束没有署名的白花。花上夹着一张卡片，只有两个字：回家。']
initialize_database()
idfile=source/'demo_project.json'
if idfile.exists(): project=repository.get_project(json.loads(idfile.read_text())['id'])
else: project=None
if project is None:
    project=repository.create_project(ProjectCreate(title='拳台最后一秒 · 有声漫剧',story_text=record['story_text'],art_style='热血体育动漫',voice='青年男声',target_duration=45))
    rows=[]
    for shot,text in zip(record['result']['shots'],narration):
        shot=dict(shot); shot['dialogue']=text
        rows.append(StoryboardCreate(**shot))
    repository.replace_storyboards(project['id'],rows)
    project=repository.confirm_storyboards(project['id'])
    idfile.write_text(json.dumps({'id':project['id']},ensure_ascii=False),encoding='utf-8')
for shot,file in zip(project['storyboards'],files): p.upload(project,shot['id'],(art/file).read_bytes())
data=p.status(project['id']);data.update(status='running',error='')
p.worker(project,data,None,False,True)
path=p.folder(project['id'])
provenance={'storyboard_run':record['run_id'],'usage':record['usage'],'artwork_source':'Codex built-in image_gen, manually imported through production.upload; not the app image API','artwork_files':files,'prompt_set':'shot1: tired young boxer; shot2: opponent approaches; shot3: straight punch into guard; shot4: final whistle; shot5: white flowers in last row. Shared: red gloves, navy sleeveless top, short black hair, vertical cel-shaded sports anime.','narration':'original story sentences manually assigned to five shots before confirmation','tts':'Windows OneCore Chinese offline','result':data}
(source/'demo_evidence.json').write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'project':project['id'],'status':data['status'],'error':data.get('error'),'path':str(path),'duration':data.get('duration')},ensure_ascii=False))
