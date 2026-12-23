"""Deterministic two-sided individual combat. Only living ranks can act."""
import numpy as np
import residents as r

UID,SKILL,HP,NERVE,TIRED,ACTION,TARGET=range(7)
HOURS=12
WIDTH=5


def enlist(w,trip,forces):
    ranks=[]
    for indices in forces:
        side=[]
        for p in w._citizens[indices]:
            uid=int(p[r.ID])
            age=w.year-int(p[r.BORN])
            skill=12+int(p[r.JOB]==6)*12+uid%9-abs(age-30)//4
            side.append([uid,skill,100,60+(uid*31+w.seed)%36,0,'行军',0])
        ranks.append(side)
    trip.update(ranks=ranks,forces=list(map(len,ranks)),routed=[0,0],round=0)
    trip.pop('remaining',None)


def roll(uid,n,seed):
    # Per-person stream independent of frame count and iteration order.
    x=(uid*2654435761+n*2246822519+seed*3266489917)&0xffffffff
    x=((x^(x>>16))*0x7feb352d)&0xffffffff
    return (x^(x>>15))%100


def clash(w,trip,towns):
    sides=trip['ranks']
    trip['round']+=1
    now=trip['round']
    damage={}
    for i,side in enumerate(sides):
        enemy=sides[1-i]
        front=enemy[:WIDTH]
        pressure=min(25,round(len(enemy)*8/len(side)))
        for j,p in enumerate(side):
            p[TARGET]=0
            chance=roll(p[UID],now,w.seed+w.steps)
            p[NERVE]-=max(1,pressure//3)+int(p[HP]<45)*6
            if p[NERVE]<16 or (p[HP]<23 and chance<60):
                p[ACTION]='撤离'
            elif p[TIRED]>=65 or j>=WIDTH:
                p[ACTION]='休整' if p[TIRED] else '候阵'
                p[TIRED]=max(0,p[TIRED]-24)
            elif p[HP]<52 and chance<55 or chance<12:
                p[ACTION]='格挡'
                p[TIRED]=max(0,p[TIRED]-8)
            else:
                lane=min(j,len(front)-1)
                target=min(enumerate(front),key=lambda x:x[1][HP]+abs(lane-x[0])*32)[1]
                p[ACTION]='突刺'
                p[TARGET]=target[UID]
                p[TIRED]+=16
                power=16+p[SKILL]+chance%14-p[TIRED]//7
                damage[target[UID]]=damage.get(target[UID],0)+power
    for i,side in enumerate(sides):
        survivors=[]
        dead=[]
        for p in side:
            hit=damage.get(p[UID],0)
            if hit:
                armor=p[SKILL]//3
                p[HP]-=max(1,(hit-armor)//(3 if p[ACTION]=='格挡' else 1))
            if p[HP]<=0:dead.append(p[UID])
            elif p[ACTION]=='撤离':trip['routed'][i]+=1
            else:survivors.append(p)
        if dead:
            ids=w._citizens[:,r.ID]
            hit=np.isin(ids,dead)
            w._citizens[hit,r.SPAN]=w.year-w._citizens[hit,r.BORN]+1
            for uid in dead:w.civic['casualties'][str(uid)]=w.year+1
            trip['casualties'][i]+=len(dead)
            for p in survivors:p[NERVE]-=min(24,100*len(dead)//len(side))
        # Exhausted front ranks yield to fresh reserves.
        survivors.sort(key=lambda p:p[TIRED]>=65)
        sides[i]=survivors
        trip['forces'][i]=len(survivors)
        t=towns[i]
        loss=.008+len(dead)/max(1,t['count'])
        before=t['loss']
        t['loss']=min(.38,before+loss)
        t['pressure']=min(.75,t['pressure']+t['loss']-before)
    return now>=HOURS or not all(trip['forces'])


def validate(w,trip,committed):
    ranks=trip['ranks']
    if len(ranks)!=2 or list(map(len,ranks))!=trip['forces'] or not all(ranks):
        raise ValueError('出征名册异常')
    if not 0<=trip['round']<HOURS or len(trip['routed'])!=2:
        raise ValueError('交战进度异常')
    for town,side in zip(trip['pair'],ranks):
        local=set(w._citizens[w._citizens[:,r.TOWN]==town,r.ID])
        for p in side:
            if not (len(p)==7 and p[UID] in local and p[UID] not in committed
                    and all(type(v)==int for v in p[:5]+p[6:])
                    and 0<p[HP]<=100 and 0<=p[SKILL]<=50 and 0<=p[TIRED]<=100
                    and p[ACTION] in ('行军','候阵','突刺','格挡','休整')):
                raise ValueError('兵员记录异常')
            committed.add(p[UID])
