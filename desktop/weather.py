"""Deterministic moving weather fronts and local observation, shared by land and renderer."""
from dataclasses import dataclass
import math
import numpy as np


def front(seed,t,x,y):
    # Coordinates are relative to the birth site, independent of frontier extent.
    a=(seed%1009)*.1237
    return (.57*np.sin(2.8*x+1.5*y+a-t*.146)
           +.29*np.sin(4.3*y-1.4*x-a*.75-t*.087)
           +.14*np.sin(7.1*x+2.4*y-2*a-t*.29))


def temperature(heat,land,latitude,ice=0.,warm=0.,season=0.):
    """An explicit ice region stays frozen even under a hot global law.

    Simulated soil and local weather include the season. Long-lived niches
    and buildings read the same underlying climate without its oscillation.
    """
    base=heat-47.*land-7.*latitude+warm+season
    return base-ice*np.maximum(26.,base+4.)


def seasonal(seed,t):
    return 1+.19*math.sin(t*.23)+.12*math.cos(t*.069+seed)


def precipitation(w,unit):
    """Rainfall at each cell. Saturated fronts bring more water to the soil."""
    axis=np.arange(-w.size//2+1,w.size//2+1,dtype='f')/unit
    pressure=front(w.seed,w.steps,axis[None,:],axis[:,None])
    return (w.laws['rain']*.01*seasonal(w.seed,w.steps))*(1.+.51*pressure)


def smooth(a,b,x):
    t=min(1.,max(0.,(float(x)-a)/(b-a)))
    return t*t*(3.-2.*t)


@dataclass(frozen=True)
class Weather:
    wind: tuple
    temperature: float
    cloud: float
    rain: float
    snow: float
    storm: float

    @property
    def label(self):
        sky=('雷雨' if self.storm>.1 else '降雪' if self.snow>.035 else '大雨' if self.rain>.62 else
             '小雨' if self.rain>.035 else '阴' if self.cloud>.69 else '多云' if self.cloud>.34 else '晴')
        speed=math.hypot(*self.wind)
        wind='强风' if speed>.72 else '和风' if speed>.41 else '微风'
        return f'{sky} · {wind} · {self.temperature:.0f}℃'


def observe(w,xy,unit,phase=1.,sea=None):
    x,y=map(float,xy)
    t=max(0.,w.steps-1+min(1.,max(0.,phase)))
    i,j=np.clip(np.rint(np.array([y,x])*unit).astype(int)+w.size//2,0,w.size-1)
    patch=np.s_[max(0,i-4):i+5,max(0,j-4):j+5]
    humidity=float(w.moist[patch].mean())
    height=float(w.height[i,j])-(w.sea if sea is None else sea)
    ice,dry,trop=(map(float,w.regional[i,j,:3]) if w.regional is not None else (0.,0.,0.))
    warm=2.5*float(w._aura['warm'][i,j]) if w._aura is not None else 0.
    temp=float(temperature(w.laws['heat'],height,float(w.latitude[i,0]),ice,warm,3*math.sin(t*.25)))
    f=float(front(w.seed,t,x,y))
    supply=w.laws['rain']*.01*seasonal(w.seed,t)*(1.+.51*f)
    moisture=supply*(.74+.52*humidity+.27*trop)*(1.-.77*dry)
    cloud=smooth(.37,1.32,moisture)
    drops=smooth(.99,1.87,moisture)
    if w.laws['mode']=='仙侠' and w.laws['power']>0 and temp>0:
        for site in getattr(w,'dao',{}).get('sects',()):
            a,b=site['xy']
            if site.get('rain_step')==w.steps and max(abs(x*unit-a),abs(y*unit-b))<=3.5:
                cloud=max(cloud,.81)
                drops=max(drops,.42)
    liquid=smooth(-1.,2.,temp)
    storm=smooth(.45,.91,drops)*smooth(2.,12.,temp)
    direction=.53+.48*math.sin(t*.062+x*.78+w.seed%389)+.28*math.sin(y*1.7+t*.11)
    strength=.22+.16*(1.+math.sin(t*.21-2.3*x+y))+.43*drops+.13*smooth(.02,.2,height)
    wind=(strength*math.cos(direction),strength*math.sin(direction))
    return Weather(wind,temp,cloud,drops*liquid,drops*(1.-liquid),storm)


def bolt(start,end,seed):
    """A jagged leading channel and progressively fainter forks in world space."""
    rng=np.random.default_rng(seed)
    a,b=np.asarray(start,float),np.asarray(end,float)
    points=[]
    def branch(p,q,depth,level):
        if depth==0:
            points.extend([(*p,level),(*q,level)])
            return
        size=np.linalg.norm(q-p)
        mid=(p+q)*.5+rng.normal(0,size*.105,3)*[1.,1.,.4]
        branch(p,mid,depth-1,level)
        if level>.6 and depth in (3,4,5) and rng.random()<.31:
            fork=mid+(q-p)*.64+rng.normal(0,size*.53,3)*[1.,1.,.17]
            branch(mid,fork,depth-1,.42)
        branch(mid,q,depth-1,level)
    branch(a,b,7,1.)
    return np.array(points,'f')


def rumble(seed):
    """Short low-frequency thunder synthesized in memory. Does not set system volume."""
    import io,wave
    rng=np.random.default_rng(seed)
    hz=22050
    t=np.arange(hz*3)/hz
    sig=np.zeros(len(t))
    for samples,weight in [(38,.54),(85,.64),(183,.32),(1270,.1)]:
        sig+=weight*np.interp(t*samples,np.arange(samples*3+1),rng.normal(size=samples*3+1))
    sig*=np.minimum(1.,t*60.)*(.64+.35*np.cos(10*t))*np.exp(-1.36*t)*np.minimum(1.,(3.-t)*4.)
    out=io.BytesIO()
    with wave.open(out,'wb') as f:
        f.setparams((1,2,hz,0,'NONE',''))
        f.writeframes((np.clip(sig,-2,2)*4600).astype('<i2').tobytes())
    return out.getvalue()


def play(seed):
    import threading
    def worker():
        try:
            import winsound
            winsound.PlaySound(rumble(seed),winsound.SND_MEMORY|winsound.SND_NODEFAULT)
        except (ImportError,RuntimeError,OSError):
            return
    threading.Thread(target=worker,daemon=True).start()
