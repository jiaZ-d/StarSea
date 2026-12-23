"""Local daylight, sun visibility, depth-aware contact shading and aerial perspective."""
import numpy as np
import moderngl as gl
import shaders

SUN=np.array([-.67,-.32,.67])
SUN/=np.linalg.norm(SUN)
RIGHT=np.cross([0.,0.,1.],SUN)
RIGHT/=np.linalg.norm(RIGHT)
UP=np.cross(SUN,RIGHT)
SIZE=2048

def daylight(zoom,full=.18):
    t=max(0.,min(1.,(.64-zoom)/(.64-full)))
    return t*t*(3-2*t)


def sun_matrix(center,span,light=SUN):
    # Snap the light plane to full texels, so that a stationary forest does not
    # shimmer when the player moves. The depth range includes tall landmarks.
    m=np.eye(4)
    right=np.cross([0.,0.,1.],light)
    right/=np.linalg.norm(right)
    m[:3,:3]=np.array([right/span,np.cross(light,right)/span,-light/2.5])
    m[:3,3]=-m[:3,:3]@center
    m[:2,3]=np.rint(m[:2,3]*SIZE/2)*2/SIZE
    return m


FINISH="""#version 330
in vec2 v;
out vec4 color;
uniform sampler2D scene,depthMap;
uniform sampler2DShadow sunMap;
uniform mat4 inv,toSun;
uniform vec3 light,skyTint;
uniform vec3 eye;
uniform float day,span,sea,cloud,drops,flash;
uniform vec2 pixel;
float luma(vec3 c){return dot(c,vec3(.25,.64,.11));}
vec3 resolve(vec2 uv){
 vec3 c=texture(scene,uv).rgb;
 vec3 l=texture(scene,uv-vec2(pixel.x,0)).rgb,r=texture(scene,uv+vec2(pixel.x,0)).rgb;
 vec3 b=texture(scene,uv-vec2(0,pixel.y)).rgb,t=texture(scene,uv+vec2(0,pixel.y)).rgb;
 vec3 avg=(l+r+b+t)*.25;
 float edge=abs(luma(avg-c));
 return mix(c,avg,.58*smoothstep(.043,.27,edge));
}
vec3 unproject(vec2 uv,float z){
 vec4 h=inv*vec4(uv*2.-1.,z*2.-1.,1.);
 return h.xyz/h.w;
}
float sunlight(vec3 p,vec3 n){
 vec3 s=(toSun*vec4(p,1.)).xyz*.5+.5;
 float weight=1.-smoothstep(.35,.495,max(abs(s.x-.5),abs(s.y-.5)));
 if(weight<.001)return 1.;
 float ndl=abs(dot(n,light));
 float bias=(.75+1.8*(1.-ndl))*2.*span/2048.;
 s.z-=bias/5.;
 vec2 d=vec2(.74,.31)/2048.;
 float a=texture(sunMap,s+vec3(d,0))+texture(sunMap,s-vec3(d,0));
 d=vec2(-d.y,d.x);
 a+=texture(sunMap,s+vec3(d,0))+texture(sunMap,s-vec3(d,0));
 return mix(1.,a*.25,weight);
}
float contact(vec3 p,vec3 n,vec2 uv,float d){
 float occ=0.;
 vec2 dir=vec2(.68,.73);
 for(int i=0;i<8;i++){
    float r=2.+float(i*i)*.52;
    vec2 q=uv+dir*pixel*r;
    vec3 ray=unproject(q,texture(depthMap,q).x)-p;
    float dist=length(ray);
    occ+=max(0.,dot(n,ray)/max(.000001,dist)-.14)*(1.-smoothstep(.0003,.003+d*.02,dist));
    dir=mat2(-.737,.676,-.676,-.737)*dir;
 }
 return clamp(1.-occ*.134,.57,1.);
}
uniform sampler3D vapour;
uniform vec3 precinct;
uniform float courtMix,elapsed,solarHeight;
float haze(vec3 p){
    vec3 q=p*vec3(1.19,1.38,2.48)+vec3(elapsed*-.013,elapsed*.006,elapsed*.002);
    float large=texture(vapour,q).r;
    float fine=texture(vapour,q*3.41+vec3(0.,0.,elapsed*.013)).r;
    return large*.72+fine*.28;
}
vec3 heavenlyAir(vec3 rgb,vec3 ray,float dist,vec2 uv){
    vec3 at=eye-precinct;
    float dawn=1.-smoothstep(.03,.46,abs(solarHeight));
    float daySun=smoothstep(-.19,.19,solarHeight);
    float glint=pow(max(.0,dot(ray,light)),3.);
    float valley=1.-smoothstep(-.14,.31,ray.z);
    vec3 horizon=mix(vec3(.78,.89,.953),vec3(1.,.816,.697),dawn+.16*glint);
    vec3 dusk=mix(vec3(.061,.105,.207),vec3(.238,.343,.469),valley);
    vec3 mist=mix(dusk,horizon,daySun);
    // A high, luminous sea of cloud. Stop at the opaque scene, including
    // the undersides of the eaves and openings between the railings.
    float maxT=min(dist,2.55);
    float dy=ray.z+(abs(ray.z)<.0001?.0002:0.);
    float a=(-.245-at.z)/dy,b=(.124-at.z)/dy;
    float lo=max(0.,min(a,b)),hi=min(maxT,max(a,b));
    float width=max(.0,hi-lo);
    float jitter=fract(52.982*fract(dot(gl_FragCoord.xy,vec2(.06711056,.00583715))));
    vec3 clouds=vec3(0.);
    float transmit=1.;
    if(width>.001){
        const int slices=24;
        float stride=width/float(slices);
        for(int k=0;k<slices;k++){
            float along=lo+stride*(float(k)+.39+.22*jitter);
            vec3 p=at+ray*along;
            float r=length(p.xy);
            float bank=smoothstep(.18,.53,r);
            float v=haze(p);
            float altitude=p.z+.067-.041*bank;
            float field=v-.25-max(altitude*4.76,-altitude*2.9)+bank*.065;
            float wisp=max(.0,v-.51-abs(p.z-.009)*1.93);
            float rho=(max(.0,field)*32.+wisp*13.)*(1.-smoothstep(.13,.43,r));
            if(rho<=.01)continue;
            float alpha=1.-exp(-stride*rho*smoothstep(0.,.06,along));
            float bright=clamp(.59+altitude*5.8+1.7*(v-texture(vapour,(p+light*.034)*vec3(1.19,1.38,2.48)+vec3(-.013,.006,.002)*elapsed).r),.0,1.);
            vec3 shade=mix(vec3(.293,.495,.66),vec3(.981,.98,1.),bright);
            shade=mix(shade,vec3(1.09,.778,.64),bright*min(.82,dawn*.76+.105+glint*.43));
            shade=mix(vec3(.053,.118,.198)+bright*vec3(.203,.287,.359),shade,daySun);
            clouds+=transmit*alpha*shade;
            transmit*=1.-alpha;
            if(transmit<.014)break;
        }
    }
    float deep=smoothstep(.97,2.34,dist)*valley;
    mist+=vec3(.105,.049,.012)*daySun*valley;
    float path=dot(ray,light);
    mist+=vec3(.12,.105,.068)*daySun*max(.0,path);
    float film=smoothstep(.04,1.55,dist)*.15;
    vec3 farSky=mix(rgb,mist,clamp(.07*deep+.4*film,0.,.96));
    vec3 result=clouds+farSky*transmit;
    // A small diffusion kernel for gold trim, lit windows, and highlights.
    vec3 bloom=vec3(0.);
    vec2 arm=vec2(1.,0.);
    for(int i=1;i<=12;i++){
        vec3 tap=texture(scene,uv+pixel*arm*(1.+float(i)*.82)).rgb;
        bloom+=max(vec3(0.),tap-.69);
        arm=mat2(-.737,.676,-.676,-.737)*arm;
    }
    result+=bloom*(.061-.029*daySun)*transmit;
    return mix(rgb,result,courtMix);
}
void main(){
 vec2 uv=v*.5+.5;
 float z=texture(depthMap,uv).x;
 vec3 c=resolve(uv);
 vec3 p=unproject(uv,z);
 vec3 f=cross(dFdx(p),dFdy(p));
 vec3 n=f*inversesqrt(max(dot(f,f),1e-30));
 if(z<.999999){
    float dist=length(p-eye);
    vec3 ray=(p-eye)/max(dist,.000001);
    float lit=mix(sunlight(p,n),.76,cloud*.78);
    float ambient=dist<1.5?contact(p,n,uv,dist):1.;
    // Cool indirect light survives in open shade. Retain detail in sunlit snow.
    vec3 base=c*mix(vec3(.52,.63,.76),vec3(1.064,1.024,.94),lit)*ambient;
    base=mix(vec3(luma(base)),base,.88);
    base=base*(1.05-.11*smoothstep(.65,1.2,base));
    // Air density falls with height. Valleys carry more haze than the summits.
    float altitude=max(0.,.5*(p.z+eye.z)-sea);
    float air=.32+.74*exp(-altitude*5.);
    float glow=pow(max(0.,dot(ray,light)),4.);
    vec3 mist=mix(vec3(.63,.725,.804),vec3(.93,.857,.72),glow);
    mist=mix(mist,vec3(.465,.54,.59),cloud*.72);
    mist*=skyTint;
    base*=mix(vec3(1.),vec3(.65,.71,.78),cloud);
    float optical=max(0.,dist-.046)*air*(1.+drops*1.9);
    vec3 transmit=exp(-vec3(.91,1.05,1.23)*optical);
    c=mix(c,mix(mist,base,transmit),day);
 }
 if(courtMix>.001)c=heavenlyAir(c,normalize(p-eye),length(p-eye),uv);
 c+=vec3(.19,.22,.29)*flash;
 color=vec4(c*(1.-day*.052*dot(v,v)),1.);
}
"""


def cloud_volume():
    """A seamless 3D density field, shared across all viewing directions."""
    rng=np.random.default_rng(86)
    n=96
    field=np.zeros((n,n,n),'f')
    for size,weight in [(5,.57),(10,.32),(20,.20),(40,.122),(80,.066)]:
        grid=rng.random((size,size,size),dtype=np.float32)-.5
        pos=np.arange(n,dtype='f')*size/n
        i=pos.astype(int)
        u=pos-i
        u=(u*u*(3.-2.*u)).astype('f')
        for axis in range(3):
            blend=u.reshape(tuple(n if j==axis else 1 for j in range(3)))
            grid=grid.take(i,axis=axis)*(1-blend)+grid.take((i+1)%size,axis=axis)*blend
        field+=grid*weight
    return np.clip(128+field*342,0,255).astype('u1')

class Air:
    def __init__(self,ctx):
        self.ctx=ctx
        self.target=None
        self.vapour=ctx.texture3d((96,96,96),1,cloud_volume().tobytes())
        self.depth=ctx.depth_texture((SIZE,SIZE))
        self.depth.repeat_x=self.depth.repeat_y=False
        self.depth.compare_func='<='
        self.sun=ctx.framebuffer(depth_attachment=self.depth)
        self.program=ctx.program(vertex_shader=shaders.SKY_V,fragment_shader=FINISH)
        self.quad=ctx.vertex_array(self.program,[])
        for i,key in enumerate(('scene','depthMap','sunMap')):
            self.program[key].value=i

    def resize(self,size):
        if self.target is not None:
            if self.target.size==size:return self.target
            self.target.release()
            self.rgb.release()
            self.z.release()
        self.rgb=self.ctx.texture(size,4,dtype='f2')
        self.z=self.ctx.depth_texture(size)
        self.z.compare_func=''
        self.z.filter=(gl.NEAREST,gl.NEAREST)
        for tex in (self.rgb,self.z):tex.repeat_x=tex.repeat_y=False
        self.target=self.ctx.framebuffer([self.rgb],self.z)
        return self.target

    def finish(self,fb,view,day):
        fb.use()
        self.ctx.viewport=(0,0,*self.target.size)
        self.ctx.enable_only(0)
        for i,tex in enumerate((self.rgb,self.z,self.depth)):tex.use(i)
        p=self.program
        p['inv'].write(view.inverse.T.astype('f').tobytes())
        p['toSun'].write(self.matrix.T.astype('f').tobytes())
        p['span'].value=self.span
        self.vapour.use(3)
        p['vapour'].value=3
        p['elapsed'].value=view.clock_time
        air=view.court_mix
        p['solarHeight'].value=view.high_sun[2]
        centre=view.court_centre
        p['precinct'].value=tuple(centre) if centre is not None else (0.,0.,0.)
        p['courtMix'].value=air
        p['day'].value=day
        p['light'].value=tuple(view.high_sun if air>.5 else view.light)
        radiance=view.sunshine+(1-view.sunshine)*air
        p['skyTint'].value=tuple(np.array([.11,.18,.30])*(1.-radiance)+radiance)
        p['flash'].value=view.storm.flash*(1-air)
        p['cloud'].value=view.weather.cloud*(1-air)
        p['drops'].value=(view.weather.rain+view.weather.snow)*(1-air)
        p['sea'].value=view.current_sea
        p['eye'].value=tuple(view.eye)
        p['pixel'].value=tuple(1./n for n in self.target.size)
        self.quad.render(vertices=3)

DROP_V="""#version 330
uniform mat4 vp;
uniform vec3 eye;
uniform vec2 drift,wind;
uniform float time,rain,snow,day;
uniform vec2 pixel;
out float opacity;
out vec2 dropUV;
out float frozen;
void main(){
    int k=gl_VertexID%6;
    vec2 uv=vec2(k==1||k==2||k==4?1.:-1.,k==2||k==4||k==5?1.:-1.);
    float id=float(gl_InstanceID);
    vec3 h=fract((id+17.)*vec3(.1031,.11369,.13787));
    h+=dot(h,h.yzx+33.33);
    vec3 rnd=fract((h.xxy+h.yzz)*h.zyx);
    float s=step(rain,(rain+snow)*fract(id*.75488));
    frozen=s;
    vec3 offset=vec3(drift,-time*(.058+.048*rnd.y)*mix(1.,.22,s));
    offset.xy+=s*.003*vec2(sin(time*1.5+id),cos(time*1.16+id));
    vec3 pos=eye+mod(rnd*.18+offset-eye+.09,.18)-.09;
    vec3 trail=vec3(wind*.34,-1.)*uv.y*.0029*(.64+.52*rnd.z)*(1.-s);
    vec4 p=vp*vec4(pos+trail,1.);
    p.xy+=pixel*vec2(uv.x*(1.6+1.9*s),uv.y*3.*s)*p.w;
    gl_Position=p;
    dropUV=uv;
    float d=distance(eye,pos);
    opacity=(.48+.2*s)*smoothstep(.005,.018,d)*(1.-smoothstep(.054,.09,d))*day;
}
"""
DROP_F="""#version 330
in float opacity,frozen;
in vec2 dropUV;
out vec4 color;
void main(){
 float alpha=mix((1.-abs(dropUV.x))*(1.-.78*abs(dropUV.y)),1.-smoothstep(.2,1.,length(dropUV)),frozen);
 color=vec4(.82+.17*frozen,.88+.1*frozen,.98,opacity*alpha);
}
"""
BOLT_V="""#version 330
uniform mat4 vp;
in vec3 pos;
in float intensity;
out float brightness;
void main(){gl_Position=vp*vec4(pos,1.);brightness=intensity;}
"""
BOLT_F="""#version 330
in float brightness;
uniform float flash;
out vec4 color;
void main(){color=vec4(vec3(.79,.86,1.)*brightness*flash*2.,1);}
"""


class Storm:
    def __init__(self,ctx):
        self.ctx=ctx
        self.sound=True
        self.drops=ctx.program(vertex_shader=DROP_V,fragment_shader=DROP_F)
        self.rain=ctx.vertex_array(self.drops,[])
        self.program=ctx.program(vertex_shader=BOLT_V,fragment_shader=BOLT_F)
        self.buffer=ctx.buffer(reserve=32768,dynamic=True)
        self.arc=ctx.vertex_array(self.program,[(self.buffer,'3f 1f','pos','intensity')])
        self.world=None
        self.shift=np.zeros(2)
        self.flash=0.
        self.pending=None

    def advance(self,view,dt,clock,local,day):
        from PySide6.QtCore import Qt
        import weather
        w=view.game.world
        if self.world is not w:
            self.world=w
            self.shift[:]=0.
            self.when=-100.
            self.pending=None
            self.last=-1
        self.shift+=np.array(local.wind)*dt*.028
        if self.pending and clock>=self.pending[0]:
            if day>.1 and self.sound and not view.window().testAttribute(Qt.WA_DontShowOnScreen):
                weather.play(self.pending[1])
            self.pending=None
        # World step determines whether a discharge exists. Never retrigger
        # on a second render or during a pause. Rate-limit flashes at high speed.
        if self.last!=w.steps:
            self.last=w.steps
            seed=(int(w.seed)*7919+w.steps*2654435761)&0xffffffff
            import firmament, palace
            trial=None
            if day>.15 and firmament.enabled(w):
                for i,s in enumerate(w.dao['sects']):
                    if s.get('trial_step')==w.steps:
                        at=palace.anchor(view,i)
                        if at is not None and np.linalg.norm(at-view.eye)<1.7:
                            trial=at+[0,0,.052]
                            break
            if (not w.paused and day>.15 and clock-self.when>6. and
                    (trial is not None or (local.storm>.1 and (seed%991)/991.<.16*local.storm))):
                rng=np.random.default_rng(seed)
                direction=rng.uniform(0.,np.pi*2)
                at=view.eye[:2]+np.array([np.cos(direction),np.sin(direction)])*rng.uniform(.34,.89)
                xy=np.clip(at,-w.radius+.025,w.radius-.025)
                end=trial if trial is not None else np.array([*xy,view.elevation(*xy)])
                start=end+[rng.uniform(-.16,.16),rng.uniform(-.1,.1),.61]
                points=weather.bolt(start,end,seed)
                self.buffer.write(points.tobytes())
                self.count=len(points)
                self.when=clock
                self.pending=(clock+.65+np.linalg.norm(view.eye-end)*1.65,seed)
        self.flash=day*max(0.,1.-(clock-self.when)/.48)**2

    def draw(self,view,vp,local,clock,day,fb):
        if day<=.01 or (self.flash<=0. and local.rain+local.snow<.001):return
        ctx=self.ctx
        ctx.enable_only(gl.DEPTH_TEST|gl.BLEND)
        fb.depth_mask=False
        if self.flash>0.:
            ctx.blend_func=gl.ONE,gl.ONE
            self.program['vp'].write(vp.T.astype('f').tobytes())
            self.program['flash'].value=self.flash
            self.arc.render(mode=gl.LINES,vertices=self.count)
        ctx.blend_func=gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA
        p=self.drops
        p['vp'].write(vp.T.astype('f').tobytes())
        for k,v in dict(wind=local.wind,drift=tuple(self.shift),time=clock,eye=tuple(view.eye),
                    rain=local.rain,snow=local.snow,day=day,pixel=tuple(1./n for n in fb.size)).items():
            p[k].value=v
        self.rain.render(vertices=6,instances=int(24700*(local.rain+local.snow)))
        fb.depth_mask=True
        ctx.enable_only(0)
