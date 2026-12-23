"""Shared world rules. Coordinates are relative to the origin, never the camera."""
import numpy as np

LATE_LIFE = 4_530_000_000
TILE = 24
UNIT = 72
KM_PER_TILE = 100
CELL_KM = KM_PER_TILE / TILE
MAX_RINGS = 12
ISLAND_RINGS = 18  # Reserve six additional frontier rings for immortal islands.
MODES = ('自然', '仙侠', '玄幻', '科技')
FOCUS = ('均衡', '拓土', '繁育', '求知')
AGES = ('荒芜空间', '原初生命', '陆生植被', '莽荒山林', '早期人群', '原始聚落', '文明初兴')
MICROBES, PLANTS, WOODS = 750_000_000, 4_060_000_000, 4_150_000_000
HUMANS, FARMS = 4_539_700_000, 4_539_988_000
CLOCK = ((MICROBES,25_000_000),(PLANTS,25_000_000),(LATE_LIFE,4_000_000),
         (HUMANS,250_000),(FARMS,6000))


def duration(n):
    if n>=100_000_000:
        return f'{n/1e8:.3f}'.rstrip('0').rstrip('.')+' 亿年'
    if n>=10_000:
        return f'{n/1e4:g} 万年'
    return f'{n:,} 年'
LIMITS = {'rain': (0, 250), 'heat': (-20, 55), 'gravity': (20, 250), 'power': (0, 200)}
DEFAULT = dict(mode='自然', rain=100, heat=15, gravity=100, power=100)
LABELS = dict(mode='体系', rain='降雨', heat='气温', gravity='重力', power='强度')


def valid_laws(law):
    return (isinstance(law, dict) and law.keys() == DEFAULT.keys() and law['mode'] in MODES
            and all(type(law[k]) is int and lo <= law[k] <= hi for k, (lo, hi) in LIMITS.items()))


def clip(x):
    return np.clip(x, 0, 1)


def mean4(a):
    # Add in the same order as edge-padding, without a full padded copy.
    out=np.empty_like(a)
    np.add(a[:-2],a[2:],out=out[1:-1])
    out[0]=a[0]+a[1]
    out[-1]=a[-2]+a[-1]
    out[:,1:]+=a[:,:-1]
    out[:,0]+=a[:,0]
    out[:,:-1]+=a[:,1:]
    out[:,-1]+=a[:,-1]
    out*=.25
    return out


RULE_VERSION = 9
RADIUS = 5
MIN_SETTLERS = 12
CIVIL_KNOWLEDGE = 30


def age(w):
    if w.population:
        milestones={e['id'] for e in w.events}
        if w.viable<FARMS or 'tribe' not in milestones:
            return 4
        return 6 if w.knowledge>=CIVIL_KNOWLEDGE and 'city' in milestones else 5
    if w.plants.max()>.1:
        return 3 if w.viable>=WOODS and w.plants.max()>.42 else 2
    return int(w.micro.max()>0)


def interval(w):
    for end,dt in CLOCK:
        if w.viable<end:
            return min(dt,end-w.viable)
    return 100 if w.knowledge<CIVIL_KNOWLEDGE else 10


def powers(law):
    return tuple(law['power']*.01 if law['mode']==mode else 0. for mode in MODES[1:])


def habitat(land,temp,water):
    warmth=clip((temp+4)/14)*clip((47-temp)/19)
    return warmth*clip((water-.11)*2)*clip(land*65)


def fertility(w,hab,micro):
    return hab*clip((micro-.22)*2.4)*(w.viable>=PLANTS)


def evaporation(water,temp,land):
    return water*(.061+.00165*np.maximum(0,temp)+.09*clip(land*4))


def blocked(w,suitability):
    if suitability<=.012:return '平均适生度需超过 1.2%'
    if w.viable>=PLANTS and w.micro.max()<=.12:return '微生物峰值需超过 12%'
    if w.viable>=LATE_LIFE and w.plants.max()<=.38:return '植被峰值需超过 38%'
    return ''


def layout(w):
    return w.rings,tuple(tuple(p) for p in w.fringe)


def exists(w,xy):
    x,y=(v+w.size//2 for v in xy)
    return 0<=x<w.size and 0<=y<w.size and (w._void is None or not w._void[y,x])


def area(w,xy,temp=None,sea=None):
    """Four-neighbour paths. Exclude barriers BEFORE searching for routes."""
    from ecology import distances
    x,y=(v+w.size//2 for v in xy)
    sl=np.s_[max(0,y-RADIUS):min(w.size,y+RADIUS+1),max(0,x-RADIUS):min(w.size,x+RADIUS+1)]
    yy,xx=np.ogrid[sl]
    mask=((yy-y)**2+(xx-x)**2<=RADIUS**2)&(w.height[sl]>(w.sea if sea is None else sea))
    if w._void is not None:mask &= ~w._void[sl]
    if w.regional is not None:
        mask &= (w.regional[sl][...,0]<.5)&(w.regional[sl][...,3]<.9)
    if temp is not None:mask &= (temp[sl]>0)&(temp[sl]<47)
    ty,tx=y-sl[0].start,x-sl[1].start
    if 0<=ty<mask.shape[0] and 0<=tx<mask.shape[1]:
        mask=distances(mask,ty,tx,RADIUS*2)>=0
    else:mask[:]=False
    return sl,mask


def residents(density):
    return round(float(density.sum())*6)


def settlement(w):
    """Find a real community even if the densest cell is a stranded outpost."""
    from ecology import climate
    if w.viable<FARMS or w.population<MIN_SETTLERS:return
    sea=w.sea
    temp=climate(w)['temp']
    ys,xs=np.nonzero((w.people>=.1)&(w.height>sea)&(temp>0)&(temp<47))
    mid=w.size//2
    for i in np.argsort(-w.people[ys,xs],kind='stable'):
        xy=[int(xs[i])-mid,int(ys[i])-mid]
        sl,mask=area(w,xy,temp,sea)
        if residents(w.people[sl][mask])>=MIN_SETTLERS:return xy


def facts(w):
    """Read-only assessment of the current climate, not a promise for next tick."""
    from ecology import climate
    from territory import mean
    c=climate(w)
    score=mean(w,habitat(c['land'],c['temp'],w.moist))
    stage=w.age
    target=('微生物需要适生土壤','陆生植物需要微生物和水分','森林需要植被峰值超过 42%',
            '早期人群需要植被峰值超过 60% 和宜居缓坡','部落需要同一片可达宜居地至少 12 人',
            '文明需要可达聚落和至少 30 点知识','文明仍受环境与人口制约')[stage]
    threshold=(MICROBES,PLANTS,WOODS,HUMANS,FARMS,FARMS,FARMS)[stage]
    return dict(适生年=w.viable,步长年=w.interval,常年适生度百分比=round(score*100,2),
                适生限制=blocked(w,score) or '常年条件允许积累',阶段条件=target,
                距时间门槛年=max(0,threshold-w.viable),已生成面积平方公里=w.area_km2)


def neighbours(w,a):
    """A missing tile reflects flux like the outer edge of a square world."""
    out=mean4(a)
    if w._void is not None:
        for i,j,ii,jj in w._seams:
            out[i,j]+=(a[i,j]-a[ii,jj])*.25
    return out


def nearby(w,xy):
    from ecology import climate
    if not exists(w,xy):return False
    sl,mask=area(w,xy,climate(w)['temp'])
    return residents(w.people[sl][mask])>0
