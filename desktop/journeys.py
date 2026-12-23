"""Grounded, persistent trade and military expeditions between adjacent polities."""
import math
import heapq
import numpy as np
import ecology
import economy
import residents as r
import rules
import skirmish
import adaptation
import institutions
import weave


def ground(w):
    c=ecology.climate(w)
    mask=(c['land']>.002)&(c['temp']>0)&(c['temp']<47)
    if w.regional is not None:mask &= (w.regional[...,0]<.5)&(w.regional[...,3]<.9)
    if w._void is not None:mask &= ~w._void
    return mask


def route(w,origin,goal,dry):
    """Least-cost walk. Distance, passable slopes and a finite supply range."""
    n=w.size//2
    start,end=tuple(origin),tuple(goal)
    if not dry[n+start[1],n+start[0]] or not dry[n+end[1],n+end[0]]:return
    # Houses are centred on odd/odd parcels. Prefer streets between them.
    # Keep the route outside the actual footprints of the mountain schools.
    sites=[s['xy'] for s in w.dao['sects']] if w.laws['mode']=='仙侠' else []
    blocked=set()
    for sx,sy in sites:
        clearance=min(2.55**2,*((x-sx)**2+(y-sy)**2 for x,y in (start,end)))
        blocked.update((sx+i,sy+j) for i in range(-2,3) for j in range(-2,3) if i*i+j*j<clearance)
    queue=[(0.,0.,start)]
    parent={start:None}
    best={start:0.}
    while queue:
        _,cost,here=heapq.heappop(queue)
        if cost>best[here]:continue
        if here==end:
            path=[]
            while here is not None:
                path.append(list(here))
                here=parent[here]
            return path[::-1] if 1<len(path)<=49 else None
        x,y=here
        for u,v in ((x+1,y),(x-1,y),(x,y+1),(x,y-1)):
            if max(abs(u),abs(v))>n or not dry[n+v,n+u]:continue
            slope=abs(float(w.height[n+v,n+u]-w.height[n+y,n+x]))
            if slope>.057:continue
            if (u,v) in blocked:continue
            new=cost+1+40*slope+(4.0 if u%2 and v%2 else 0.)
            dist=abs(end[0]-u)+abs(end[1]-v)
            if new+dist>64 or new>=best.get((u,v),math.inf):continue
            best[u,v]=new
            parent[u,v]=here
            heapq.heappush(queue,(new+dist,new,(u,v)))


def possible(w,trip,dry):
    yx=np.asarray(trip['path'],int)[:,::-1]+w.size//2
    i,j=yx.T
    return bool(dry[i,j].all() and (np.abs(np.diff(w.height[i,j]))<=.057).all())


def active(w):
    return [rel['trip'] for rel in w.civic['ties'].values() if rel.get('trip')]


def find(w,uid):
    return next((trip for trip in active(w) if trip['id']==uid),None)


def hours(w,path,army):
    # Caravans average 20 km/day. Two armies each cover half the route at
    # 24 km/day. The travel rate includes overnight rest and gradient.
    n=w.size//2
    rise=sum(abs(float(w.height[n+y,n+x])-float(w.height[n+v,n+u]))
             for (x,y),(u,v) in zip(path,path[1:]))
    distance=rules.CELL_KM*(len(path)-1+rise*10)
    return max(2,math.ceil(distance*24/(48 if army else 20)))


def start(w,a,b,path,army=False):
    return dict(id=f"{w.steps}-{a['id']}-{b['id']}",pair=[a['id'],b['id']],
                names=[a['name'],b['name']],kind='军队' if army else '商队',path=path,
                tick=0,duration=hours(w,path,army),
                cargo=[[0.,0.,0.],[0.,0.,0.]],forces=[0,0],casualties=[0,0])


def book(t,amounts,sign):
    for i,k in enumerate(economy.STOCKS):
        value=amounts[i]*sign
        t[k]=max(0.,t[k]+value)
        t['exchange'][i]+=value


def dispatch(w,a,b,path,cargo):
    trip=start(w,a,b,path)
    trip['cargo']=cargo
    for i,t in enumerate((a,b)):
        book(t,cargo[i],-1.)
        if not any(cargo[1-i]):
            trip['aid']=[i,int(np.argmax(cargo[i]))]
    return trip


def deliver(a,b,trip):
    amount=sum(map(sum,trip['cargo']))
    for i,t in enumerate((a,b)):
        book(t,trip['cargo'][1-i],1.)
        t['trade']+=amount
    return amount


def cancel(w,rel,towns,note):
    trip=rel.get('trip')
    if not trip:return
    if 'package' in trip:weave.settle(w,trip,towns,False)
    survivors=[]
    for i,uid in enumerate(trip['pair']):
        t=towns.get(uid)
        if not t:continue
        survivors.append(t)
        if trip['kind']=='商队':book(t,trip['cargo'][i],1.)
    if survivors:
        text='与'.join(trip['names'])+'之间的道路中断。'
        text+=('在途物资退还原主，消散聚落的物资遗失。' if len(survivors)<2 else '在途物资退还原主。') if trip['kind']=='商队' else '两军撤离。'
        note(w,survivors[0],'道路中断',text)
    rel.pop('trip',None)
    rel.update(state='道路中断',war=0,tension=0)


def troops(w,t):
    a=w._citizens
    age=w.year-a[:,r.BORN]
    available=(a[:,r.TOWN]==t['id'])&(age>=18)&(age<61)
    if w.civic['casualties']:
        available &= ~np.isin(a[:,r.ID],[int(k) for k in w.civic['casualties']])
    guard=available&(a[:,r.JOB]==6)
    reserve=np.flatnonzero(available&~guard)[:max(1,t['count']//20)]
    return np.r_[np.flatnonzero(guard),reserve]


def mobilize(w,a,b,committed,limits=None):
    """Rotate the roster between periods, never enlarge a column in transit."""
    forces=[]
    for i,t in enumerate((a,b)):
        pool=troops(w,t)
        pool=pool[~committed[pool]]
        if limits is not None:pool=pool[:limits[i]]
        if not len(pool):return None
        forces.append(pool)
    for pool in forces:committed[pool]=True
    return forces


def battle(w,rel,a,b,note):
    trip=rel['trip']
    for t in (a,b):t['war']=True
    if trip['tick']<trip['duration']:
        rel['state']='行军'
        return
    rel['state']='交战'
    if '两军交锋' not in w.civic['first']:
        note(w,a,'两军交锋',f"{a['name']}与{b['name']}行军 {trip['duration']} 小时后交锋。")
    if trip['tick']==trip['duration']:return
    ended=skirmish.clash(w,trip,(a,b))
    rel['war']=skirmish.HOURS-trip['round']
    if ended:
        rel.pop('trip')
        loss=trip['casualties']
        cost=sum(loss)/max(1,a['count']+b['count'])
        rest=max(1,round(trip['round']**.5+cost*40))
        rel.update(war=0,tension=0,truce=rest,state='停战',rapport=-min(.6,cost*4))
        left=trip['routed']
        note(w,a,'停战',f"{a['name']}与{b['name']}交锋 {trip['round']} 小时后停战，"
             f"两地分别战殁 {loss[0]}、{loss[1]} 人，撤离 {left[0]}、{left[1]} 人，休战 {rest} 期。")


def progress(w,rel,towns,note,dry=None,delta=1):
    trip=rel['trip']
    if dry is not None and not possible(w,trip,dry):
        cancel(w,rel,towns,note)
        return
    a,b=(towns[k] for k in trip['pair'])
    trip['tick']+=delta
    if trip['kind']=='军队':
        battle(w,rel,a,b,note)
    elif trip['tick']>=trip['duration']:
        rel['goods']=deliver(a,b,trip)
        # Knowledge can travel only on a completed route. Infrastructure
        # still has to be maintained locally.
        if a.get('fluency',[0]*3)[2] or b.get('fluency',[0]*3)[2]:
            gap=a.get('tradition',0.)-b.get('tradition',0.)
            junior=b if gap>0 else a
            junior['tradition']=junior.get('tradition',0.)+.12*abs(gap)
        package=trip.get('package')
        if package:
            weave.settle(w,trip,towns,True)
            rel['goods']+=package['amount']
            for t in (a,b):t['trade']+=package['amount']
            note(w,(a,b)[package['side']],'新物交割',f"{package['action']} · {package['item']} {package['amount']:.2f} 份送达{trip['names'][1-package['side']]}。")
        adaptation.receive(w,trip,rel,a,b)
        rel.update(state='送达',tension=round(rel['tension']*(1-max(0.,rel['rapport']))))
        rel.pop('trip')
        if not package and 'aid' not in trip:
            note(w,a,'互市',f"{a['name']}与{b['name']}历时 {trip['duration']} 小时交割，共 {rel['goods']:.1f} 份，其中矿石 {sum(c[1] for c in trip['cargo']):.1f} 份。")


def tick(w,note,fast=False,manual=False):
    """One local hour. Headless runs can skip hours with no state changes."""
    if w.paused and not manual:return
    moving=[rel for rel in w.civic['ties'].values() if rel.get('trip')]
    if not moving:return
    delta=1
    if fast:
        delta=max(1,min(r['trip']['duration']-r['trip']['tick'] for r in moving))
    towns={t['id']:t for t in (w.civic['towns']+w.civic['clans'])}
    dry=ground(w)
    for rel in moving:progress(w,rel,towns,note,dry,delta)


def finish(w,note):
    if w.paused:return
    while active(w):tick(w,note,True)
    w.civic['hour_fraction']=0.


def migrate(w):
    """v25 saved abstract steps. Preserve distance travelled and existing losses."""
    busy=np.zeros(len(w._citizens),bool)
    towns={t['id']:t for t in (w.civic['towns']+w.civic['clans'])}
    for rel in w.civic['ties'].values():
        if not (-1<=rel.get('rapport',0.)<=1 and 0<=rel['tension']<=100 and 0<=rel.get('completed',0)):
            raise ValueError('关系存档异常')
        if 'last_cargo' in rel and not (len(rel['last_cargo'])==2 and all(
                len(c)==3 and all(0<=v<1e15 for v in c) for c in rel['last_cargo'])):raise ValueError
        t=rel.get('trip')
        if not t:continue
        army=t['kind']=='军队'
        elapsed=t['tick']/t['duration']
        t['duration']=hours(w,t['path'],army)
        t['tick']=min(t['duration']-int(not army),int(t['duration']*elapsed))
        if army:
            a,b=(towns[k] for k in t['pair'])
            forces=mobilize(w,a,b,busy,t.get('remaining',t['forces']))
            if not forces:
                rel.pop('trip')
                rel.update(war=0,tension=0,truce=1,state='撤军')
                continue
            skirmish.enlist(w,t,forces)
            rel['war']=skirmish.HOURS


def diplomacy(w,edges,note):
    d=w.civic
    old=d['ties']
    d['ties']={}
    towns={t['id']:t for t in d['towns']+d['clans'] if t['count']>=6}
    dry=ground(w)
    contacts={f'{x}-{y}':(x,y) for x,y in edges if x in towns and y in towns}
    for key,rel in old.items():
        if key not in contacts:
            cancel(w,rel,{t['id']:t for t in d['towns']+d['clans']},note)
    committed=np.zeros(len(w._citizens),bool)
    # Give existing columns priority over newly opened fronts.
    def priority(key):
        return old.get(key,{}).get('trip',{}).get('kind')!='军队'
    for key in sorted(contacts,key=priority):
        x,y=contacts[key]
        a,b=towns[x],towns[y]
        rel=old.get(key,dict(pair=[x,y],tension=0,war=0,truce=0,state='接壤',goods=0.))
        d['ties'][key]=rel
        rel['goods']=0.
        trip=rel.get('trip')
        if trip:
            progress(w,rel,towns,note,dry)
            continue
        path=route(w,a['xy'],b['xy'],dry)
        if not path:
            rel.update(state='无通路',war=0,tension=0)
            continue
        # Pre-v25 conflicts have no saved march. Mobilize on a real path.
        if not rel['war']:
            cargo,conflict=institutions.negotiate(a,b,rel,len(path)-1)
            package=None if conflict else weave.offer(w,a,b,rel,len(path)-1)
            if cargo or package:
                trade=dispatch(w,a,b,path,cargo) if cargo else start(w,a,b,path)
                if package:
                    trade['package']=package
                    trade.pop('aid',None)
                rel.update(trip=trade,state=package['action'] if package else '接济' if 'aid' in trade else '运输')
                if '商队启程' not in d['first']:
                    note(w,a,'商队启程',f"{a['name']}与{b['name']}的商队携货启程，预计 {trade['duration']} 小时后交割。")
            else:
                rel['state']='休战' if rel['truce'] else ('对峙' if rel['tension'] else '接壤')
                if conflict and min(x,y)>0:rel['war']=skirmish.HOURS
                elif conflict:rel['state']='避让'
            rel['truce']=max(0,rel['truce']-1)
        if rel['war']:
            trip=start(w,a,b,path,True)
            forces=mobilize(w,a,b,committed)
            if not forces:
                rel.update(war=0,state='对峙')
                continue
            skirmish.enlist(w,trip,forces)
            a['war']=b['war']=True
            rel.update(state='行军',trip=trip)
            note(w,a,'资源争端',a['name']+'与'+b['name']+'的争端升级，两军出发。')


def validate(w):
    committed=set()
    if not 0<=w.civic['hour_fraction']<1:raise ValueError('行程时钟异常')
    towns={t['id'] for t in (w.civic['towns']+w.civic['clans'])}
    for rel in w.civic['ties'].values():
        if not (-1<=rel.get('rapport',0.)<=1 and 0<=rel['tension']<=100 and 0<=rel.get('completed',0)):
            raise ValueError('关系存档异常')
        if 'last_cargo' in rel and not (len(rel['last_cargo'])==2 and all(
                len(c)==3 and all(0<=v<1e15 for v in c) for c in rel['last_cargo'])):raise ValueError
        t=rel.get('trip')
        if not t:continue
        path=t['path']
        if not (2<=len(path)<=49 and t['pair']==rel['pair'] and t['kind'] in ('军队','商队')
                and type(t['tick'])==type(t['duration'])==int and set(t['pair'])<=towns
                and 0<=t['tick']<t['duration']+skirmish.HOURS and 2<=t['duration']<=512
                and len(t['cargo'])==len(t['forces'])==len(t['names'])==len(t['casualties'])==2
                and all(type(v)==int and v>=0 for v in t['forces']+t['casualties'])
                and ('remaining' not in t or (len(t['remaining'])==2 and all(type(v)==int and 0<=v<=cap
                    for v,cap in zip(t['remaining'],t['forces']))))
                and all(len(c)==3 and all(0<=v<1e15 for v in c) for c in t['cargo'])
                and all(len(p)==2 and all(type(v)==int for v in p) and rules.exists(w,p) for p in path)
                and all(abs(a[0]-b[0])+abs(a[1]-b[1])==1 for a,b in zip(path,path[1:]))):
            raise ValueError('商路或行军记录异常')
        if 'aid' in t and (t['kind']!='商队' or t['aid'] not in ([0,0],[1,0],[0,1],[1,1],[0,2],[1,2])):
            raise ValueError('接济物资异常')
        if t['kind']=='军队':
            skirmish.validate(w,t,committed)
            if t['round']!=max(0,t['tick']-t['duration']):raise ValueError('交战时间异常')
        elif t['tick']>=t['duration']:raise ValueError('已送达商队仍在途中')
