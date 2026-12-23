"""Procedural terraces, halls, gates, and independent immortal islands."""
import math
import numpy as np
import moderngl as gl
import construct, housing, firmament, heaven
from simulation import UNIT

IVORY=np.array([.88,.83,.70])
GOLD=np.array([1.,.64,.22])
RED=np.array([.64,.135,.08])
ROCK=np.array([.25,.33,.38])
JADE=np.array([.23,.95,.85])
PICK=100000


def anchor(view,i):
    w=view.game.world
    s=firmament.site(w,i)
    if not s:return None
    x,y=np.array(s['xy'])/UNIT
    if i<0:
        return np.asarray(s['direction'])*(1.62*w.radius+.39+.56*s['layer'])
    a=np.arange(12)*math.tau/12
    z=max(view.elevation(x,y),view.elevation(x+.021*np.cos(a),y+.021*np.sin(a)).max())
    return np.array([x,y,z+.002])


def clearance(x,y):
    """Raise a close orbit smoothly at the eaves, including while panning."""
    floor=.018
    for a,b,w,d,h in ((0,.022,.060,.038,.143),(-.149,-.047,.024,.023,.04),(.114,.092,.026,.022,.066)):
        gap=max(abs(x-a)-w,abs(y-b)-d,0.)
        floor=max(floor,h-1.88*gap)
    return floor+.009


def architecture(court,level,style):
    if court:return heaven.model(level==2,style)
    b=construct.Builder(171+style)
    roof=([.155,.345,.375],[.16,.24,.40],[.20,.39,.26],[.40,.14,.19])[style]
    def hall(center,size,high=False):
        rows=housing.mesh(4 if high else 3,True)
        vertices=rows[:,:3].copy()
        vertices[:,2]=np.maximum(-.05,vertices[:,2])
        vertices[:,0]*=1.26
        groups=rows[:,6].astype(int)
        cols=np.array([IVORY*.66,RED,GOLD,IVORY,roof,GOLD,IVORY,RED,IVORY])
        vs=np.asarray(center)+vertices*size
        vs=vs.reshape(-1,3,3)
        groups=groups[::3]
        for m in np.unique(groups):
            b.triangles(vs[groups==m],cols[m],1 if m==5 else 0)
        for floor in range(2 if high else 1):
            for j in range(-3,4):
                x,y,z=np.array(center)+np.array([.28*j,-.644 if not floor else -.54,.11+floor*1.02])*size
                b.tube([(x,y,z),(x,y,z+.84*size)],size*.036,RED,6)
                if j<3:
                    for pane in range(3):
                        xx=x+(.05+.09*pane)*size
                        b.tube([(xx,y,z+.16*size),(xx,y,z+.57*size)],size*.025,GOLD,4,1)
        for sign in (-1,1):
            root=np.asarray(center)+np.array([sign*1.15,-.77,.84])*size
            b.stack(root,[(-.26*size,0),(-.22*size,.07*size),(-.06*size,.078*size),(0,0)],GOLD,8,1)
    def mountain_gate():
        b.stack([0,0,0],[(-.075,.029),(-.004,.026),(-.003,.0265),(-.002,.0265)],ROCK,12)
        for j in range(18):
            t=j*math.tau/18
            base=[.025*math.cos(t),.025*math.sin(t),0]
            b.stack(base,[(-.065,.006),(-.014,.005),(-b.rng.uniform(.003,.011),.004),(-.002,0)],ROCK*b.rng.uniform(.83,1.45),6,0,.24)
        for j in range(5):
            b.stack([0,0,0],[(-.004-j*.004,.0266),(-.0035-j*.004,.0266)],IVORY*.7,12)
        b.stack([0,0,0],[(-.002,.027),(0,.027),(0,0)],IVORY*.8,12)
        for j in range(11):
            b.tube([[-.006,-.024-j*.0011,-j*.0011],[.006,-.024-j*.0011,-j*.0011]],.001,IVORY,6)
        hall([0,.002,0],.012+.0015*level,level>0)
        if level>=1:
            for sign in (-1,1):
                hall([sign*.016,-.011,0],.0046)
        if level==2:
            b.band([0,0,.016],.025,JADE,.00045)
            b.band([0,0,.019],.026,GOLD,.00021)
    mountain_gate()
    return np.concatenate(b.batches)


class Renderer:
    def __init__(self,ctx,program):
        self.ctx=ctx
        self.pr=program(construct.VERT,construct.FRAG)
        self.items={}
        self.court=program(heaven.VERT,heaven.FRAG)
        self.birds=program(heaven.CRANE_V,heaven.CRANE_F)
        self.cranes=ctx.vertex_array(self.birds,[(ctx.buffer(heaven.crane()),'3f 3f 1f','vertex','pigment','wing')])

    def draw(self,view,vp,picking,shadow=False):
        w=view.game.world
        if w.laws['mode']!='仙侠':return
        pr=self.pr
        pr['vp'].write(vp.T.astype('f').tobytes())
        pr['progress'].value=1.
        pr['factor'].value=1.
        for i in firmament.sites(w):
            s=firmament.site(w,i)
            if not s:continue
            pr=self.court if i<0 else self.pr
            pr['vp'].write(vp.T.astype('f').tobytes())
            p=anchor(view,i)
            if i<0:
                pr['light'].value=tuple(view.high_sun)
                pr['solarDir'].value=tuple(view.high_sun)
                pr['sunshine'].value=1.
                distance=np.linalg.norm(view.eye-p)
                if shadow and np.linalg.norm(view.target-p)>1.3:continue
                level=2 if distance<.85 and view.zoom<.19 else 1
            else:level=2 if s['peak']>=600 else int(s['peak']>=200)
            key=i<0,level,s['style'] if i<0 else s['serial']%4
            if key not in self.items:
                buf=self.ctx.buffer(architecture(*key))
                self.items[key]=self.ctx.vertex_array(pr,[(buf,'3f 3f 3f 1f','vertex','normal','pigment','shine')])
            pr['anchor'].value=tuple(p)
            pr['pickIndex'].value=PICK+(8-i if i<0 else i+1) if picking else 0
            self.items[key].render()
        if shadow or picking:return
        focus=view.shrine
        if focus is not None and focus<0 and view.zoom<.27:
            c=anchor(view,focus)
            if c is not None:
                self.birds['sunshine'].value=1.
                self.birds['perch'].value=tuple(c)
                self.cranes.render(instances=3)

