"""OpenAI-style chat completions adapter. No references to mutable world objects."""
import base64
from io import BytesIO
import json
import ipaddress
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler
from urllib.error import HTTPError, URLError
from PIL import Image, ImageOps

import landform
import scenery
import creation
import vision
import council
import civic
import institutions
import weave
import wishes
from simulation import DEFAULT, MODES, FOCUS, valid_laws, LIMITS

LOCAL = 'http://127.0.0.1:11435/v1'
DIRECT = 'http://127.0.0.1:11434/v1'
LOCAL_MODEL = 'qwen3.5-4b-agent'
WISH_MODEL = 'gemma4:e2b-it-qat'
SMALL = 'wanxiang-qwen:0.8b'
CONFIG = dict(url=LOCAL,model=LOCAL_MODEL,context=16384,strict=True)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None


def endpoint(url):
    u=urlsplit(url)
    if not u.hostname or u.username or u.password or u.query or u.fragment:
        raise ValueError('请填写不含密钥和查询参数的 Base URL')
    try:
        local=ipaddress.ip_address(u.hostname).is_loopback
    except ValueError:
        local=u.hostname=='localhost'
    if not (u.scheme=='https' or (local and u.scheme=='http')):
        raise ValueError('远程服务须使用 HTTPS，本机可使用 HTTP')
    return url.rstrip('/')+'/chat/completions'


def picture(path):
    with Image.open(path) as img:
        if img.width*img.height>36_000_000:
            raise ValueError('图片过大')
        img.thumbnail((768,768))
        b=BytesIO()
        ImageOps.exif_transpose(img).convert('RGB').save(b,'JPEG',quality=85)
    return 'data:image/jpeg;base64,'+base64.b64encode(b.getvalue()).decode()


def wish_config(config):
    """Auto-detect only for the stock, local profile. Never change the caller's model."""
    choice=config.get('wish_model','auto')
    if config['url'].rstrip('/') not in (LOCAL,DIRECT) or choice=='main':return config
    if choice==WISH_MODEL:return dict(config,model=WISH_MODEL)
    if config['model']!=LOCAL_MODEL:return config
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(config['url'].rstrip('/')+'/models',timeout=2) as r:
            if any(x.get('id')==WISH_MODEL for x in json.loads(r.read(65536))['data']):
                return dict(config,model=WISH_MODEL,object_model=config['model'])
    except (ValueError,KeyError,TypeError,OSError,AttributeError):pass
    return config


def require_local(config):
    if (config['url'].rstrip('/') not in (LOCAL,DIRECT) or
            config['model'] not in (LOCAL_MODEL,LOCAL_MODEL+':latest','qwen3.5:4b','gemma4:e4b','gemma4:e2b','gemma4:e2b-it-qat','qwen2.5-coder:7b',SMALL,'qwen3.5:0.8b')):
        raise ValueError('自主演化仅支持本机预设端口和受支持的本地模型')

def unique(pairs):
    obj=dict(pairs)
    if len(obj)!=len(pairs):
        raise ValueError('重复字段')
    return obj

def schema(task):
    fields={'reason':{'type':'string'}}
    if task in wishes.PROMPTS:fields.update(wishes.fields(task))
    if task=='customs':fields.update(institutions.fields())
    if task=='innovation':fields.update(weave.fields())
    if task=='strategy':
        fields.update(first=dict(type='string',enum=list(civic.POLICIES)),
                      second=dict(type='string',enum=list(civic.POLICIES)),
                      reason=dict(type='string',minLength=1,maxLength=50))
    if task=='council':
        fields.update(action=dict(type='string',enum=list(council.ACTIONS)),
                      reason=dict(type='string',minLength=1,maxLength=50))
    if task=='creation':
        fields.update(creation.schema())
    if task=='vision':
        fields.update(vision.fields())
    if task=='scenery':
        fields.update(scenery.schema())
    if task=='terrain':
        fields.update(region=dict(type='string',enum=list(landform.REGIONS)),
                      action=dict(type='string',enum=list(landform.ACTIONS)),
                      strength=dict(type='integer',minimum=1,maximum=2),
                      reason=dict(type='string',minLength=1,maxLength=50))
    if task=='laws':
        fields['mode']={'type':'string','enum':list(MODES)}
        for k,(lo,hi) in LIMITS.items():
            fields[k]={'type':'integer','minimum':lo,'maximum':hi}
    if task=='plan':
        fields['focus']={'type':'string','enum':list(FOCUS)}
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)


def parse(raw,task):
    if task in ('customs','innovation') and (type(raw)!=str or len(raw)>8192):raise ValueError('制度提案过长')
    if task=='strategy' and (type(raw)!=str or len(raw)>1024):raise ValueError('方针提案无效')
    if task=='council' and (type(raw)!=str or len(raw)>1024):
        raise ValueError('议事提案无效')
    if task=='terrain' and (type(raw)!=str or len(raw)>1024):
        raise ValueError('地势提案格式无效')
    raw=raw.strip()
    if task!="terrain" and raw.startswith('\x60\x60\x60'):
        raw=raw.partition('\n')[2].rsplit('\x60\x60\x60',1)[0]
    data=json.loads(raw,object_pairs_hook=unique)
    if type(data)!=dict or set(data)!=set(schema(task)['properties']):
        raise ValueError('返回字段不合规')
    text=data.pop('reason')
    if not isinstance(text,str) or not text.strip():
        raise ValueError('模型缺少说明')
    if task in ('customs','innovation'):
        (weave.compile_model if task=='innovation' else institutions.validate)(data)
        if len(text)>80 or not text.isprintable() or set('<>&')&set(text):raise ValueError('制度说明无效')
    if task=='strategy' and (any(data[k] not in civic.POLICIES for k in ('first','second'))
            or len(text)>50 or not text.isprintable() or '<' in text or '>' in text):
        raise ValueError('文明方针超出允许范围')
    if task=='council' and (type(data['action'])!=str or data['action'] not in council.ACTIONS
            or len(text)>50 or not text.isprintable() or '<' in text or '>' in text):
        raise ValueError('聚落提案超出范围')
    if task=='terrain' and (data['region'] not in landform.REGIONS or data['action'] not in landform.ACTIONS
            or type(data['strength'])!=int or data['strength'] not in (1,2)
            or len(text)>50 or not text.isprintable() or '<' in text or '>' in text):
        raise ValueError('地势提案超出范围')
    if task=='laws' and not valid_laws(data):
        raise ValueError('模型法则不符合游戏范围')
    if task=='plan' and data['focus'] not in FOCUS:
        raise ValueError('无效方向')
    if task=='scenery':
        scenery.validate(data)
    if task=='creation':
        creation.validate_model(data)
    return data,' '.join(text.split())[:120]


VOTES={'A':'覆土保墒','B':'封山育林','C':'传授技艺'}


def ballot(snapshot):
    """Few-shot classification for the small text model, without a prose channel."""
    messages=[dict(role='system',content='判断聚落需求。干旱保墒选A，荒芜育林选B，繁荣教学选C。仅回答一个大写字母。')]
    def question(water,plants):
        return dict(role='user',content=f'水分{water}，植被{plants}。聚落需要哪种方案？')
    for wet,green,choice in [('缺水','茂盛','A'),('充足','稀少','B'),('充足','茂盛','C')]:
        messages.extend([question(wet,green),dict(role='assistant',content=choice)])
    messages.append(question('缺水' if snapshot['土壤水分百分比']<36 else '充足',
                             '稀少' if snapshot['植被百分比']<50 else '茂盛'))
    if snapshot.get('治理方针'):
        messages[-1]['content']+=' 当地方针为'+snapshot['治理方针']+'，环境需要优先。'
    return messages


def read_ballot(raw,snapshot):
    if type(raw)!=str or raw.strip() not in VOTES:
        raise ValueError('议事表决无效')
    action=VOTES[raw.strip()]
    if action not in snapshot['可选行动']:
        raise ValueError('该议案不符合当地条件')
    focus={'A':'优先减缓水分流失','B':'优先恢复林地','C':'优先积累知识'}[raw.strip()]
    return {'action':action},'评议时水分 {土壤水分百分比}%、植被 {植被百分比}%，'.format(**snapshot)+focus+'。'


def request(config,key,task,snapshot,text='',image=''):
    if task in ('terrain','council','customs','innovation'):
        require_local(config)
        key,text,image='ollama',text if task in ('customs','innovation') else '',''
    url=endpoint(config['url'])
    fmt=schema(task)
    if task in wishes.PROMPTS:wishes.constrain(fmt,task,text)
    if task=='physics':
        import re
        effect=re.findall(r'(?:增加|提高|降低|侵蚀|减少|补充|促进|滋养|损失|增强)[^，。；]{0,8}?(水分|地势|植被)',text)
        if effect:fmt['properties']['target']['enum']=[effect[-1]]
        if '扩散' in text:fmt['properties']['diffusion']['minimum']=1
        if re.search('侵蚀|减少|降低',text):fmt['properties']['amount']['maximum']=-1
        elif re.search('滋养|增加|提高|促进|补充',text):fmt['properties']['amount']['minimum']=1
    if task=='scenery' and '本段指定方位' in snapshot:
        fmt['properties']['region']['enum']=[snapshot['本段指定方位']]
    if task=='innovation':
        if snapshot.get('玩家拟订'):
            fmt['properties']['rules']['items']['properties']['value']['maximum']=100
        fmt['properties']['use']['enum']+=snapshot['已有职业']
        fmt['properties']['inputs']['items']['properties']['item']=dict(type='string',enum=snapshot['可用材料'])
    if task=='vision':vision.constrain(fmt,snapshot,text)
    if task=='council':
        fmt['properties']['action']['enum']=snapshot['可选行动']
    prompt={**wishes.PROMPTS,'innovation':weave.PROMPT,'customs':institutions.PROMPT,'strategy':'为一个聚落制定前后各六步的两阶段方针。结合本地优先级、库存、缺粮、战乱和玩家目标。屯田保粮，工造促进采矿与工具，守土加强守卫，通商鼓励交换，兴学增加传艺。不可虚构事实。',
            'council':council.PROMPT,'vision':vision.PROMPT,'creation':creation.PROMPT,'scenery':scenery.PROMPT,'terrain':'根据区域采样[相对海拔,水分,植被,人口密度]提议一次小幅地形演化。从可选区域中选择一处及一种作用，强度1或2。',
            'laws':'将玩家愿景与图像转为世界参数。mode体系，rain降雨百分比，heat摄氏气温，gravity重力百分比，power体系强度百分比。未指定的保留输入值。',
            'plan':'若快照后附有玩家愿景，优先选择符合愿景的方向，否则根据环境推荐。拓土促进地壳隆起和扩张，繁育促进植被，求知在人类定居后促进知识增长，均衡保持自然演化。不可更改世界法则。请说明取舍。',
            'story':'依据状态写一句中文世界纪事，不虚构人口、文明或事件。'}[task]
    if task not in wishes.PROMPTS and task not in ('terrain','council','scenery','creation','vision','strategy','customs','innovation'):
        prompt+=' 玩家明确指定的体系优先于快照。灵气属于仙侠，魔法属于玄幻。'
    prompt+=' 用一句不超过50字的中文填写reason。只返回符合以下结构的JSON对象。'+json.dumps(fmt,ensure_ascii=False)
    content=json.dumps(snapshot,ensure_ascii=False)+'\n'+text[:800]
    if task=='scenery':
        content+='\n请使用与描述匹配的几何形状逐层设计。' + scenery.PROMPT
    if task=='scenery' and '本段指定方位' in snapshot:
        content+=' 环的宽深均为半径，须小于中心至最近边缘的距离，否则无法闭合。'
    if task in ('creation','vision'):
        content+='\n地点、名称、通道约束：'+json.dumps(creation.specified(text),ensure_ascii=False)
        if image:
            content+='\n按配图的轮廓与颜色设计形态。'
        content+='\n规则的 if 为条件属性名，min 为达到的最低值，无条件时用空串和 0。every=1 表示每次触发，radius 默认 4，at 默认起点。'
        if '树' in text:
            content+='\n完整树形由单个枝叶层长成，无需立柱。推荐半径30、高度90、分枝18。'
        content+='\n按玩家的材质和形状选择层。每步变化、点击效果等要分别写入独立的规则，未要求数值效果时 rules 使用 []。'
    if image:
        content=[dict(type='text',text=content),dict(type='image_url',image_url=dict(url=image))]
    body=dict(model=config['model'],stream=False,max_tokens=3000 if task in ('vision','creation') else 1100 if task=='scenery' else 400,temperature=.25,
              messages=[dict(role='system',content=prompt),dict(role='user',content=content)])
    if task in wishes.PROMPTS:body.update(temperature=.1,max_tokens=2400 if task=='sweep' else 1600)
    if task=='innovation':body.update(temperature=.55,max_tokens=1300)
    if task=='customs':body.update(temperature=.45,max_tokens=960)
    if task=='council':body.update(temperature=0,max_tokens=160)
    compact=task=='council' and config['model'] in (SMALL,'qwen3.5:0.8b')
    if compact:
        # Validate the single vote locally. JSON generation biased this model
        # toward the first enum member, irrespective of growing conditions.
        body.update(messages=ballot(snapshot),max_tokens=12)
    elif config['strict'] or task in wishes.PROMPTS or task in ('terrain','council','strategy','customs','innovation'):
        body['response_format']=dict(type='json_schema',json_schema={'name':'evolution','strict':True,'schema':fmt})
    if config['url'].rstrip('/') in (LOCAL,DIRECT):
        body.update(think=False,reasoning_effort='none',options={'num_ctx':config['context']},
                    chat_template_kwargs={'enable_thinking':False})
    headers={'Content-Type':'application/json'}
    if key:
        headers['Authorization']='Bearer '+key
    req=Request(url,data=json.dumps(body).encode(),headers=headers)
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=120 if task in wishes.PROMPTS or task in ('scenery','creation','vision') else 45) as r:
            payload=r.read(512*1024+1)
            if len(payload)>512*1024:
                raise ValueError('模型响应过长')
            answer=json.loads(payload,object_pairs_hook=unique)
        raw=answer['choices'][0]['message']['content']
        if compact:return read_ballot(raw,snapshot)
        data,reason=parse(raw,task)
        if task=='council' and data['action'] not in snapshot['可选行动']:
            raise ValueError('方案不符合当地条件')
        if task=='vision':
            if '本段指定方位' in snapshot:
                for s in data['stages']:
                    if s['effect']=='无' or s['delta']==0:s.update(effect='无',delta=0)
            data=vision.compile_plan(data,text,snapshot)
        return data,reason
    except HTTPError as e:
        raise ValueError(f'模型服务返回 HTTP {e.code}，请检查地址、密钥和输出格式') from None
    except (URLError, OSError):
        raise ValueError('模型连接失败或超时，模拟仍在本机运行') from None
    except (KeyError,TypeError,IndexError,AttributeError,json.JSONDecodeError):
        raise ValueError('模型响应不合规，已忽略') from None
