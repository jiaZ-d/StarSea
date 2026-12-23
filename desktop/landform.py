"""Bounded relief commands shared by local inference and player previews."""
import re
import numpy as np
import intent

ACTIONS=('隆起','下沉','侵蚀','沉积')
REGIONS=intent.REGIONS[1:]
TERMS={'隆起':'隆起|抬升|地势升高|地面升高|造山|高山|群山|山脉|崇山|山峰',
       '下沉':'下沉|沉降|地势降低|地面降低|凹陷|盆地|峡谷',
       '侵蚀':'侵蚀|风化|削平|平坦|平原','沉积':'沉积|淤积|填海'}

def parse(text):
    text=''.join(text.split())
    region=next((k for k in REGIONS[5:] if k in text),None)
    if not region:
        region=next((k for k,v in intent.DIRECTIONS.items() if re.search(v,text)),'全境')
    rule=bool(re.search('法则|持续|永久',text))
    action=next((k for k,p in TERMS.items() if re.search(p,text)),None)
    if re.search('解除|取消|撤销|停止',text):
        if action or re.search('地形法则|地势法则|地貌法则',text):
            return region,'解除',True
        return
    if action and (rule or region!='全境' or re.search('隆起|下沉|抬升|沉降|造山|沉积|侵蚀|缓慢|逐渐',text)):
        return region,action,rule

def change(w,region,action,rule=False,strength=3,model=False):
    if (region not in intent.REGIONS or type(strength)!=int or not 1<=strength<=3
            or (action not in ACTIONS and not (rule and action=='解除'))
            or (model and (rule or region not in REGIONS or strength>2))):
        raise ValueError('无效地形指令')
    if not model:
        for key,job in list(w.relief_jobs.items()):
            if job['model'] and (region==key or action!='解除'):
                del w.relief_jobs[key]
    if action=='解除':
        w.relief_rules.pop(region,None)
        w.relief_jobs.pop(region,None)
    elif rule:
        w.relief_rules[region]=action
        w.relief_jobs.pop(region,None)
    else:
        if model and (w.relief_jobs or region in w.relief_rules or '全境' in w.relief_rules or w._shape_left):
            raise ValueError('优先执行玩家地势指令')
        w.relief_jobs[region]=dict(action=action,left=8 if model else 24,strength=strength,model=model)
    title='模型地势' if model else '地形法则' if rule else '地势渐变'
    w.record(f'{title} · {region} · {action}')

def restore(w,meta):
    rules=meta.get('relief_rules',{})
    jobs=meta.get('relief_jobs',{})
    if not isinstance(rules,dict) or not isinstance(jobs,dict):
        raise ValueError('地势记录无效')
    for region,action in rules.items():
        if region not in intent.REGIONS or action not in ACTIONS:
            raise ValueError('地形法则无效')
    for region,j in jobs.items():
        if (region not in intent.REGIONS or not isinstance(j,dict)
                or set(j)!={'action','model','strength','left'} or j['action'] not in ACTIONS
                or type(j['model'])!=bool or type(j['strength'])!=int or type(j['left'])!=int
                or not 1<=j['strength']<=(2 if j['model'] else 3)
                or not 1<=j['left']<=(8 if j['model'] else 24)
                or (j['model'] and (region not in REGIONS or len(jobs)>1 or region in rules or '全境' in rules))):
            raise ValueError('地势进度无效')
    w.relief_rules,w.relief_jobs=rules,jobs

def summary(w):
    # Sparse slices keep inference preparation independent of full map resolution.
    result={}
    sea=w.sea
    n=w.size
    for name,ys,xs in [('北方',(2,3),(0,3)),('南方',(0,1),(0,3)),
                       ('东方',(0,3),(2,3)),('西方',(0,3),(0,1)),('中部',(1,2),(1,2))]:
        y,x=(slice(a*n//3,b*n//3,5) for a,b in (ys,xs))
        active=True if w._void is None else ~w._void[y,x]
        if not np.any(active):continue
        result[name]=[round(float(np.mean(v[y,x],where=active)-offset),4)
                      for v,offset in ((w.height,sea),(w.moist,0),(w.plants,0),(w.people,0))]
    return result

TREAD=.004    # deepest a trodden home cell sits below its four neighbours

def settle(w):
    """Home cells stay a shallow hollow. An animal stands about .008 tall, so
    a deeper one hides the whole herd from every side view."""
    h=w.height
    for s in w.wildlife:
        if s['count'] and s['form'] in ('鹿','狼'):
            k=w.size//2
            j=min(max(s['xy'][0]+k,1),w.size-2)
            i=min(max(s['xy'][1]+k,1),w.size-2)
            if h[i,j]>w.sea:
                h[i,j]=max(h[i,j],min(h[i-1,j],h[i+1,j],h[i,j-1],h[i,j+1])-TREAD)

def advance(w,curvature):
    h=w.height
    # Hoof and paw traffic compacts the inhabited cell.
    if w.wildlife:
        k=w.size//2
        sea=w.sea
        for s in w.wildlife:
            if s['count'] and s['form'] in ('鹿','狼'):
                x,y=s['xy']
                i,j=y+k,x+k
                if h[i,j]>sea:
                    h[i,j]-=min(.00018,.000025+s['count']*.000001)
        settle(w)
    if not (w.relief_rules or w.relief_jobs):
        return
    total=None
    def add(region,action,rate,model=False):
        nonlocal total
        if region not in w._masks:
            w._masks[region]=intent.mask(w,region,w.size//2)
        weight=w._masks[region]
        if action=='隆起':
            effect=.6+.65*w.rock
        elif action=='下沉':
            effect=-1.
        elif action=='侵蚀':
            effect=np.clip(curvature*70,-1,1)-.15*w.moist
        else:
            effect=.25+.75*w.moist
        delta=weight*effect*rate
        if model:
            # Never stack an autonomous edit onto a player-protected cell.
            for protected in w.relief_rules:
                np.copyto(delta,0,where=w._masks[protected]>0)
        if total is None:
            total=delta
        else:
            total+=delta
    for region,action in w.relief_rules.items():
        add(region,action,.00032)
    for region,j in list(w.relief_jobs.items()):
        add(region,j['action'],j['strength']*(.00024 if j['model'] else .00075),j['model'])
        j['left']-=1
        if not j['left']:
            del w.relief_jobs[region]
    np.clip(total,-.003,.003,out=total)
    h+=total
