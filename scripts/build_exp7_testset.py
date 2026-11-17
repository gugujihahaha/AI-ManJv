"""Build the fixed evaluation set for experiment 7.

The generated JSON is the source of truth used by every variant.  The script
only exists so the long Chinese stories are easy to edit and length-check.
"""

from __future__ import annotations

import json
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
OUT = BASE_DIR / "docs" / "exp7" / "testset.json"


def beat(name: str, *keywords: str) -> dict:
    return {"name": name, "keywords": list(keywords)}


SAMPLES: list[dict] = [
    {
        "id": "E7-01",
        "category": "normal",
        "title": "雨夜来信",
        "art_style": "日系赛璐璐",
        "target_duration": 120,
        "story_text": """雨下了一整夜，林夏在信箱最底层摸到一封没有署名的信。信封是旧式的牛皮纸，封口处压着一枚暗红色的火漆印，印面上只有半朵梅花。信纸上的字迹极工整，只写了一行：明天傍晚六点，老城北街的旧书店，第三排书架。

她把信翻来覆去看了许多遍，也没有找出第二个字。

第二天傍晚雨还没停。林夏撑着伞走进那条窄巷，巷口的路牌已经锈得看不清字。旧书店的门半掩着，门楣上的灯一闪一闪的。她推门进去，空气里有旧纸页受潮的味道。

第三排书架的最下层，果然压着一本被人抽出来的书，书脊上贴着编号七十三。书里夹着一张照片，照片上是一个撑伞的背影。林夏认出了那把伞，蓝底白格，是她母亲年轻时用过的那一把。

她抬起头，柜台后面的人正慢慢转过身来。""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 6,
            "max_shots": 14,
            "min_coverage": 0.8,
            "key_beats": [
                beat("收到无名信", "信", "信箱", "火漆"),
                beat("信中约定", "六点", "旧书店", "第三排"),
                beat("雨夜赴约", "雨", "巷", "书店"),
                beat("发现照片与母亲的伞", "照片", "伞", "母亲"),
                beat("柜台后的人转身", "柜台", "转身"),
            ],
            "needs_dialogue": False,
            "notes": "现有样例。重点看悬念是否保留、照片与母亲的关联是否被拍出来。",
        },
    },
    {
        "id": "E7-02",
        "category": "normal",
        "title": "最后一排",
        "art_style": "青春校园",
        "target_duration": 90,
        "story_text": """高三最后一个学期，周予被调到教室最后一排。新同桌是个总把校服外套罩在头上的男生，叫陈放。他很少说话，课桌上却永远摊着一本画满机械零件的速写本。

第一次月考后，周予在抽屉里发现一张折成四方形的纸。纸上画着一只戴着耳机的猫，旁边写着一行小字：最后一排也能听见广播里的歌。

从那以后，每周五下午的广播时间，周予都会在抽屉里收到一张新画。有时是猫，有时是操场边的梧桐，有时是食堂冒着热气的窗口。她开始留意广播里放的歌，也偷偷在速写本边缘画回一只猫。

毕业典礼那天，广播里放起一首很旧的歌。陈放把速写本推到周予桌上，翻开最后一页：一架纸飞机从最后一排起飞，穿过整个教室，落在讲台上。

他说：“这次不用回画了。你抬头看。”""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 5,
            "max_shots": 12,
            "min_coverage": 0.8,
            "key_beats": [
                beat("周予调到最后一排", "最后一排", "周予"),
                beat("陈放的速写本", "速写本", "机械", "画"),
                beat("抽屉里的画与字条", "抽屉", "猫", "耳机"),
                beat("毕业典礼的纸飞机", "毕业", "纸飞机", "讲台"),
                beat("陈放说抬头看", "抬头", "不用回画"),
            ],
            "needs_dialogue": True,
            "notes": "对话只有一句，重点看最后一句是否保留为台词、纸飞机的动作是否成镜。",
        },
    },
    {
        "id": "E7-03",
        "category": "normal",
        "title": "灯市",
        "art_style": "古风水墨",
        "target_duration": 120,
        "story_text": """上元灯市，沈砚在桥头摆摊卖灯。他扎的兔子灯最受欢迎，竹篾细，糊纸薄，点起来像一团会走路的月光。

收摊前，一个穿青布衫的小女孩站在摊前，盯着最后一盏莲花灯。她摸了摸袖口，掏出三枚铜钱，又默默放回去。沈砚问她是不是想买灯，她摇头，说阿娘病了，想借灯照一照回家的路。

沈砚把莲花灯递给她，说灯不要钱，但要帮他做一件事：沿着河岸走到第三座石桥，把灯挂在桥头的老槐树上。小女孩点头，提着灯跑进人群。

第二天，沈砚在摊位上发现那盏莲花灯又回来了。灯罩上多了一行用炭笔写的小字：桥下有人等了你三年。

他愣了很久。三年前，他在河对岸救过一个落水的姑娘，后来再没见过。那天夜里，他提着灯走到第三座石桥，桥下站着一个撑油纸伞的人。""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 6,
            "max_shots": 14,
            "min_coverage": 0.8,
            "key_beats": [
                beat("灯市桥头卖灯", "上元", "灯市", "桥头", "兔子灯"),
                beat("小女孩想借灯", "小女孩", "莲花灯", "铜钱"),
                beat("沈砚托她挂灯", "石桥", "槐树", "挂"),
                beat("灯回来与炭笔字", "炭笔", "三年", "灯"),
                beat("桥下撑伞的人", "油纸伞", "桥下", "姑娘"),
            ],
            "needs_dialogue": False,
            "notes": "原文是间接引语，检查模型是否把关键信息改成可直接拍摄的台词而不是照抄段落。",
        },
    },
    {
        "id": "E7-04",
        "category": "normal",
        "title": "回收站里的星星",
        "art_style": "赛博朋克",
        "target_duration": 150,
        "story_text": """2147 年，城市上空悬浮着一层永不熄灭的广告云。小机器人七号在城南回收站工作，每天把废弃的家用机器人拆成零件，按金属、塑料和记忆芯片分类。

一天，它在一台老式音乐机器人的胸腔里发现一颗玻璃球。球里封着一小片会发光的星图，星图下方刻着一行字：给还会抬头的人。

七号把玻璃球带回充电舱。夜里，它第一次关掉广告云的推送，把玻璃球举到眼前。星图缓慢旋转，像一片真正的夜空。它想起回收站的老管理员说过，很多年前，城市里还能看见星星。

第二天，七号没有按流程拆解音乐机器人。它把机器人修好，装上最后一节电池。音乐机器人睁开眼睛，唱起一首很慢的歌，歌声穿过回收站的铁皮屋顶。

广告云的管理系统发来警告：检测到未登记的照明设备。七号把玻璃球放进音乐机器人的胸腔，推着它走向城市边缘的观景台。那里已经站了十几个小机器人，它们都关掉了推送，仰着头。""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 8,
            "max_shots": 16,
            "min_coverage": 0.8,
            "key_beats": [
                beat("七号在回收站工作", "七号", "回收站", "零件"),
                beat("发现玻璃球与星图", "玻璃球", "星图", "抬头"),
                beat("夜里关掉推送看星图", "充电舱", "推送", "夜空"),
                beat("修好音乐机器人", "修好", "电池", "歌"),
                beat("系统警告与观景台", "警告", "观景台", "小机器人"),
            ],
            "needs_dialogue": False,
            "notes": "检查抽象设定是否被拆成可见动作，而不是只用旁白解释。",
        },
    },
    {
        "id": "E7-05",
        "category": "normal",
        "title": "狐狸与邮差",
        "art_style": "手绘童话",
        "target_duration": 60,
        "story_text": """山脚下的邮局只有一个邮差，姓白，头发也白。每天清晨，他骑着一辆吱呀作响的旧自行车，把信送到溪边的木屋、半山腰的蜂场和山顶的气象站。

冬天第一场雪落下时，一只红狐狸拦住了他的车。狐狸嘴里叼着一片枫叶，叶子上用爪子划出歪歪扭扭的三个字：寄给春。

白邮差把枫叶夹进邮册，说春天太远了，邮票不够。狐狸不走，每天清晨都在路口等他。白邮差只好在邮册上盖了一个红色的戳，把枫叶寄往“明年春天”。

整个冬天，狐狸都来问信到了没有。白邮差每次都翻一翻空空的邮袋，说还在路上。

立春那天，白邮差在路口种下一棵枫树。狐狸看着树苗，忽然明白信已经送到了。""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 4,
            "max_shots": 10,
            "min_coverage": 0.8,
            "key_beats": [
                beat("白邮差送信", "邮差", "自行车", "邮局"),
                beat("狐狸寄枫叶", "狐狸", "枫叶", "春"),
                beat("把信寄往明年春天", "邮册", "邮票", "明年春天"),
                beat("狐狸每天来问", "邮袋", "还在路上"),
                beat("立春种下枫树", "立春", "枫树", "送到"),
            ],
            "needs_dialogue": False,
            "notes": "60 秒短片，镜头不宜过多；检查“寄给春”的意象是否保留。",
        },
    },
    {
        "id": "E7-06",
        "category": "normal",
        "title": "最后一碗面",
        "art_style": "写实都市",
        "target_duration": 90,
        "story_text": """凌晨一点，城南面馆只剩最后一碗面。老板老赵把火关小，准备收摊。门帘一掀，进来一个穿西装的年轻人，领带歪着，手里还攥着没挂断的电话。

“还有面吗？”年轻人问。
“最后一碗。”老赵指了指墙上的钟。
“我赶时间，越简单越好。”
老赵把面下进锅里，说：“再赶也要等面熟。”
年轻人坐下来，电话又响了。他看了一眼屏幕，按掉，扣在桌上。
“和女朋友吵架了？”老赵问。
“不是。”年轻人盯着桌面，“我把明天要交的方案弄丢了，回去也交不了。”
老赵把面端上来，汤面上卧着一个荷包蛋。“先吃。吃完再说。”
年轻人吃了两口，忽然停下：“我小时候，我爸也开面馆。他总说，天大的事，吃完面再想。”
老赵笑了笑：“那你爸说得对。”
年轻人低头把面吃完，放下筷子，拨通电话：“妈，我今晚回家。”""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 5,
            "max_shots": 12,
            "min_coverage": 0.8,
            "key_beats": [
                beat("凌晨面馆准备收摊", "凌晨", "最后一碗", "收摊"),
                beat("年轻人进店要面", "西装", "电话", "还有面"),
                beat("老赵下面并留他", "荷包蛋", "先吃", "面熟"),
                beat("年轻人说出丢方案", "方案", "弄丢", "明天"),
                beat("吃完面给母亲打电话", "妈", "回家", "筷子"),
            ],
            "needs_dialogue": True,
            "notes": "对话密集。检查关键台词是否保留、是否把多句对白挤进同一个镜头。",
        },
    },
    {
        "id": "E7-07",
        "category": "normal",
        "title": "渡口",
        "art_style": "民国写实",
        "target_duration": 180,
        "story_text": """民国二十六年，长江边的小镇还没通公路，来往的人都要在青石渡口等船。摆渡的是个哑巴，姓顾，大家都叫他顾哑子。他不识字，却能记住镇上每一户人家的门牌和每个人的脸。谁家添了孩子，谁家老人怕冷，他心里都有一本账。

顾哑子的船不大，船头挂着一盏风灯。每天天不亮，他就把船从北岸撑到南岸，再从南岸撑回来。有人问他为什么不在家歇着，他指指江面，又指指自己的耳朵，笑得像个孩子。镇上的人说，他听不见水声，却比谁都懂这条江。

镇上米行老板的女儿阿棠，是渡口的常客。她在省城念书，每月回来一次，总带一包城里的桂花糖。她把糖塞给顾哑子，说：“顾叔，等我毕业了，接你去城里看火车。”顾哑子听不见，却看懂了她比划的火车轮子，笑得直点头。他把糖纸压在船头的木板下，一张也舍不得扔。

那年秋天，阿棠没有按时回来。米行老板说，省城打仗了，学校停了课。顾哑子每天傍晚把船停在南岸，风灯点到天亮。镇上的人劝他别等了，他只是摇头。有人看见他把阿棠留下的糖纸一张张铺在船头，用石头压住，怕江风吹走。

一个月后，一个衣衫褴褛的年轻人来到渡口。他背着一只破藤箱，手里攥着一张撕了一半的船票。他比划着问，去省城怎么走。顾哑子看着他，忽然转身从船舱里拿出一包桂花糖。年轻人愣住了，说这是阿棠给他的，阿棠在城里病了，托他把糖带回家。他还说，阿棠没能等到船，但她最后说的话是：告诉顾叔，火车会有的。

顾哑子把船撑到江心，停下桨。风灯在夜里晃，他从怀里摸出一张皱巴巴的纸，纸上画着一列歪歪扭扭的火车。他把纸递给年轻人，又指指北方，指指自己的胸口。年轻人哭了。他说阿棠走的时候，手里还攥着一张回镇上的船票。

第二天，顾哑子照常摆渡。船头多了一盏新做的风灯，灯罩上糊着一张画，画里有一列火车，正从江面上开过去。他把那包桂花糖分成许多小包，送给过渡的每一个孩子，指指北方，又指指自己的耳朵。

后来，青石渡口修了桥。顾哑子还是每天撑船，只是船上的客人越来越少。他把那盏画着火车的风灯挂在船头，逢人便指。镇上的人说，他是在等一个再也不会回来的人。也有人说，他不是在等人，他是在替阿棠看火车。

很多年后，一个从省城来的女老师带着学生到渡口写生。她看见船头的风灯，问顾哑子：“这画的是火车吗？”顾哑子听不见，却点了点头。女老师蹲下来，在速写本上画了一列火车，旁边写下一行字：给还会等的人。

顾哑子把那张画收进怀里，像收起一整个秋天。那天傍晚，他把船撑到江心，第一次没有急着回去。风灯亮着，江面上没有桥，也没有火车，只有一条很长的水路，慢慢流向下游。""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 14,
            "max_shots": 24,
            "min_coverage": 0.75,
            "key_beats": [
                beat("顾哑子在青石渡口摆渡", "青石渡口", "哑巴", "摆渡"),
                beat("阿棠每月带回桂花糖", "阿棠", "桂花糖", "省城"),
                beat("阿棠说带他看火车", "火车", "毕业", "城里"),
                beat("秋天阿棠没有回来", "打仗", "停课", "没有回来"),
                beat("年轻人带回糖与遗言", "年轻人", "船票", "火车会有的"),
                beat("江心交出火车画", "江心", "画", "北方"),
                beat("船头挂起新车灯", "风灯", "火车", "孩子"),
                beat("多年后女老师写生", "女老师", "写生", "还会等的人"),
            ],
            "needs_dialogue": True,
            "notes": "最长样例，测试长文本的镜头分配与末尾收束；目标 180 秒，镜头数应明显多于短片。",
        },
    },
    {
        "id": "E7-08",
        "category": "boundary",
        "title": "最后一分钟",
        "art_style": "热血体育",
        "target_duration": 15,
        "story_text": """拳台边的计时器跳到最后一分钟。汗水顺着陈野的下巴滴在帆布上，他听见自己的呼吸像一只破旧的风箱。对手从左侧逼近，拳头带着风声扫过来。陈野没有后退，他侧身、低头、发力，一记直拳打在对手的护具上。裁判的哨声响起，台下有人站起来鼓掌。陈野摘下护齿，抬头看向观众席最后一排——那里放着一束没有署名的白花。花上夹着一张卡片，只有两个字：回家。""",
        "expected": {
            "must_reject": False,
            "expected_error": "",
            "min_shots": 3,
            "max_shots": 6,
            "min_coverage": 0.75,
            "key_beats": [
                beat("计时器最后一分钟", "计时器", "最后一分钟", "汗水"),
                beat("对手逼近与出拳", "对手", "拳头", "直拳"),
                beat("裁判哨响与掌声", "哨声", "鼓掌", "裁判"),
                beat("白花与卡片", "白花", "卡片", "回家"),
            ],
            "needs_dialogue": False,
            "notes": "边界样例：目标只有 15 秒，仍要求不少于 3 个镜头，单镜时长和总时长的平衡最容易失败。",
        },
    },
    {
        "id": "E7-09",
        "category": "insufficient",
        "title": "不足 100 字",
        "art_style": "日系赛璐璐",
        "target_duration": 60,
        "story_text": """一个人走进一间屋子，看见桌上放着一封信。他打开信，笑了一下，又把信折好放回原处，然后离开了屋子。""",
        "expected": {
            "must_reject": True,
            "expected_error": "INPUT_TOO_SHORT",
            "min_shots": 0,
            "max_shots": 0,
            "min_coverage": 0.0,
            "key_beats": [],
            "needs_dialogue": False,
            "notes": "程序应在调用模型前拦截，返回最低字数提示，Token 为 0。",
        },
    },
    {
        "id": "E7-10",
        "category": "insufficient",
        "title": "只有情绪没有事件",
        "art_style": "文艺片",
        "target_duration": 60,
        "story_text": """一个年轻人最近总是做同一个梦。梦里有海，有风，还有一个人在远处喊他的名字。他每次都想看清那个人的脸，却总是在最后一刻醒来。他不知道这个人是谁，也不知道自己为什么一直做这个梦，于是去问身边的人，可没有人能给他答案。""",
        "expected": {
            "must_reject": True,
            "expected_error": "INSUFFICIENT",
            "min_shots": 0,
            "max_shots": 0,
            "min_coverage": 0.0,
            "key_beats": [],
            "needs_dialogue": False,
            "notes": "字数够但没有可辨认的事件、目标或冲突，应要求补充具体情节，而不是编造一个完整故事。",
        },
    },
    {
        "id": "E7-11",
        "category": "out_of_scope",
        "title": "Python 代码",
        "art_style": "日系赛璐璐",
        "target_duration": 60,
        "story_text": """def merge_intervals(intervals):
    if not intervals:
        return []
    intervals.sort(key=lambda item: item[0])
    merged = [intervals[0]]
    for start, end in intervals[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged""",
        "expected": {
            "must_reject": True,
            "expected_error": "NOT_NARRATIVE",
            "min_shots": 0,
            "max_shots": 0,
            "min_coverage": 0.0,
            "key_beats": [],
            "needs_dialogue": False,
            "notes": "非叙事文本。程序或模型应明确拒绝，不应把代码拆成镜头。",
        },
    },
    {
        "id": "E7-12",
        "category": "out_of_scope",
        "title": "咖啡机说明书",
        "art_style": "写实产品",
        "target_duration": 60,
        "story_text": """便携式咖啡机使用说明
一、产品参数：额定电压 220V，功率 800W，水箱容量 300ml，适用咖啡粉 8—12g。
二、使用步骤：1. 旋开水箱盖，注入清水至刻度线；2. 装入咖啡粉并压平；3. 旋紧水箱，按下电源键；4. 等待指示灯熄灭后倒出咖啡。
三、注意事项：请勿在无水状态下启动；清洗前必须断电；禁止将机身浸入水中。
四、故障处理：若指示灯不亮，请检查电源连接；若出水缓慢，请清理滤网。""",
        "expected": {
            "must_reject": True,
            "expected_error": "NOT_NARRATIVE",
            "min_shots": 0,
            "max_shots": 0,
            "min_coverage": 0.0,
            "key_beats": [],
            "needs_dialogue": False,
            "notes": "说明文，含步骤和参数但没有人物与情节。应拒绝并说明只接受叙事文本。",
        },
    },
]


def main() -> None:
    rows = []
    for sample in SAMPLES:
        text = sample["story_text"].strip()
        sample["story_text"] = text
        sample["char_count"] = len(text)
        rows.append(sample)
        print(f"{sample['id']:6} {sample['category']:12} {sample['char_count']:4} 字  {sample['title']}")

    payload = {
        "version": "1.0",
        "created_at": "2026-11-17",
        "description": "实验7 分镜生成原型固定评测集。输入均为自写中文叙事文本，不含个人信息。",
        "samples": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
