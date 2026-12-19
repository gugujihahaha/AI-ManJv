"""Create the new manually authored demo, without model calls or freezing it."""
import json
from pathlib import Path
from app import repository
from app.database import initialize_database
from app.schemas import ProjectCreate, StoryboardCreate

FOLDER=Path('docs/stories/最后一班公交')
text=(FOLDER/'故事与导演方案.md').read_text(encoding='utf-8-sig')
story=text.split('## 完整故事\n',1)[1].split('\n## 情节因果',1)[0].strip()
identity='20岁林夏，黑色齐肩直发偏左分缝，米白连帽外套、深蓝长裤、白色运动鞋、墨绿帆布斜挎包，棕色A5速写本。角色衣着和手持物全片固定。'
rows=[
(7,'现实深夜。家中暖色台灯，成年林夏坐在桌前，桌上是报到车票和打开的行李箱。手停在棕色速写本上，迟迟没有收进行李。','明天就要离开。可父亲走后，她连画笔都很少再拿起。','迟疑','手从本子边缘抬起，轻轻合上本子；镜头固定。','本子打开，手停在页边','本子合上，行李箱仍开着'),
(7,'同一桌面的近景。母亲的手将旧信轻放在速写本旁，林夏伸手接过。母亲不出现正脸，封面文字后期叠加。','他住院时留下的，说等你二十岁，再给你。','意外','只有递信和接信的一次交接，无额外人物入镜。','信在母亲手中','信落在林夏双手'),
(7,'成年林夏肩后特写。展开的信纸上夹着旧公交票与小太阳图案，旁边是棕色速写本。信中可读内容后期叠加。','最后一班十二路，终点站。带上你的速写本。','疑惑','双手将折叠信纸缓缓打开，不再折回。','信纸折叠','信纸展开，车票露出'),
(8,'暖色童年回忆。8岁林夏穿浅黄上衣，举着紫色海洋儿童画；父亲穿深蓝公交司机制服，在画上添一轮小太阳。','小时候，父亲答应带她去看海。后来，这个约定再没有人提起。','怀念','父亲在纸上画一条短线，孩子看向纸面；不改变时间场景。','孩子举画，父亲拿笔','父亲落笔，孩子微笑'),
(7,'切回现实夜晚。蓝白12路公交停靠站台，米白外套的林夏背墨绿包，拿着速写本踏上车门台阶。地面雨痕反光。','她没有回复同学的消息，赶上了那班开往海边的车。','决意','林夏由站台迈上一个台阶进入车内，公交保持停靠。','她在车门外','她进入门内'),
(7,'现实公交后排右侧靠窗。成年林夏坐定，用外套袖口擦去玻璃上一小块雾气，窗外是缓慢后退的夜间路灯。','还是后排靠窗的位置。她记得，父亲总坐在她身旁。','失落','只做一次短距离擦窗，玻璃由雾变清，人物不站起。','右手在膝上，窗上有雾','袖口停在窗边，一小块玻璃清晰'),
(8,'暖色童年回忆，沿用相同的后排靠窗构图。8岁林夏抱着紫色海洋画，父亲坐在她身边，用手指比出远处地平线。','男：那就给我寄一张，你画的海。','温柔','父亲缓缓抬手指向窗外，再保持姿势；孩子安静看他。','父亲手放膝上','父亲手指向窗外'),
(8,'现实深夜终点站，雨已停。林夏在空候车亭的长椅坐下，背后蓝白公交驶离。远方只有黑色海面与微弱灯光。','终点到了。海还是黑的。她从信封里，找到另一张折起的纸。','孤独','林夏坐下后从信封中抽出折纸，公交驶离只作背景，不同时展开信。','林夏站在椅旁','她坐定，手中拿着折纸'),
(8,'近景，林夏坐在候车亭，将父亲的手绘路线图摊在速写本上；图上小太阳和终点记号可见，文字后期叠加。','这次不能陪你等了。别急，天总会亮。','悲伤','折纸从半开到完全铺平，林夏手指停在小太阳边。','路线图半折','路线图铺平在速写本上'),
(8,'时间跳切到黎明，同一候车亭、同一方向海岸。路灯已暗，天边泛金。林夏翻开速写本，开始画真实的日出。','夜慢慢过去。她终于在空白的一页，落下第一笔。','释然','翻到空白页后只落一笔；背景为稳定黎明，不在镜内快进整夜。','本子合着，笔在手中','本子打开，纸上有第一条线'),
(8,'黎明暖光下，林夏用手机拍下本子里的日出速写，画面同时见真实海岸。手机文字使用后期叠加，不要求模型生成可读屏幕。','她把照片发给母亲，又回复同学：车站见。','坚定','手机举起对准速写本并保持，避免一镜完成拍摄打字多个动作。','手机在胸前','手机对准速写本'),
(7,'黎明海边中远景。林夏米白外套、墨绿包，合上速写本，背向金色海面走向返程站牌。最后留出空镜停顿。','爸，我到了。……我也该出发了。','平静','她从停立到向站牌走两步，镜头保持在身后，不突然变为海边奔跑。','林夏面向海站立','她转向站牌迈步离开'),
]
shots=[];plans=[]
for i,(duration,scene,dialogue,emotion,motion,start,end) in enumerate(rows,1):
 prompt='电影感日系叙事漫画，9:16竖屏，细腻赛璐璐。'+('8岁林夏，黑色齐肩发偏左分缝、浅黄色上衣，手持紫色海洋儿童画；父亲约40岁，短黑发、深蓝司机制服、浅蓝衬衫。' if i in (4,7) else identity)+'当前画面：'+scene+'。无水印无字幕，信纸手机上的文字留白。'
 if '童年回忆' in scene:prompt+='此镜是明确的童年回忆，只出现8岁浅黄上衣林夏和40岁深蓝制服父亲，不出现成年林夏。'
 else:prompt+='此镜为当前时间线，父亲已经去世，不出现父亲或幽灵。'
 shots.append(StoryboardCreate(sequence=i,scene_description=scene,dialogue=dialogue,emotion=emotion,duration=duration,image_prompt=prompt))
 plans.append({'sequence':i,'start_pose':start,'action':motion,'end_pose':end,'transition':'回忆切入' if i in [4,7] else '回到现实' if i in [5,8] else '夜至黎明时间跳切' if i==10 else '正常切镜','status':'人工导演方案，尚未接入自动动作规划字段'})
assert sum(s.duration for s in shots)==90
assert 100<=len(story)<=3000
(FOLDER/'故事正文.txt').write_text(story,encoding='utf-8')
(FOLDER/'分镜草案.json').write_text(json.dumps({'title':'最后一班公交','target_duration':90,'source':'人工编写的分镜草案，不是模型输出','storyboards':[s.model_dump() for s in shots],'motion_plans':plans},ensure_ascii=False,indent=2),encoding='utf-8')
initialize_database()
record=Path('storage/final_validation/last_bus_project.json');record.parent.mkdir(parents=True,exist_ok=True)
if record.exists():
 pid=json.loads(record.read_text(encoding='utf-8'))['id'];project=repository.get_project(pid)
else:project=None
if project is None:
 project=repository.create_project(ProjectCreate(title='最后一班公交',story_text=story,art_style='电影感日系叙事漫画，雨夜蓝灰与黎明暖金',voice='温柔女声',target_duration=90))
 project=repository.replace_storyboards(project['id'],shots)
 record.write_text(json.dumps({'id':project['id'],'source':'manual_story_draft','confirmed':False},ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'id':project['id'],'status':project['status'],'shots':len(project['storyboards']),'planned_duration':sum(s['duration'] for s in project['storyboards']),'story_chars':len(story)},ensure_ascii=True))
