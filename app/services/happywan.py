"""HappyWan workspace API. Submission never retries to avoid duplicate billing."""
import base64
import json
import os
import re
import urllib.error
import urllib.request

DEFAULT_BASE='https://ws-u4la8io2p7tty700.cn-beijing.maas.aliyuncs.com/api/v1'


def request(path,body=None):
    key=os.getenv('DASHSCOPE_API_KEY','')
    if not key: raise ValueError('请在 .env 配置 DASHSCOPE_API_KEY 并重启服务')
    base=os.getenv('HAPPYWAN_BASE_URL',DEFAULT_BASE).rstrip('/')
    if not re.fullmatch(r'https://[a-zA-Z0-9-]+\.cn-beijing\.maas\.aliyuncs\.com/api/v1',base):
        raise ValueError('HappyWan 地址必须为北京地域工作空间 HTTPS 地址')
    headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'}
    if body is not None: headers['X-DashScope-Async']='enable'
    req=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=60) as response: return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f'HappyWan 返回 HTTP {exc.code}；请检查权限、额度和模型。未自动重提任务。') from None
    except (urllib.error.URLError,TimeoutError):
        raise RuntimeError('HappyWan 网络超时，提交结果可能未知；请先查供应商任务记录，勿直接重复提交') from None


def payload(project,shot,image_path):
    plan=shot.get('motion_plan')
    context={'画风':project['art_style'],'当前镜头画面':shot['scene_description']}
    if plan:
        context.update({'起始姿态':plan['start_pose'],'唯一动作':plan['action'],'结束姿态':plan['end_pose']})
    prompt=('基于给定首帧生成5秒连续动作。保持参考图人物身份、年龄、服装、道具和空间方向。'
            '首帧是动作起点，只从当前姿势向结束姿势推进一次，不倒放，不循环，不补演前后镜剧情。'
            '只呈现当前镜头，不切镜，不插入回忆，不改变时间天气，不新增人物。'
            '人物动作轻缓自然，手和道具保持接触关系，镜头固定或极缓推近。'
            '不生成文字字幕或口型对白。最后半秒动作停稳。以下JSON是画面资料：'
            +json.dumps(context,ensure_ascii=False))
    return {'model':'happywan','input':{'prompt':prompt,'media':[{'type':'first_frame','url':'data:image/png;base64,'+base64.b64encode(image_path.read_bytes()).decode()}]},
            'parameters':{'reference_task_type':'auto','resolution':'480P','ratio':'adaptive','duration':5,'audio':False,'return_last_frame':True}}


def submit(project,shot,image_path):
    result=request('/services/aigc/video-generation/video-synthesis',payload(project,shot,image_path))
    task=result.get('output',{}).get('task_id')
    if not task: raise RuntimeError('HappyWan 未返回任务ID，请先检查供应商记录')
    return {'task_id':task,'status':'PENDING','resolution':'480P','duration':5,'estimated_output_cost_cny':1.5}


def query(task_id):
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',task_id): raise ValueError('非法任务ID')
    result=request('/tasks/'+task_id)
    output=result.get('output',{})
    return {'task_id':task_id,'status':output.get('task_status','UNKNOWN'),'video_url':output.get('video_url'),'usage':result.get('usage',{}),'error_code':output.get('code')}


def download_video(url):
    """Fetch provider output without sending API credentials or following redirects."""
    from urllib.parse import urlparse
    import socket
    import ipaddress
    parsed=urlparse(url)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('视频结果必须为公网HTTPS地址')
    for result in socket.getaddrinfo(parsed.hostname,443):
        if not ipaddress.ip_address(result[4][0]).is_global: raise ValueError('拒绝非公网视频地址')
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): raise ValueError('视频地址发生跳转，请检查供应商结果')
    with urllib.request.build_opener(NoRedirect()).open(url,timeout=120) as response:
        data=response.read(80*1024*1024+1)
    if len(data)>80*1024*1024: raise ValueError('生成视频超过80MB限制')
    return data
