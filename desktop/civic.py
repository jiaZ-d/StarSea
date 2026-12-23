"""Connected polities, local government and bounded inter-settlement agency."""
import numpy as np
import chronicle
import adaptation
import institutions
import weave
import cultures
import ecology
import economy
import journeys
import residents as r
import rules

POLICIES=('屯田','工造','通商','守土','兴学')
LAWS=('公仓制','行会制','议会制','宗族制','军府制')
LIMIT=10
REACH=10
TERM=6


def initial():
    return dict(clans=[],arts=[],next_person=1,next_town=1,towns=[],ties={},deposits={},journal=[],
                births=0,lost=0,departed=[],first=[],serial=0,lineage=[],last_birth={},
                total_births=0,total_deaths=0,casualties={},hour_fraction=0.)


def note(w,t,kind,text):
    d=w.civic
    d['serial']+=1
    d['journal'].insert(0,[w.year,t['id'],text])
    del d['journal'][80:]
    if kind not in d['first']:
        d['first'].append(kind)
        chronicle.emit(w,'civic-'+kind,t['xy'][:],kind,text)


def lookup(w,uid):
    return next((t for t in cultures.all_groups(w) if t['id']==uid),None)


def found(w,xy):
    d=w.civic
    uid=d['next_town']
    d['next_town']+=1
    name=chronicle.name(w.seed if uid==1 else w.seed+13*uid,xy,True)
    taken={t['name'] for t in d['towns']}
    if name in taken:
        name=next(n for i in range(64) if (n:=chronicle.name(w.seed+13*uid+i,xy,True)) not in taken)
    t=dict(id=uid,name=name,xy=xy,year=w.year,rank=0,law='自治',leader=0,
           jobs=[0]*9,policy='自治',order=None,reason='初立聚落',count=0,stress=0,
           food=0.,ore=0.,fuel=0.,tools=0.,pressure=0.,hunger=0.,trust=.65,
           deposit=1.,war=False,trade=0.,sects=[],land=[0.,0.],loss=0.)
    d['towns'].append(t)
    return t


def organize(w,c):
    d=w.civic
    mid=w.size//2
    viable=(c['land']>0)&(c['temp']>0)&(c['temp']<47)
    if w._void is not None:viable &= ~w._void
    if w.regional is not None:
        viable &= (w.regional[...,0]<.5)&(w.regional[...,3]<.9)
    # Every capital must keep a viable centre. Neighbours may inherit the site.
    for t in d['towns'][:]:
        x,y=t['xy']
        if viable[mid+y,mid+x] and w.people[mid+y,mid+x]>.025:continue
        d['towns'].remove(t)
        note(w,t,'聚落消散',t['name']+'失去可以定居的中心，居民不再受原制度约束。')
    if len(d['towns'])<LIMIT and (not d['towns'] or w.steps%6==0):
        candidates=w.people*viable
        def exclude(x,y):
            i,j=y+mid,x+mid
            candidates[max(0,i-8):i+9,max(0,j-8):j+9]=0
        for t in d['towns']:exclude(*t['xy'])
        sea=w.sea
        for _ in range(24):
            i,j=divmod(int(candidates.argmax()),w.size)
            if candidates[i,j]<.1:break
            xy=[j-mid,i-mid]
            sl,mask=rules.area(w,xy,c['temp'],sea)
            if rules.residents(w.people[sl][mask])>=rules.MIN_SETTLERS:
                found(w,xy)
                if len(d['towns'])==LIMIT:break
            exclude(*xy)
    return borders(w,viable)


def borders(w,viable):
    """Assign cells by shortest traversable route. Contacts need a shared dry edge."""
    n=w.size//2
    labels=np.zeros(w.height.shape,np.int32)
    distances=np.full(w.height.shape,REACH+1,np.int16)
    edges=set()
    views=[]
    for t in w.civic['towns']:
        x,y=t['xy']
        i,j=y+n,x+n
        sl=np.s_[max(0,i-REACH):i+REACH+1,max(0,j-REACH):j+REACH+1]
        dist=ecology.distances(viable[sl],i-sl[0].start,j-sl[1].start,REACH)
        take=(dist>=0)&(dist<distances[sl])
        labels[sl][take]=t['id']
        distances[sl][take]=dist[take]
        views.append((t,labels[max(0,i-REACH-1):i+REACH+2,max(0,j-REACH-1):j+REACH+2]))
    for t,area in views:
        uid=t['id']
        for a in (area,area.T):
            x,y=a[:-1],a[1:]
            for other in np.unique(y[(x==uid)&(y>uid)]):edges.add((uid,int(other)))
            for other in np.unique(x[(y==uid)&(x>uid)]):edges.add((uid,int(other)))
    return labels,sorted(edges)


def pressure(w,capacity):
    """Last period's famine and war affect local carrying capacity, never distant land."""
    a=w._citizens
    if not len(a):return
    n=w.size//2
    for t in w.civic['towns']:
        if t['pressure']<=0:continue
        loc=a[a[:,r.TOWN]==t['id']]
        y,x=n+loc[:,r.Y],n+loc[:,r.X]
        capacity[y,x]*=1.-t['pressure']


def priorities(t):
    f,m,s,h,g,d,e=t.get('allocation',[1/7]*7)
    return dict(zip(POLICIES,(f,m+h,g,d,e)))


def strategy(w,t):
    scores=priorities(t)
    return dict(聚落=t['name'],体系=w.laws['mode'],制度=t['law'],居民=t['count'],
                缺粮百分比=round(100*t['hunger']),库存=[round(t[k],1) for k in economy.STOCKS],
                资源顺序='粮食、矿石、燃料',信任百分比=round(t['trust']*100),
                交战=t['war'],上期贸易量=round(t['trade'],1),方向=w.focus,
                本地优先级={k:round(v,2) for k,v in scores.items()},每阶段步数=TERM)


def enact(w,uid,choices,reason,source):
    t=lookup(w,uid)
    if not t or not t['count']:raise ValueError('该聚落已消散')
    if len(choices)!=2 or any(p not in POLICIES for p in choices):raise ValueError('未知治理方针')
    t['order']=dict(choices=list(choices),left=TERM*2,source=source,reason=reason[:80])
    note(w,t,'制定方针',t['name']+'采纳'+source+'方针，先'+choices[0]+'，再'+choices[1]+'。')


def govern(w,t,idx,labels,neighbors=()):
    a=w._citizens[idx]
    t['count']=len(idx)
    t['sects']=[s['name'] for s in w.dao['sects'] if w.laws['mode']=='仙侠' and w.laws['power'] and
                labels[w.size//2+s['xy'][1],w.size//2+s['xy'][0]]==t['id']]
    age=w.year-a[:,r.BORN]
    if not np.any(a[:,r.ID]==t['leader']):
        eligible=(age>=18)&(age<75)
        score=np.minimum(age,55)+9*(a[:,r.JOB]==7)+4*(a[:,r.FRIEND]>0)
        t['leader']=int(a[np.argmax(np.where(eligible,score,-1)),r.ID]) if eligible.any() else 0
    if not t['rank'] and len(idx)>=45 and w.knowledge>=30 and t['trust']>=.3:
        t['rank']=1
        note(w,t,'城邦兴起',t['name']+'形成城邦，推举在地居民主持议事。')
    elif t['rank']==1 and len(idx)>=120 and w.knowledge>=50 and t['trust']>.45:
        t['rank']=2
        a[:,r.MEM]|=128
        w._citizens[idx]=a
        note(w,t,'立国',t['name']+'从城邦建国，沿用本地制度。')
    if t['rank'] and (len(idx)<15 or t['trust']<.16):
        t['rank']-=1
        note(w,t,'制度衰退',t['name']+'人口或信任不足，退回'+('氏族','城邦')[t['rank']]+'。')
    y,x=a[:,r.Y]+w.size//2,a[:,r.X]+w.size//2
    t['land']=[float(w.moist[y,x].mean()),float(w.plants[y,x].mean())]
    cultures.learn(w,t)
    institutions.prepare(w,t,neighbors)
    t['law']='自治'
    o=t['order']
    if o:
        t['policy']=o['choices'][int(o['left']<=TERM)]
        t['reason']=o['source']+' · '+o['reason']
        o['left']-=1
        if not o['left']:t['order']=None
    else:
        t['policy']='自治'
        t['reason']=t['response_text']


def diplomacy(w,edges):
    journeys.diplomacy(w,edges,note)


def advance(w,dt):
    d=w.civic
    cultures.awaken(w)
    if not w.population and not len(w._citizens) and not d['towns'] and not d['clans'] and not d['ties']:return
    if w.population and any(e['id']=='tribe' for e in w.events):
        labels,edges=organize(w,ecology.climate(w))
    else:
        labels,edges=np.zeros(w.height.shape,np.int32),[]
    r.reconcile(w,labels,dt)
    a=w._citizens
    outside=a[:,r.TOWN]==0
    a[outside,r.JOB]=np.where(w.year-a[outside,r.BORN]>=15,1,0)
    groups={}
    peers=institutions.surroundings(w)
    index=None
    for t in d['towns'][:]:
        idx=np.flatnonzero(a[:,r.TOWN]==t['id'])
        if not len(idx):
            d['towns'].remove(t)
            continue
        groups[t['id']]=idx
        govern(w,t,idx,labels,peers[t["id"]])
        economy.produce(w,t,idx,t['policy'])
        economy.consume(w,t,idx,dt,harvest=True)
        if t.get('works'):
            if index is None or len(index)!=len(w.civic['arts'])+len(w.flora_kinds):index=weave.catalog(w)
            weave.advance(w,t,index)
        adaptation.assess(w,t)
    for t in d['clans']:
        cultures.run(w,t,peers[t['id']])
    cultures.contacts(w,edges)
    diplomacy(w,edges)
    institutions.finish(w)
    # Logging changes live cover after the ecosystem tick. Rebuild the same
    # derived fields that loading this exact snapshot will reconstruct.
    if groups or d['clans']:ecology.aura(w)
    w._climate=None


def restore(w,data,meta):
    if 'civic' not in meta:
        # No invented prior decisions or events in a legacy save.
        r.reconcile(w,np.zeros(w.height.shape,np.int32),0,True)
        a=w._citizens
        a[:,r.JOB]=np.where(w.year-a[:,r.BORN]>=15,1,0)
        return
    try:
        w.civic=d=meta['civic']
        if meta.get('rules_version',0)<3:
            d.update(lineage=[],last_birth={},total_births=0,total_deaths=0,casualties={})
        if meta.get('rules_version',0)<7:
            d.setdefault('arts',[])
            d.setdefault('clans',[])
        legacy=meta.get('rules_version',0)<4
        if legacy:d['hour_fraction']=0.
        if set(d)!=set(initial()) or len(d['towns'])>LIMIT:raise ValueError
        if len(set(t['id'] for t in d['towns']))!=len(d['towns']):raise ValueError
        for t in d['towns']:
            if not (0<t['id']<d['next_town'] and t['law'] in LAWS+('自治',) and t['policy'] in POLICIES+('自治',)
                    and rules.exists(w,t['xy']) and t['rank'] in (0,1,2)):raise ValueError
            if not all(0<=t[k]<1e15 for k in (*economy.STOCKS,'tools','deposit')):raise ValueError
            institutions.restore(t)
            o=t['order']
            if o and (not 0<o['left']<=2*TERM or len(o['choices'])!=2 or
                      any(p not in POLICIES for p in o['choices'])):raise ValueError
        if 'citizens' in data:r.restore(w,data['citizens'])
        elif d['next_person']>1 and any(t['count'] for t in d['towns']):raise ValueError
        if legacy:journeys.migrate(w)
        journeys.validate(w)
        weave.restore(w)
        cultures.restore(w)
    except (TypeError,KeyError,ValueError,IndexError,OverflowError,AttributeError) as exc:
        raise ValueError('文明或居民存档异常') from exc
