"""View-only sampling of saved routes. No pathfinding or simulation in a frame."""
import math
import numpy as np
import fauna
import journeys
import skirmish
from rules import UNIT


def progress(trip,phase):
    return min(1.,(trip['tick']+phase)/trip['duration'])


def sample(trip,side,phase,behind=0.,lateral=0.):
    pts=trip['path']
    length=len(pts)-1
    army=trip['kind']=='军队'
    dist=progress(trip,phase)*(.5*length-.31 if army else length)
    u=max(0.,min(length,dist-behind))
    if side:u=length-u
    j=min(length-1,int(u))
    x,y=pts[j]
    dx,dy=pts[j+1][0]-x,pts[j+1][1]-y
    pos=(x+dx*(u-j)-dy*lateral,y+dy*(u-j)+dx*lateral)
    return np.array(pos)/UNIT,math.atan2(dy,dx)+math.pi*side


def focus(trip,phase):
    if trip['kind']=='军队' and trip['tick']>=trip['duration']:
        return np.mean([sample(trip,i,phase)[0] for i in (0,1)],axis=0)
    return sample(trip,trip.get('package',{}).get('side',trip.get('aid',[0])[0]),phase)[0]


def status(trip):
    names=' ↔ '.join(trip['names'])
    if trip['kind']=='军队':
        action='交战' if trip['tick']>=trip['duration'] else '行军'
        return f"{names} · {action}　{trip['forces'][0]} 对 {trip['forces'][1]}　{trip['tick']} 小时"
    f,o,h=np.sum(trip['cargo'],axis=0)
    if trip.get('package'):
        q=trip['package']
        side=q['side']
        return (f"{trip['names'][side]} → {trip['names'][1-side]} · {q['action']} · {q['item']} {q['amount']:.2f} 份"
                f"　{trip['tick']}/{trip['duration']} 时 · 粮 {f:.1f} 矿 {o:.1f} 薪 {h:.1f}")
    if trip.get('aid'):
        i,j=trip['aid']
        return f"{trip['names'][i]} → {trip['names'][1-i]} · 接济　{trip['tick']}/{trip['duration']} 时　粮 {f:.1f}　矿 {o:.1f}　薪 {h:.1f}"
    return f"{names} · 商队 {trip['tick']}/{trip['duration']} 时　粮 {f:.1f}　矿 {o:.1f}　薪 {h:.1f}"


def batches(w,target,zoom,phase,clock,follow):
    if zoom>.42:return
    groups={}
    n=w.size//2
    sea=w.sea
    for trip in sorted(journeys.active(w),key=lambda t:t['id']!=follow):
        kind=trip['kind']
        army=kind=='军队'
        fighting=army and trip['tick']>=trip['duration']
        rows,poses=groups.setdefault(kind,([],[]))
        for side in (0,1):
            if not army and not any(trip['cargo'][side]) and trip.get('package',{}).get('side')!=side:continue
            lead,_=sample(trip,side,phase)
            if np.linalg.norm(lead-target)>zoom*2.2+.06:continue
            count=trip['forces'][side] if army else max(1,math.ceil(sum(trip['cargo'][side])/5.))
            count=min(count,fauna.CAPACITY//2)
            width=skirmish.WIDTH if army else 2
            colour=((1.62,.49,.36) if not side else (.42,1.02,1.73)) if army else (1.23,1.08,.72)
            for k in range(count):
                behind=(k//width)*.43
                lateral=((k%width-(width-1)*.5)*.24 if army else (k%2-.5)*.17)
                # Spread out on the approach instead of stacking at the gate.
                available=progress(trip,phase)*((len(trip['path'])-1)*(.5 if army else 1.)-(.31 if army else 0.))
                if available<behind:break
                pos,yaw=sample(trip,side,phase,behind,lateral)
                beat=clock*5.+k*1.75+side*math.pi
                action=trip['ranks'][side][k][skirmish.ACTION] if army else ''
                strike=fighting and action=='突刺'
                if strike:
                    pos+=np.array([math.cos(yaw),math.sin(yaw)])*.0011*math.sin(beat)
                x,y=np.rint(pos*UNIT).astype(int)+n
                if w.height[y,x]<=sea+.0015:continue
                gait=clock*9.+k*2.3
                pose=fauna.human_pose('驻立' if fighting or w.paused else '走',
                    np.array([clock]),np.array([gait]),np.array([k*.18]))[0]
                if army:
                    # Hold shield forward, brace the shaft on the march and
                    # extend the attacker's arm while the opponent recovers.
                    swing=math.sin(beat)
                    pose[1],pose[5]=-35.,-38.
                    pose[2]=-22.-13.*swing if strike else -8.
                    pose[6]=5.+19.*swing if strike else -57.
                    if fighting and action=='格挡':
                        pose[1],pose[5],pose[0]=-65.,-55.,6.
                    elif fighting and action=='休整':
                        pose[0],pose[2]=12.,12.
                    if strike:
                        pose[0]=8.+7.*swing
                        pose[3],pose[4]=-19.,13.
                        pose[7],pose[8]=30.,6.
                        pose[fauna.ROOT+2]=-.03
                else:pose[0]+=7.
                rows.append((*pos,yaw,.0061 if army else .00585,*colour,0.))
                poses.append(pose)
    for kind,(rows,poses) in groups.items():
        if rows:yield kind,np.asarray(rows,'f'),np.asarray(poses,'f')
