"""Coupled food web. The renderer observes learned tendencies, never advances them."""
import math
import random
from copy import deepcopy
import ecology

TIMES=('午夜','黎明','白昼','黄昏')


def unit(x):
    return max(0.,min(1.,float(x)))


def instinct(s):
    # A founder's initial variation belongs to its lineage, not to its species label.
    x,y=s['xy']
    rng=random.Random(int(s.get('born',0))*101+x*7919+y*607+int(s.get('seen',0)))
    clock=[rng.uniform(.18,.94) for _ in TIMES]
    return dict(clock=clock,bias=clock[:],cohesion=rng.uniform(.25,.7),
                energy=.6,alert=.1,food='',taste={},rounds=0,seed=None,spread=0,loss=0.)


def fork(s,child):
    if 'habit' not in s:return
    child['habit']=deepcopy(s['habit'])
    child['habit'].update(seed=None,food='',rounds=0,spread=0)


def overlap(p,q):
    a,b=p.get('habit'),q.get('habit')
    if not a or not b:return 1.
    x,y=a['clock'],b['clock']
    activity=sum(i*j for i,j in zip(x,y))/max(.1,sum(x))
    return (.3+1.25*activity)*(1.15-.38*b['cohesion'])


def nearby(w,s,i,j):
    c=ecology.climate(w)
    for di,dj in ((0,0),(1,0),(-1,0),(0,-1),(0,1)):
        u,v=i+di,j+dj
        if not (0<=u<w.size and 0<=v<w.size):continue
        if c['water'][u,v] or c['people'][u,v]>.025:continue
        if w.regional is not None and w.regional[u,v,0]>.5:continue
        if s['form']!='飞鸟' and (c['water'][i,j] or abs(w.height[u,v]-w.height[i,j])>.16):continue
        yield u,v


def disperse(w,h,sites):
    seed=h['seed']
    if not seed or w.flora is None:return
    code,life=seed
    h['seed']=[code,life-1] if life>1 else None
    plant=w.flora_kinds[code-1]
    if not plant['area'] or 'gone' in plant:
        h['seed']=None
        return
    # Dispersal competes for existing unclaimed ground. It adds no biomass.
    options=[(ecology.fitness(w,plant,i,j),i,j) for i,j in sites
             if not w.flora[i,j] and w.plants[i,j]>.12]
    if not options:return
    fit,i,j=max(options)
    if fit<ecology.TAKE:return
    w.flora[i,j]=code
    plant['area']+=1
    plant['seeded']=plant.get('seeded',0)+1
    w.flora_version+=1
    h['spread']+=1
    h['seed']=None


def graze(w,s,h,sites,rng):
    options=[]
    for i,j in sites:
        code=int(w.flora[i,j]) if w.flora is not None else 0
        plant=w.flora_kinds[code-1] if code else {}
        # Body size vs. mature plant height influences accessibility. Previously
        # eaten plants may invest in defence at a cost to reproduction.
        height=plant.get('size',1.)*(1.+.45*bool(ecology.LOOKS.get(plant.get('look'))))
        reach=s.get('scale',1.)+(.8 if s['form']=='飞鸟' else 0.)
        quality=(.55+.45*min(1.,reach/max(.1,height)))*(1.-.55*plant.get('defence',0.))
        amount=max(0.,float(w.plants[i,j])-.035)
        if not amount:continue
        learned=h['taste'].get(str(code),.5)
        score=amount*(quality+learned+rng.random()*.28)
        options.append((score,i,j,code,amount,quality))
    if not options:return 0.
    _,i,j,code,amount,quality=max(options)
    # The patch represents many square kilometres of plant cover.
    demand=.00032*math.sqrt(s['count'])*(.6+.6*sum(h['clock'])/4)
    bite=min(amount,demand)
    w.plants[i,j]-=bite
    reward=quality*bite/demand
    key=str(code)
    h['taste'][key]=.7*h['taste'].get(key,.5)+.3*reward
    if len(h['taste'])>12:del h['taste'][min(h['taste'],key=h['taste'].get)]
    if code:
        plant=w.flora_kinds[code-1]
        h['food']=plant['name']
        plant['grazer']=s['name']
        plant['browsed']=plant.get('browsed',0.)+bite
        plant['damage']=plant.get('damage',0.)+bite
        if not h['seed'] and rng.random()<reward*(1.-plant.get('defence',0.)):
            h['seed']=[code,4]
    else:h['food']='野生草本'
    return reward


def live(w,s,n,pressed,prey):
    h=s.get('habit')
    if not h:
        h=s['habit']=instinct(s)
    h['rounds']+=1
    h['food']=''
    rng=random.Random((int(w.seed)<<36)^(int(w.steps)<<12)^n)
    i,j=s['xy'][1]+w.size//2,s['xy'][0]+w.size//2
    c=ecology.climate(w)
    heat=(float(c['temp'][i,j])-18.)/40
    green=float(w.plants[i,j])
    danger=unit(pressed)
    h['alert']=unit(.73*h['alert']+.27*danger)
    sun=(-1,0,1,0)
    # Estimate the return of four activity windows over the entire period,
    # independently of pause, camera time and the display's day/night cycle.
    threat=[0.]*4
    if pressed or prey:
        for other in w.wildlife:
            if other is s:continue
            if pressed and ecology.can_hunt(w,other,s):sign=-1.
            elif prey and ecology.can_hunt(w,s,other):sign=1.
            else:continue
            times=other.get('habit',{}).get('clock',[.5]*4)
            for k,v in enumerate(times):threat[k]+=sign*v
    h['cohesion']=unit(.92*h['cohesion']+.08*unit(.25+.62*danger+.25*green-.3*(1-h['energy'])))
    for k,v in enumerate(h['clock']):
        exposure=abs(heat+.27*sun[k])
        value=.43+.72*h['bias'][k]-.57*exposure+.33*threat[k]+.21*(1-h['energy'])+rng.uniform(-.14,.14)
        h['clock'][k]=.88*v+.12*unit(value)
    if '狩猎' in s.get('effect',()) or s.get('guild') in ('猛兽','猛禽'):
        gain=unit(.33+prey*.65)
    elif s.get('guild')=='灵' or s['form']=='灵体':
        gain=unit(.35+w.energy/130)
    else:
        sites=list(nearby(w,s,i,j))
        disperse(w,h,sites)
        gain=graze(w,s,h,sites,rng)
    h['energy']=unit(.78*h['energy']+.22*gain)
    h['loss']=danger
    return .016*(h['energy']-.54)


def response(w):
    for plant in w.flora_kinds:
        damage=plant.pop('damage',0.)
        if not damage and 'defence' not in plant:continue
        defence=plant.get('defence',0.)
        plant['defence']=unit(.85*defence+.15*min(1.,damage*8.))


def motion(s,choices,day,draw):
    h=s.get('habit')
    if not h:return choices[min(len(choices)-1,int(draw*len(choices)))]
    active=h['clock'][round(day*4)%4]
    weights=[]
    for action in choices:
        if action in ('休憩','栖息','隐没'):value=3*(1-active)
        elif action in ('觅食','巡游','聚灵'):value=active*(1.+3*(1-h['energy']))
        elif action in ('嚎叫','嬉戏'):value=active*h['energy']*h['cohesion']
        else:value=active
        weights.append(max(.01,value))
    point=draw*sum(weights)
    for action,value in zip(choices,weights):
        point-=value
        if point<=0:return action
    return choices[-1]


def report(s):
    h=s.get('habit')
    if not h:return '尚在观察'
    preferred=TIMES[max(range(4),key=h['clock'].__getitem__)]
    food=' · 近食'+h['food'] if h['food'] else ''
    seeds=f" · 传种扎根 {h['spread']} 处" if h['spread'] else ''
    return f"{preferred}较活跃 · 聚群 {h['cohesion']:.0%} · 饱足 {h['energy']:.0%} · 戒备 {h['alert']:.0%}"+food+seeds


def plant_report(p):
    if not p.get('grazer'):return ''
    return f"近受{p['grazer']}取食 · 防御 {p.get('defence',0.):.0%} · 借动物扎根 {p.get('seeded',0)} 处"


def restore(w):
    def real(v):return type(v) in (float,int) and 0<=v<=1
    try:
        for s in w.wildlife:
            if 'habit' not in s:continue
            h=s['habit']
            if not (len(h['clock'])==len(h['bias'])==4 and all(real(v) for v in h['clock']+h['bias']) and all(
                real(h[k]) for k in ('energy','alert','cohesion','loss')) and type(h['food'])==str
                and len(h['taste'])<=12 and all(real(v) for v in h['taste'].values())
                and all(type(h[k])==int and h[k]>=0 for k in ('rounds','spread'))):raise ValueError
            seed=h['seed']
            if seed is not None and not (len(seed)==2 and type(seed[0])==type(seed[1])==int
                 and 0<seed[0]<=len(w.flora_kinds) and 0<seed[1]<=4):raise ValueError
        for p in w.flora_kinds:
            if not (real(p.get('defence',0.)) and all(0<=p.get(k,0)<1e12 for k in ('browsed','damage','seeded'))):
                raise ValueError
    except (AttributeError,ValueError,KeyError,TypeError,IndexError) as exc:
        raise ValueError('生灵习性存档异常') from exc
