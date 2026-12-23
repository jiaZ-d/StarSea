"""An institution is data: guarded contributions to intentions, never executable code."""
import math
import random

STOCKS=('food','ore','fuel')
LABOUR=('耕作','采矿','采薪','工造','行商','守卫','传艺')
GOODS=('粮','矿','薪')
STATE=GOODS+('人口','信任','缺粮','缺暖','工具','战损','林地','水分')
PAIR=('往来','摩擦','相距','收粮','收矿','收薪','付粮','付矿','付薪')
OBS=STATE+tuple('邻'+s for s in STATE)+PAIR+('期龄','记忆')
LOCAL=LABOUR+('留粮','留矿','留薪','师承','记忆')
OFFERS=tuple(direction+k for direction in ('送出','索取') for k in GOODS)
BILATERAL=OFFERS+('亲近','强硬')
OUTPUT=LOCAL+BILATERAL
PROMPT="""你是这片土地上居民的议事代表。依据资源、过往成败与愿景，自拟一种能试行、能被检验的地方制度。无需模仿已有制度，不能宣称已经发生。给制度取简短名字。
clauses 是独立条款，可用不同条件、先后期龄、往来记录和记忆组合成多期安排。每条 when 全满足才加总 change。空 when 表示无条件。数值都是整数。粮矿薪为库存占一期需求的百分比，人口和期龄是计数，水分林地、信任、缺粮、缺暖、战损是百分比。邻表示对方，往来是已送达次数，相距为格数，收付为上次实际交割量。分工数值是意愿增减，留粮留矿留薪调整保留意愿，师承影响择业，记忆是自定义计数器初值0。
含邻居条件的内政条款在上期至少一个邻居满足全部条件时生效一次，双方关系按各自邻居判断。送出表示本地愿给对方，索取表示希望对方给本地。送出和索取的强度只用正数。期龄从1到period，先后安排优先使用期龄。只有其他条款确实改变记忆才可以判断记忆。亲近与强硬影响评估交往及冲突的倾向。每条只写有意义的变化。只写规则，不许给世界直接增加物资或决定对方接受。"""


def object_schema(**fields):
    return dict(type='object',properties=fields,required=list(fields),additionalProperties=False)


def fields():
    def choice(seq):return dict(type='string',enum=list(seq))
    def integer(lo,hi):return dict(type='integer',minimum=lo,maximum=hi)
    def sequence(item,n,lo=1):return dict(type='array',items=item,minItems=lo,maxItems=n)
    test=object_schema(metric=choice(OBS),op=choice(('>=','<=')),value=integer(-10000,10000000))
    term=object_schema(effect=choice(OUTPUT),amount=integer(-100,100))
    return dict(name=dict(type='string',minLength=1,maxLength=22),period=integer(2,40),
                clauses=sequence(object_schema(when=sequence(test,3,0),change=sequence(term,5)),5))


def validate(plan):
    def check(ok):
        if not ok:raise ValueError('制度的条件、权重或范围无效')
    def integer(v,a,b):return type(v)==int and a<=v<=b
    check(type(plan)==dict and set(plan)=={'name','period','clauses'})
    name=plan['name']
    check(type(name)==str and name.strip() and len(name)<=22 and name.isprintable() and not set('<>&')&set(name))
    check(integer(plan['period'],2,40) and type(plan['clauses'])==list and 1<=len(plan['clauses'])<=5)
    for c in plan['clauses']:
        check(type(c)==dict and set(c)=={'when','change'} and type(c['when'])==list and len(c['when'])<=3
              and type(c['change'])==list and 1<=len(c['change'])<=5)
        for test in c['when']:
            check(type(test)==dict and set(test)=={'metric','op','value'} and test['metric'] in OBS
                  and test['op'] in ('>=','<=') and integer(test['value'],-10000,10000000))
        for term in c['change']:
            check(type(term)==dict and set(term)=={'effect','amount'} and term['effect'] in OUTPUT
                  and integer(term['amount'],-100,100))
            if term['effect'] in OFFERS:check(term['amount']>0)
        check(any(t['amount'] for t in c['change']))
    # Bound the possible counter range before each period. Ignore exogenous
    # conditions here so that a merely uncertain proposal is still allowed.
    lo=hi=0
    possible=set()
    for age in range(1,plan['period']+1):
        low,high=lo,hi
        for i,c in enumerate(plan['clauses']):
            bounds={'期龄':[age,age],'记忆':[lo,hi]}
            for test in c['when']:
                limits=bounds.setdefault(test['metric'],[-math.inf,math.inf])
                if test['op']=='>=':limits[0]=max(limits[0],test['value'])
                else:limits[1]=min(limits[1],test['value'])
            if any(a>b for a,b in bounds.values()):continue
            possible.add(i)
            v=sum(t['amount'] for t in c['change'] if t['effect']=='记忆')
            low+=min(0,v)
            high+=max(0,v)
        lo,hi=max(-10000,low),min(10000,high)
    if len(possible)!=len(plan['clauses']):raise ValueError('存在无法达到的期龄、记忆或矛盾条件')


def needs(t):
    n=max(t['count'],1)
    food,wood=n,n*.12
    return (max(.01,food),max(.2,n*.06),max(.01,wood))


def facts(t):
    stock=[round(100*t[k]/n) for k,n in zip(STOCKS,needs(t))]
    wet,green=t.get('land',[.5,.5])
    cold=1-min((s[1] for s in t.get('seasons',[])),default=1.)
    return dict(zip(STATE,stock+[t['count'],round(t['trust']*100),round(t['hunger']*100),
               round(cold*100),round(t['tools']),round(t['loss']*100),round(green*100),round(wet*100)]))


def snapshot(w,t):
    peers=[]
    for rel in w.civic['ties'].values():
        if t['id'] in rel['pair']:
            other=next((s for s in (w.civic['towns']+w.civic.get('clans',[])) if s['id']==sum(rel['pair'])-t['id']),None)
            if other:peers.append(dict(聚落=other['name'],数据=facts(other),往来=rel.get('completed',0),摩擦=rel['tension']))
    history=[dict(分工={k:round(v*100) for k,v in zip(LABOUR,x['work'])},同期福祉变化=round(x['delta'],3))
             for _,x in similar(t,context(t))[:3]]
    return dict(体系=w.laws['mode'],聚落=t['name'],传承=round(t.get('tradition',0.)*100),本地=facts(t),邻居=peers,相近经历=history,近期尝试=t.get('experiments',[])[-2:],
                当前制度=[x['plan'] for x in t.get('customs',[])])


def adopt(t,plan,origin,reason):
    validate(plan)
    rules=t.setdefault('customs',[])
    if len(rules)>=3:raise ValueError('该地已有三种制度在试行')
    if any(x['plan']['name']==plan['name'] for x in rules):raise ValueError('该制度正在试行')
    rules.append(dict(plan=plan,origin=origin,why=reason,age=0,memory=0,score=0.,uses=0,hits=[]))


def bilateral(t,peer,rel,distance):
    result={'邻'+k:v for k,v in facts(peer).items()}
    i=rel['pair'].index(t['id'])
    last=rel.get('last_cargo',[[0.]*3,[0.]*3])
    result.update(dict(zip(PAIR,[rel.get('completed',0),rel['tension'],distance]+
                       [round(v) for v in last[1-i]+last[i]])))
    return result


def surroundings(w):
    towns={t['id']:t for t in (w.civic['towns']+w.civic.get('clans',[]))}
    peers={k:[] for k in towns}
    for rel in w.civic['ties'].values():
        for i,k in enumerate(rel['pair']):
            if k in towns and rel['pair'][1-i] in towns:
                peers[k].append(bilateral(towns[k],towns[rel['pair'][1-i]],rel,rel.get('distance',0)))
    return peers


def evaluate(t,peer=None,rel=None,distance=0,neighbors=()):
    world=facts(t)
    if peer:neighbors=[bilateral(t,peer,rel,distance)]
    effects={}
    for trial in t.get('customs',[]):
        world.update(期龄=trial['age'],记忆=trial['memory'])
        for i,c in enumerate(trial['plan']['clauses']):
            def matches(other):
                for x in c['when']:
                    v=world.get(x['metric'],other.get(x['metric']))
                    if v is None or not (v>=x['value'] if x['op']=='>=' else v<=x['value']):return False
                return True
            if not any(map(matches,neighbors or [{}])):continue
            for term in c['change']:
                key=term['effect']
                if (key in BILATERAL)!=bool(peer):continue
                effects[key]=effects.get(key,0)+term['amount']
                if i not in trial['hits']:trial['hits'].append(i)
    return {k:max(-100,min(100,v)) for k,v in effects.items()}


def welfare(t):
    stock=sum(math.log1p(min(5,t[k]/n)) for k,n in zip(STOCKS,needs(t)))
    return stock*.15+t['trust']-t['hunger']-t['pressure']+math.log1p(t['count'])*.15


def context(t):
    return [t[k]/(n+t[k]) for k,n in zip(STOCKS,needs(t))]+[
        t['trust'],t['hunger'],t['pressure'],min(1.,t['loss']),float(t['war']),
        *t['land'],t['trade']/(max(1,t['count'])+t['trade'])]


def similar(t,state):
    def distance(x):return sum((u-v)**2 for u,v in zip(x['state'],state))
    return sorted(((distance(x),x) for x in t.get('experience',[])),key=lambda entry:entry[0])[:5]


def remember(t,delta):
    # Retain both positive and negative returns observed after each decision.
    records=t.setdefault('experience',[])
    if 'previous' in t:
        records.append(dict(state=t['previous'],work=t['allocation'],genes=t['genes'],delta=delta))
        del records[:-24]
    t['previous']=context(t)
    matches=similar(t,t['previous'])
    t['evidence']=[round(x['delta'],3) for _,x in matches]
    return [(math.exp(-3*d)*math.tanh(4*x['delta']),x) for d,x in matches]


def prepare(w,t,neighbors=()):
    # Measure changes over periods in which each trial actually fired.
    now=welfare(t)
    delta=now-t.get('baseline',now)
    t['baseline']=now
    active=t.setdefault('customs',[])
    for trial in active[:]:
        if trial['hits']:
            trial['uses']+=1
            trial['score']+=delta
        trial['hits']=[]
        if trial['age']>=trial['plan']['period']:
            t.setdefault('experiments',[]).append(dict(制度=trial['plan']['name'],条款=trial['plan'],生效期数=trial['uses'],
                                                    福祉变化=round(trial['score'],3)))
            del t['experiments'][:-8]
            active.remove(trial)
    for trial in active:
        trial['age']+=1
    influence=evaluate(t,neighbors=neighbors)
    t['intent']=influence
    # Bounded online policy search. Each settlement explores its own mixture
    # of labour, social learning, storage preferences and attitudes to risk.
    rng=random.Random((w.seed<<32)^(w.steps<<12)^t['id'])
    evidence=remember(t,delta)
    genes=t.get('genes')
    if genes is None:
        genes=[rng.uniform(-.14,.14) for _ in range(13)]
        t['best']=genes[:]
    elif delta>0:
        t['best']=[.6*x+.4*y for x,y in zip(t['best'],genes)]
    scale=1+sum(abs(u) for u,x in evidence)
    genes=[]
    for j,v in enumerate(t['best']):
        learned=sum(u*(x['genes'][j]-v) for u,x in evidence)/scale
        genes.append(max(-1.,min(1.,v+learned+rng.gauss(0,.09))))
    t['genes']=genes
    # Project production under candidate labour allocations. No lookup table
    # from a shortage to an occupation, a political regime or a social event.
    n=max(t['count'],1)
    wet,trees=t.get('land',[.5,.5])
    preference=[sum(u*(x['work'][i]-1/7) for u,x in evidence)/scale for i in range(7)]
    def value(x):
        f,m,s,h,g,d,e=x
        outputs=((f*3.15+.12)*min(1.,wet*1.9)*min(1.,trees*1.22),
                 min(t['deposit']/n,m*.65),s*1.9)
        scores=0.
        for j,(key,flow,req) in enumerate(zip(STOCKS,outputs,(1.,.06,.12))):
            available=t[key]/n+flow
            scores+=math.log(.025+min(available/req,1.4))*(1+genes[7+j]*.4)
        scores+=min(h,min(outputs[1]+t['ore']/n,outputs[2]*2))*2
        scores+=math.log1p(5*g)*(.1+t['trade']/n)+math.log1p(6*d)*(.15+t['loss']+float(t['war']))
        scores+=math.log1p(4*e)*(.15+t['trust']*.3)
        scores+=.3*(f*(w.focus=='繁育')+e*(w.focus=='求知'))
        return scores+sum(v*(genes[i]+preference[i]+influence.get(LABOUR[i],0)*.035) for i,v in enumerate(x))
    prior=t.get('allocation',[1/7]*7)
    options=[prior]+[x['work'] for u,x in evidence if u>0]
    for _ in range(14):
        draw=[(p+.05)*rng.lognormvariate(0,.72) for p in prior]
        total=sum(draw)
        options.append([v/total for v in draw])
    t['allocation']=max(options,key=value)
    t['response_text']='、'.join(f'{LABOUR[i]} {t["allocation"][i]:.0%}' for i in sorted(range(7),key=lambda i:-t['allocation'][i])[:3])


def finish(w):
    for t in (w.civic['towns']+w.civic.get('clans',[])):
        for trial in t.get('customs',[]):
            if trial['hits']:
                for i in trial['hits']:
                    for term in trial['plan']['clauses'][i]['change']:
                        if term['effect']=='记忆':
                            trial['memory']=max(-10000,min(10000,trial['memory']+term['amount']))


def describe(t):
    lines=['分工意向　'+t.get('response_text','待下一期推演')]
    if t.get('evidence'):
        lines.append('参考相似经历的福祉变化　'+'　'.join(f'{v:+.2f}' for v in t['evidence']))
    for x in t.get('customs',[]):
        p=x['plan']
        lines.append(f"【{p['name']}】{x['origin']}　{x['age']}/{p['period']} 期　记忆 {x['memory']}　福祉变化 {x['score']:+.2f}")
        lines.append(x['why'])
        for i,c in enumerate(p['clauses']):
            cond=' 且 '.join(v['metric']+v['op']+str(v['value']) for v in c['when']) or '每期'
            def explain(v):
                k,n=v['effect'],v['amount']
                if k in OFFERS:
                    return ('愿意给出' if k.startswith('送出') else '希望收到')+k[-1]+'（意愿 '+str(n)+'）'
                return k+format(n,'+d')
            actions='、'.join(map(explain,c['change']))
            lines.append(('已触发　' if i in x['hits'] else '等待中　')+cond+' → '+actions)
    for item in reversed(t.get('experiments',[])):
        lines.append(f"已结束　{item['制度']}　生效 {item['生效期数']} 期　福祉变化 {item['福祉变化']:+.2f}")
    return '\n'.join(lines)

    
def restore(t):
    def check(ok):
        if not ok:raise ValueError('制度存档异常')
    if 'genes' in t:
        for k,n in [('genes',13),('best',13),('allocation',7)]:
            check(len(t[k])==n and all(-1<=v<=1 for v in t[k]))
        check(min(t['allocation'])>=0 and abs(sum(t['allocation'])-1)<1e-6 and math.isfinite(t['baseline']))
    def vector(values,n):
        return len(values)==n and all(type(v) in (float,int) and -1<=v<=1 for v in values)
    if 'previous' in t:check('genes' in t and vector(t['previous'],11))
    check(len(t.get('experience',[]))<=24)
    for x in t.get('experience',[]):
        check(vector(x['state'],11) and vector(x['work'],7) and vector(x['genes'],13)
              and min(x['work'])>=0 and abs(sum(x['work'])-1)<1e-6 and math.isfinite(x['delta']))
    check(len(t.get('evidence',[]))<=5 and all(math.isfinite(v) for v in t.get('evidence',[])))
    check(len(t.get('customs',[]))<=3 and len(t.get('experiments',[]))<=8)
    for x in t.get('customs',[]):
        validate(x['plan'])
        check(type(x['age'])==type(x['memory'])==type(x['uses'])==int and
              0<=x['uses']<=x['age']<=x['plan']['period'] and abs(x['memory'])<=10000 and math.isfinite(x['score']))
        check(type(x['why'])==type(x['origin'])==str and len(x['why'])<=120 and len(x['origin'])<=40)
        check(type(x['hits'])==list and len(set(x['hits']))==len(x['hits']) and
              all(type(i)==int and 0<=i<len(x['plan']['clauses']) for i in x['hits']))
    for e in t.get('experiments',[]):
        if '条款' in e:validate(e['条款'])
        check(type(e['制度'])==str and 0<=e['生效期数']<=40 and math.isfinite(e['福祉变化']))


def negotiate(a,b,rel,distance):
    """Optimize signed cargo vectors against both parties' outside options."""
    rel['distance']=distance
    sides=(a,b)
    wants=[evaluate(t,sides[1-i],rel,distance) for i,t in enumerate(sides)]
    goods=[[t[k] for k in STOCKS] for t in sides]
    req=[needs(t) for t in sides]
    genes=[t.get('genes',[0.]*13) for t in sides]
    free=[]
    affinity=[]
    risks=[]
    capacity=(1+sum(t['jobs'][5] for t in sides))*2/(1+distance*.02)
    for i,t in enumerate(sides):
        g=genes[i]
        retain=[max(0.,.55+g[7+j]+t.get('intent',{}).get('留'+k,0)*.01) for j,k in enumerate(GOODS)]
        free.append([min(capacity,max(0.,v-n*r)) for v,n,r in zip(goods[i],req[i],retain)])
        affinity.append(g[11]*.4+rel.get('rapport',0.)+wants[i].get('亲近',0)*.01)
        other=sides[1-i]
        strength=(t['jobs'][6]+t['count']*.05+1)/(other['jobs'][6]+other['count']*.05+1)
        cost=(1+distance*.015)/math.sqrt(strength)+t['loss']+t['trust']*.3
        need=sum(math.log1p(min(target,supply)/(target+held)) for target,supply,held in
                 zip(req[i],goods[1-i],goods[i]))/3
        drive=(t['hunger']+t['pressure'])*(.5+need)+g[12]+wants[i].get('强硬',0)*.02-affinity[i]
        risks.append(drive+rel['tension']*.005-cost)
    weights=[[(bid.get('送出'+k,0)-bid.get('索取'+k,0))*.01 for k in GOODS] for bid in wants]
    # Every dimension is bidirectional. Include combined proposals and
    # search different terms of trade without declaring a currency or price.
    proposals=[[max(0.,weights[0][j])*free[0][j]-max(0.,weights[1][j])*free[1][j] for j in range(3)]]
    for j in range(3):
        for k in range(3):
            if j==k or not (free[0][j] or free[1][k]):continue
            for ratio in (.25,.5,1.,2.,4.):
                vec=[0.,0.,0.]
                vec[j]=free[0][j]*min(1.,ratio)
                vec[k]=-free[1][k]*min(1.,1/ratio)
                proposals.append(vec)
    best=0.
    cargo=None
    for vec in proposals:
        size=sum(map(abs,vec))
        if size<.001:continue
        scale=min(1.,capacity/size)
        vec=[v*scale for v in vec]
        utility=[]
        for i in range(2):
            score=0.
            for j,v in enumerate(vec):
                out=v*(1-2*i)
                score+=math.log1p(-out/(req[i][j]+goods[i][j]))+weights[i][j]*out/req[i][j]
            utility.append(score)
        gains=[u+affinity[i]*max(0.,utility[1-i])-.00005*distance for i,u in enumerate(utility)]
        merit=math.sqrt(max(0.,gains[0])*max(0.,gains[1]))
        if merit>best:
            best=merit
            cargo=[[max(0.,v*sign) for v in vec] for sign in (1,-1)]
    # Staying home has value zero. Force is unilateral, exchange voluntary.
    risk=max(risks)
    rel['tension']=round(min(100.,max(0.,.62*rel['tension']+30*(risk-best))))
    rel['estimate']=[round(v,3) for v in (best,risk)]
    conflict=not rel['truce'] and risk>best
    return (None if conflict else cargo),conflict
