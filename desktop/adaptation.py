"""Observe the lives of citizens and record verified outcomes."""
import numpy as np
import chronicle
import residents as r


def account(w,t,key,title,story,actor='',**facts):
    # Preserve one landmark per community and theme. Repeated episodes change
    # the simulation as usual without crowding out other timeline snapshots.
    seen=t.setdefault('accounts',[])
    if key in seen:return
    seen.append(key)
    data=w.civic
    data['journal'].insert(0,[w.year,t['id'],title+'　'+story])
    del data['journal'][80:]
    data['serial']+=1
    variant=str(facts.get('job',facts.get('resource','')))
    event_id=f'civic-life-{key}-{variant}'
    if any(e['id']==event_id for e in w.events):return
    chronicle.emit(w,event_id,t['xy'][:],title,story,actor)
    w.events[-1].update(town=t['id'],theme=key,facts=facts)


def mentor(t,people,age,scores):
    """A living local guardian can teach a skill, not assign a profession."""
    order=np.argsort(people[:,r.ID])
    pos=np.searchsorted(people[order,r.ID],people[:,r.KIN])
    parent=order[np.minimum(pos,len(order)-1)]
    old=people[parent,r.JOB]
    eligible=((people[parent,r.ID]==people[:,r.KIN])&(age>=15)&(age<72)
              &(age[parent]-age>=18)&(age[parent]<72)&(old>=1)&(old<=7))
    rows=np.flatnonzero(eligible)
    scores[rows,old[rows]-1]+=.15+t.get('genes',[0.]*13)[10]*.45+t.get('intent',{}).get('师承',0)/140
    return parent,eligible


def inheritance(w,t,people,chosen,parent,eligible):
    match=eligible&(chosen==people[parent,r.JOB])&(chosen==chosen[parent])
    fresh=match&((people[:,r.MEM]&32)==0)
    r.remember(people,match,5,w.year)
    if 'craft' in t.get('accounts',[]):return
    # Record only an actual first apprenticeship in a specialised trade.
    hits=np.flatnonzero(fresh&np.isin(chosen,[2,4,5,7]))
    if not len(hits):return
    i=int(hits[0])
    elder=int(people[parent[i],r.ID])
    child=int(people[i,r.ID])
    job=int(chosen[i])
    old,young=r.name(w,elder),r.name(w,child)
    age=w.year-int(people[i,r.BORN])
    title={
        2:'又一代采矿人',4:'两代工匠',5:'同行的两代人',7:'两代传艺人'}[job]
    scene={
        2:f"{old}靠采矿为生。如今，矿工名册上又多了一个名字，{age} 岁的{young}。当年抚育这个孩子的人，今天还在同一座城里采矿。",
        4:f"{old}抚育长大的孩子，如今也成了工匠。{young}今年 {age} 岁，和长辈一起，为这座城打制器具。",
        5:f"{young}小时候由{old}抚育。如今，{age} 岁的{young}也成了行商。这一年的商人名册里，两代人的名字都在。",
        7:f"曾经由{old}照料的{young}，今年 {age} 岁。长辈还在传艺，晚辈也开始把学到的本领教给别人。"}[job]
    account(w,t,'craft',t['name']+' · '+title,scene,young,
            child=child,guardian=elder,job=job,age=age)


def assess(w,t):
    previous=t.get('observed')
    now=[round(100*min(s[i] for s in t['seasons'])) for i in (0,1)]
    t['observed']=now
    if not previous:return
    for j,key in enumerate(('口粮','供暖')):
        if previous[j]<100 and now[j]==100:
            account(w,t,'recovery'+str(j),t['name']+' · '+key+'再无缺口',
                    f"上一期末年，最难的季节里只够满足 {previous[j]}% 的{key}需要。如今四季都够了。",
                    previous=previous[j],current=now[j])


def receive(w,trip,rel,a,b):
    rel['completed']=rel.get('completed',0)+1
    rel['last_cargo']=trip['cargo']
    rel['rapport']=min(.6,rel.get('rapport',0.)*.85+.07)
    if 'aid' not in trip:return
    i,_=trip['aid']
    giver,receiver=(a,b)[i],(b,a)[i]
    items='、'.join(f'{k} {v:.1f} 份' for k,v in zip('粮矿薪',trip['cargo'][i]) if v)
    account(w,receiver,'aid',giver['name']+'的赠礼',
            f"{trip['duration']} 小时后，{items}送到{receiver['name']}，这次没有索要回礼。",
            sender=giver['id'],cargo=trip['cargo'][i][:])
