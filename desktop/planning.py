"""Deterministic local action comparison. Operates only on an isolated catchment."""
import numpy as np
import rules
import ecology

ID='local-forecast'
STEPS=12


def effect(action,water,plants,people,fertility,loss,dt):
    """Direct policy effect, used both on copies and on the live settlement."""
    if action=='覆土保墒':
        water[:]=np.minimum(1.,water+.18*loss)
    elif action=='封山育林':
        mask=plants>.01
        plants[mask]+=.045*fertility[mask]*(1-plants[mask])
    elif action=='传授技艺':
        return .18*min(1.,float(people.sum())*6/110)*dt/100
    else:
        raise ValueError('未知聚落行动')
    return 0.


def charter(w,xy):
    for t in w.civic['towns']:
        if list(xy)==t['xy']:return t['policy']
    return ''


def compare(w,xy,choices):
    """Estimate direct marginal gains against an unchanged, no-project baseline.

    Normal rainfall offsets baseline evaporation. Only excess stored water
    evaporates net. Neighbours, season, population and natural growth are fixed.
    """
    c=ecology.climate(w)
    sl,mask=rules.area(w,xy,c['temp'])
    if not mask.any():return {}
    wet,green,people,micro,temp,land=(a[sl][mask] for a in
        (w.moist,w.plants,w.people,w.micro,c['temp'],c['land']))
    base_loss=rules.evaporation(wet,temp,land)
    _,grow,learn=w.strengths()
    dt=w.interval
    result={}
    preferred={'屯田':'覆土保墒','工造':'封山育林','兴学':'传授技艺'}.get(charter(w,xy))
    for action in choices:
        water,plants=wet.copy(),green.copy()
        knowledge=0.
        for _ in range(STEPS):
            loss=rules.evaporation(water,temp,land)
            water+=base_loss-loss
            fert=rules.fertility(w,rules.habitat(land,temp,water),micro)
            knowledge+=effect(action,water,plants,people,fert,loss,dt)
        if action=='覆土保墒':
            delta=float((water-wet).mean())*100
            score=delta*max(.05,1.-float(wet.mean())/.68)/3
            title=f'水分 +{delta:.2f} 个百分点'
        elif action=='封山育林':
            delta=float((plants-green).mean())*100
            score=delta*(1.+grow/100)/14
            title=f'植被 +{delta:.2f} 个百分点'
        else:
            score=knowledge*(1.+learn/100)/(STEPS*.18*dt/100)
            title=f'知识 +{knowledge:.3f}'
        result[action]=(score*1.20 if action==preferred else score,title)
    return result


def propose(w,xy,choices):
    forecast=compare(w,xy,choices)
    if not forecast:raise ValueError('当地已不宜居')
    best=max(forecast,key=lambda action:forecast[action][0])
    return {'action':best},f'按当前环境估算，持续 {STEPS} 步可使'+forecast[best][1]+'。'
