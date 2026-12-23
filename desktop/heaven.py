"""Build the celestial precinct in milliscale units. Each face has one surface type."""
import math
from functools import lru_cache
import numpy as np

# material, relative albedo
STONE=(0,.82,.82,.75)
EDGE=(0,.985,.949,.825)
TILES=(1,.095,.265,.285)
JADE=(1,.106,.32,.32)
GILT=(2,.94,.638,.258)
LACQUER=(3,.47,.085,.05)
BEAM=(3,.215,.088,.046)
LIGHT=(4,1.,.67,.245)
CLIFF=(5,.26,.318,.348)
PINE=(6,.095,.269,.187)
PETAL=(6,1.,.61,.61)
TURF=(7,.27,.42,.274)
SILK=(8,.95,.42,.205)
FALL=(9,.60,.856,.95)
POOL=(10,.09,.61,.62)


class Mason:
    def __init__(self,detail):
        self.d=detail
        self.rng=np.random.default_rng(72)
        self.tris=[]
        self.mats=[]

    def q(self,a,b,c,d,m):
        self.tris.extend(((a,b,c),(a,c,d)))
        self.mats.extend((m,m))

    def block(self,x,y,z,w,d,h,m):
        p=[(x-w,y-d,z),(x+w,y-d,z),(x+w,y+d,z),(x-w,y+d,z)]
        r=[(a,b,z+h) for a,b,_ in p]
        self.q(*r,m)
        self.q(*reversed(p),m)
        for i in range(4):self.q(p[i-1],p[i],r[i],r[i-1],m)

    def stack(self,x,y,z,rings,m,n=8,rough=0):
        t=np.arange(n)*(math.tau/n)
        w=self.rng.uniform(1-rough,1+rough,n) if rough else np.ones(n)
        xy=np.stack((w*np.cos(t),w*np.sin(t)),axis=-1)
        prev=None
        for h,r in rings:
            p=[(x+dx*r,y+dy*r,z+h) for dx,dy in xy]
            if prev is not None:
                for i in range(n):self.q(prev[i-1],prev[i],p[i],p[i-1],m)
            prev=p

    def line(self,a,b,r,m,n=5):
        a,b=np.array(a),np.array(b)
        d=b-a
        s=np.linalg.norm(d)
        if s<1e-8:return
        d=d/s
        u=np.cross(d,[0,1,0] if abs(d[1])<.9 else [1,0,0])
        u/=np.linalg.norm(u)
        v=np.cross(d,u)
        t=np.arange(n)*math.tau/n
        rim=r*(np.cos(t)[:,None]*u+np.sin(t)[:,None]*v)
        p=a+rim
        q=b+rim
        for i in range(n):self.q(p[i-1],p[i],q[i],q[i-1],m)

    def roof(self,x,y,z,w,d,h,mat,ornate=False):
        # A curved hip roof. The extended ridges curl past the eave corners.
        steps=6 if self.d and ornate else 4 if self.d else 2
        width=18 if self.d and ornate else 10 if self.d else 6
        ridge=max(w-d*.87,w*.13)
        def point(side,u,t):
            a=w*(1-t)+ridge*t
            b=d*(1-t)
            dx,dy=((u*a,-b),(a,u*b),(-u*a,b),(-a,-u*b))[side]
            lift=h*(.64*t*t+.36*t+.37*abs(u)**4*(1-t)**2)
            return (x+dx,y+dy,z+lift)
        for side in range(4):
            for i in range(width):
                u,v=2*i/width-1,2*(i+1)/width-1
                for j in range(steps):
                    t,l=j/steps,(j+1)/steps
                    a,b=point(side,u,t),point(side,v,t)
                    c,e=point(side,v,l),point(side,u,l)
                    self.q(a,b,c,e,mat)
                    if i==width-1:
                        self.line(b,c,h*.035,GILT)
                a,b=point(side,u,0),point(side,v,0)
                low=lambda p:(p[0],p[1],p[2]-h*.10)
                self.q(a,low(a),low(b),b,BEAM)
                self.q(low(b),low(a),(x,y,z-h*.23),(x,y,z-h*.23),BEAM)
                if self.d:self.line(a,b,h*.019,GILT,4)
            a,b,c=point(side,1,0)
            p=(a+(a-x)*.046,b+(b-y)*.053,c+.147*h)
            self.line((a,b,c),p,h*.038,GILT)
            if self.d and ornate:
                self.stack(*p,[(0,.052*h),(.09*h,.043*h),(.18*h,0)],GILT,6)
                self.line((a,b,c),(a,b,c-.23*h),.009*h,GILT)
                self.stack(a,b,c-.23*h,[(-.1*h,.06*h),(0,.035*h),(.03*h,0)],GILT,6)
        self.block(x,y,z+h-.025*h,ridge*1.06,h*.052,h*.084,GILT)
        for sign in (-1,1):
            a=x+ridge*sign
            self.line((a,y,z+h),(a+sign*.15*h,y,z+1.16*h),h*.06,GILT)
            if self.d:self.line((a+.14*h*sign,y,z+1.15*h),(a+.15*h*sign,y,z+1.25*h),.042*h,GILT)

    def hall(self,x,y,z,w,d,h,tiers=1,bays=5,mat=TILES,ornate=False):
        self.block(x,y,z,w*.85,d*.86,h*.11,STONE)
        for k in range(tiers):
            height=h if k==0 else h*.74
            top=z+height
            # Recessed glowing windows behind a continuous colonnade.
            self.block(x,y,z+.09*h,w*.715,d*.638,height-.13*h,BEAM)
            self.block(x,y,top-.23*h,w*.82,d*.79,h*.13,LACQUER)
            self.block(x,y,top-.14*h,w*.865,d*.83,h*.048,GILT)
            self.block(x,y,top-.1*h,w*.9,d*.88,h*.12,BEAM)
            for s in (-1,1):
                for j in range(bays+1):
                    c=(2*j/bays-1)*w*.768
                    t=y+s*d*.78
                    rad=min(h*.051,w*.038)
                    self.block(x+c,t,z,rad,rad,height*.88,LACQUER)
                    if self.d:
                        self.block(x+c,t,z+.084*h,rad*1.52,rad*1.52,h*.073,STONE)
                        self.block(x+c,t,top-.274*h,rad*1.6,rad*1.53,h*.068,GILT)
                        self.block(x+c,t,top-.206*h,rad*2.5,rad*2.4,h*.069,TILES)
                    if j==bays:continue
                    xx=x+c+.768*w/bays
                    yy=y+s*.647*d
                    self.block(xx,yy,z+h*.236,.578*w/bays,.014*d,height*.445,LIGHT)
                    if self.d:
                        for post in (-1,0,1):
                            self.block(xx+post*.272*w/bays,yy+s*.016*d,z+h*.211,.021*w/bays,.017*d,height*.486,BEAM)
                        self.block(xx,yy+s*.017*d,z+.30*height,.605*w/bays,.012*d,.026*h,BEAM)
                        self.block(xx,yy+s*.017*d,z+.52*height,.605*w/bays,.012*d,.021*h,BEAM)
                for j in (-1,0,1):
                    self.block(x+s*w*.726,y+j*d*.412,z+h*.228,w*.013,d*.135,height*.397,LIGHT)
                    self.block(x+s*w*.758,y+(j+.5)*d*.412,z,w*.019,w*.019,height*.90,LACQUER)
                if self.d:
                    self.block(x,y+s*d*.894,top-.316*h,w*.135,.62,.198*h,TILES)
                    for j in (-1,0,1):self.block(x+j*w*.066,y+s*(d*.895+.7),top-.28*h,w*.012,.12,.095*h,GILT)
            if ornate and self.d:
                for sign in (-1,1):
                    for side in (-1,1):
                        a=x+sign*w*.827
                        b=y+side*d*.838
                        self.line((a,b,top),(a,b,top-.21*h),.012*h,GILT)
                        self.stack(a,b,top-.45*h,[(0,.055*h),(.04*h,.083*h),(.19*h,.083*h),(.24*h,.035*h)],LIGHT,9)
                        self.stack(a,b,top-.53*h,[(0,.017*h),(.095*h,.02*h)],LACQUER,5)
            last=k==tiers-1
            self.roof(x,y,top,w,d,h*(.85 if last else .46),mat,ornate)
            z=top+h*.225
            w*=.806
            d*=.81
        if tiers>=3 or ornate:
            self.stack(x,y,top+.86*h,[(0,.11*h),(.135*h,.072*h),(.29*h,.06*h),(.56*h,0)],GILT)

    def rail(self,a,b,height=5):
        x,y,z=a
        u,v,l=b
        count=max(2,round(math.dist(a,b)/(height*1.65)))
        for ratio in (.32,.86):
            h=ratio*height
            self.line((x,y,z+h),(u,v,l+h),.10*height,EDGE,4)
        if self.d:
            for i in range(count+1):
                xx=x+(u-x)*i/count
                yy=y+(v-y)*i/count
                zz=z+(l-z)*i/count
                self.block(xx,yy,zz,.12*height,.12*height,1.12*height,STONE)
                if i%3==0:self.block(xx,yy,zz+1.12*height,.168*height,.168*height,.22*height,GILT)

    def walk(self,a,b,w,rise,n):
        # Segment tops meet along a shared line, even where an arch bends.
        x,y,z=a
        u,v,k=b
        l=math.hypot(u-x,v-y)
        nx,ny=(y-v)/l,(u-x)/l
        def at(i,side,h):
            t=i/n
            return (x+(u-x)*t+side*w*nx,y+(v-y)*t+side*w*ny,z+(k-z)*t+rise*math.sin(t*math.pi)+h)
        for i in range(n):
            self.q(at(i,-1,0),at(i+1,-1,0),at(i+1,1,0),at(i,1,0),STONE)
            self.q(at(i,1,-4),at(i+1,1,-4),at(i+1,-1,-4),at(i,-1,-4),BEAM)
            for s in (-1,1):
                self.q(at(i,s,-4),at(i+1,s,-4),at(i+1,s,0),at(i,s,0),EDGE)
                self.line(at(i,s,5),at(i+1,s,5),.67,GILT,4)
                if self.d:self.line(at(i,s,0),at(i,s,6),.72,EDGE)
        for s in (-1,1):
            self.line(at(n,s,0),at(n,s,6),.72,EDGE)

    def flight(self,y,z,rise,run,w):
        steps=max(4,int(rise/.92)) if self.d else 4
        for i in range(steps):
            self.block(0,y+(i+.5)*run/steps,z-2,w,run/steps*.507,2+rise*(i+1)/steps,EDGE)
        for s in (-1,1):
            self.rail((s*w,y,z),(s*w,y+run,z+rise))
        if self.d:
            self.walk((0,y,z+.68),(0,y+run,z+rise+.68),w*.186,0,1)

    def mountain(self,x,y,z,r,h):
        # Stratified cliff spurs have different lengths and lean into the massif.
        rng=self.rng
        self.stack(x,y,z,[(-h*.86,0),(-h*.51,.71*r),(-h*.15,.92*r),(-4,r),(-.4,r*.9),(-.4,0)],CLIFF,23,.12)
        for i in range(39 if self.d else 15):
            a=i*2.39996
            u,v=math.cos(a),math.sin(a)
            f=r*rng.uniform(.71,.92)
            w=r*rng.uniform(.095,.26)
            length=h*rng.uniform(.29,.8)
            top=rng.uniform(-6.,1.4)
            m=(5,*(np.asarray(CLIFF[1:])*rng.uniform(.71,1.23)))
            self.stack(x+u*f,y+v*f,z+top,[(-length,.01*w),(-length*.76,.62*w),(-length*.54,.75*w),
                    (-length*.51,w),(-length*.16,.92*w),(-3,.84*w),(0,.57*w),(1,0)],m,7,.22)
            if i%3==0:
                self.stack(x+u*f,y+v*f,z+top,[(-3,.87*w),(0,.8*w),(2,0)],TURF,8,.25)
        self.stack(x,y,z,[(-5,r*.96),(0,r*.90),(0,0)],TURF,30,.055)

    def tree(self,x,y,z,h,pink=False):
        rng=self.rng
        a=rng.uniform(0,math.tau)
        ux,uy=math.cos(a),math.sin(a)
        self.line((x,y,z-1),(x+.15*h*ux,y+.15*h*uy,z+h*.85),h*.033,BEAM,5)
        for j in range(9 if self.d else 4):
            t=(j%4)*.146+.45
            r=(.46-.27*t)*h
            u,v=math.cos(a+j*2.4),math.sin(a+j*2.4)
            end=(x+h*.15*ux*t+u*r,y+h*.15*uy*t+v*r,z+h*t)
            self.line((x+.15*h*ux*t,y+.15*h*uy*t,z+h*(t-.16)),end,h*.02,BEAM,4)
            for k in range(6 if self.d else 1):
                c=np.array(PETAL[1:] if pink else PINE[1:])*rng.uniform(.64,1.13)
                w=h*(.213 if pink else .18)*rng.uniform(.47,1.15)
                self.stack(end[0]+rng.uniform(-.7,.7)*w,end[1]+rng.uniform(-.7,.7)*w,end[2]+rng.uniform(-.19,.35)*w,
                           [(-.42*w,0),(-.19*w,w),(.16*w,w*.97),(.36*w,w*.64),(.57*w,0)],(6,*c),6,.31)

    def water(self,x,y,z,w,l):
        for j in range(4 if self.d else 1):
            xx=x+w*(j-1.6)*.46 if self.d else x
            half=w*(.245 if self.d else .85)
            for i in range(12):
                def pt(t,u):
                    return (xx+u*half*(1+t*.39),y-19*t-3*math.sin(t*1.9),z-l*t)
                if i==0:
                    self.q((xx-half,y+max(22,w*6),z+3),(xx+half,y+max(22,w*6),z+3),pt(0,1),pt(0,-1),FALL)
                self.q(pt(i/12,-1),pt(i/12,1),pt((i+1)/12,1),pt((i+1)/12,-1),FALL)

    def banner(self,x,y,z,h):
        self.stack(x,y,z,[(0,1.05),(h,.52),(h+5,0)],GILT)
        self.block(x,y,z+h-1,4.5,.45,.74,GILT)
        for j in range(12):
            z1=z+h-1-j*h*.055
            z2=z1-h*.055
            self.q((x-3,y,z1),(x+3,y,z1),(x+3,y,z2),(x-3,y,z2),SILK)

    def island(self,style):
        """A private mountain retreat, an open waterside garden or a scripture tower."""
        self.rng=np.random.default_rng(89+style)
        self.mountain(0,0,-2,124,182)
        self.block(0,18,-5,61,44,8,STONE)
        self.block(0,18,3,62,45,1,EDGE)
        self.flight(-41,-1,5,14,19)
        jade=(JADE,(1,.25,.32,.45),(1,.41,.154,.081))[style]
        self.hall(0,22,4,(54,46,32)[style],30,(29,25,22)[style],(2,1,4)[style],5,jade,True)
        for side in (-1,1):
            self.rail((side*20,-27,4),(side*60,-27,4))
            self.rail((side*60,-27,4),(side*60,61,4))
            self.banner(side*27,-34,-2,25)
            for j in range(9 if self.d else 4):
                a=-1.+2.28*j/9
                self.tree(side*self.rng.uniform(84,103)*math.cos(a),99*math.sin(a),-3,
                          self.rng.uniform(23,48),j%3==style)
        self.walk((0,-41,0),(0,-99,0),10,1,6)
        self.block(0,-95,-5,22,11,5,STONE)
        self.block(38,-60,-2,22,22,.9,POOL)
        self.block(43,-95,-3,6,21,1.6,POOL)
        self.water(43,-118,-2,10,150)
        if style!=2:
            self.mountain(-148,-47,-5,42,98)
            self.walk((-43,-26,4),(-130,-44,-1),6,11,12)
            self.hall(-149,-47,-4,22,18,17,1,3,jade)
            self.tree(-162,-26,-6,30,True)
            self.water(-160,-88,-6,6,98)
        if style!=0:
            self.mountain(108,87,-5,57,128)
            self.walk((41,49,4),(97,81,-1),6,9,10)
            self.hall(114,92,-3,23,18,17,2,3,jade)
            self.tree(146,92,-6,40)

    def mesh(self):
        v=np.asarray(self.tris,'f')*.001
        # Continuous displacement keeps adjacent faces joined while breaking up
        # the vertical column silhouette and the edge of each turf shelf.
        m=np.asarray(self.mats,'f')
        rock=(m[:,0]==5)|(m[:,0]==7)
        x,y,z=v[rock].transpose(2,0,1)
        v[rock,:,0]+=.0027*np.cos(188*y+326*z)*np.sin(197*x+61*z)
        v[rock,:,1]+=.0034*np.cos(206*x+219*z)*np.sin(248*y-96*z)
        v[rock,:,2]+=.0028*np.cos(177*x+71*y)*np.sin(268*y)

        face=np.cross(v[:,1]-v[:,0],v[:,2]-v[:,0])
        length=np.linalg.norm(face,axis=1)
        valid=length>1.e-12
        data=np.empty((len(v),3,10),'f')
        data[:,:,:3]=v
        data[:,:,3:6]=(face/np.maximum(length,1e-12)[:,None])[:,None,:]
        data[:,:,6:9]=m[:,None,1:]
        data[:,:,9]=m[:,None,0]
        return data[valid].reshape(-1,10)


@lru_cache(6)
def model(detail,style=0):
    # Release builds store the two meshes once to avoid a one-second stall at ascension.
    import sys
    from pathlib import Path
    if getattr(sys,'frozen',False):
        with np.load(Path(sys._MEIPASS)/'heaven.npz',allow_pickle=False) as source:
            return source[('near' if detail else 'far')+str(style)]
    builder=Mason(detail)
    builder.island(style)
    return builder.mesh()

VERT="""#version 330
uniform vec3 anchor;
uniform mat4 vp;
uniform float time;
in vec3 vertex,normal,pigment;
in float shine;
out vec3 p,n,dye;
flat out int material;
void main(){
    p=vertex;
    n=normal;
    dye=pigment;
    material=int(shine);
    if(material==8){
        float y=clamp(((abs(vertex.x)>.052?.030:.036)-vertex.z)*55.,0.,1.);
        p.xy+=y*vec2(.004+.003*sin(4.*time+p.z*198.+p.x*15.),.005*sin(time*3.2+p.z*160.+p.x*180.));
    }
    if(material==9)p.x+=.001*max(0.,-.02-p.z)*sin(time*1.53+p.z*88.)*12.;
    gl_Position=vp*vec4(p+anchor,1.);
}
"""

FRAG="""#version 330
in vec3 p,n,dye;
flat in int material;
uniform int pickIndex;
uniform sampler2D stone,slates,timber,grass,stoneNormal;
uniform vec3 light,solarDir,eye,anchor;
uniform float sunshine,time;
out vec4 color;
void main(){
    if(pickIndex>0){color=vec4(-float(pickIndex),-8.,0.,1.);return;}
    vec3 N=normalize(gl_FrontFacing?n:-n);
    vec3 V=normalize(eye-anchor-p);
    vec3 c=dye;
    float tilt=abs(N.z);
    bool along=abs(N.x)>abs(N.y);
    float across=along?p.y:p.x;
    vec2 uv=vec2(across,p.z);
    vec3 glow=vec3(0.);
    float gleam=.0;
    float dusk=1.-smoothstep(.04,.45,abs(solarDir.z));
    if(material==0){
        vec2 t=tilt>.68?p.xy:uv;
        vec2 tiles=t*vec2(160.,230.);
        vec2 edge=abs(fract(tiles+.5)-.5);
        float seam=(1.-smoothstep(.01,.044,min(edge.x,edge.y)))*(1.-smoothstep(.12,.41,length(fwidth(tiles))));
        c*=.81+.37*texture(stone,t*32.).rgb-.19*seam;
        gleam=.1;
    }else if(material==1){
        float ridge=across*1100.;
        float stripe=(1.-smoothstep(.17,.69,fwidth(ridge)))*cos(ridge*6.283);
        c*=.68+1.12*texture(slates,uv*25.).rgb+.24*stripe;
        c+=.055*smoothstep(.15,.89,tilt);
        gleam=.47+.24*stripe;
    }else if(material==2){
        gleam=.88;
        glow=vec3(1.,.58,.16)*(.092+.21*(1.-sunshine));
    }else if(material==3){
        c*=.73+texture(timber,uv*55.).rgb*.73;
    }else if(material==4){
        float grid=abs(fract(across*1294.)-.5);
        float detail=(1.-smoothstep(.06,.12,grid))*(1.-smoothstep(.2,.68,fwidth(across*1294.)));
        glow=c*(.61+.96*(1.-sunshine))*(1.-.72*detail);
        c*=.16;
    }else if(material==5){
        vec2 t=uv*vec2(19.,8.)+p.xy*4.;
        vec3 rock=texture(stone,t).rgb;
        c*=.42+1.66*rock;
        float strata=.5+.5*sin(1100.*uv.x+18.*rock.x+sin(uv.y*70.));
        c*=.82+.24*strata;
        float moss=smoothstep(.30,.75,texture(grass,t*.62).g+.16*sin(127.*p.z));
        c=mix(c,c*vec3(.6,1.05,.69),moss);
        N=normalize(N+.52*(texture(stoneNormal,t).xyz*2.-1.));
        c=mix(c,c*vec3(.5,1.05,.68),.72*smoothstep(.3,.85,N.z));
    }else if(material==6||material==7){
        c*=.42+texture(grass,p.xy*72.+p.z*20.).rgb*1.6;
        if(material==6){
            float leaf=texture(grass,p.xz*84.+p.y*53.).r;
            c*=.52+.95*leaf;
            if(dye.r>.44)c+=vec3(.46,.29,.29)*smoothstep(.42,.72,leaf);
        }
    }else if(material==8){
        c=c*vec3(.95,.65,.40)*(.92+.35*cos(270.*p.z+3.*time+p.x*15.));
        glow=c*.24;
    }else if(material==9){
        float ripples=sin(10365.*p.x+cos(715.*p.z+time*12.))*.15+cos(8741.*p.x+91.*p.z+6.*time)*.13;
        if(p.z<-.085 && fract(sin(dot(floor(uv*4800.),vec2(42.4,19.3)))*123.4)<smoothstep(.085,.198,-p.z))discard;
        c=(c+ripples)*vec3(.88,.93,.94);
        glow=c*(.18+.12*sunshine);
    }else if(material==10){
        float wave=cos(2000.*p.y+sin(420.*p.x+time)*3.+time*3.);
        c+=.1*wave;
        gleam=.46;glow=vec3(.01,.12,.14);
    }
    float rim=pow(1.-max(0.,dot(N,V)),3.);
    float highlight=pow(max(0.,dot(normalize(V+light),N)),32.);
    float sun=max(0.,dot(N,light));
    vec3 lit=c*(vec3(.39,.49,.56)*(.70+.33*N.z)+vec3(1.,.883,.69)*sun);
    lit+=gleam*(highlight+.24*rim)*vec3(1.,.89,.58);
    vec3 tint=mix(vec3(.236,.374,.66),mix(vec3(1.),vec3(1.27,.74,.49),dusk),sunshine);
    color=vec4(lit*tint+glow,1.);
}
"""

def crane():
    """A long-necked crane. The primaries flex separately from the shoulder."""
    b=Mason(False)
    white=(0,.96,.965,1.)
    black=(0,.056,.072,.088)
    def spindle(x,z,length,r,m):
        prev=None
        for t,w in [(0,0),(.2,.71),(.55,1.),(.82,.86),(1,0)]:
            ring=[(x+length*t,r*w*math.sin(j*math.pi/4),z+r*w*math.cos(j*math.pi/4)) for j in range(8)]
            if prev is not None:
                for j in range(8):b.q(prev[j-1],prev[j],ring[j],ring[j-1],m)
            prev=ring
    spindle(-.297,.02,.461,.086,white)
    b.line([.11,0,.02],[.307,0,.061],.034,white,8)
    b.line([.296,0,.06],[.46,0,.087],.024,black,8)
    spindle(.412,.086,.141,.043,black)
    b.stack(.491,0,.114,[(0,.029),(.015,.023),(.02,0)],(0,.94,.12,.045),8)
    spindle(.524,.084,.178,.014,(0,.76,.48,.18))
    for sign in (-1,1):
        b.line([-.18,.025*sign,0],[-.606,.052*sign,-.041],.008,black,5)
        def pt(t,v):
            x=.112-.26*t*t+.067*math.sin(math.pi*t)-(.28-.143*t)*v
            return (x,sign*t*(.813+.18*v),.025+.032*math.sin(math.pi*v))
        for j in range(16):
            a,c=j/16,(j+1)/16
            b.q(pt(a,0),pt(c,0),pt(c,.73),pt(a,.73),(1,.91,.949,1.))
            b.q(pt(a,.66),pt(c,.66),pt(c-.012,1.13),pt(a+.012,1.16),(1,.094,.112,.13))
    out=np.empty((len(b.tris),3,7),'f')
    out[:,:,:3]=b.tris
    out[:,:,3:6]=np.array(b.mats)[:,None,1:]
    out[:,:,6]=np.array(b.mats)[:,None,0]
    return out.reshape(-1,7)


CRANE_V="""#version 330
uniform mat4 vp;
uniform float time,sunshine;
uniform vec3 perch,eye;
in vec3 vertex,pigment;
in float wing;
out vec3 plume;
void main(){
    float i=float(gl_InstanceID);
    float follower=ceil(i*.5);
    float r=.215+follower*.021*cos(i*3.141593);
    float t=time*.164+4.93-follower*.109;
    vec3 centre=perch+vec3(cos(t)*r,sin(t)*r,.124+.037*sin(t*2.2)+.012*sin(3.4*i+time*.69));
    float cycle=6.82*time+2.14*i;
    float wingbeat=.28+.72*smoothstep(-.19,.48,sin(time*.95+1.4*i));
    vec3 p=vertex;
    float u=abs(p.y);
    if(wing>.5){
        float beat=.16+.68*sin(cycle-u*.87)*wingbeat;
        float wrist=.76*sin(cycle-u*1.66)*wingbeat;
        vec2 part=min(u,.46)*vec2(cos(beat),sin(beat))+
             max(.0,u-.46)*vec2(cos(wrist),sin(wrist));
        p.y=sign(p.y)*part.x;
        p.z+=part.y;
    }
    p.z+=.036*sin(cycle-1.7);
    p.yz=mat2(.985,-.172,.172,.985)*p.yz;
    p.xy=mat2(-sin(t),cos(t),-cos(t),-sin(t))*p.xy;
    float scale=min(.008,.046*distance(centre,eye));
    gl_Position=vp*vec4(centre+scale*p,1.);
    plume=pigment*mix(vec3(.42,.58,.81),vec3(1.13,1.08,.99),sunshine);
}
"""
CRANE_F="""#version 330
in vec3 plume;
out vec4 color;
void main(){color=vec4(plume,1.);}
"""
