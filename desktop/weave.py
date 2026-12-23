"""World-local production and social protocols.

Names have no executable semantics. Programs are guarded transitions between
local states, moving actual lots between owners. Only the transport layer
can commit transfers across a border.
"""
import math
import random
import institutions as inst

BASE=dict(zip(inst.GOODS,inst.STOCKS))
POOLS={'私库':'wares','公库':'commons'}
DEST=tuple(POOLS)+('民用','邻地')
USES=('拆用','耕作','工造','采矿','传艺')
METRICS=inst.STATE+('私存','公存','工龄','履约','从业')
LIMIT=128
LOCAL_LIMIT=10
PROMPT="""你是当地居民。根据可用材料、生态、社会处境和愿景，创造一种当地从未有过的职业、一种有用的新物资和一套组织生产与分享的制度。自由命名，勿复用已有名称。只写提案，不声称发生过。
job职业、product新物资、charter制度、account自定义权益名称各限十二个汉字。inputs用一至三种已有材料，item必须来自可用材料，parts为配比，不能使用新物资本身。总量守恒，产品拆用后只能提供原材料对应的粮食、矿石、燃料价值。
rules 为 1 至 4 条自创交互。给 action 取短名，route 中箭头左侧为来源，右侧为去向。初始新产品先入私库，第一条须从私库开始。公库初始为零，必须先从私库转入，才能使用公库。每期执行当前阶段中第一条可行交互。follow 选顺延时下一条属于下一阶段，选同段备选时紧随其后的条款是本阶段另一种选择。末尾自动回到第一阶段。邻地可自行拒绝，民用时由用途use决定。拆用按原材料回收。选择某个职业会消耗物资并辅助这个职业下期的生产。每阶段权益余额不得为负，除非回到起点，不能花费比已获取更多的权益。amount 是源库存的百分比。私存、公存为产品份数，工龄为经过的期数，履约为已完成次数，从业为该职业人数，粮矿薪是库存占常规需求的百分数。初始只有私库会收到产品，公库存量为零。balance变化用delta，代表本地取得或花费自定义权益，初始为零，第一步必须非负。可设0表示不变，余额不能透支。通常第一步取得、之后花费。用简短名词命名制度，避免长句。一般只有1至5人从业，初期产物常不足一份，注意让提案可执行。reason用一句话说明用途。"""


def fields():
    obj=inst.object_schema
    name=dict(type='string',minLength=1,maxLength=12)
    def enum(items):return dict(type='string',enum=list(items))
    def number(a,b):return dict(type='integer',minimum=a,maximum=b)
    def many(item,n):return dict(type='array',items=item,minItems=1,maxItems=n)
    rule=obj(action=name,delta=number(-100,100),metric=enum(METRICS+('权益',)),op=enum(('>=','<=')),value=number(0,1000000),
             route=enum([a+'→'+b for a in POOLS for b in DEST if a!=b]),amount=number(1,100),
             follow=enum(('顺延','同段备选')))
    return dict(job=name,product=name,charter=name,account=name,use=enum(USES),inputs=many(obj(item=name,parts=number(1,100)),3),
                rules=many(rule,4))


def compile_model(p):
    check(type(p)==dict and type(p.get('rules'))==list and 1<=len(p['rules'])<=4)
    stage=1
    for i,r in enumerate(p['rules']):
        check(type(r)==dict and set(r)=={'action','metric','op','value','route','amount','follow','delta'})
        route=r.pop('route')
        follow=r.pop('follow')
        check(type(route)==str and route.count('→')==1 and follow in ('顺延','同段备选'))
        a,b=route.split('→')
        r.update(source=a,target=b,stage=stage,next=stage+1)
        if follow=='顺延' and i+1<len(p['rules']):stage+=1
    for r in p['rules']:
        if r['next']>stage:r['next']=1
    validate(p)
    balance=0
    for i in range(1,stage+1):
        balance+=max(r['delta'] for r in p['rules'] if r['stage']==i)
        check(balance>=0,'提案需要透支尚未取得的权益')


def check(condition,msg='新业条款无效'):
    if not condition:raise ValueError(msg)


def names(w):
    import residents
    return residents.JOBS+tuple(p['job'] for p in w.civic['arts'])


def known(w,t):
    return {w.civic['arts'][r['id']]['product'] for r in t.get('works',[])}|set(t.get('wares',{}))


def snapshot(w,t):
    nearby=[]
    for x in w.wildlife:
        if x['count'] and math.dist(t['xy'],x['xy'])<=18:
            nearby.append(x['name'])
    return dict(已设权益=t.get('rights',{}).copy(),主体='人类' if 'owner' not in t else w.wildlife[t['owner']]['name'],能力=t.get('fluency',[]),体系=w.laws['mode'],聚落=t['name'],现况=inst.facts(t),可用材料=list(BASE)+sorted(known(w,t)),
                周围生灵=nearby[:6],已有职业=[w.civic['arts'][r['id']]['job'] for r in t.get('works',[])])


def validate(p,available=None):
    def integer(x,lo,hi):return type(x)==int and lo<=x<=hi
    def name(x):return type(x)==str and 1<=len(x)<=12 and all(c.isalnum() or c in '·，、' for c in x)
    check(type(p)==dict and set(p)=={'job','product','charter','inputs','rules','account','use'} and name(p['use']))
    check(all(name(p[k]) for k in ('product','job','charter','account')))
    check(p['product'] not in BASE and p['product'] not in METRICS)
    check(type(p['inputs'])==list and 1<=len(p['inputs'])<=3)
    used=set()
    for x in p['inputs']:
        check(type(x)==dict and set(x)=={'item','parts'} and name(x['item']) and integer(x['parts'],1,100))
        label=x['item']
        check(label not in used and label!=p['product'] and (available is None or label in available),'原料未知、重复或形成循环')
        used.add(label)
    check(type(p['rules'])==list and 1<=len(p['rules'])<=4)
    stages=set()
    for r in p['rules']:
        check(type(r)==dict and set(r)=={'action','delta','stage','metric','op','value','source','target','amount','next'})
        check(name(r['action']) and all(integer(r[k],1,8) for k in ('stage','next')))
        check(integer(r['delta'],-100,100))
        check(r['metric'] in METRICS+('权益',) and r['op'] in ('>=','<=') and integer(r['value'],0,1000000))
        check(r['source'] in POOLS and r['target'] in DEST and r['source']!=r['target'] and integer(r['amount'],1,100))
        stages.add(r['stage'])
    check(any(r['stage']==1 and r['delta']>=0 for r in p['rules']),'首次履约不能透支权益')
    reach={1}
    for _ in stages:
        reach.update(r['next'] for r in p['rules'] if r['stage'] in reach)
    check(reach==stages,'交互阶段存在断点')
    stocked=set()
    for _ in stages:
        for r in p['rules']:
            if r['stage'] in stocked or r['target']=='公库':stocked.add(r['next'])
    check(all(r['source']!='公库' or r['stage'] in stocked for r in p['rules']),'使用公库前没有安排入库')
    check(any(r['stage']==1 and r['source']=='私库' for r in p['rules']),'初始公库为空，请从私库起步')


def recipe(p,index):
    total=sum(x['parts'] for x in p['inputs'])
    mix=[0.,0.,0.]
    for x in p['inputs']:
        key=x['item']
        for j,base in enumerate(BASE):
            mix[j]+=x['parts']/total*((key==base) if key in BASE else index[key][j])
    return mix


def fibres(w):
    return {p['name']+'材':[0.,0.,1.] for p in w.flora_kinds}


def sort_wood(w,t,code,amount):
    # Divert a portion of actual harvested timber into species-specific lots.
    if code and amount>0:
        name=w.flora_kinds[int(code)-1]['name']+'材'
        amount=min(amount*.12,max(0.,t['count']*.025-quantity(t,name)))
        if amount:
            credit(t,'私库',name,amount)
            return amount
    return 0.


def catalog(w):
    result=fibres(w)
    for p in w.civic['arts']:result[p['product']]=recipe(p,result)
    return result


def work(uid,source):
    return dict(id=uid,source=source,stage=1,age=0,done=0,volume=0.,workers=0,last='等待开工',enabled=True)


def register(w,t,p,source):
    validate(p,set(BASE)|known(w,t))
    check(p['use'] in USES+names(w)[9:],'未找到用途对应的职业')
    arts=w.civic['arts']
    check(len(arts)<LIMIT and len(t.get('works',[]))<LOCAL_LIMIT,'本地新业名额已满')
    check(p['product'] not in fibres(w) and p['job'] not in names(w) and all(a['product']!=p['product'] for a in arts),'职业或物资已存在')
    uid=len(arts)
    arts.append(p)
    t.setdefault('works',[]).append(work(uid,source))
    import civic
    civic.note(w,t,'新业萌芽',f"{t['name']}提出{p['charter']}，准备让{p['job']}试制{p['product']}。")
    return uid


def quantity(t,item):
    return t[BASE[item]] if item in BASE else t.get('wares',{}).get(item,0.)


def discover(w,t):
    """Recombine abundant inputs and evolve a local circulation protocol."""
    jobs=t.get('works',[])
    if len(jobs)>=5 or len(w.civic['arts'])>=LIMIT-24 or t['count']<16:return
    rng=random.Random((w.seed<<32)^(w.steps<<10)^t['id']^0x3AD)
    budget=sum(t['jobs'][1:8])
    if rng.random()>min(.24,budget/(500+budget))**1.1/(1+len(jobs)**2):return
    stock=[k for k in list(BASE)+sorted(known(w,t)) if quantity(t,k)>1.]
    if not stock:return
    rng.shuffle(stock)
    stock.sort(key=lambda k:k in BASE)
    materials=stock[:rng.randint(1,min(3,len(stock)))]
    mixtures=catalog(w)
    mix=[sum((float(k==base) if k in BASE else mixtures[k][i]) for k in materials) for i,base in enumerate(BASE)]
    major=max(range(3),key=mix.__getitem__)
    # Vocabulary is presentation only. None of these words dispatch behaviour.
    noun,craft=rng.choice(((('行粮','备粮'),('谷饼','烘焙'),('干粮','制粮')),
                           (('薄片','锻造'),('合金','冶炼'),('磨石','琢石')),
                           (('木炭','烧炭'),('束材','束材'),('木板','木作')))[major])
    root=materials[0][:-1] if materials[0].endswith('材') else t['name'].split('·')[0][:3]
    channel=t.get('fluency',[0.,0.,0.])
    if max(channel)>.15:root+=('灵','晶','精')[channel.index(max(channel))]
    root=''.join(c for c in root if c.isalnum()) or '乡'
    product=root[:5]+noun
    if any(a['product']==product for a in w.civic['arts']):product=product+'·'+str(len(w.civic['arts']))
    # Ordered transfers are synthesized as a walk through available owners.
    rules=[]
    source='私库'
    n=rng.randint(2,4)
    points=rng.randint(1,6)
    for i in range(n):
        choices=[k for k in DEST if k!=source]
        target=rng.choice(choices)
        if i==n-1 and source=='公库':target=rng.choice(('私库','民用','邻地'))
        k=rng.choice(('工龄','履约','私存' if source=='私库' else '公存'))
        limit=rng.randrange(1,6) if k=='工龄' else 0
        label=product[-2:]+{'公库':'合储','私库':'返还','民用':'拆用','邻地':'远送'}[target]
        rules.append(dict(delta=points if i==0 else -points if i==n-1 else 0,stage=i+1,next=(i+1)%n+1,action=label,metric=k,op='>=',value=limit,
                          source=source,target=target,amount=rng.randrange(15,91)))
        source=target if target in POOLS else '私库'
    duty=rng.choice(list(USES)+[w.civic['arts'][x['id']]['job'] for x in jobs])
    p=dict(use=duty,job=root[:5]+craft+rng.choice(('匠','工','师')),product=product,
           account=root[:5]+rng.choice(('工分','信额','份额')),charter=product+rng.choice(('分润约','轮转契','共济规')),
           inputs=[dict(item=k,parts=rng.randint(1,5)) for k in materials],rules=rules)
    if product not in fibres(w) and p['job'] not in names(w) and all(a['product']!=product for a in w.civic['arts']):
        register(w,t,p,'本地探索')


def recruit(w,t,people,chosen,scores):
    import residents as r
    discover(w,t)
    works=t.get('works',[])
    if not works:return
    # Reassignment replaces a base occupation before harvesting, so one person
    # cannot both harvest and process in a period.
    import numpy as np
    candidates=(chosen>=1)&(chosen<=7)
    limit=max(1,int(candidates.sum()*.10))
    ranked=sorted(works,key=lambda x:((x['id']-w.steps)%max(1,len(w.civic['arts']))))
    for x in ranked:
        x['workers']=0
        if not x['enabled'] or not limit:continue
        p=w.civic['arts'][x['id']]
        supply=min(quantity(t,m['item']) for m in p['inputs'])
        if supply<=.01:continue
        need=1+int(min(supply,math.sqrt(t['count']))/(3+quantity(t,p['product'])))
        ids=np.flatnonzero(candidates)
        if not len(ids):break
        job=len(r.JOBS)+x['id']
        fit=(people[ids,r.ID]*137+job*71)%251/251.+.35*(people[ids,r.JOB]==job)-scores[ids].max(axis=1)
        kin=np.isin(people[ids,r.KIN],people[people[:,r.JOB]==job,r.ID])
        fit+=kin*(.26+t.get('intent',{}).get('师承',0)/160)
        take=ids[np.argsort(-fit,kind='stable')[:min(need,limit)]]
        chosen[take]=job
        candidates[take]=False
        x['workers']=len(take)
        limit-=len(take)


def credit(t,pool,item,amount):
    stock=t.setdefault(POOLS[pool],{})
    stock[item]=stock.get(item,0.)+amount


def effort(t,job,workers):
    return workers+min(workers*.45,t.get('support',{}).get(job,0.))


def manufacture(w,t,x,p):
    total=sum(m['parts'] for m in p['inputs'])
    out=min([effort(t,p['job'],x['workers'])*.6*t.get('skill',1.)]+[quantity(t,m['item'])*total/m['parts'] for m in p['inputs']])
    if out<.001:return
    for m in p['inputs']:
        k=m['item']
        amount=out*m['parts']/total
        if k in BASE:
            j=list(BASE).index(k)
            t[BASE[k]]=max(0.,t[BASE[k]]-amount)
            t['used'][j]+=amount
            t['converted'][j]+=amount
        else:t['wares'][k]=max(0.,t['wares'][k]-amount)
    credit(t,'私库',p['product'],out)
    if not x['volume']:
        import civic
        civic.note(w,t,'新物问世',f"{t['name']}的{p['job']}首次制成{p['product']}，共 {out:.2f} 份。")
    x['volume']+=out


def complete(w,t,x,p,r,amount):
    import civic
    if r['delta']>0 or r['target']!='邻地':adjust(t,p,r['delta'])
    x.update(stage=r['next'],done=x['done']+1,last=f"{r['action']} · {amount:.2f} 份已完成")
    if x['done']==1:
        civic.note(w,t,'新约施行',f"{t['name']}按{p['charter']}首次完成{r['action']}，动用{p['product']} {amount:.2f} 份。")


def adjust(t,p,delta):
    rights=t.setdefault('rights',{})
    k=p['account']
    rights[k]=rights.get(k,0)+delta


def advance(w,t,index):
    support={}
    t['converted']=[0.,0.,0.]
    t['recovered']=[0.,0.,0.]
    for x in t.get('works',[]):
        if not x['enabled']:continue
        x['age']+=1
        p=w.civic['arts'][x['id']]
        manufacture(w,t,x,p)
        if x.get('pending'):continue
        x.pop('offer',None)
        key=p['product']
        values=inst.facts(t)
        balance=t.get('rights',{}).get(p['account'],0)
        values.update(权益=balance,私存=quantity(t,key),公存=t.get('commons',{}).get(key,0.),工龄=x['age'],履约=x['done'],从业=x['workers'])
        x['last']='等待条件或原料'
        for line,r in enumerate(p['rules']):
            if x['stage']!=r['stage']:continue
            if balance+r['delta']<0:
                x['last']=p['account']+'不足'
                continue
            v=values[r['metric']]
            if not (v>=r['value'] if r['op']=='>=' else v<=r['value']):continue
            stock=t.get(POOLS[r['source']],{})
            amount=stock.get(key,0.)*r['amount']/100
            if amount<.001:continue
            if r['target']=='邻地':
                x['offer']=line
                x['last']='等待通路和对方同意'
                break
            stock[key]=max(0.,stock[key]-amount)
            if r['target']=='民用' and p['use']!='拆用':
                support[p['use']]=support.get(p['use'],0.)+amount
            elif r['target']=='民用':
                for j,k in enumerate(inst.STOCKS):
                    value=amount*index[key][j]
                    t[k]+=value
                    t['output'][j]+=value
                    t['recovered'][j]+=value
            else:credit(t,r['target'],key,amount)
            complete(w,t,x,p,r,amount)
            break
    t['support']=support


def offer(w,a,b,rel,distance):
    for side,(t,other) in enumerate(((a,b),(b,a))):
        for x in t.get('works',[]):
            if 'offer' not in x or not x['enabled'] or x.get('pending'):continue
            p=w.civic['arts'][x['id']]
            line=x['offer']
            r=p['rules'][line]
            key=p['product']
            stock=t[POOLS[r['source']]]
            amount=min(stock.get(key,0.)*r['amount']/100,(1+t['jobs'][5])*2/(1+.02*distance))
            # Counterpart can decline: receiving, handling and relations have a cost.
            room=other['count']/(1+quantity(other,key))
            value=math.log1p(room)*.24+other['trust']+rel.get('rapport',0.)
            if amount<.001 or value<=.3+.015*distance+other['pressure']:continue
            if r['delta']<0:
                if t.get('rights',{}).get(p['account'],0)+r['delta']<0:continue
                adjust(t,p,r['delta'])
            stock[key]-=amount
            x.pop('offer')
            x['pending']=True
            x['last']=r['action']+' · 在途'
            return dict(side=side,id=x['id'],line=line,amount=amount,item=key,action=r['action'])


def settle(w,trip,towns,success):
    package=trip['package']
    side=package['side']
    owner=towns.get(trip['pair'][side])
    if not owner:return
    x=next(y for y in owner['works'] if y['id']==package['id'])
    p=w.civic['arts'][x['id']]
    r=p['rules'][package['line']]
    amount=package['amount']
    x.pop('pending',None)
    if not success:
        if r['delta']<0:adjust(owner,p,-r['delta'])
        credit(owner,r['source'],p['product'],amount)
        x['last']='断路退还'
        return
    other=towns[trip['pair'][1-side]]
    credit(other,'私库',p['product'],amount)
    complete(w,owner,x,p,r,amount)
    # A supplied product can itself become an input. A receiving community
    # can learn the process only if it already knows the prerequisite inputs.
    works=other.setdefault('works',[])
    if (len(works)<LOCAL_LIMIT-4 and all(v['id']!=x['id'] for v in works)
            and all(k['item'] in set(BASE)|known(w,other) for k in p['inputs'])):
        works.append(work(x['id'],owner['name']+'传入'))


def restore(w):
    d=w.civic
    arts=d['arts']
    check(type(arts)==list and len(arts)<=LIMIT)
    items=set(BASE)|set(fibres(w))
    for p in arts:
        validate(p,items)
        check(p['use'] in USES+names(w)[9:])
        check(p['product'] not in items)
        items.add(p['product'])
    check(len(set(names(w)))==len(names(w)))
    pending=set()
    for t in d['towns']+d['clans']:
        check(all(k in USES+names(w)[9:] and 0<=v<1e15 for k,v in t.get('support',{}).items()))
        check(type(t.get('rights',{}))==dict and type(t.get('support',{}))==dict)
        check(all(key in {p['account'] for p in arts} and type(v)==int and 0<=v<10**15 for key,v in t.get('rights',{}).items()))
        for k in POOLS.values():
            stock=t.get(k,{})
            check(type(stock)==dict and all(key in items-set(BASE) and type(v) in (float,int)
                                            and 0<=v<1e15 for key,v in stock.items()))
        jobs=t.get('works',[])
        check(type(jobs)==list and len(jobs)<=LOCAL_LIMIT and len({r['id'] for r in jobs})==len(jobs))
        for x in jobs:
            check(all(type(x[k])==int and 0<=x[k]<10**12 for k in ('id','age','stage','done','workers')))
            check(x['id']<len(arts) and type(x['enabled'])==bool and type(x['last'])==type(x['source'])==str
                  and 0<=x['volume']<1e15)
            rules=arts[x['id']]['rules']
            check(x['stage'] in {r['stage'] for r in rules})
            if 'offer' in x:
                check(type(x['offer'])==int and 0<=x['offer']<len(rules) and rules[x['offer']]['target']=='邻地')
            if x.get('pending'):pending.add((t['id'],x['id'],x['stage']))
    for rel in d['ties'].values():
        trip=rel.get('trip',{})
        if 'package' not in trip:continue
        q=trip['package']
        check(trip['kind']=='商队' and type(q['side'])==int and q['side'] in (0,1)
              and type(q['id'])==int and 0<=q['id']<len(arts) and .001<=q['amount']<1e15)
        p=arts[q['id']]
        check(q['item']==p['product'] and type(q['line'])==int and 0<=q['line']<len(p['rules']))
        r=p['rules'][q['line']]
        key=trip['pair'][q['side']],q['id'],r['stage']
        check(r['target']=='邻地' and q['action']==r['action'] and key in pending)
        pending.remove(key)
    check(not pending)


def describe(p):
    materials='、'.join(m['item']+'×'+str(m['parts']) for m in p['inputs'])
    use=p['use'] if p['use']=='拆用' else '辅助'+p['use']
    lines=[f"【{p['charter']}】{p['job']}　{materials} → {p['product']}　民用 · {use}"]
    for r in p['rules']:
        lines.append(f"  {r['stage']} → {r['next']}　{r['action']}　{r['metric']}{r['op']}{r['value']}　"
                     f"{r['source']} → {r['target']} {r['amount']}%　{p['account']}{r['delta']:+d}")
    return lines


def report(w,t):
    lines=[]
    for x in t.get('works',[]):
        p=w.civic['arts'][x['id']]
        key=p['product']
        lines.extend(describe(p))
        status='第'+str(x['stage'])+'阶段' if x['enabled'] else '停办'
        lines.append(f"  {x['source']} · {status} · {x['workers']} 人 · 累计制成 {x['volume']:.2f} · 履约 {x['done']} 次")
        lines.append(f"  {p['account']} {t.get('rights',{}).get(p['account'],0)}　私存 {quantity(t,key):.2f}　公存 {t.get('commons',{}).get(key,0.):.2f}　{x['last']}\n")
    extra=known(w,t)-{w.civic['arts'][x['id']]['product'] for x in t.get('works',[])}
    if extra:lines.append('可用物资　'+'、'.join(f'{k} {quantity(t,k):.2f}' for k in sorted(extra)))
    return '\n'.join(lines) or '当地尚未形成新业。居民会在有余料时自行试验，也可以请本机模型起草。'
