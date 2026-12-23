"""Player authored recipes. Models supply data, never executable Python or GLSL."""
import copy
import sweep
import objmesh
import re
import numpy as np
import chronicle
import ecology
import intent
import vision
import rules

PRIMITIVES=('枝叶','立柱','球体','锥体','光环','晶簇','岩台','楼阁','光带')
TIMES=('成形','每步','有人时','使用','抵达','返回','居民往来')
FIELDS=('知识','能量','水分','植被','地势','人口','往来次数')
PART={'x':(-60,60),'y':(-60,60),'z':(0,120),'radius':(1,55),'height':(1,120),'count':(1,24)}
PROMPT="""把玩家原文编译成游戏中真实、可交互的三维造物与规则。保留地点、主体、功能和指定名称。
name为造物名称，region指定方位，无方位用中部。scale为总尺度百分数，宏伟奇观用100。steps是成形步数。
parts是自下而上叠放的几何层，每层可独立组合。x/y是相对中心的水平偏移，z为底部高度，radius为半径，height为高度，全以100为一个单位。count表示枝数、晶体数或环形重复数，单体用1。color是#RRGGBB。枝叶只用于树木，晶簇用于水晶，楼阁用于建筑，岩台用于岛屿，立柱锥体可搭建高塔。主体从地表z=0开始。
若要求通行，destination填另一端的地名，action为玩家点击时的动词。通道自动在z=100生成浮空落脚点，附近有可达居民时自动往来，不需要额外规则。无通行时destination用空字符串，若有互动则action为动词，否则为空。无视自然物理限制，悬浮物底层z必须大于20。
rules为执行效果列表。when取成形、每步、有人时、使用、抵达、返回、居民往来。使用在点击action时触发。target取知识、能量、水分、植被、地势，或玩家明确命名的新数值属性，delta为非零变化量，水分植被用百分点，地势用千分之一单位。严格只添加明说的效果，不得擅自修改地势、能量或知识。纯装饰或仅通行用空规则。无法落实的功能在reason中直说。"""


def management(text):
    """Only explicit management commands may open an existing design."""
    text=re.sub(r'^(?:请|帮我|请帮我)\s*','',text.strip()).rstrip('。！!')
    delete='删除|移除|删掉|去掉|销毁'
    edit='修改|编辑|更改|调整'
    op=re.fullmatch(rf'({delete}|{edit})\s*(.*)',text)
    if op:
        action,name=op.groups()
    else:
        op=re.fullmatch(rf'(?:把|将)?(.+?)\s*({delete}|改名为|重命名为|更名为|改名叫|移动到|移到)\s*(.*)',text)
        if not op:return
        name,action,extra=op.groups()
        if re.fullmatch(delete,action):
            if extra:return
        else:
            name+=action+extra
    name=name.strip()
    if re.fullmatch(delete,action):
        return 'delete',name.strip('「」“”" '),''
    change=re.fullmatch(r'(.+?)\s*(改名为|重命名为|更名为|改名叫|移动到|移到)\s*(.+)',name)
    if change:
        name,what,value=change.groups()
        return ('move' if '移' in what else 'rename'),name.strip('「」“”" '),value.strip('「」“”" ')
    return 'edit',name.strip('「」“”" '),''


def specified(text):
    """Extract explicit constraints without requiring a particular landmark."""
    text=re.sub(r'\s+','',text)
    out={}
    region=next((k for k in intent.REGIONS[6:] if k in text),None)
    if not region:
        region=next((k for k,v in intent.DIRECTIONS.items() if re.search(v,text)),None)
    if region:
        out['region']=region
    name=re.search(r'(?:名为|取名|叫做|命名为|叫)([“「"]?)('+intent.NAME_RE+')',text)
    if name:
        out['name']=name[2] if name[1] else name[2].split('的',1)[0]
    else:
        name=re.search(r'(?:长出|生长|出现|建造|生成|生出|建起|种下)(?:出|了)?一[棵座根扇个株片条]?(?:名为)?([\u3400-\u9fff]{2,12})(?:[，,。]|$)',text)
        if name:out['name']=name[1]
    end=re.search(r'(?:通往|前往|抵达|直达|传送到|连接到|通向)[“「"]?([\u3400-\u9fffA-Za-z0-9]{1,12}?)(?:[”」"，,。]|的|$)',text)
    if end:
        out['destination']=end[1]
    elif re.search('天人通道|人天通道|天地通道|天人两界|天界.*(?:通道|通路)|人间与天界',text):
        out['destination']='天界'
    return out


def reconcile(text,p):
    p=copy.deepcopy(p)
    p.update(specified(text))
    if p.get('destination') and not p.get('action'):
        p['action']='通行'
    # A model may use count=1 to mean one tree. The renderer expects branch count.
    for d in p['parts']:
        if d['kind']=='枝叶' and d['count']==1 and not re.search('枝|枯|稀疏|独木',text):
            d['count']=min(22,max(8,d['height']//5))
    if not re.search('浮空|悬浮|空中|凌空|漂浮|天上|云端|悬空|悬在',text):
        bottom=min(d['z'] for d in p['parts'])
        for d in p['parts']:d['z']-=bottom
    if re.search('生长|长出|逐渐|慢慢|渐渐',text) and not re.search(r'\d+\s*步|瞬间|立刻',text):
        p['steps']=max(12,p['steps'])
    duration=re.search(r'(\d+)\s*步(?:内|后)?(?:成形|长成|完成)',text)
    if duration and 'stages' not in p:p['steps']=int(duration[1])
    # Preserve explicitly named variables even if the model substituted a
    # familiar built-in metric. Apply no unrequested periodic numeric effect.
    clauses=re.split('[，,、。；;]',re.sub(r'\s+','',text))
    periodic={}
    for i,clause in enumerate(clauses):
        m=re.fullmatch(r'每步(增加|产生|积累|生成|获得|减少|消耗)(\d+)?(?:点)?([\u3400-\u9fffA-Za-z_]{1,12})',clause)
        if not m or (i and re.search('若|当|达到|超过|至少|条件',clauses[i-1])):
            continue
        sign=-1 if m[1] in ('减少','消耗') else 1
        periodic[m[3]]=sign*int(m[2] or 1)
    if periodic:
        kept=[]
        for r in p['rules']:
            # A periodic grant starts on the formation step. Do not count it
            # twice if the model also used it as an unsolicited initial grant.
            if (r['when']=='成形' and r['target'] in periodic
                    and not re.search('成形时|成形后|建成时|建成后|初始|首次|诞生时|开局|额外',text)):
                continue
            if r['when']!='每步' or r.get('if'):
                kept.append(r)
            elif r['target'] in periodic:
                r['delta']=periodic.pop(r['target'])
                kept.append(r)
            elif r['target'] in text:
                kept.append(r)
        p['rules']=[dict(when='每步',target=k,delta=v) for k,v in periodic.items()]+kept
    # A literal named operation with a numeric reward and optional threshold
    # takes priority over a model guess, including an omitted condition.
    for i,clause in enumerate(clauses):
        m=re.fullmatch(r'(?:点击|使用|按下)[“「"]?([\w·-]{1,14}?)[”」"]?(?:时|后)?(增加|获得|消耗|减少)(\d+)点?([\u3400-\u9fffA-Za-z_]{1,16})',clause)
        if not m:continue
        cond=re.fullmatch(r'当?([\w·-]{1,16}?)(?:达到|至少|>=|≥)(\d+)点?(?:时|后)?',clauses[i-1]) if i else None
        if i and not cond and re.search('若|当|达到|超过|至少|条件',clauses[i-1]):continue
        p['action']=m[1]
        effect=dict(when='使用',target=m[4],delta=int(m[3])*(-1 if m[2] in ('消耗','减少') else 1))
        if cond:effect.update({'if':cond[1],'min':int(cond[2])})
        p['rules']=[r for r in p['rules'] if (r['when'],r['target'])!=('使用',m[4])]
        p['rules'].append(effect)
    if p['destination'] and not re.search('增加|生成.*点|生机|滋养|积累|恢复|减少|每步|提升|灵气|能量|知识|水分|改变|赋予|每次|获得|消耗|扣除|消减|触发|奖励|给予|赠送|收集|点数|[+-]',text):
        p['rules']=[]
    validate(p)
    return p


def obj(fields):
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)


def schema():
    def num(lo,hi):return dict(type='integer',minimum=lo,maximum=hi)
    def word(n):return dict(type='string',maxLength=n)
    def one(options):return dict(type='string',enum=list(options))
    part=obj(dict(kind=one(PRIMITIVES),color=dict(type='string',pattern='^#[0-9a-fA-F]{6}$'),
                  **{k:num(*v) for k,v in PART.items()}))
    rule=obj(dict(when=one(TIMES),target=word(16),delta=num(-100,100),
                  **{'if':word(16),'min':num(-999999,999999),'every':num(1,100000),
                     'radius':num(1,36),'at':one(('起点','终点'))}))
    return dict(name=word(24),region=one(intent.REGIONS),steps=num(1,96),scale=num(10,120),
                action=word(14),destination=word(16),
                parts=dict(type='array',items=part,minItems=1,maxItems=12),
                rules=dict(type='array',items=rule,maxItems=12))


def check(ok,msg):
    if not ok:
        raise ValueError(msg)


def word(s,n):
    return isinstance(s,str) and len(s)<=n and s.isprintable() and not re.search('[<>]',s)


def validate_model(p):
    if p.get('destination') and p.get('action')=='':
        p['action']='通行'
    # Some local models put a threshold expression in the attribute field.
    # Accept only an integer lower bound, never evaluate an expression.
    if isinstance(p.get('rules'),list):
        for r in p['rules']:
            if not isinstance(r,dict) or not isinstance(r.get('if'),str):
                continue
            m=re.fullmatch(r'([^<>≥≤=]{1,16}?)\s*(>=|≥|>|达到|至少)\s*(-?\d{1,9})点?',r['if'])
            if m:
                n=int(m[3])+(m[2]=='>')
                check(r.get('min',0) in (0,n),'模型给出了冲突的触发条件')
                r['if'],r['min']=m[1].strip(),n
    validate(p)


def validate(p):
    check(type(p)==dict and set(schema())<=p.keys()<=set(schema())|{'xy','end','stages'},'请检查造物字段')
    if 'stages' in p:
        vision.validate(p['stages'])
        check(p['steps']==len(p['stages'])*vision.UNITS,'模型路径按阶段年数演化，不能改为固定步数')
    check(p['region'] in intent.REGIONS and word(p['name'],24) and p['name'].strip(),'请指定造物名称与方位')
    check(word(p['action'],14) and word(p['destination'],16),'操作或目的地名称无效')
    check(type(p['steps'])==int and 1<=p['steps']<=96 and type(p['scale'])==int and 10<=p['scale']<=120,'成形步数 1 至 96，尺度 10 至 120')
    for k,n in [('xy',2),('end',3)]:
        if k in p:
            check(type(p[k])==list and len(p[k])==n and all(type(v)==int and abs(v)<=100 for v in p[k]),'坐标为 -100 到 100 的整数')
    check(type(p['parts'])==list and 1<=len(p['parts'])<=12,'需要 1 至 12 个形态层')
    budget=0
    imported=False
    for d in p['parts']:
        if isinstance(d,dict) and d.get('kind')=='网格':
            check(not imported,'每个造物最多一个外部网格')
            objmesh.geometry(d)
            imported=True
            continue
        if isinstance(d,dict) and d.get('kind')=='曲面':
            check('surface' in d and sweep.wrap(d['surface'])==d,'曲面包围范围不匹配')
            budget+=d['surface']['copies']
            check(budget<=24,'每个造物最多 24 条曲面副本')
            continue
        check(type(d)==dict and d.keys()==set(PART)|{'kind','color'} and d['kind'] in PRIMITIVES,'形态层字段不正确')
        check(isinstance(d['color'],str) and re.fullmatch('#[a-fA-F0-9]{6}',d['color']),'颜色请用 #RRGGBB')
        for k,(lo,hi) in PART.items():
            check(type(d[k])==int and lo<=d[k]<=hi,f'{k} 取值应为 {lo} 至 {hi}')
    check(type(p['rules'])==list and len(p['rules'])<=12,'最多允许 12 条规则')
    for r in p['rules']:
        check(type(r)==dict and {'when','target','delta'}<=r.keys()<={'when','target','delta','if','min','every','radius','at'},'规则字段无效')
        check(r['when'] in TIMES and word(r['target'],16) and r['target'].strip(),'请检查触发时机与效果名')
        check(r['target'] not in ('人口','往来次数'),'人口与往来次数只能作为条件')
        check(type(r['delta'])==int and 0<abs(r['delta'])<=100,'变化量范围为 -100 到 100，不能为 0')
        check(word(r.get('if',''),16) and type(r.get('min',0))==int and abs(r.get('min',0))<=10**9,'条件格式无效')
        check(type(r.get('every',1))==int and 1<=r.get('every',1)<=100000,'执行间隔无效')
        check(type(r.get('radius',4))==int and 1<=r.get('radius',4)<=36 and r.get('at','起点') in ('起点','终点'),'影响范围无效')
        if r['when'] in ('抵达','返回','居民往来'):
            check(p['destination'],'通行规则需要目的地')
        if r['when']=='使用':
            check(p['action'],'使用规则需要操作名称')
    if p['destination']:
        check(p['action'],'请为通道命名操作按钮')


def place(w,p):
    k=w.size//2
    if 'xy' in p:
        xy=[round(v*.01*k) for v in p['xy']]
        check(rules.exists(w,xy),'该处疆域尚未生成，请选择已形成的位置')
        return xy
    region=p['region']
    return [round((int(a in region)-int(b in region))*k*.63) for a,b in [('东','西'),('北','南')]]


def describe(r):
    cond=f'当{r["if"]} ≥ {r.get("min",0)} 时，' if r.get('if') else ''
    period=f'每 {r["every"]} 次触发一次' if r.get('every',1)>1 else ''
    return f'{r["when"]} · {cond}{r["target"]} {r["delta"]:+d}  {period}'


def landing(plan):
    # Reserve empty space above the tallest object so even very tall designs
    # cannot envelop the player camera in foliage at the destination.
    top=max(d['height']+d['z'] for d in plan['parts'])
    return plan.get('end',[0,0,max(104,top+13)])


def create(w,p,text):
    validate(p)
    check(len(w.creations)<32,'本世界已有 32 个造物')
    check(not any(o['plan']['name']==p['name'] for o in w.creations),'同名造物已存在，请修改名称')
    xy=place(w,p)
    o=dict(plan=copy.deepcopy(p),text=text[:500],xy=xy,elapsed=0,trips=0,values={},ticks={},
           born=w.year,id=w.next_creation_id)
    w.next_creation_id+=1
    w.creations.append(o)
    chronicle.emit(w,'creation-'+str(o['id']),xy,p['name']+(' · 愿景落定' if 'stages' in p else '初现'),text[:140])
    return o


def ready(o):
    return o['elapsed']>=o['plan']['steps']


def updated(w,index,p):
    """Validate and prepare an edit without altering the running simulation."""
    validate(p)
    check(not any(i!=index and o['plan']['name']==p['name'] for i,o in enumerate(w.creations)),
          '已有其他造物使用这个名称，请修改名称')
    o=copy.deepcopy(w.creations[index])
    old=o['plan']
    if any(old.get(k)!=p.get(k) for k in ('xy','region')):
        o['xy']=place(w,p)
    # Preserve growth fraction, or time since formation for mature objects.
    # Editing a mature design must never replay its one-shot rewards.
    if ready(o):
        o['elapsed']+=p['steps']-old['steps']
    else:
        o['elapsed']=o['elapsed']*p['steps']//old['steps']
    defaults={'if':'','min':0,'every':1,'radius':4,'at':'起点'}
    remaining={i:defaults|r for i,r in enumerate(old['rules'])}
    ticks={}
    for j,r in enumerate(p['rules']):
        match=next((i for i,rule in remaining.items() if rule==defaults|r),None)
        if match is not None:
            del remaining[match]
            ticks[str(j)]=o['ticks'].get(str(match),0)
    o.update(plan=copy.deepcopy(p),ticks=ticks,version=o.get('version',0)+1)
    return o


def trigger(w,o,event):
    for i,r in enumerate(o['plan']['rules']):
        if r['when']!=event:
            continue
        key=str(i)
        o['ticks'][key]=o['ticks'].get(key,0)+1
        if o['ticks'][key]%r.get('every',1):
            continue
        x,y=o['xy']
        if r.get('at')=='终点':
            a,b,_=o['plan'].get('end',[0,0,100])
            x+=round(a*o['plan']['scale']*.0001*72)
            y+=round(b*o['plan']['scale']*.0001*72)
        x,y=[min(w.size-1,max(0,i+w.size//2)) for i in (x,y)]
        condition=r.get('if')
        if condition:
            reading={'人口':w.population,'知识':w.knowledge,'能量':w.energy,'往来次数':o['trips'],
                     '植被':100*w.plants[y,x],'水分':100*w.moist[y,x],'地势':1000*w.height[y,x]}
            if reading.get(condition,o['values'].get(condition,0))<r.get('min',0):
                continue
        t,d=r['target'],r['delta']
        if t=='知识':
            w.knowledge=max(0.,w.knowledge+d)
        elif t=='能量':
            w.energy=min(100.,max(0.,w.energy+d))
        elif t in ('植被','水分','地势'):
            radius=r.get('radius',4)
            ys,xs,mask=ecology.disc(w.height.shape,y,x,radius)
            a={'植被':w.plants,'水分':w.moist,'地势':w.height}[t][ys,xs]
            if t=='地势':
                a[:]=np.clip(a+mask*d*.001,-.20,.55)
            else:
                a[:]=np.clip(a+mask*d*.01,0,1)
            w.terrain_changed()
        else:
            o['values'][t]=max(-10**9,min(10**9,o['values'].get(t,0)+d))


def advance(w,dt=None):
    for o in w.creations:
        p=o['plan']
        if not rules.exists(w,o['xy']):continue
        if 'stages' in p and not ready(o):
            if not vision.advance(w,o,w.interval if dt is None else dt):
                continue
        else:
            if 'stages' in p and vision.barrier(w,o):
                continue
            o['elapsed']+=1
        if not ready(o):
            continue
        if o['elapsed']==p['steps']:
            trigger(w,o,'成形')
            story='通往「'+p['destination']+'」的通道开启。' if p['destination'] else '造物已在世界中成形。'
            chronicle.emit(w,'formed-'+str(o['id']),o['xy'],p['name']+'成形',story)
        trigger(w,o,'每步')
        if w.population:
            trigger(w,o,'有人时')
            if p['destination'] and (o['elapsed']-p['steps'])%8==0 and rules.nearby(w,o['xy']):
                o['trips']+=1
                trigger(w,o,'居民往来')
                if o['trips']==1:
                    chronicle.emit(w,'cross-'+str(o['id']),o['xy'],'首次往来 · '+p['name'],
                                   '居民经由'+p['name']+'前往'+p['destination']+'，随后返回。')


def restore(w,entries,next_id=0):
    check(isinstance(entries,list) and len(entries)<=32,'无效造物存档')
    seen=set()
    for o in entries:
        validate(o['plan'])
        check(type(o['id'])==int and o['id']>=0 and o['id'] not in seen
              and type(o.get('version',0))==int and type(o['elapsed'])==int and o['elapsed']>=0 and len(o['xy'])==2
              and all(type(x)==int and abs(x)<=w.size//2 for x in o['xy']),'造物存档数据异常')
        if 'stages' in o['plan'] and not ready(o):
            n,ticks=divmod(o['elapsed'],vision.UNITS)
            credit=o.get('credit',0)
            years=o['plan']['stages'][n]['years']
            check(type(credit)==int and 0<=credit<4*years and credit*vision.UNITS//(4*years)==ticks,'演化进度无效')
        seen.add(o['id'])
    check(type(next_id)==int and next_id>=0,'无效造物编号')
    w.next_creation_id=max(next_id,max(seen,default=-1)+1)
    w.creations=entries
