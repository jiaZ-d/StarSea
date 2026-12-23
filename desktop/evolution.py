"""One authoritative simulation tick. UI and model calls stay outside this module."""
import math
import numpy as np
import rules
from rules import UNIT, AGES, PLANTS, MICROBES, WOODS, HUMANS, FARMS, clip, mean4
import chronicle
import civic
import journeys
import council
import creation
import ecology
import firmament
import intent
import landform
import scenery
import territory
import weather
import wishes
import dynamics


def advance(w):
    if w.paused:return
    journeys.finish(w,civic.note)
    old_age=w.age
    dt=w.interval
    w.year+=dt
    w.steps+=1
    explore,grow,learn=(v*.01 for v in w.strengths())
    qi,magic,tech=rules.powers(w.laws)
    curvature=geology(w,min(1,dt/10_000_000),explore)
    dynamics.advance(w)
    temp,evaporation=climate(w,curvature,magic,tech)
    del curvature
    fertility,land=biosphere(w,temp,dt,grow,qi,tech)
    society(w,temp,land,fertility,evaporation,dt,learn,qi,magic,tech)
    del temp,land,fertility,evaporation
    ecology_and_creations(w,dt)
    chronicle.observe(w,WOODS,FARMS)
    if w.age!=old_age:
        w.record('世界进入「'+AGES[w.age]+'」。')
    territory.clear(w)
    firmament.step(w,dt)
    civic.advance(w,dt)
    wishes.advance(w)


def geology(w,geo,explore):
    law=w.laws
    gravity=law['gravity']*.01
    w.scale += (1.035-w.scale)*(.009 + .011*explore)*geo
    w.frontier+=(geo*.013+(.0015 if w.population else 0))*(1+explore)
    if w.frontier>=1:
        w.frontier-=1
        w.expand()
    # Soil creeps down slopes. Uplift follows ridges, roots resist erosion.
    if w._shape_left:
        # Move only the generator baseline. All accumulated changes ride on it.
        shift=(w._shape_to-w._bed)/w._shape_left
        w.height+=shift
        w._bed+=shift
        w._shape_left-=1
        if not w._shape_left:
            w._shape_to=None
    h = w.height
    curvature=rules.neighbours(w,h)-h
    # Move material from exposed crests to their four neighbours.
    erosion_rate=max(geo,.012)*min(.42,.092*gravity)
    load=np.maximum(-curvature,0)*(w.moist*(law['rain']*.01))*(1-.65*w.plants)
    # Roots and spells that hold the soil: less of it is carried off.
    aura=w._aura
    if aura is not None and aura['hold'].any():
        load*=1-.35*aura['hold']
    h+=erosion_rate*(curvature*.7+(.35*(rules.neighbours(w,load)-load)))
    if geo:
        uplift=(.00038+.00043*explore)*geo/math.sqrt(gravity)
        h+=uplift*(w.rock-.21)*(1-np.abs(h)*1.95)
    if w.viable>=PLANTS or w.plants.any() or w.people.any():
        h+=w.plants*(.000018*w.moist)+w.people*(.12*curvature-.00004)
    landform.advance(w,curvature)
    scenery.advance(w)
    np.clip(h,-.20,.55,out=h)
    territory.clear(w)
    return curvature


def climate(w,curvature,magic,tech):
    law=w.laws
    t,h,aura=w.steps,w.height,w._aura
    land = h-w.sea
    rain = weather.precipitation(w,UNIT)
    # Resolve this step's regional law before soil, residents and wildlife
    # read it. Previously the renderer saw ice one step before the land.
    intent.advance_regions(w)
    # Player-authored regions: ice chills the land, deserts dry it and
    # rainforests keep it humid. Channels come from intent.rebuild().
    zones = w.regional
    if zones is None:
        ice=dry=trop=supp=0.
    else:
        ice,dry,trop,supp=(zones[...,i] for i in range(4))
    warm=2.5*aura['warm'] if aura is not None and aura['warm'].any() else 0.
    temp=weather.temperature(law['heat'],land,w.latitude,ice,warm,3*math.sin(t*.25))
    # Rainfall, diffusion, slope runoff and evaporative losses.
    water = w.moist
    runoff = clip(curvature*24) * .12
    wet=rules.neighbours(w,water)
    wet-=water
    wet*=.29
    wet+=water
    wet+=rain*(.032+.032*w.sources)
    wet+=runoff
    if aura is not None and aura['wet'].any():
        wet+=.006*aura['wet']
    if magic:
        wet+=.018*magic*w.rock
    if tech:
        wet+=.012*tech*w.people
    if zones is not None:
        wet+=.012*trop
        wet-=.03*dry
    evaporation=rules.evaporation(water,temp,land)
    wet-=evaporation
    if not w.project:evaporation=None
    np.clip(wet,0,1,out=water)
    del wet,runoff
    water[land<0] = 1
    if w._void is not None:water[w._void]=0.
    return temp,evaporation


def biosphere(w,temp,dt,grow,qi,tech):
    h,water,aura=w.height,w.moist,w._aura
    trop=0. if w.regional is None else w.regional[...,2]
    # Water storage changes sea level within this very step.
    land=h-w.sea
    habitat=rules.habitat(land,temp,water)
    if not rules.blocked(w,territory.mean(w,habitat)):
        w.viable+=dt
    m = w.micro
    m[:] = clip(m + (w.viable>=MICROBES)*habitat*(.004*w.sources+.22*m+.1*rules.neighbours(w,m))*(1-m)
                - (1-habitat)*m*.056)
    p = w.plants
    fertility=rules.fertility(w,habitat,m)
    green=aura['green'] if aura is not None and aura['green'].any() else None
    p[:] = clip(p + fertility*(1-p)*(.005*w.sources+.105*p+.15*rules.neighbours(w,p))
                *(1+.52*grow+qi*w.rock+.35*trop) - p*(.028+.085*(1-fertility)+.026*tech*w.people)
                + (.012*green*(1-p) if green is not None else 0.))
    return fertility,land


def society(w,temp,land,fertility,evaporation,dt,learn,qi,magic,tech):
    h,water,p,aura=w.height,w.moist,w.plants,w._aura
    zones=w.regional
    ice,supp=(0.,0.) if zones is None else (zones[...,0],zones[...,3])
    submerged=land<=0.
    # People can settle only on fertile, accessible ground. A settlement expands
    # locally and contracts when carrying capacity falls.
    a = w.people
    w.update_shore(submerged)
    if w.project:
        council.advance(w,temp,fertility,evaporation,dt)
        del evaporation
    dy,dx=np.gradient(h)
    np.abs(dy,out=dy)
    np.abs(dx,out=dx)
    slope=dy
    slope+=dx
    del dx
    capacity = clip((p-.12)*1.65)*clip(1-slope*20)*clip(1.3-land*4)*clip(land*52)
    # Old vegetation can outlast a frost. It does not support new farms
    # while the ground is frozen. Existing populations recede over time.
    comfort=clip((temp+7.)/10.)*clip((52.-temp)/12.)
    if zones is not None:comfort*=1.-ice
    capacity*=comfort
    if zones is not None:
        # A region declared uninhabited suppresses new settlement; a
        # thriving one gently raises the carrying capacity.
        capacity = capacity*np.clip(1-.9*supp,.2,1.7)
    if aura is not None and (aura['folk'].any() or aura['fear'].any()):
        # Auspicious beasts draw people; fearsome ones keep them away.
        capacity = capacity*np.clip(1+.2*aura['folk']-.2*aura['fear'],.5,1.5)
    if w.viable >= HUMANS and p.max() > .60 and not a.any() and not any(e["id"]=="people" for e in w.events):
        score = capacity*(.5+w.sources)*clip(1.6-w.border)
        if score.max()>.34:
            cell = np.unravel_index(score.argmax(),score.shape)
            # Found one contiguous group. Further expansion uses local flows only.
            y,x=cell
            patch=np.s_[max(0,y-2):y+3,max(0,x-2):x+3]
            suitable=capacity[patch]>.25
            suitable[min(y,2),min(x,2)]=True
            group=ecology.distances(suitable,min(y,2),min(x,2),4)>=0
            a[patch][group]=.24
    civic.pressure(w,capacity)
    # Pairwise flows conserve population before births and losses. A
    # shore reflects movement, and a safe neighbour draws more settlers.
    access=(.18+.82*comfort)*(1.-.82*np.maximum(supp,0.))
    access[submerged]=0.
    movement=mean4(a)*access-a*mean4(access)
    a[:] = clip(a + .36*movement + a*(capacity-a)*(.18+.062*tech)
                - a*(1-capacity)*.14)
    a[a<.0001] = 0
    w.energy = float(min(100, w.energy*.985 +
        ((qi*territory.mean(w,p*w.rock)*9 if qi else 0) +
         (magic*territory.mean(w,water*w.rock)*4 if magic else 0) +
         (tech*min(2,w.population/220) if tech else 0))))
    if w.viable >= FARMS and dt <= 100:
        w.knowledge += (1.0+tech+.55*magic+.3*qi+.95*learn) * min(1,w.population/110)*dt/100


def ecology_and_creations(w,dt):
    # Wildlife responds to the same regional state as the land.
    ecology.step(w)
    intent.advance_fauna(w)
    intent.baseline(w)
    creation.advance(w,dt)
    if w.steps%ecology.EVERY==0:
        ecology.cycle(w)
    else:
        # Gifts follow the animals and plant ranges between ecology rounds.
        ecology.aura(w)
