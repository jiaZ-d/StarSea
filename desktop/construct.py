"""Build 3D geometry from editable recipe data. One cached VAO per creation."""
import hashlib
import numpy as np
import moderngl as gl
import housing
import creation
import vision
import sweep
import objmesh
from simulation import UNIT
from shaders import COMMON

VERT=COMMON+"""
in vec3 vertex,normal,pigment;
in float shine;
uniform vec3 anchor;
uniform float factor,progress;
out vec3 rgb;
out vec3 obj;
out float kind;
void main(){
  vec3 p=vertex;
  float wave=sin(time*1.3+p.x*16.+p.z*12.)*.0017;
  if(shine==2.){
    float gust=dot(anchor.xy,normalize(wind+vec2(.0001)))*82.-time*2.85;
    p.xy+=wind*max(vertex.z,0.)*(.004+.005*sin(gust)+wave);
    p.z+=length(wind)*.0017*sin(time*7.6+vertex.x*270.+vertex.y*132.);
  }
  if(shine==3.)p.z+=wave*3.;
  float g=.09+.91*progress;
  p*=vec3(sqrt(g),sqrt(g),g);
  p=anchor+factor*p;
  gl_Position=vp*vec4(p,1.);
  obj=vertex;
  kind=shine;
  vec3 n=normal;
  float sun=clamp(dot(n,light),0.,1.);
  float rim=pow(1.-abs(dot(normalize(eye-p),n)),2.);
  rgb=pigment*(vec3(.44,.53,.65)+vec3(.93,.79,.62)*sun);
  rgb*=illumination();
  if(shine==2.)rgb+=pigment*(.14+.25*rim)+vec3(.07,.14,.055)*rim;
  if(shine==1.)rgb=pigment*(1.08+.19*sin(time*2.+vertex.z*17.));
  if(shine==3.)rgb=pigment*1.38;
}
"""
FRAG="""#version 330
in vec3 rgb,obj;
in float kind;
uniform int pickIndex;
out vec4 color;
void main(){
 if(pickIndex>0){color=vec4(-float(pickIndex),-8.,0.,1.);return;}
 float m=1.;
 if(kind==0.){
   vec3 p=obj*380.;
   m=.91+.07*sin(p.x+p.y+sin(p.z*.45))+.06*cos(1.9*p.y-p.x+p.z);
 }
 if(kind==2.){
    vec3 q=floor(obj*660.);
    float flakes=fract(sin(dot(q,vec3(23.1,15.3,63.2)))*43758.);
    m=.82+.32*flakes;
 }
 color=vec4(m*rgb,1.);
}
"""
GOLD=np.array([1.,.79,.36])
STONE=np.array([.23,.27,.30])
WOOD=np.array([.35,.19,.105])
JADE=np.array([.15,.89,.73])


def rgb(code):
    return np.frombuffer(bytes.fromhex(code[1:]),dtype=np.uint8)/255.


class Builder:
    def __init__(self,seed):
        self.rng=np.random.default_rng(seed)
        self.batches=[]
        self.trees=1

    def triangles(self,v,c,shine=0):
        v=np.asarray(v,dtype='f').reshape(-1,3,3)
        normals=np.cross(v[:,1]-v[:,0],v[:,2]-v[:,0])
        normals/=np.maximum(1e-12,np.linalg.norm(normals,axis=1,keepdims=True))
        rows=np.empty((len(v),3,10),'f')
        rows[:,:,:3]=v
        rows[:,:,3:6]=normals[:,None,:]
        rows[:,:,6:9]=np.asarray(c).reshape(-1,1,3)
        rows[:,:,9]=shine
        self.batches.append(rows.reshape(-1,10))

    def tube(self,path,radius,c,n=9,shine=0):
        p=np.array(path,dtype='f')
        direction=p[-1]-p[0]
        if np.linalg.norm(direction)<1.e-6:direction=np.array([0.,0.,1.])
        direction/=np.linalg.norm(direction)
        u=np.cross(direction,[1,0,0] if abs(direction[0])<.86 else [0,1,0])
        u/=np.linalg.norm(u)
        v=np.cross(direction,u)
        t=np.arange(n)*2*np.pi/n
        ring=np.cos(t[:,None])*u+np.sin(t[:,None])*v
        verts=p[:,None,:]+ring[None,:,:]*np.array(radius).reshape(-1,1,1)
        self.skin(verts,c,shine)

    def skin(self,verts,c,shine):
        a,b=verts[:-1],verts[1:]
        x,y=np.roll(a,-1,axis=1),np.roll(b,-1,axis=1)
        self.triangles(np.stack((a,x,b,x,y,b),axis=2),c,shine)

    def stack(self,center,layers,c,n=16,shine=0,rough=0):
        t=np.arange(n)*2*np.pi/n
        r=1+self.rng.uniform(-rough,rough,n)
        circ=np.stack((r*np.cos(t),r*np.sin(t),t*0),axis=-1)
        self.skin(center+np.stack([circ*w+[0,0,z] for z,w in layers]),c,shine)

    def band(self,center,r,c,thickness=.0013):
        a,b=np.meshgrid(np.linspace(0,2*np.pi,81),np.arange(6)*np.pi/3,indexing='ij')
        s=r+thickness*np.cos(b)
        self.skin(center+np.stack((s*np.cos(a),s*np.sin(a),thickness*np.sin(b)),axis=-1),c,1)

    def sparks(self,points,size,color,light):
        # Faceted leaf clusters or little luminous seeds.
        d=np.array([[1,0,0],[0,1,0],[-1,0,0],[0,-1,0],[0,0,1],[0,0,-1]])
        ids=np.array([(i,(i+1)%4,4) for i in range(4)]+[((i+1)%4,i,5) for i in range(4)])
        v=points[:,None,:]+d[None,:,:]*np.asarray(size).reshape(-1,1,3)
        self.triangles(v[:,ids],np.repeat(color,8,axis=0) if len(color)>1 else color,light)

    def tree(self,o,r,h,color,count):
        rng=self.rng
        def trunk(t):
            return o+np.array([.082*r*np.sin(t*10),.08*r*np.sin(t*13),h*t])
        def ray(a):return np.array([np.cos(a),np.sin(a),0.])
        def rise(z):return np.array([0.,0.,h*z])
        axis=np.linspace(0,.94,22)
        core=np.array([trunk(t) for t in axis])
        rad=r*(.014+.136*(1-axis)+.11*np.exp(-axis*27))
        self.tube(core,rad,WOOD,16)
        for i in range(9):
            a=i*2.39996
            braid=core+np.array([ray(a+t*7)*s*.84 for t,s in zip(axis,rad)])
            self.tube(braid,rad*.36,WOOD*rng.uniform(.78,1.37),6)
            if i%3==0 and self.mature:
                seam=core+np.array([ray(a+t*7+.32)*s*1.16 for t,s in zip(axis,rad)])
                self.tube(seam,r*.0045,GOLD,4,1)
            self.tube([trunk(.19),o+ray(a)*r*.16+rise(.048),o+ray(a+.18)*r*.38,o+ray(a+.27)*r*.55-rise(.025)],
                      r*np.array([.088,.094,.041,.002]),WOOD,7)
        tips=[]
        for i in range(count):
            t=(i+.5)/count
            a=i*2.39996+rng.uniform(-.19,.19)
            run=r*(1-.63*t)*rng.uniform(.79,1.1)
            start=trunk(.27+.59*t)
            elbow=start+ray(a)*run*.38+rise(.11)
            end=start+ray(a+.14)*run+rise(.18-.10*t)
            self.tube([start,elbow,(end+elbow)*.5-rise(.018),end],r*np.array([.071,.047,.032,.012])*(1-.48*t),WOOD,8)
            for j in (-1,0,1):
                twig=end+ray(a+j*1.35)*run*.25+rise(rng.uniform(.028,.11))
                self.tube([elbow,end+ray(a+j*1.3)*run*.13,twig],r*np.array([.025,.015,.002]),WOOD,5)
                tips.append(twig)
        tips.append(trunk(.97))
        k=len(tips)
        per=max(6,72//self.trees)
        v=rng.normal(size=(k*per,3))
        v/=np.linalg.norm(v,axis=1,keepdims=True)
        v*=rng.random((len(v),1))**.36
        p=np.repeat(tips,per,axis=0)+v*[r*.225,r*.225,h*.041]
        color=color/(1+.95*color.max())+.12*color
        tint=(.83+.28*v[:,2:])*rng.uniform(.70,1.24,(len(v),1))*color+[.034,.056,.085]
        self.sparks(p,rng.uniform(.52,1.28,(len(v),1))*[r*.084,r*.081,h*.018],tint,2)
        if not self.mature:return
        self.sparks(p[::10]+[0,0,h*.016],[r*.009]*3,GOLD[None,:],3)
        for twig in tips[::3]:
            span=h*rng.uniform(.05,.18)
            axis=np.linspace(0,1,12)
            path=twig+np.stack((.007*np.sin(axis*5),axis*0,-axis*span),axis=1)
            self.tube(path,.00066,GOLD,4,1)
            self.sparks(path[-1:],[.0028,.0028,.006],GOLD[None,:],3)

    def part(self,d):
        o=np.array([d[k] for k in ('x','y','z')],float)*.01
        h,r=d['height']*.01,d['radius']*.01
        c=rgb(d['color'])
        kind=d['kind']
        count=d['count']
        if kind=='枝叶':
            self.tree(o,r,h,c,max(1,round(count*self.branch_ratio)))
            return
        if kind=='光环':
            for z in np.linspace(0,h,count):
                self.band(o+[0,0,z],r,c)
            return
        if kind=='光带':
            t=np.linspace(0,1,60)
            for i in range(count):
                a=t*6+i*2*np.pi/count
                self.tube(o+np.stack((r*np.cos(a),r*np.sin(a),t*h),axis=1),.0019,c,5,1)
            return
        for i in range(count):
            a=i*2.39996
            u=(i/count)**.5
            center=o+[r*u*np.cos(a),r*u*np.sin(a),0]
            w=r/(count**.5)
            z=h*(1-.61*u)
            if kind=='岩台':
                self.stack(center,[(-.04,0),(0,w*.54),(z*.84,w),(z,w*.96),(z,0)],c,25,0,.13)
            elif kind=='楼阁':
                v=housing.mesh(4,True)
                p=v[:,:3]*[w*.83,w*.83,z/2.8]
                p[:,2]=np.maximum(p[:,2],0.)
                palette=np.array([STONE,WOOD,WOOD,[.89,.8,.6],c,GOLD,STONE,WOOD,[.99,.83,.6]]+[STONE]*5)
                self.triangles(center+p,palette[v[::3,6].astype(int)])
            elif kind=='球体':
                self.stack(center,[(z*(.5-.5*np.cos(t)),w*np.sin(t)) for t in np.linspace(0,np.pi,15)],c,22)
            elif kind=='晶簇':
                self.stack(center,[(0,0),(0,w*.52),(z*.76,w*.48),(z,0)],c,6,2)
            else:
                self.stack(center,[(0,0),(0,w),(z,w if kind=='立柱' else 0),(z,0)],c,16)

    def passage(self,end):
        end=np.array(end)*.01
        self.stack(end,[(-.081,0),(-.04,.091),(-.012,.125),(0,.114),(0,0)],STONE,31,0,.11)
        self.stack(end,[(0,.111),(.003,.10),(.003,0)],[.5,.63,.62],36)
        for r in (.054,.083,.116):
            self.band(end+[0,0,.004],r,GOLD)
        for i in range(12):
            a=i*np.pi/6
            pos=end+[.095*np.cos(a),.095*np.sin(a),.004]
            self.stack(pos,[(0,.005),(.025,.003),(.029,0)],GOLD,6,1)
        # Vertical portal at the destination, with real depth and orbiting sparks.
        t=np.linspace(0,np.pi*2,72)
        for r in (.044,.051):
            self.tube(end+np.stack((r*np.cos(t),t*0,.055+r*np.sin(t)),axis=1),.0018,GOLD,6,1)
        axis=np.linspace(0,1,104)
        for i in range(2):
            a=axis*10+i*np.pi
            path=axis[:,None]*end+np.stack((np.sin(a),np.cos(a),a*0),axis=-1)*.064
            self.tube(path,.0016,JADE,5,1)
        p=self.rng.uniform(-.105,.105,(115,3))
        p[:,2]=self.rng.uniform(0,.16,len(p))
        self.sparks(p+end,[.0012,.0012,.0023],GOLD[None,:],3)


def geometry(plan,seed,stage=None,passage=True):
    key=int.from_bytes(hashlib.sha256(plan['name'].encode()).digest()[:4],'little')
    builder=Builder([seed,key])
    builder.trees=max(1,sum(d['kind']=='枝叶' for d in plan['parts']))
    builder.branch_ratio=1. if stage is None else min(1.,(stage+1)/len(plan['stages']))
    builder.mature=stage is None or stage==len(plan['stages'])
    for part in vision.parts_at(plan,stage):
        if part['kind']=='曲面':builder.batches.append(sweep.surface(part['surface']))
        elif part['kind']=='网格':builder.batches.append(objmesh.geometry(part))
        else:builder.part(part)
    if passage and plan['destination']:
        builder.passage(creation.landing(plan))
    return np.concatenate(builder.batches)


def anchor(view,o):
    x,y=np.asarray(o['xy'])/UNIT
    return np.array([x,y,view.elevation(x,y)])


def scale(o):
    return o['plan']['scale']*.01


class Renderer:
    def __init__(self,ctx):
        self.ctx=ctx
        self.program=ctx.program(vertex_shader=VERT,fragment_shader=FRAG)
        self.items={}
        self.world=None

    def draw(self,view,vp,picking=False):
        w=view.game.world
        if self.world is not w:
            for buf,vao in self.items.values():
                vao.release()
                buf.release()
            self.items.clear()
            self.world=w
        pr=self.program
        pr['vp'].write(vp.T.astype('f').tobytes())
        pr['eye'].value=tuple(view.eye)
        pr['time'].value=view.clock_time
        pr['wind'].value=view.weather.wind
        pr['light'].value=tuple(view.light)
        pr['sunshine'].value=view.sunshine
        pr['solarDir'].value=tuple(view.sun)
        active={}
        for index,o in enumerate(w.creations):
            stage=vision.visible_stage(o)
            if stage is not None:
                if not vision.parts_at(o['plan'],stage):continue
                if creation.ready(o):stage=len(o['plan']['stages'])
            passage=bool(o['plan']['destination'] and (stage is None or
                (creation.ready(o) and (not vision.barrier(w,o) or (view.landmark==index and view.arrived)))))
            active[o['id'],o.get('version',0),stage,passage]=index
        for key in self.items.keys()-active:
            buf,vao=self.items.pop(key)
            vao.release()
            buf.release()
        for key,index in active.items():
            o=w.creations[index]
            if key not in self.items:
                buf=self.ctx.buffer(geometry(o['plan'],w.seed,*key[2:]))
                vao=self.ctx.vertex_array(pr,[(buf,'3f 3f 3f 1f','vertex','normal','pigment','shine')])
                self.items[key]=buf,vao
            pr['factor'].value=scale(o)
            pr['pickIndex'].value=index+1 if picking else 0
            pr['anchor'].value=tuple(anchor(view,o))
            pr['progress'].value=vision.fraction(o)
            self.items[key][1].render(gl.TRIANGLES)
