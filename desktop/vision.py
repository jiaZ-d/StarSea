"""Model-authored evolution paths. The simulation owns time, laws and effects."""
import copy
import re
import numpy as np
import chronicle
import ecology
import rules

PROCESSES=('地质','生长','营造','灵气','魔法','科研','超凡')
NEEDS=('无','水分','植被','海拔','人口','知识','能量','体系强度')
TARGETS=('无','地势','水分','植被')
UNITS=12

PROMPT="""你为一座独立世界制定可执行演化路径。按玩家的愿景、指定方位、当前法则和当地数据设计一个主体。只用已提供的操作，不要替玩家切换世界体系。不要把尚未发生的事说成事实。
先确定名称name、region、scale总尺度百分比，再给2到5个有因果关系的stages。各阶段用独特中文短标题title，process取地质、生长、营造、灵气、魔法、科研、超凡。普通植被可自然生长，神异功能只在最后阶段按相应体系开启。years是阶段所需世界年数。need和minimum表示额外最低条件，水分植被用百分数、海拔用相对海平面千分数。无额外条件用无与0。除非玩家明确指定阈值，need填无，minimum填0，不要把当前采样值作为门槛。effect是此阶段逐渐改变的周围环境，delta为全阶段总量，地势用千分数，植被水分用百分点，radius为影响格数；不要无根据地改变地貌。无变化填无、0。不要把阶段变化重复写入rules。
parts是最终形态，按长成顺序排列，第一层从地表开始。x/y是水平偏移，z是底高，radius半径，height高度，100为一个单位。count是枝数、晶体数或重复数。通道自动提供另一端，destination填地名、action填动词，无通道留空。rules只写玩家明确要求的成熟后数值效果或交互，默认[]。if是属性名，min是下限，every为触发间隔，radius为影响范围，at默认起点。没有能力实现的核心功能写入unsupported，能实现时填空串，不能用名字或装饰冒充功能。"""


def fields():
    import creation
    def enum(values):return dict(type='string',enum=list(values))
    def num(a,b):return dict(type='integer',minimum=a,maximum=b)
    stage=creation.obj(dict(title=dict(type='string',minLength=1,maxLength=18),
        process=enum(PROCESSES),years=num(1,1000000000),need=enum(NEEDS),minimum=num(-200,1000000),
        effect=enum(TARGETS),delta=num(-30,30),radius=num(1,20)))
    base=creation.schema()
    del base['steps']
    return dict(name=base.pop('name'),region=base.pop('region'),scale=base.pop('scale'),
                stages=dict(type='array',items=stage,minItems=2,maxItems=5),
                **base,unsupported=dict(type='string',maxLength=80))


def validate(stages):
    import creation
    check=creation.check
    check(type(stages)==list and 2<=len(stages)<=5,'演化需要 2 到 5 个阶段')
    spec=fields()['stages']['items']['properties']
    for item in stages:
        check(type(item)==dict and item.keys()==spec.keys(),'演化阶段字段不完整')
        for k,rule in spec.items():
            v=item[k]
            if 'enum' in rule:
                check(v in rule['enum'],'未知演化条件或效果')
            elif rule['type']=='integer':
                check(type(v)==int and rule['minimum']<=v<=rule['maximum'],'演化数值超出允许范围')
            else:
                check(creation.word(v,18) and v.strip(),'缺少阶段名称')
        check((item['effect']=='无')==(item['delta']==0),'阶段效果与变化量不一致')
        cap={'水分':100,'植被':100,'能量':100,'海拔':620,'体系强度':200}.get(item['need'],1000000)
        check((-200 if item['need']=='海拔' else 0)<=item['minimum']<=cap,'阶段条件超出世界范围')


def scope(text,mode):
    """Constrain authority before inference and recheck non-strict adapters."""
    import creation
    portal=bool(creation.specified(text).get('destination') or re.search('通道|通向|传送|穿梭|通行|往返|连接两界|前往|联通|通往|往来',text))
    interactive=bool(re.search('点击|触摸|使用|交互|按下|启动|激活|触发|按钮',text))
    triggers=[]
    if interactive:triggers.append('使用')
    if re.search('每步|每隔|每[一二三四五六七八九十0-9]+步|定期|持续|不断|永久',text):triggers.append('每步')
    if re.search('成形时|成形后|建成时|建成后|诞生时',text):triggers.append('成形')
    if re.search('有人|有居民|人口存在',text):triggers.append('有人时')
    if portal:
        if re.search('抵达|到达|传送后',text):triggers.append('抵达')
        if re.search('返回|折返',text):triggers.append('返回')
        if re.search('往来|往返',text):triggers.append('居民往来')
    allowed=['地质','生长','营造']
    for system,process in [('仙侠','灵气'),('玄幻','魔法'),('科技','科研')]:
        if mode==system or system in text or process in text:
            allowed.append(process)
    if portal or mode!='自然' or re.search('神|灵|法术|超凡|悬浮|浮空|奇迹',text):
        allowed.append('超凡')
    return portal,interactive,triggers,allowed


def stage_needs(text):
    """Separate requirements on the environment from interaction counters."""
    names={'水分':'水分|湿度','植被':'植被|覆盖率','海拔':'海拔|高度','人口':'人口|居民',
           '知识':'知识','能量':'能量','体系强度':'体系强度|灵气|魔力'}
    limit='达到|足够|高于|至少|充足|超过|不低于|≥|>=|门槛|条件'
    return ['无']+[k for k,n in names.items() if any(re.search(n,c) and re.search(limit,c)
                    for c in re.split('[，,。；;]',text))]


def allow_loss(text):
    return bool(re.search('减少|消耗|清除|开采|砍|伐|枯|干旱|沙化|干涸|降低|下沉|凹|谷|盆地|裂|坑|海洋|侵蚀|损失|吸收|抽取|荒芜|负|下降|削|破坏|剥离|抽干|迁走|[-−]',text))


def constrain(fmt,snapshot,text):
    portal,interactive,triggers,allowed=scope(text,snapshot['laws']['mode'])
    fields=fmt['properties']
    stage=fields['stages']['items']['properties']
    stage['process']['enum']=allowed
    if not allow_loss(text):stage['delta']['minimum']=0
    stage['need']['enum']=stage_needs(text)
    if stage['need']['enum']==['无']:stage['minimum']['enum']=[0]
    if not re.search('年|世纪|万载|漫长|亿载',text):
        stage['years']['maximum']=min(1000000000,24*snapshot['每步年数'])
    if not portal:fields['destination']['enum']=['']
    if not interactive:fields['action']['enum']=['通行' if portal else '']
    if triggers:
        fields['rules']['items']['properties']['when']['enum']=triggers
    else:
        fields['rules']['maxItems']=0


def compile_plan(data,text,snapshot=None):
    import creation
    p=copy.deepcopy(data)
    unsupported=p.pop('unsupported')
    if not isinstance(unsupported,str) or unsupported.strip() not in ('','无','无。'):
        raise ValueError('未执行，现有世界能力暂不支持：'+str(unsupported)[:80])
    stages=p['stages']
    if snapshot and isinstance(stages,list):
        needs=stage_needs(text)
        for s in stages:
            if isinstance(s,dict) and s.get('need') in NEEDS and 'minimum' in s and s['need'] not in needs:
                s.update(need='无',minimum=0)
    validate(stages)
    mode=snapshot['laws']['mode'] if snapshot else '自然'
    portal,interactive,triggers,allowed=scope(text,mode)
    if not portal:p['destination']=''
    if not interactive:p['action']='通行' if portal else ''
    # A click must not grant the model permission to also issue periodic rewards.
    if isinstance(p['rules'],list):
        p['rules']=[r for r in p['rules'] if not isinstance(r,dict) or
                    r.get('when') not in creation.TIMES or r['when'] in triggers]
    if snapshot:
        for s in stages:
            if s['delta']<0 and not allow_loss(text):
                s.update(delta=0,effect='无')
            if not re.search('年|世纪|万载|漫长|亿载',text):
                s['years']=min(s['years'],24*snapshot['每步年数'])
            creation.check(s['process'] in allowed,'模型引入了不相容的体系，请重新推演')
    p['steps']=len(stages)*UNITS
    creation.validate_model(p)
    p=creation.reconcile(text,p)
    if not portal and not any(r['when']=='使用' for r in p['rules']):p['action']=''
    creation.check(not portal or p['destination'],'未推演出通道目的地，请补充目的地')
    creation.check(not interactive or (p['action'] and (p['destination'] or any(r['when']=='使用' for r in p['rules']))),'没有可执行的交互效果，请补充触发方式')
    return p


def readings(w,xy):
    x,y=xy
    i,j=y+w.size//2,x+w.size//2
    return {'水分':round(float(w.moist[i,j])*100,2),'植被':round(float(w.plants[i,j])*100,2),
            '海拔':round(float(w.height[i,j]-w.sea)*1000,2),'人口':w.population,
            '知识':float(w.knowledge),'能量':float(w.energy),'体系强度':w.laws['power']}


def context(w,text):
    import creation
    spot=creation.place(w,{'region':creation.specified(text).get('region','中部')})
    return {'目标点':readings(w,spot),'每步年数':w.interval,
            '世界条件':'生长需要陆生植被时代、陆地与水分。营造需要居民。超凡通道需要仙侠、玄幻或成熟科技。条件不足会等待。'}


def barrier(w,o):
    """Check the current snapshot, not the one supplied to the model."""
    p=o['plan']
    if not rules.exists(w,o['xy']):return '等待疆域生成'
    if 'stages' not in p:return ''
    done=o['elapsed']>=p['steps']
    n=min(o['elapsed']//UNITS,len(p['stages'])-1)
    s=p['stages'][n]
    mode=w.laws['mode']
    def power(kind):
        if kind in ('灵气','魔法','科研'):
            system={'灵气':'仙侠','魔法':'玄幻','科研':'科技'}[kind]
            if mode!=system:return '需要'+system+'体系'
        if kind in ('灵气','魔法','科研','超凡'):
            if mode=='自然':return '自然法则下无法开启超凡能力'
            if w.laws['power']<=0:return '等待体系强度恢复'
            if mode=='科技':
                if w.population<=0 or w.knowledge<rules.CIVIL_KNOWLEDGE:return '需要居民和知识达到 30'
            elif w.energy<1:return '等待世界能量达到 1'
        return ''
    # A freely suspended body cannot bypass gravity by calling itself rock.
    if min(d['z'] for d in p['parts'])>0:
        reason=power('超凡')
        if reason:return reason
    if done:
        for step in p['stages']:
            reason=power(step['process'])
            if reason:return reason
        return power('超凡') if p['destination'] else ''
    for past in p['stages'][:n]:
        reason=power(past['process'])
        if reason:return reason
    kind=s['process']
    readings_=readings(w,o['xy'])
    emerging=parts_at(p,n)
    if kind=='生长' or (s['effect']=='植被' and s['delta']>0) or any(d['kind']=='枝叶' for d in emerging):
        if w.age<2:return '等待陆生植被出现'
        if readings_['海拔']<=0:return '等待此地露出水面'
        if readings_['水分']<8:return '等待当地水分达到 8%'
    if kind=='营造' or any(d['kind']=='楼阁' for d in emerging):
        if not readings_['人口']:return '等待居民出现'
        if min(d['z'] for d in p['parts'])==0 and not rules.nearby(w,o['xy']):
            return '等待附近有居民可以抵达工地'
        if readings_['海拔']<=0 and min(d['z'] for d in p['parts'])==0:return '等待此地露出水面'
    reason=power(kind)
    if reason:return reason
    if n==len(p['stages'])-1 and p['destination']:
        reason=power('超凡')
        if reason:return reason
    need=s['need']
    if need!='无' and readings_[need]<s['minimum']:
        return f'等待{need}达到 {s["minimum"]}，当前 {readings_[need]:g}'
    return ''


def fraction(o):
    p=o['plan']
    if 'stages' not in p or o['elapsed']>=p['steps']:
        return min(1.,o['elapsed']/p['steps'])
    n=o['elapsed']//UNITS
    return (n+o.get('credit',0)/(4*p['stages'][n]['years']))/len(p['stages'])


def visible_stage(o):
    """Do not expose the next layer until that stage has actually started."""
    p=o['plan']
    if 'stages' not in p:return None
    n=o['elapsed']//UNITS
    return min(len(p['stages'])-1,n if o.get('credit') else n-1)


def parts_at(p,n):
    if n is None:return p['parts']
    stages=p['stages']
    count=(len(p['parts'])*(n+1)+len(stages)-1)//len(stages)
    # Let geological preparation take place before exposing living structures.
    start={kind:next((i for i,s in enumerate(stages) if s['process']==process),0)
           for kind,process in [('枝叶','生长'),('楼阁','营造')]}
    return [d for d in p['parts'][:count] if n>=start.get(d['kind'],0)]


def caption(o):
    p=o['plan']
    if o['elapsed']>=p['steps']:return '已成形'
    title=p['stages'][o['elapsed']//UNITS]['title'] if 'stages' in p else '成形'
    return f'{title} · {int(100*fraction(o))}%'


def status(w,o):
    p=o['plan']
    if 'stages' not in p:
        return '已成形' if o['elapsed']>=p['steps'] else f'成形 {o["elapsed"]}/{p["steps"]} 步'
    name=caption(o)
    reason=barrier(w,o)
    return name+(' · '+reason if reason else '')


def outline(p):
    for i,s in enumerate(p.get('stages',[]),1):
        msg=f'{i}. {s["title"]} · {s["process"]} · 至少 {s["years"]:,} 年'
        if s['need']!='无':msg+=f' · {s["need"]} ≥ {s["minimum"]}'
        if s['effect']!='无':
            unit='‰' if s['effect']=='地势' else ' 个百分点'
            msg+=f' · {s["effect"]} {s["delta"]:+d}{unit}（半径 {s["radius"]} 格）'
        yield msg


def advance(w,o,dt):
    """Spend only eligible years, at most one quarter of a phase per tick."""
    if o['elapsed']>=o['plan']['steps'] or barrier(w,o):return False
    p=o['plan']
    n,ticks=divmod(o['elapsed'],UNITS)
    s=p['stages'][n]
    # Fixed point years in quarters. Never spend unused years on a later stage.
    credit=min(4*s['years'],o.get('credit',0)+min(s['years'],4*dt))
    next_ticks=credit*UNITS//(4*s['years'])
    o['credit']=credit
    if next_ticks==ticks:return False
    o['elapsed']+=next_ticks-ticks
    field=s['effect']
    if field!='无':
        a={'地势':w.height,'植被':w.plants,'水分':w.moist}[field]
        x,y=o['xy']
        ys,xs,mask=ecology.disc(a.shape,y+w.size//2,x+w.size//2,s['radius'])
        scale,lo,hi=(.001,-.2,.55) if field=='地势' else (.01,0,1)
        patch=a[ys,xs]
        patch[:]=np.clip(patch+mask*scale*s['delta']*(next_ticks-ticks)/UNITS,lo,hi)
        w.terrain_changed()
    if next_ticks==UNITS:
        o['credit']=0
        if o['elapsed']<p['steps']:
            chronicle.emit(w,f'stage-{o["id"]}-{n}',o['xy'],p['name']+' · '+s['title'],
                           '已完成'+s['title']+'，下一阶段为'+p['stages'][n+1]['title']+'。')
    return o['elapsed']==p['steps']
