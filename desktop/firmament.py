"""One observable sky per world and the history of its cultivation lineages."""
import math
import numpy as np
import chronicle
import territory
import ecology

MONTH=29.53059
START=14.44
PERIOD=180.
PHASES=('朔月','娥眉月','上弦月','盈凸月','满月','亏凸月','下弦月','残月')
REALMS=('炼气','筑基','金丹','元婴','化神','渡劫','飞升')
PATHS={'顺势修行':'正常修行，参与邻近宗门的灵脉争夺。','避世静修':'避开争斗，修行慢一成，寿元增加四十年。','结阵护法':'修行慢一成，门人足够时提升渡劫成功率。'}
LIMITS=(232,420,650,940,1280,1700)


def sky(days):
    angle=(.5-days%1)*math.tau
    phase=days%MONTH/MONTH
    def orbit(a,tilt):
        return np.array([math.sin(a),-math.sin(tilt)*math.cos(a),math.cos(tilt)*math.cos(a)])
    sun=orbit(angle,.58)
    moon=orbit(angle+phase*math.tau,.50)
    t=min(1.,max(0.,(sun[2]+.19)/.40))
    brightness=t*t*(3-2*t)
    light=(sun if sun[2]>0 else moon).copy()
    light[2]=max(.18,light[2])
    light/=np.linalg.norm(light)
    return sun,moon,light,brightness


def high_sun(days):
    """The upper realm has a separate sun which never goes below its horizon."""
    t=days*math.tau
    azimuth=-.99+.61*math.sin(t)
    altitude=.71-.18*math.cos(t)
    v=math.cos(altitude)
    return np.array([v*math.cos(azimuth),v*math.sin(azimuth),math.sin(altitude)])


def clock(days):
    minutes=int(days%1*1440+.00001)
    return f'{minutes//60:02d}:{minutes%60:02d}  ·  {PHASES[round(days%MONTH/MONTH*8)%8]}'


def initial():
    return dict(sects=[],islands=[],wheel=[],study=0.,serial=0,souls=0,contest=0)


def enabled(w):
    return w.laws['mode']=='仙侠' and w.laws['power']>0


def active(w):
    return enabled(w) and bool(w.dao['islands'])


def realm(s):
    return REALMS[min(6,int(s['xp']//100))]


def sites(w):
    if active(w):
        for a in w.dao['islands']:yield -a['soul']
    yield from range(len(w.dao['sects']))


def site(w,i):
    if i<0:
        if enabled(w):return next((a for a in w.dao['islands'] if a['soul']==-i),None)
    elif i<len(w.dao['sects']) and w.laws['mode']=='仙侠':
        s=w.dao['sects'][i]
        x,y=s['xy']
        if w.height[y+w.size//2,x+w.size//2]>w.sea:return s


def status(w):
    d=w.dao
    if not enabled(w):return '灵气断绝，传承沉寂'
    if d['sects'] or d['islands'] or d['wheel']:
        return f'宗门 {len(d["sects"])}　界外仙岛 {len(d["islands"])}　待轮回 {len(d["wheel"])}'
    if not any(e['id']=='cultivation' for e in w.events):return '等待第一位修行者'
    return f'开山传道 · {int(d["study"])}%'


def roll(w,*parts):
    # Replaying the same branch must produce the same soul, duel and tribulation.
    import hashlib
    key=','.join(map(str,(w.seed,*parts))).encode('ascii')
    return int.from_bytes(hashlib.blake2s(key,digest_size=4).digest(),'big')


def lifespan(s):
    return LIMITS[min(5,int(s['xp']//100))]+(40 if s['path']=='避世静修' else 0)


def chance(w,s):
    p=s['person']
    ward=16 if s['path']=='结阵护法' and s['disciples']>=6 else 0
    return min(96,max(12,int(30+min(18,w.energy*.35)+min(15,s['disciples']*.45)
                   +min(10,w.laws['power']*.08)+ward+min(12,p['attempt']*5)+s['luck']*8)))


def record(w,s,kind,title,story,person=None):
    p=person or s['person']
    key=f'dao-{kind}-{s["serial"]}-{p["soul"]}-{p["life"]}-{w.steps}'
    chronicle.emit(w,key,s['xy'],title,story,p['name'])
    w.events[-1].update(soul=p['soul'],life=p['life'],sect=s['serial'])
    return key


def recruit(w,s,legacy=''):
    d=w.dao
    old=None if legacy else next((p for p in d['wheel'] if p['ready']<=w.year),None)
    if old:
        d['wheel'].remove(old)
        soul,life=old['soul'],old['life']+1
    else:
        d['souls']+=1
        soul,life=d['souls'],1
    seed=roll(w,soul,life)
    name=legacy or chronicle.name(seed,s['xy'])+'清霁玄辞昭尘雪松星白云秋'[(seed//64)%12]
    if not legacy:
        used={e['actor'] for e in w.events}
        used.update(other['person']['name'] for other in d['sects'] if other.get('person'))
        for offset in range(1,769):
            if name not in used:break
            name=chronicle.name(seed+offset,s['xy'])+'清霁玄辞昭尘雪松星白云秋'[((seed+offset)//64)%12]
        if name in used:name+=str(soul)+'·'+str(life)
    p=dict(soul=soul,life=life,name=name,age=16,attempt=0,injury=0,previous=old['name'] if old else '')
    s['person']=p
    if old:
        s['xp']=min(72.,old['memory']*.13)
        record(w,s,'rebirth','转世 · '+name,
               f'{old["name"]}轮回后以{name}之名拜入{s["name"]}，带着前世感悟开启第{life}世。')
    return p


def die(w,s,cause):
    p=s['person']
    record(w,s,'death',cause+' · '+p['name'],
           f'{s["name"]}传人{p["name"]}{cause}，享年{p["age"]}岁。魂归轮回，待有缘山门接引。')
    w.dao['wheel'].append(dict(soul=p['soul'],life=p['life'],name=p['name'],ready=w.year+36,
                               memory=s['xp'],cause=cause))
    s.update(person=None,xp=0.)


def ascend(w,s,legacy=None):
    p=s['person']
    islands=w.dao['islands']
    seed=roll(w,p['soul'],p['life'],s['serial'])
    name=chronicle.name(seed,s['xy'],True)+('屿','洲','岛','岫')[seed//64%4]
    taken={a['name'] for a in islands}
    for off in range(1,257):
        if name not in taken:break
        name=chronicle.name(seed+off,s['xy'],True)+('屿','洲','岛','岫')[(seed+off)//64%4]
    if name in taken:name+=str(len(islands)+1)
    a=dict(name=name,owner=p['name'],soul=p['soul'],life=p['life'],sect=s['serial'],
           school=s['name'],year=w.year,style=seed%3,xy=s['xy'][:],age=p['age'],previous=p['previous'])
    if legacy is not None:
        a['event']=legacy['id']
        a['year']=legacy['year']
        a['age']=0
    else:
        a['event']=record(w,s,'rise','飞升开岛 · '+p['name'],
                    f'{s["name"]}的{p["name"]}于{p["age"]}岁渡过天劫，在母世界天穹外的虚空开辟了{name}。')
    a['direction'],a['layer']=attachment(s['xy'],islands)
    a.update(years=0,span=1250+seed%1000)
    if legacy is not None:a['years']=min(a['span']-1,max(0,w.year-a['year']))
    islands.append(a)
    s.update(person=None,xp=0.,peak=600.)


def setup(s):
    s.update(peak=s['xp'],person=None,path='顺势修行',luck=0,until=0)
    s.pop('rain_step',None)


def upgrade(w,d):
    # The former joint court did not own a separate soul. Preserve the named
    # ascendants, original rise years and timeline keys, never mint an emperor.
    if not isinstance(d.get('sects'),list) or len(d['sects'])>4:raise ValueError('宗门记录异常')
    w.dao=dict(initial(),serial=d['serial'],study=d['study'],sects=d['sects'])
    for s in d['sects']:
        owner=s.pop('master')
        setup(s)
        if owner:
            recruit(w,s,owner)
            event=next((e for e in w.events if e['id']=='dao-rise-'+str(s['serial'])),
                       dict(id='dao-rise-'+str(s['serial']),year=w.year))
            ascend(w,s,event)
        else:
            recruit(w,s)
    for node in w.nodes:
        if 'dao-court' in node.get('events',[]):node['title']='旧纪 · 诸仙结缘'
    for e in w.events:
        if e['id']=='dao-court':
            e.update(title='旧纪 · 诸仙结缘',story='昔日飞升者已各自开辟界外仙岛。',legacy=True)
    return w.dao


def restore(w,meta):
    days=meta.get('sky_days',START)
    if type(days) in (int,float) and 0<=days<1e8:w.sky_days=days
    d=meta.get('dao')
    if not d:return
    def valid(test):
        if not test:raise ValueError('仙道记录异常')
    def integer(n):return type(n)==int and n>=0
    def number(n,limit):return type(n) in (int,float) and 0<=n<=limit
    def coords(s):
        valid(isinstance(s,dict) and isinstance(s.get('name'),str))
        valid(isinstance(s.get('xy'),list) and len(s['xy'])==2 and
              all(type(a)==int and abs(a)<=w.size//2 for a in s['xy']))
    valid(isinstance(d,dict))
    if 'court' in d:
        try:d=upgrade(w,d)
        except (KeyError,TypeError,AttributeError,IndexError):raise ValueError('旧版仙道记录异常')
    valid(set(d)==set(initial()) and all(isinstance(d[k],list) for k in ('sects','wheel','islands')))
    valid(len(d['sects'])<=4 and number(d['study'],100) and all(integer(d[k]) for k in ('serial','souls','contest')))
    seen=set()
    def soul(p,key='name'):
        valid(isinstance(p,dict) and isinstance(p.get(key),str) and integer(p.get('life')) and p['life']>0)
        valid(integer(p.get('soul')) and 0<p['soul']<=d['souls'] and p['soul'] not in seen)
        seen.add(p['soul'])
    for s in d['sects']:
        coords(s)
        valid(all(integer(s.get(k)) for k in ('serial','year','loss','disciples','until')))
        valid(isinstance(s.get('founder'),str) and number(s.get('peak'),600) and number(s.get('xp'),s['peak']))
        valid(s.get('path') in PATHS and s.get('luck') in (-1,0,1) and 'person' in s)
        p=s['person']
        if p is not None:
            soul(p)
            valid(all(integer(p.get(k)) for k in ('age','attempt','injury')) and isinstance(p.get('previous'),str))
    for p in d['wheel']:
        soul(p)
        valid(integer(p.get('ready')) and number(p.get('memory'),600) and isinstance(p.get('cause'),str))
    for a in d['islands']:
        coords(a)
        soul(a,'owner')
        v=a.get('direction')
        valid(isinstance(v,list) and len(v)==3 and all(type(x) in (float,int) for x in v) and abs(math.hypot(*v)-1.)<1e-6)
        valid(integer(a.get('span')) and a['span']>0
              and integer(a.get('years')) and a['years']<=a['span'])
        valid(all(integer(a.get(k)) for k in ('sect','style','age','year','layer')) and a['style']<3)
        valid(all(isinstance(a.get(k),str) for k in ('school','event','previous')))
    valid(len(seen)==d['souls'])
    w.dao=d


def home(w,origin):
    """Choose a dry inhabited foothill near people, not the centre of a house."""
    mid=w.size//2
    t=ecology.climate(w)['temp']
    valid=(w.people>.075)&(w.height>w.sea+.009)&(w.plants>.22)&(t>0)&(t<42)
    if w.regional is not None:valid&=(w.regional[...,0]<.45)&(w.regional[...,3]<.75)
    y,x=np.nonzero(valid)
    if not len(x):return
    dx,dy=x-mid,y-mid
    score=(.35+w.rock[y,x])*(.3+w.plants[y,x])*(1.+np.minimum(.24,w.people[y,x]))
    # Avoid cliffs by comparing the full extent of the terrace, not only its centre.
    best=np.zeros_like(score)
    for dx0,dy0 in ((2,0),(-2,0),(0,2),(0,-2),(2,2),(-2,-2),(2,-2),(-2,2)):
        best=np.maximum(best,abs(w.height[np.clip(y+dy0,0,w.size-1),np.clip(x+dx0,0,w.size-1)]-w.height[y,x]))
    score/=1.+(best*85)**2
    score[(abs(dx)>mid-3)|(abs(dy)>mid-3)]=0.
    if not w.dao['sects']:
        score/=1+((dx-origin[0])**2+(dy-origin[1])**2)/180
    for s in w.dao['sects']:
        a,b=s['xy']
        score[(dx-a)**2+(dy-b)**2<12**2]=0
    i=int(score.argmax())
    if score[i]>.12:return [int(dx[i]),int(dy[i])]


def attachment(xy,islands):
    # The birthplace fixes a preferred longitude. Offset crowded berths before
    # adding another layer. Store unit vectors so expansion never swallows an island.
    az=math.atan2(xy[1],xy[0])
    layer=0
    while True:
        others=[a['direction'] for a in islands if a['layer']==layer]
        for j in range(64):
            t=az+((j+1)//2)*(.38 if j%2 else -.38)
            z=(.50,.79,.16,.96)[j//16]
            v=math.sqrt(1-z*z)
            p=[v*math.cos(t),v*math.sin(t),z]
            if all(math.dist(p,q)>.265 for q in others):return p,layer
        layer+=1


def contest(w):
    d=w.dao
    if d['contest']>w.year:return
    options=[]
    ready=[s for s in d['sects'] if s['path']!='避世静修' and not s['loss']
           and s['person'] and s['disciples']>=6 and s['until']<=w.year]
    for i,a in enumerate(ready):
        for b in ready[:i]:
            gap=math.dist(a['xy'],b['xy'])
            if gap<18+min(15,(a['disciples']+b['disciples'])/4):
                options.append((gap/(a['disciples']+b['disciples']),a,b))
    if not options:return
    _,a,b=min(options,key=lambda row:row[0])
    def strength(s):
        return s['disciples']+s['xp']*.035+roll(w,w.steps,s['serial'],3)%38
    if strength(a)<strength(b):a,b=b,a
    loss=max(1,b['disciples']//5)
    b['disciples']-=loss
    a.update(luck=1,until=w.year+100)
    b.update(luck=-1,until=w.year+100)
    d['contest']=w.year+160
    record(w,a,'contest','争脉 · '+a['name']+'胜',
           f'{a["name"]}与{b["name"]}争夺邻近灵脉。{loss}名败方弟子离山，百年内双方修行速度分别增减两成，渡劫胜算随之改变。')


def return_islands(w,dt):
    """Consume each island once, before the next generation takes its place."""
    d=w.dao
    keep=[]
    for a in d['islands']:
        a['years']+=dt
        if a['years']<a['span']:
            keep.append(a)
            continue
        before=w.area_km2
        xy=territory.attach(w,a)
        after=w.area_km2
        w.energy=min(100.,w.energy+6.)
        d['wheel'].append(dict(soul=a['soul'],life=a['life'],name=a['owner'],ready=w.year+36,
                               memory=600.,cause='仙陨'))
        story=(f'在一处边界接入 {after-before:,} 平方公里新土，疆域共 {after:,} 平方公里。'
               if xy else '母世界已达疆域上限，仙岛化作灵气。')
        chronicle.emit(w,'dao-merge-'+a['event'],xy or a['xy'],'仙陨归界 · '+a['name'],
                       f'{a["owner"]}仙寿{a["span"]}年，身陨入轮回。{a["name"]}融入母世界，'+story,a['owner'])
        w.events[-1].update(soul=a['soul'],life=a['life'],before_km2=before,after_km2=after,origin=a['event'])
    d['islands']=keep


def step(w,dt):
    d=w.dao
    if not enabled(w):return
    first=next((e for e in w.events if e['id']=='cultivation'),None)
    if not first:return
    sects=d['sects']
    dt=int(dt)
    return_islands(w,dt)
    mid=w.size//2
    if not sects and not w.people.any():return
    if len(sects)<4 and w.energy>=5 and w.population>=36*(len(sects)+1):
        d['study']=min(100.,d['study']+min(dt,40)*.46*min(1.5,w.laws['power']/100)*min(1.,w.energy/15))
        if d['study']>=100 and (not sects or max(s['peak'] for s in sects)>=len(sects)*110):
            xy=home(w,first['xy'] or [0,0])
            if xy:
                serial=d['serial']
                title=chronicle.name(w.seed+serial,xy,True)+('剑宗','道院','丹阁','仙宫')[serial%4]
                founder=first['actor'] if not serial else chronicle.name(w.seed+serial+3,xy)
                sects.append(dict(name=title,xy=xy,founder=founder,xp=0.,disciples=1,
                                  year=w.year,loss=0,serial=serial))
                setup(sects[-1])
                d['study']=0.
                d['serial']+=1
                chronicle.emit(w,'dao-sect-'+str(serial),xy,'开山 · '+title,
                               f'{founder}一脉在灵脉交汇处立下山门，开始收徒。')
    living=[]
    climate=ecology.climate(w)['temp']
    for s in sects:
        x,y=s['xy']
        i,j=y+mid,x+mid
        sl=np.s_[max(0,i-3):i+4,max(0,j-3):j+4]
        temp=climate[sl]
        green=w.plants[sl]
        hab=(w.height[sl]>w.sea)&(temp>0)&(temp<44)&(green>.1)
        if w.regional is not None:hab&=(w.regional[sl][...,0]<.45)&(w.regional[sl][...,3]<.75)
        hab=ecology.distances(hab,i-sl[0].start,j-sl[1].start,6)>=0
        people=int(w.people[sl][hab].sum()*6)
        viable=(w.height[i,j]>w.sea and 0<climate[i,j]<44 and people>=6 and w.energy>=3)
        if w.year>=s['until']:s['luck']=0
        p=s['person']
        if p:
            p['age']+=dt
            if p['age']>=lifespan(s):
                p['age']=lifespan(s)
                die(w,s,'寿尽')
                p=None
        if not viable:
            s['loss']+=1
            s['disciples']=min(s['disciples'],people)
            if s['loss']>=12:
                if p:
                    # A dispersed lineage has no position for the heir. Keep their
                    # soul outside the next incarnation until the remaining lifespan ends.
                    d['wheel'].append(dict(soul=p['soul'],life=p['life'],name=p['name'],
                        ready=w.year+lifespan(s)-p['age']+36,memory=s['xp'],cause='散修余生'))
                chronicle.emit(w,'dao-end-'+str(s['serial']),s['xy'],'山门消散 · '+s['name'],'灵脉或人烟长期断绝，门人离散。')
                continue
            living.append(s)
            continue
        s['loss']=0
        living.append(s)
        s['disciples']=min(s['disciples']+2,max(1,people//5),int(8+s['peak']/4))
        if not p:
            if d['wheel'] and not any(x['ready']<=w.year for x in d['wheel']) and any(
                    0<x['ready']-w.year<=36 for x in d['wheel']):continue
            recruit(w,s)
            continue
        if p['injury']>w.year:continue
        before=realm(s)
        rate=(.42+float(w.rock[i,j]))*min(1.,s['disciples']/6)*min(1.,w.energy/18)
        rate*=(1.+s['luck']*.2)*(1. if s['path']=='顺势修行' else .9)
        # Never skip the visible trial, even with a century step or strong laws.
        ceiling=600. if before=='渡劫' else 599.
        s['xp']=min(ceiling,s['xp']+min(dt,100)*.8*rate*w.laws['power']/100)
        if s['xp']>=600:
            odds=chance(w,s)
            draw=roll(w,p['soul'],p['life'],p['attempt'],71)%100
            p['attempt']+=1
            if draw<odds:
                ascend(w,s)
            elif draw>=88 or p['attempt']>=3:
                s['xp']=599.
                die(w,s,'渡劫陨落')
            else:
                s['xp']=418.
                p['injury']=w.year+60
                record(w,s,'failed','渡劫重伤 · '+p['name'],
                       f'{p["name"]}未抵住劫雷，跌回化神境，须休养六十年。再度渡劫时会记得本次教训。')
        elif realm(s)!=before and realm(s)=='渡劫':
            s['trial_step']=w.steps
            record(w,s,'trial','天劫降临 · '+p['name'],f'{s["name"]}弟子{p["name"]}引来劫云，门人开始护法。')
        s['peak']=max(s['peak'],s['xp'])
    d['sects']=living
    contest(w)
