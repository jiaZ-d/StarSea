"""Compile free player wishes off-thread. Only validated data reaches the simulation."""
from copy import deepcopy
import re
import dynamics, morph, sweep
import numpy as np
import creation, vision, scenery, intent, rules, institutions, weave, cultures, civic, landform

KINDS=('物理','异兽','曲面','风土','地貌','造物','生态','生灵','新业','制度','法则')
TASKS=dict(物理='physics',异兽='birth',曲面='sweep',风土='zone',地貌='scenery',造物='vision',生态='flux',生灵='birth',新业='innovation',制度='customs',法则='laws')
PROMPT="""按原文顺序把玩家完整愿望拆成可连续执行的变化。每个text逐字截取连续原文，不要改写，把各段合起来必须覆盖全文。相同主体的描述和功能放在同一段。不同主体或先后发生的不同变化各占一段，最多六段。region填该段方位，那里、当地等继承前段。group仅制度和新业填写现有聚落或族群的准确名称，否则空串。
物理=发明一种会随时间积累、流动或扩散的新物理量并反馈世界。异兽=有独特外形、肢体数量或颜色的新动物。曲面=自定义空间曲线、螺旋、扭转或任意轮廓的立体结构。地貌=用连续高度场创造山川水域岛屿等，火山、山岭属于地貌。风土=区域冰原、荒漠、雨林及人烟疏密。造物=一个独特三维物体、建筑或地标，含其成长、触发、交互和通道。生态=逐格依据环境条件改变水分、植被或地势，不依赖单个物体。生灵=诞生一个有名字的新个体或一个种群。新业=为一个现有群体发明职业和物资及其交换方式。制度=一个群体的条件分工和分配。法则=只用于明确修改全世界的物理参数或体系。不要将局部愿望改为全世界法则。不要主动添加新愿望。当前没有满足的条件由游戏自动等待，绝不能拒绝或假设限制。只有超出全部功能时kind填不支持。"""
READS=('任意','海拔','水分','植被','人口','邻地植被','邻地水分','坡度','水源')
WRITES=('水分','植被','地势')
FLUX="""把玩家要求的生态变化设计成一个独特且能运行的局部反馈过程。floor和ceiling限制相对海面的高度千分数。未要求海拔时填-500和600。低地可用0到60。每步依次执行rules，后面的条款能读到前面造成的变化。每条在符合条件的格子改变一项数值。read为观测量，low和high为包含端点的区间。除海拔(相对海面千分数)外用0到100百分数。任意表示所有格子。水分、植被只在陆地生效。delta为每步增减，地势单位千分数，其他为百分点，正增负减，不能0。period每隔几步生效，通常1。steps是总时长，逐渐变化通常取12至32步。必须忠实使用原文阈值。稀少、稀疏或匮乏时区间取0到20，茂盛取60到100。严禁用0到100代替有条件的变化。湿润用水分40到100，周围树林用邻地植被20到100。只有无条件时可读任意。除非明确要求，禁止降低或破坏环境。name请自行命名。"""
BIRTH="""按原文创造新生生灵，name保留玩家指定的名字或物种名，否则自行创造一个名字。不加‘一群’等前缀。独立个体kind填生灵且count=1，多只填种群，一群至少2只。form选择最接近的体态，准确物种有专属模型时会自动使用。"""
PROMPTS=dict(physics=dynamics.PROMPT,sweep=sweep.PROMPT,morph=morph.PROMPT,zone='保持没有指定的项目，biome为地域气候，density为人烟疏密倾向。',wish=PROMPT,flux=FLUX,birth=BIRTH)


def fields(task):
    if task=='physics':return dynamics.design()
    if task=='sweep':return sweep.fields()
    if task=='morph':return morph.fields()
    def choice(seq):return dict(type='string',enum=list(seq))
    def word(n):return dict(type='string',maxLength=n)
    def num(a,b):return dict(type='integer',minimum=a,maximum=b)
    def many(**props):
        return dict(type='array',minItems=1,maxItems=6,items=institutions.object_schema(**props))
    if task=='wish':
        return dict(steps=many(text=word(500),kind=choice(KINDS+('不支持',)),region=choice(intent.REGIONS),group=word(40)))
    if task=='zone':return dict(biome=choice(intent.BIOMES),density=choice(intent.DENSITY))
    if task=='birth':
        return dict(name=word(16),kind=choice(intent.KINDS[1:]),form=choice(intent.FORMS),habitat=choice(intent.HABITATS),count=num(1,9999))
    return dict(name=word(16),steps=num(1,120),floor=num(-500,599),ceiling=num(-499,600),rules=many(read=choice(READS),low=num(-500,600),high=num(-500,600),
                write=choice(WRITES),delta=num(-5,5),period=num(1,20)))


def check(ok,message='演进方案不完整，请调整原文后重试'):
    if not ok:raise ValueError(message)


def integer(value,a,b):
    return type(value)==int and a<=value<=b


def constrain(fmt,task,text):
    props=fmt['properties']
    if task=='birth':
        amount=re.search(r'(\d+)\s*[只头羽条匹个]',text)
        if amount:
            count=int(amount[1])
            check(1<=count<=9999,'生灵初始数量为 1 至 9999')
            props['count']['enum']=[count]
            props['kind']['enum']=['种群' if count>1 else '生灵']
        elif re.search('种群|一群|一批|成群|族群',text):
            props['kind']['enum']=['种群']
            props['count']['minimum']=2
        elif re.search('一[只头羽条匹]',text):
            props['kind']['enum']=['生灵']
            props['count']['enum']=[1]
    if task=='flux':
        if re.search('逐渐|缓慢|慢慢|渐渐|逐步',text) and not re.search(r'\d+\s*步',text):props['steps']['minimum']=8
        f=props['rules']['items']['properties']
        if not vision.allow_loss(text):f['delta']['minimum']=1
        if not re.search('地势|海拔|地形|高地隆起|下沉|侵蚀|抬升|沉积|山体|填海',text):
            f['write']['enum']=['水分','植被']


def validate_flux(p):
    check(type(p)==dict and set(p)=={'name','steps','floor','ceiling','rules','region'} and integer(p['floor'],-500,599) and integer(p['ceiling'],p['floor']+1,600) and type(p['name'])==str and
          re.fullmatch(intent.NAME_RE,p['name']) and p['region'] in intent.REGIONS and integer(p['steps'],1,120)
          and type(p['rules'])==list and 1<=len(p['rules'])<=6)
    for r in p['rules']:
        check(type(r)==dict and set(r)=={'read','low','high','write','delta','period'} and
              r['read'] in READS and r['write'] in WRITES and integer(r['period'],1,min(p['steps'],20))
              and integer(r['low'],-500,600) and integer(r['high'],r['low'],600)
              and integer(r['delta'],-5,5) and r['delta']!=0,'生态条件或变化量无效')


def context(w,text):
    # Freeze the small text snapshots on the simulation thread, never the live world.
    base=dict(state=w.summary(),laws=w.laws.copy(),演化依据=rules.facts(w),区域=landform.summary(w))
    groups=sorted((t for t in cultures.all_groups(w) if t['count']),key=lambda t:(t['name'] not in text,-t['count']))[:24]
    base['已有物理量']=list(w.physics)
    base['群体']=[(t['name'],t['xy'],'人类' if 'owner' not in t else w.wildlife[t['owner']]['name']) for t in groups]
    profiles={t['name']:(t['id'],weave.snapshot(w,t),institutions.snapshot(w,t)) for t in groups}
    return deepcopy((base,profiles,vision.context(w,text)))


def split(plan,text):
    steps=plan['steps']
    check(type(steps)==list and 1<=len(steps)<=6)
    for s in steps:
        if isinstance(s,dict) and s.get('kind')=='不支持':raise ValueError('暂不能执行这部分愿望 · '+str(s.get('text',''))[:90])
        check(type(s)==dict and set(s)=={'text','kind','group','region'} and s['kind'] in KINDS
              and s['region'] in intent.REGIONS and type(s['group'])==str and type(s['text'])==str and 0<len(s['text'].strip())<=500)
    if len(steps)==1:steps[0]['text']=text
    def clean(t):return re.sub(r'[\s，,。；;、！!？?：:“”「」"]','',t)
    check(clean(''.join(s['text'] for s in steps))==clean(text),'模型遗漏或改写了部分原话，未执行。可以用分号分隔不同变化后重试。')
    return steps


def compile_request(config,key,snapshot,text,image,notify):
    import advisor
    base,profiles,site=snapshot
    notify('正在理解完整愿望')
    explicit_kind=re.match(r'^(新物理|物理|异兽|曲面)\s*[：:]\s*(.+)$',text)
    if explicit_kind:
        steps=[dict(text=explicit_kind[2],kind=explicit_kind[1].removeprefix('新'),group='',region='全境')]
    for attempt in range(0 if explicit_kind else 2):
        plan,_=advisor.request(config,key,'wish',dict(可用组织=base['群体'],要求=base.get('重新规划','拆分并逐字复制原文')),text,image)
        try:
            steps=split(plan,text)
            break
        except ValueError as e:
            if attempt or not str(e).startswith('模型遗漏'):raise
            base['重新规划']='逐字照抄，连接词也要保留。'
    # Keep geometric and anatomical modifiers with their subject, even if
    # the small planner treated an adjectival clause as a standalone event.
    linked=[]
    for item in steps:
        if linked and re.match(r'^[，,、\s]*(?:围绕|绕着|绕其|沿着其|通体|全身|表面|外形|末端|顶端|底端|颜色|呈现|周身|翅膀|身披|长有|带有|逐渐变细|上半部)',item['text']):
            linked[-1]['text']+='，'+item['text'].lstrip('，,、 ')
        else:linked.append(dict(item))
    steps=linked
    actions=[]
    for i,s in enumerate(steps,1):
        phrase=s['text'].strip()
        k=s['kind']
        if re.search('物理量|物理机制',phrase):k='物理'
        if k in ('生灵','造物','生态','物理') and re.search(r'骨骼|异兽|[零一二两双三四五六七八九0-9](足|翼|尾|条腿|只翅膀)',phrase):k='异兽'
        if k in ('地貌','造物','物理','曲面') and re.search('螺旋|扭转|曲面|放样',phrase) and not re.search('物理量|地貌|山脉|海域|海岸|群岛',phrase):k='曲面'
        # Check capability mismatches *after* decomposition. A height field
        # cannot carry a portal, cool a region or suppress settlement.
        if k in ('地貌','生态','风土','造物'):
            region_request=intent.parse(phrase)
            portal,interactive,_,_=vision.scope(phrase,base['laws']['mode'])
            if portal or interactive:k='造物'
            elif k=='地貌' and region_request and region_request['kind']=='无':
                if region_request['density']!='保持' or phrase.strip('。！ ').endswith(region_request['biome']):
                    k='风土'
        region=scenery.region_of(phrase) or s['region']
        notify(f'推演 {i}/{len(steps)} · {k}')
        job=dict(kind=k,text=phrase)
        context=base
        if k in ('制度','新业'):
            group=s['group']
            check(group in profiles,'尚未找到能承接这段愿望的群体，请在原文中写明已有聚落或族群的名称。')
            uid,art,customs=profiles[group]
            job.update(uid=uid,group=group)
            context=dict(art if k=='新业' else customs,玩家拟订=True)
        elif k=='造物':
            context={**base,**site}
        if k in ('曲面','物理','异兽'):context=dict(体系=base['laws']['mode'],已有物理量=base['已有物理量'])
        if k in ('地貌','造物','生灵','生态'):
            context=dict(context,本段指定方位=region)
        # For the automatic local pair, leave detailed geometry to the
        # model already configured for the standalone object designer.
        selected=config
        if k=='造物' and config.get('object_model'):
            selected=dict(config,model=config['object_model'])
            notify(f'推演 {i}/{len(steps)} · 千问造物')
        try:
            p,_=advisor.request(selected,key,TASKS[k],context,phrase,image if k in ('造物','地貌','曲面','异兽') else '')
        except ValueError as e:
            if k not in ('新业','制度') or not str(e).startswith(('制度提案','新业','首次履约','交互阶段','原料未知','使用公库','提案需要','初始公库')):raise
            notify(f'重拟 {i}/{len(steps)} · {k}')
            p,_=advisor.request(config,key,TASKS[k],context,phrase+'。上一次未通过：'+str(e))
        if k=='曲面':
            p=sweep.build(p,phrase,region,{**base,**site})
            job['kind']=k='造物'
        if k=='物理':
            p=dynamics.compile_law(p,region,phrase,base['已有物理量'])
            check(p['name'] not in base['已有物理量'],'物理量已存在，请用「物理」查看或修改')
            base['已有物理量'].append(p['name'])
            check(len(base['已有物理量'])<=dynamics.LIMIT,'请先移除不用的物理量')
        if k=='异兽':
            notify(f'推演 {i}/{len(steps)} · 生成骨骼')
            body,_=advisor.request(config,key,'morph',context,phrase,image)
            job['morph']=morph.reconcile(body,phrase)
            job['kind']=k='生灵'
            p['form']='飞鸟' if body['wingPairs'] else ('狼' if body['diet']=='捕食' else '鹿')
        if k in ('地貌','造物','生态'):p['region']=region
        if k=='新业':
            for r in p['rules']:
                check(r['value']<=100,'新业门槛超出本次试行范围，未执行')
        if k=='地貌':
            # Fit closed contours to the available frame without changing aspect.
            for layer in p['layers']:
                if layer['shape']=='环':
                    margin=min(layer['x'],100-layer['x'],layer['y'],100-layer['y'])
                    scale=min(1.,max(2,margin*.82)/max(layer['width'],layer['depth']))
                    for dim in ('width','depth'):layer[dim]=max(2,round(layer[dim]*scale))
        if k=='风土':
            p={**intent.DEFAULTS,**p,'region':region}
            exact=intent.parse(phrase)
            if exact:
                for field in ('biome','density'):
                    if exact[field]!='保持':p[field]=exact[field]
        if k=='生态':
            # The service may ignore schema bounds. Never infer destructive
            # side effects from a request that did not involve terrain loss.
            fmt=dict(properties=fields('flux'))
            constrain(fmt,'flux',phrase)
            limits=fmt['properties']['rules']['items']['properties']
            if not re.search('海拔|高地|低地|山|平原|岸|高度|高原|坡|丘陵|平地|谷',phrase):
                p.update(floor=-500,ceiling=600)
            validate_flux(p)
            p['steps']=max(p['steps'],fmt['properties']['steps']['minimum'])
            p['rules']=[r for r in p['rules'] if r['write'] in limits['write']['enum'] and r['delta']>=limits['delta']['minimum']]
            check(p['rules'],'推演未给出原文允许的生态效果，已取消')
        if k=='生灵':
            p={**intent.DEFAULTS,**p,'region':region,'effect':'自带'}
            name=creation.specified(phrase).get('name')
            if name and re.search('叫做|名为|取名|命名',phrase):p['name']=name
            explicit=intent.parse(re.sub(r'\s','',phrase))
            if explicit and explicit['kind']!='无':
                if 'species' in explicit:p['species']=explicit['species']
                if re.search(r'\d+\s*[只头羽条匹个]|一[只头羽条匹]',phrase):
                    p.update(count=explicit['count'],kind=explicit['kind'])
                if re.search('种群|一群|一批|成群|族群',phrase) and p['count']==1:
                    p.update(count=explicit['count'],kind='种群')
        if k=='法则':
            check(region=='全境','区域变化不能替换全世界法则，未执行')
            check(p!=base['laws'],'这段法则没有产生可执行的变化')
            base=dict(base,laws=p)
        job['plan']=p
        actions.append(job)
    return new(text,actions),''



def new(text,actions):
    path=dict(text=text,actions=actions,index=0,elapsed=0,object=None,note='等待开始',hits=0,xy=None,stopped=False)
    validate(path)
    return path


def validate(path):
    if path is None:return
    check(type(path)==dict and set(path)=={'text','actions','index','elapsed','object','note','hits','xy','stopped'})
    actions=path['actions']
    check(type(path['text'])==str and 0<len(path['text'])<=500 and type(actions)==list and 1<=len(actions)<=6
          and integer(path['index'],0,len(actions)) and integer(path['elapsed'],0,120)
          and integer(path['hits'],0,10**12) and type(path['stopped'])==bool
          and (path['object'] is None or integer(path['object'],0,10**9))
          and type(path['note'])==str and len(path['note'])<=500)
    xy=path['xy']
    check(xy is None or type(xy)==list and len(xy)==2 and all(integer(v,-100000,100000) for v in xy))
    for a in actions:
        check(type(a)==dict and a.get('kind') in KINDS and type(a.get('text'))==str and 0<len(a['text'])<=500)
        k=a['kind']
        group=k in ('制度','新业')
        expected={'kind','text','plan'}
        if group:expected.update(('uid','group'))
        if k=='生灵' and 'morph' in a:
            morph.validate(a['morph'])
            expected.add('morph')
        check(set(a)==expected and k not in ('异兽','曲面'))
        if group:check(type(a['group'])==str and type(a['uid'])==int)
        p=a['plan']
        check(type(p)==dict)
        if k=='造物':
            creation.validate(p)
            check('stages' in p)
        elif k=='地貌':scenery.validate(p)
        elif k=='物理':dynamics.validate(p)
        elif k=='生态':validate_flux(p)
        elif k=='风土':
            intent.validate(p)
            check(p['kind']=='无')
        elif k=='生灵':
            intent.validate(p)
            check(p['kind']!='无')
        elif k=='法则':check(rules.valid_laws(p))
        elif k=='新业':weave.validate(p)
        else:institutions.validate(p)


def active(w):
    path=w.wish_path
    return bool(path and not path['stopped'] and path['index']<len(path['actions']))


def apply_flux(w,path,p):
    import ecology
    # Work on the current extent. An expansion or a vanished island cannot
    # leave stale references to a previous grid in the saved path.
    region=intent.mask(w,p['region'],w.size//2)
    tick=path['elapsed']+1
    changed=0
    for r in p['rules']:
        if tick%r['period']:continue
        field=r['read']
        land=w.height-w.sea
        area=region*((land>=p['floor']*.001)&(land<=p['ceiling']*.001))
        if field!='任意':
            if field=='海拔':v=land*1000
            elif field=='坡度':v=np.hypot(*np.gradient(w.height))*100
            else:
                v={'植被':w.plants,'水分':w.moist,'人口':w.people,'水源':w.sources}[field.removeprefix('邻地')]
                if field.startswith('邻地'):v=rules.neighbours(w,v)
                v=v*100
            area=area*((v>=r['low'])&(v<=r['high']))
        dest=r['write']
        if dest!='地势':area=area*(land>0)
        if dest=='植被' and r['delta']>0:
            area=area*rules.fertility(w,rules.habitat(land,ecology.climate(w)['temp'],w.moist),w.micro)
        target={'植被':w.plants,'水分':w.moist,'地势':w.height}[dest]
        unit,lo,hi=(.001,-.2,.55) if dest=='地势' else (.01,0.,1.)
        delta=area*(r['delta']*unit)
        np.clip(delta,np.minimum(0,lo-target),np.maximum(0,hi-target),out=delta)
        count=int(np.count_nonzero(delta))
        if count:
            if not changed:
                j,i=np.unravel_index(abs(delta).argmax(),delta.shape)
                path['xy']=[int(i-w.size//2),int(j-w.size//2)]
            changed+=count
            target+=delta
            w._climate=None
            if dest=='地势':w.terrain_changed()
    path['hits']+=changed
    if tick==p['steps'] and not path['hits']:
        path['elapsed']=0
        return '尚无地块满足条件，下一步重新观测'
    path['elapsed']=tick
    if tick<p['steps']:return f"第 {tick}/{p['steps']} 步 · 累计影响 {path['hits']:,} 格次"


def execute(w,path,a):
    k,p=a['kind'],a['plan']
    if k=='地貌':
        if not path['elapsed']:
            if w.scenery:return '等待前一处地貌成形'
            scenery.begin(w,p,scenery.elevation(w,p))
            path.update(elapsed=1,xy=w.scenery['xy'])
        if w.scenery:return '地形生长中 · 还需 '+str(w.scenery['left'])+' 步'
    elif k=='造物':
        if path['object'] is None:
            o=creation.create(w,p,a['text'])
            path.update(object=o['id'],xy=o['xy'])
        o=next((o for o in w.creations if o['id']==path['object']),None)
        if not o or o['plan']!=p:
            path['stopped']=True
            return '造物已被删除或编辑，后续演进已停止'
        if not creation.ready(o):return vision.status(w,o)
    elif k=='风土':
        if not path['elapsed']:
            intent.apply(w,p)
            path['elapsed']=1
        z=w.zones.get(p['region'])
        if z and z['left']:return f"风土过渡 · 还需 {z['left']} 步"
    elif k=='生灵':
        if w.viable<rules.WOODS or not w.plants.any():return '等待陆生生态成熟'
        path['xy']=list(map(int,intent.apply(w,p)))
        if 'morph' in a:
            s=w.wildlife[-1]
            s.update(morph=deepcopy(a['morph']),form=p['form'],guild='猛兽' if a['morph']['diet']=='捕食' else '食草')
    elif k=='物理':
        dynamics.install(w,p)
    elif k=='生态':
        if w.viable<rules.PLANTS and all(r['write']=='植被' for r in p['rules']):return '等待陆生植被时代'
        return apply_flux(w,path,p)
    elif k=='法则':
        changed=p['mode']!=w.laws['mode']
        w.laws=p.copy()
        w._climate=None
        if changed:w.reshape(p['mode'])
    else:
        t=civic.lookup(w,a['uid'])
        check(t and t['count'] and t['name']==a['group'],'原定群体已消散，请停止后重新推演')
        if k=='新业':weave.register(w,t,deepcopy(p),'玩家愿景')
        else:institutions.adopt(t,deepcopy(p),'玩家愿景',a['text'][:120])
        path['xy']=list(map(int,t['xy']))


def advance(w):
    if not active(w):return
    path=w.wish_path
    a=path['actions'][path['index']]
    try:
        wait=execute(w,path,a)
    except ValueError as exc:
        wait='等待 · '+str(exc)[:150]
    if wait:
        path['note']=wait
        return
    path['index']+=1
    msg='进入下一段' if active(w) else '已落实'
    details=f" · {path['hits']:,} 格次" if path['hits'] else ''
    w.record(f"愿景 {path['index']}/{len(path['actions'])} · {a['text'][:72]}"+details)
    path.update(note=msg+details,elapsed=0,object=None,hits=0)


def describe(a):
    p,k=a['plan'],a['kind']
    if k=='生态':
        yield f"{p['region']} · {p['name']} · 观察 {p['steps']} 步"
        if (p['floor'],p['ceiling'])!=(-500,600):yield f"海拔范围 {p['floor']}～{p['ceiling']}‰（相对海面）"
        for r in p['rules']:
            cond='全区域' if r['read']=='任意' else f"{r['read']} {r['low']}～{r['high']}"+('‰' if r['read']=='海拔' else '%')
            yield f"每 {r['period']} 步　{cond} → {r['write']} {r['delta']:+}"+('‰' if r['write']=='地势' else ' 个百分点')
    if k=='风土':yield '{region} · 气候 {biome} · 人烟 {density} · 8 步'.format(**p)
    if k=='生灵':
        yield '{region} · {name} × {count} · {kind} · {habitat}'.format(**p)
        if 'morph' in a:
            d=a['morph']
            yield f"新骨架 · {len(d['spine'])} 个脊柱截面 · {d['legPairs']*2} 足 · {d['wingPairs']*2} 翼 · {d['tails']} 尾 · {d['horns']} 角"
            yield '体长 {length} cm · 体色 {body} / {accent} · {diet}'.format(**d)
        else:yield '基础体态 '+p['form']
    if k=='物理':yield from dynamics.describe(p)
    if k=='地貌':
        yield f"{p['region']} · {p['name']} · 水面目标 {p['water']}% · {scenery.STEPS} 步"
        yield '　'.join(f"{d['shape']} {d['height']:+}（{d['width']}×{d['depth']}）" for d in p['layers'])
    if k=='造物':
        yield f"{p['region']} · {p['name']} · "+'、'.join(d['kind'] for d in p['parts'])
        for part in p['parts']:
            if 'surface' in part:
                d=part['surface']
                yield f"{len(d['points'])} 个截面 · {d['copies']} 条 · 环绕 {d['turns']}° · 扭转 {d['twist']}° · {d['color']}"
        yield from vision.outline(p)
        if p['destination']:yield p['action']+' → '+p['destination']
        for r in p['rules']:yield creation.describe(r)
    if k=='法则':yield '{mode} · 降雨 {rain}% · 气温 {heat}℃ · 重力 {gravity}% · 强度 {power}%'.format(**p)
    if k=='新业':
        yield a['group']+' · 登记后由当地自行试制'
        yield from weave.describe(p)
    if k=='制度':
        yield a['group']+' · 开始试行'
        t={}
        institutions.adopt(t,p,'玩家愿景','')
        yield from institutions.describe(t).splitlines()[1:]
