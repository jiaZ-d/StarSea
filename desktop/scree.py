"""Reusable local rocks. Meshes are the three decimated Poly Haven scans in the Blender project."""
import numpy as np
from shaders import COMMON
from simulation import UNIT

VERT=COMMON+"""
in vec3 rock;
in vec4 site;
out vec3 pos;
void main(){
 vec2 xy=site.xy;
 vec4 state=sampleWorld(xy*(.5/radius)+.5);
 float z=state.x+relief(xy,state.x);
 if(z<sea-.001||nearHouse(xy,1.48)>.08){gl_Position=vec4(2,2,2,1);return;}
 float fade=1.-smoothstep(.16,.30,distance(eye,vec3(xy,z)));
 float a=site.w*6.283;
 mat2 rot=mat2(cos(a),sin(a),-sin(a),cos(a));
 vec3 p=rock;
 p.xz=rot*p.xz;
 p.xy=rot*(p.xy*vec2(.77,1.25));
 p.z=p.z*(.5+.44*site.w)-.055;
 pos=vec3(xy,z)+p*site.z*fade;
 gl_Position=vp*vec4(pos,1.);
}
"""
FRAG=COMMON+"""
in vec3 pos;
out vec4 color;
uniform sampler2D stone,stoneNormal;
void main(){
 vec3 n=normalize(cross(dFdx(pos),dFdy(pos)));
 vec3 w=n*n;
 vec3 m=texture(stone,pos.xy*98.).rgb*w.z+texture(stone,pos.yz*98.).rgb*w.x+texture(stone,pos.xz*98.).rgb*w.y;
 vec3 grain=texture(stoneNormal,(pos.xy+pos.z*vec2(.33,.77))*139.).rgb-.5;
 float sun=max(dot(light,normalize(n+grain*.58)),0.);
 float snow=smoothstep(.62,.97,n.z)*(1.-smoothstep(-3.,3.,heat));
 vec3 c=mix(m*vec3(.84,.89,.94),vec3(.88,.91,.96),snow);
 color=vec4(c*illumination()*(vec3(.43,.49,.56)+vec3(.75,.69,.57)*sun)*(1.-shower*.27),1.);
}
"""


def sites(w,xy,sea):
    # Jitter on an absolute lattice. New frontier tiles don't move old rocks.
    axis=np.arange(-55,56)
    u,v=np.rint(np.asarray(xy)*180).astype(int)
    x,y=np.meshgrid(axis+u,axis+v)
    h=((x*374761393+y*668265263+w.seed)&0xffffffff)
    h=((h^(h>>13))*1274126177)&0xffffffff
    h=h^(h>>16)
    x=(x+(h&255)/256.)/180
    y=(y+((h>>8)&255)/256.)/180
    ix,iy=[np.clip(np.rint(k*UNIT).astype(int)+w.size//2,0,w.size-1) for k in (x,y)]
    height=w.height[iy,ix]-sea
    alpine=np.clip((height-.056)*10.,0.,1.)
    bank=np.clip(1.-height*97.,0.,1.)
    outcrop=(.5+.5*np.sin(92*x+34*y)*np.sin(49*y-117*x))**2
    chance=(.024+outcrop*(.47*alpine+.33*bank))*(1.-w.people[iy,ix])
    ok=(height>-.001)&(np.maximum(abs(x),abs(y))<w.radius)&(((h>>16)&255)/256.<chance)
    scale=(.00075+.008*alpine+.0029*bank+.0013*outcrop)*(.12+((h>>24)/256.)**1.6)
    return np.column_stack([x[ok],y[ok],scale[ok],(h[ok]%151)/151.]).astype('f')


class Stones:
    def __init__(self,ctx,program,path):
        self.buffer=ctx.buffer(reserve=111*111*16,dynamic=True)
        with np.load(path,allow_pickle=False) as scans:
            self.meshes=[ctx.vertex_array(program,[(ctx.buffer(scans[k]),'3f','rock'),
                          (self.buffer,'4f /i','site')]) for k in sorted(scans)]
        self.key=None

    def draw(self,view):
        w=view.game.world
        key=w,w.steps,*np.rint(view.eye[:2]*180)
        if key!=self.key:
            self.key=key
            self.rows=sites(w,view.eye[:2],view.current_sea)
        for i,mesh in enumerate(self.meshes):
            rows=self.rows[i::len(self.meshes)]
            if len(rows):
                self.buffer.orphan()
                self.buffer.write(rows.tobytes())
                mesh.render(instances=len(rows))
