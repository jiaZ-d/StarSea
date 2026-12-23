"""Settlement actions. Only the simulation thread owns coordinates and effects."""
import numpy as np
import ecology

from planning import STEPS, effect
from rules import RADIUS, MIN_SETTLERS, area, residents
ACTIONS={
    '覆土保墒':'用草屑覆盖土壤，减缓当地水分蒸发。不能凭空造水。',
    '封山育林':'保护已有草木，在适生地加快植被恢复。不能在冰原造林。',
    '传授技艺':'由当地居民传授技艺，按参与人数促进知识积累。',
}
PROMPT=('你是聚落议事者。只从可选行动中选一个。缺水优先保墒，草木稀少优先育林，'
        '水草充足时考虑技艺。条件相近时尊重玩家方向。理由说明本地依据，不虚构灾害或成效。')


def location(w,near=None):
    """Choose an inhabited centre. Zoomed-in players can address nearby communities."""
    if not any(e['id']=='tribe' for e in w.events):
        return
    mid=w.size//2
    y,x=np.nonzero((w.people>=.1)&(w.height>w.sea))
    if not len(y):return
    weight=w.people[y,x]
    if near is None:
        weight=weight*(1+np.maximum(0,.45-w.moist[y,x])*4)
    else:
        weight=weight/(1+((x-mid-near[0])**2+(y-mid-near[1])**2)/25)
    # A dense outpost may be cut off, frozen or abandoned. Try other sites.
    for _ in range(12):
        i=weight.argmax()
        if weight[i]<=0:break
        xy=int(x[i]-mid),int(y[i]-mid)
        if inspect(w,xy):return xy
        weight[(x-x[i])**2+(y-y[i])**2<=RADIUS**2]=0


def inspect(w,xy):
    if not xy or not any(e['id']=='tribe' for e in w.events):return
    x,y=(v+w.size//2 for v in xy)
    if not (0<=x<w.size and 0<=y<w.size and w.people[y,x]>=.05 and w.height[y,x]>w.sea):return
    climate=ecology.climate(w)['temp']
    sl,mask=area(w,xy,climate)
    temp=climate[sl]
    if not mask[y-sl[0].start,x-sl[1].start]:return
    people=residents(w.people[sl][mask])
    if people<MIN_SETTLERS:return
    moist=w.moist[sl][mask]
    plants=w.plants[sl][mask]
    wet=float(moist.mean())
    green=float(plants.mean())
    _,grow,learn=w.strengths()
    choices=[]
    if .01<wet<.68:
        choices.append('覆土保墒')
    if wet>.18 and ((plants>.01)&(plants<.96)).any() and green<.88:
        choices.append('封山育林')
    if wet>.27 and green>.27:
        choices.append('传授技艺')
    if not choices:return
    from planning import charter
    return dict(治理方针=charter(w,xy),居民=people,土壤水分百分比=round(wet*100),植被百分比=round(green*100),
                常年气温=round(float(temp[mask].mean())),体系=w.laws['mode'],
                成长方向=w.focus,繁育强度=grow,求知强度=learn,
                可选行动=choices)


def valid(project):
    return (type(project)==dict and set(project)=={'xy','action','left'}
            and type(project['xy'])==list and len(project['xy'])==2
            and all(type(v)==int for v in project['xy'])
            and type(project['action'])==str and project['action'] in ACTIONS
            and type(project['left'])==int and 0<project['left']<=STEPS)


def allowed(w,xy,action):
    info=inspect(w,xy)
    return info and action in info['可选行动']


def start(w,xy,action,reason=''):
    if w.project or not allowed(w,xy,action):
        raise ValueError('当地条件已经改变，请重新议事。')
    w.project=dict(xy=list(xy),action=action,left=STEPS)
    w.record(f'聚落议事 · {action}（{xy[0]}, {xy[1]}）'+(' · '+reason if reason else ''))


def finish(w,why):
    info=inspect(w,w.project['xy'])
    if info:
        why+=' · 当地水分 {土壤水分百分比}%  植被 {植被百分比}%'.format(**info)
    w.record(f'聚落 · {w.project["action"]} · {why}')
    w.project=None


def advance(w,temp,fertility,evaporation,dt):
    job=w.project
    if not job:return
    xy,action=job['xy'],job['action']
    if not allowed(w,xy,action):
        finish(w,'当地条件已改变，计划结束')
        return
    sl,mask=area(w,xy,temp)
    water,plants=w.moist[sl][mask],w.plants[sl][mask]
    w.knowledge+=effect(action,water,plants,w.people[sl][mask],
                        fertility[sl][mask],evaporation[sl][mask],dt)
    w.moist[sl][mask]=water
    w.plants[sl][mask]=plants
    job['left']-=1
    if not job['left']:finish(w,'计划完成')
