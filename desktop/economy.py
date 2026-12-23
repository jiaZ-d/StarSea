"""Local labour and sustainable output budgets, consumed in seasonal order."""
import numpy as np
import residents as r
from weave import effort

STOCKS=('food','ore','fuel')
TITLES=('粮食','矿石','燃料')


def produce(w,t,idx,policy):
    n=len(idx)
    workers=r.work(w,t,idx,policy)
    t['jobs']=workers
    a=w._citizens[idx]
    y,x=a[:,r.Y]+w.size//2,a[:,r.X]+w.size//2
    green=float(w.plants[y,x].mean())
    wet=float(w.moist[y,x].mean())
    mineral=max(.0,float(w.rock[y,x].mean()))
    t['opening']=[t[k] for k in STOCKS]
    t['exchange']=[0.,0.,0.]
    # Soil, water and technology constrain harvest. Grain spoils in storage.
    fertility=min(1.,green*1.22)*min(1.,wet*1.9)
    tools=1.+min(.3,t['tools']/n*.5)
    food=(n*.12+effort(t,'耕作',workers[1])*3.15)*fertility*tools
    if t['war']:food*=.8
    # A fixed vein at a signed coordinate can be exhausted, including after resettlement.
    key=','.join(map(str,t['xy']))
    deposits=w.civic['deposits']
    stock=deposits.setdefault(key,round((.25+min(mineral,1.))*4800,2))
    ore=min(stock,effort(t,'采矿',workers[2])*(.28+.9*mineral)*tools)
    t['deposit']=deposits[key]=stock-ore
    # Timber for heating and workshops comes out of actual tree cover.
    fuel=min(workers[3]*1.9,green*n*.48)
    if fuel:
        gatherers=a[:,r.JOB]==3
        sites,count=np.unique((y*w.size+x)[gatherers],return_counts=True)
        trees=w.plants.flat[sites]
        use=np.minimum(trees,count*.0038)
        fuel=float(use.sum()/.002)
        w.plants.flat[sites]=trees-use
        if w.flora is not None:
            from weave import sort_wood
            by_kind=np.bincount(w.flora.flat[sites],weights=use/.002)
            fuel-=sum(sort_wood(w,t,code,float(by_kind[code])) for code in np.flatnonzero(by_kind))
            fuel=max(0.,fuel)
    t['output']=[food,ore,fuel]
    t['need']=[float(n),0.,n*.12]
    t['land']=[round(wet,3),round(green,3)]
    t['loss']=0.


def consume(w,t,idx,dt,harvest=False):
    """Distribute the finite budget across the actual elapsed years.
    Stores carry over. Autumn grain cannot erase a missed spring ration.
    """
    n=len(idx)
    years=max(1,dt)
    crop,metal,wood=(v/years for v in t['output']) if harvest else (0.,0.,0.)
    demand=n/years
    heating=demand*.12
    food,ore,fuel=(t[k] for k in STOCKS)
    eaten=burned=made=spoiled=0.
    last=[]
    reserve=heating*max(0.,.25+t.get('genes',[0.]*13)[9]+t.get('intent',{}).get('留薪',0)*.01)
    for year in range(years):
        for season,(yield_share,heat_share) in enumerate(((.13,.22),(.24,.1),(.51,.21),(.12,.47))):
            food+=crop*yield_share
            fuel+=wood*.25
            ore+=metal*.25
            meal=min(food,demand*.25)
            heat=min(fuel,heating*heat_share)
            food-=meal
            fuel-=heat
            eaten+=meal
            burned+=heat
            forged=min(ore,max(0.,fuel-reserve)*2.,effort(t,'工造',t['jobs'][4])*.15/years)
            made+=forged
            ore-=forged
            fuel-=forged*.5
            waste=food*.03
            spoiled+=waste
            food-=waste
            if year==years-1:last.append([round(meal*4/demand,3),round(heat/(heating*heat_share),3)])
    t['seasons']=last
    t['need']=[demand,0.,heating]
    shortage=max(0.,1.-eaten/n)
    chill=max(0.,1.-burned/(n*.12))
    t['used']=[eaten+spoiled,made,burned+made*.5]
    t['food'],t['ore'],t['fuel']=food,ore,fuel
    t['tools']=t['tools']*.91+made
    t['hunger']=shortage
    t['pressure']=min(.75,.5*shortage+.08*chill+t['loss'])
    # A functioning local sect can shelter families during a crisis.
    shelters=sum(s['disciples'] for s in w.dao['sects'] if s['name'] in t['sects'] and not s['loss'])
    t['pressure']*=1.-min(.25,shelters/max(1,n))
    t['trust']=max(0.,min(1.,t['trust']+.025-.16*shortage-.1*t['war']+.03*(t['trade']>0)))
    # Skills spread from actual teachers. Aggregate contributions are bounded.
    if dt<=100 and w.knowledge>=30:
        speed=1.5 if t['policy']=='兴学' else 1.
        w.knowledge+=float(.025*speed*min(1.,effort(t,'传艺',t['jobs'][7])/12)*dt/100*(1.-shortage))
    a=w._citizens[idx]
    if shortage>.15:
        a[:,r.SPAN]=np.maximum(w.year-a[:,r.BORN]+1,a[:,r.SPAN]-1)
        r.remember(a,np.ones(n,bool),0,w.year)
    if t['trade']>0:r.remember(a,a[:,r.JOB]==5,1,w.year)
    if t['war']:r.remember(a,np.ones(n,bool),2,w.year)
    w._citizens[idx]=a
    t['war']=False
    t['trade']=0.
