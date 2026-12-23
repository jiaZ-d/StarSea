"""Culture is stored in each community, separately from human population."""
import math
import rules
import institutions as inst
import foodweb
import weave
import chronicle

CHANNELS=('灵气','元素','机巧')
ROLES=('幼体','采集','寻矿','衔枝','营造','行旅','巡护','传习','长者')


def all_groups(w):
    return w.civic['towns']+w.civic.get('clans',[])


def potential(w,xy):
    # Different physical sources, shared learning and organisation.
    i,j=xy[1]+w.size//2,xy[0]+w.size//2
    green,water,rock=(foodweb.unit(f[i,j]) for f in (w.plants,w.moist,w.rock))
    qi,magic,tech=rules.powers(w.laws)
    vein=math.sqrt(rock*green)*w.energy/100
    gradient=4*water*(1-water)*(.25+.75*abs(2*rock-1))
    return [foodweb.unit(qi*vein),foodweb.unit(magic*gradient),
            foodweb.unit(tech*rock*w.knowledge/100)]


def learn(w,t):
    n=max(1,t['count'])
    qi,element,tech=potential(w,t['xy'])
    workshop=min(1.,t['tools']/n+t['jobs'][4]/n)
    practice=weave.effort(t,'传艺',t['jobs'][7])/n
    study=t.get('study',[0.,0.,0.])
    # Practice accumulates internally. Elemental effects depend on the present
    # terrain. Machinery needs material upkeep and an operating workforce.
    focus=practice*t['trust']*(1.-t['hunger'])
    # Spiritual practice can pass between a school and surrounding lineages.
    nearby=sum(a['disciples']/(1+math.dist(t['xy'],a['xy'])**2) for a in w.dao['sects']) if qi else 0.
    study[0]=foodweb.unit(study[0]*.985+qi*(.08+focus+.04*min(1.,nearby)))
    study[1]=foodweb.unit(.5*study[1]+.5*element*(.4+focus))
    use=min(t['tools'],tech*workshop*.02*n)
    t['tools']-=use
    study[2]=foodweb.unit(.94*study[2]+use/max(.1,.04*n)+tech*focus*.2)
    t['study']=study
    active=[v if enabled else 0. for v,enabled in zip(study,rules.powers(w.laws))]
    t['fluency']=active
    # Enhanced throughput still needs inputs, available workers and transport.
    t['skill']=1.+sum(active)
    if active[1]:
        # Local elemental practice moves moisture, never produces it.
        i,j=t['xy'][1]+w.size//2,t['xy'][0]+w.size//2
        wet=w.moist
        candidates=[(y,x) for y,x in ((i-1,j),(i+1,j),(i,j-1),(i,j+1))
                    if 0<=y<w.size and 0<=x<w.size and w.height[y,x]>w.sea]
        if candidates:
            y,x=max(candidates,key=lambda pos:wet[pos])
            amount=max(0.,min(.01,active[1]*.25*(float(wet[y,x])-float(wet[i,j]))))
            wet[y,x]-=amount
            wet[i,j]+=amount
            w._climate=None
    t['tradition']=foodweb.unit(t.get('tradition',0.)*(.975+.02*active[2])
                                 +focus*(.1+.22*active[0])+.012*min(1.,t['trade']/n))


def observe(w,t):
    special='　'.join(f'{k} {v:.0%}' for k,v,on in zip(CHANNELS,t.get('fluency',[0]*3),rules.powers(w.laws)) if on)
    return f"传承 {t.get('tradition',0.):.0%}　{special}　加工效率 {t.get('skill',1.):.2f} 倍"


def awaken(w):
    import civic
    clans=w.civic['clans']
    current={t['owner']:t for t in clans}
    for i,s in enumerate(w.wildlife):
        t=current.get(i)
        if s.get('kind')!='种群' or not s['count'] or not s.get('habit'):
            if t:
                civic.note(w,t,'族群消散',t['name']+'最后的成员离去，聚藏与技艺散失。')
                clans.remove(t)
            continue
        h=s['habit']
        qi,element,tech=potential(w,s['xy'])
        # Tools transmit only through actual proximity, not global research.
        neighbours=[p for p in w.civic['towns'] if math.dist(p['xy'],s['xy'])<=9 and p['tools']>0]
        exposure=max(qi,element*.58,tech*.38*bool(neighbours))
        safety=foodweb.unit(h['energy']-.3*h['alert'])
        social=h['cohesion']*min(1.,math.log1p(s['count'])/5)
        loss=.003+.018*(1-safety)
        gain=exposure*safety*(.25+social)*(.018+.044*min(1.,h['rounds']/140))
        heritage=t.get('tradition',0.) if t else 0.
        insight=foodweb.unit(s.get('insight',0.)*(1.-loss)+gain+.01*heritage)
        s['insight']=insight
        if t and (insight<.16 or s['count']<4):
            civic.note(w,t,'传承中断',t['name']+'无力再维系共同分工，余众回归种群生活。')
            clans.remove(t)
            t=None
        if not t and exposure>0 and insight>.66 and s['count']>=16 and social>.18:
            uid=-1-i
            name=s['name']+'·'+chronicle.name(w.seed+i,s['xy'],True)+'族'
            t=dict(id=uid,owner=i,name=name,xy=s['xy'][:],year=w.year,rank=0,law='自治',leader=0,
                   jobs=[0]*9,policy='自治',order=None,reason='共同行动',count=s['count'],food=0.,ore=0.,fuel=0.,
                   tools=0.,pressure=0.,hunger=0.,trust=h['cohesion'],deposit=0.,war=False,trade=0.,sects=[],
                   land=[0.,0.],loss=0.,tradition=insight*.4)
            clans.append(t)
            origin=CHANNELS[max(range(3),key=[qi,element*.58,tech*.38*bool(neighbours)].__getitem__)]
            civic.note(w,t,'异族文明',f"{name}借{origin}累积经验，{s['count']} 名成员开始共同储备、分工和传习。")
        if t:
            t['xy']=s['xy'][:]
            t['count']=s['count']
            s['clan']=t['name']
        else:s.pop('clan',None)


def run(w,t,peers):
    import residents
    s=w.wildlife[t['owner']]
    h=s['habit']
    i,j=t['xy'][1]+w.size//2,t['xy'][0]+w.size//2
    t['land']=[float(w.moist[i,j]),float(w.plants[i,j])]
    cell=','.join(map(str,t['xy']))
    deposits=w.civic['deposits']
    t['deposit']=deposits.setdefault(cell,round((.25+foodweb.unit(w.rock[i,j]))*4800,2))
    learn(w,t)
    inst.prepare(w,t,peers)
    t['reason']=t['response_text']
    n=t['count']
    budget=int(n*min(.6,.22+.32*h['energy']))
    weave.discover(w,t)
    workers=[0]*(len(residents.JOBS)+len(w.civic['arts']))
    left=budget
    for x in t.get('works',[]):
        p=w.civic['arts'][x['id']]
        ready=x['enabled'] and all(weave.quantity(t,m['item'])>.01 for m in p['inputs'])
        x['workers']=min(left,max(1,budget//20)) if ready else 0
        left-=x['workers']
        workers[len(residents.JOBS)+x['id']]=x['workers']
    for k,v in enumerate(t['allocation']):workers[k+1]=int(left*v)
    t['jobs']=workers
    t['opening']=[t[k] for k in inst.STOCKS]
    t['exchange']=[0.,0.,0.]
    green=float(w.plants[i,j])
    # Only spare biomass is gathered, above a floor for shelter and regeneration.
    want=(weave.effort(t,'耕作',workers[1])*.08,workers[3]*.12)
    ratio=min(1.,max(0.,green-.14)/(.002*max(.001,sum(want))))
    food,wood=(v*ratio for v in want)
    w.plants[i,j]-=(food+wood)*.002
    if w.flora is not None:wood-=weave.sort_wood(w,t,w.flora[i,j],wood)
    ore=min(t['deposit'],weave.effort(t,'采矿',workers[2])*.05)
    t['deposit']=deposits[cell]=t['deposit']-ore
    t['output']=[food,ore,wood]
    for k,v in zip(inst.STOCKS,t['output']):t[k]+=v
    demand=n*.012*(1-h['energy'])
    eat=min(t['food'],demand)
    tool=min(t['fuel'],t['ore'],weave.effort(t,'工造',workers[4])*.12)
    t['used']=[eat,tool,tool]
    for k,v in zip(inst.STOCKS,t['used']):t[k]-=v
    t['tools']=t['tools']*.95+tool
    t['hunger']=(demand-eat)/max(.01,n*.012)
    t['pressure']=.5*t['hunger']
    t['trust']=foodweb.unit(.93*t['trust']+.07*(1.-t['hunger']))
    h['energy']=foodweb.unit(h['energy']+.25*eat/max(.01,n*.012))
    h['cohesion']=foodweb.unit(h['cohesion']+.05*(t['trust']-.5))
    t['trade']=0.
    if t.get('works'):weave.advance(w,t,weave.catalog(w))


def contacts(w,edges):
    groups=all_groups(w)
    for c in w.civic['clans']:
        near=sorted((math.dist(c['xy'],t['xy']),t['id']) for t in groups if t is not c)
        for distance,uid in near[:2]:
            if 0<distance<=24:
                pair=tuple(sorted((uid,c['id'])))
                if pair not in edges:edges.append(pair)


def restore(w):
    ids=set()
    for t in w.civic['clans']:
        n=t['owner']
        if not (type(n)==int and 0<=n<len(w.wildlife) and n not in ids and t['id']==-1-n):raise ValueError
        s=w.wildlife[n]
        if not (s['kind']=='种群' and s['xy']==t['xy'] and t['count']==s['count'] and s['count']>0
                and s.get('clan')==t['name'] and t['order'] is None):raise ValueError
        ids.add(n)
        inst.restore(t)
        if not all(0<=t[k]<1e15 for k in (*inst.STOCKS,'tools','deposit')):raise ValueError
    for s in w.wildlife:
        if not 0<=s.get('insight',0)<=1:raise ValueError
    for t in all_groups(w):
        for k in ('study','fluency'):
            if k in t and (len(t[k])!=3 or not all(0<=v<=1 for v in t[k])):raise ValueError
        if not 0<=t.get('tradition',0.)<=1:raise ValueError
