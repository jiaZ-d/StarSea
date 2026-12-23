# World coordinates in the local square [-1,1]². Z points toward the zenith.
COMMON = """#version 330
uniform mat4 vp;
uniform vec3 eye;
uniform float time,sea,phase,heat,power,culture,forest,town,radius;
uniform int law;
uniform sampler2D before,after;
vec2 fieldUV(vec2 uv){return uv+(vec2(.5)-uv)/float(textureSize(after,0).x);}
vec4 sampleWorld(vec2 uv){uv=fieldUV(uv);return mix(texture(before,uv),texture(after,uv),phase);}
// All tree meshes use a nominal height of .054. The common factor
// makes a mature lowland tree about as tall as a house (.015-.020).
// Use this exact scale for foliage, trunks, clearance and ground shadows.
uniform float canopyFocal,day,cloud,shower;
uniform vec2 wind,drift;
uniform bool walking;
uniform mat4 cameraVP;
float treeScale(vec2 root,vec4 state,vec4 zone_,float r,float stature){
 // Local cover controls how many trees take root. A sparse stand can
 // still contain adult trees, so it does not collapse to dots at the edge.
 float growth=forest*smoothstep(.084+r*.235,.237+r*.29,state.b)*(1.-smoothstep(.09,.52,state.a));
 growth*=(1.-.95*clamp(zone_.r,0.,1.))*(1.-.7*clamp(zone_.g,0.,1.));
 float elevation=state.x-sea;
 float exposure=smoothstep(.05,.15,elevation);
 float timberline=1.-smoothstep(.115,.19,elevation);
 float scale=growth*(.76+.34*fract(r*13.7))*stature*mix(.38,.21,exposure)*timberline;
 if(scale<.05)return 0.;
 scale=min(.50,scale);
 // Perspective can turn a foreground crown into a wall in front of a
 // mountain. Bound the projected size smoothly, using one depth per
 // trunk for the entire mesh and its shadow. Distant trees are unchanged.
 if(walking)return scale;
 float depth=(cameraVP*vec4(root,state.x,1.)).w;
 float cap=max(.035,2.75*depth/canopyFocal);
 float start=.65*cap;
 if(scale<=start)return scale;
 float extra=scale-start;
 return start+extra*(cap-start)/(extra+cap-start);
}
float hash(vec2 a){return fract(sin(dot(a,vec2(127.1,311.7)))*43758.5);}
// Ground detail: fine ripples everywhere plus, on high ground, ridged crests
// and gullies. Both wavelengths stay long enough for the rendered mesh to
// follow, so animals and shadows reading the analytic height still meet it.
uniform sampler2D crags;
float strata(float x,float y){
 vec2 p=vec2(x,y),t=fract(p);
 return textureLod(crags,(floor(p)+t*t*(3.-2.*t)+.5)/512.,0.).r;
}
float relief(vec2 xy,float h){
 float x=xy.x,y=xy.y;
 float high=smoothstep(.055,.225,h-sea);
 float ripple=.0023*smoothstep(.012,.102,h-sea)*sin(x*75.+y*40.)*cos(y*60.);
 if(high<=0.)return ripple;
 float u=x+.045*sin(y*12.+x*5.)+.009*sin(x*32.-y*21.);
 float v=y+.035*sin(x*14.-y*9.)+.008*cos(y*39.+x*17.);
 float crest=1.-abs(strata(7.*u+3.*v,7.*v-3.*u));
 float spur=1.-abs(strata(13.*u-11.*v+crest*.85,13.*v+11.*u));
 float ribs=1.-abs(strata(34.*u+9.*v,34.*v-9.*u+spur*.67));
 float cut=strata(47.*u-52.*v,47.*v+52.*u);
 return ripple+high*(.047*(crest*crest-.44)+(.013+.014*crest)*(spur*spur-.46)
                 +.009*(ribs*ribs-.46)+.0037*cut);
}
// The ground as the displacement pushes it, before built parcels level it.
float crust(vec2 p){
 float h=sampleWorld(p*(.5/radius)+.5).x;
 return h+relief(p,h);
}
// One texel of `plots` describes a two-cell building parcel: built flag,
// levelled floor and horizontal offsets. Everything that meets the ground reads it, so
// the terrain, trees, lanes and houses agree on where a home stands.
uniform sampler2D plots;
uniform float po;
vec4 parcel(ivec2 q){
 ivec2 n=textureSize(plots,0);
 if(any(lessThan(q,ivec2(0)))||any(greaterThanEqual(q,n)))return vec4(0.);
 return texelFetch(plots,q,0);
}
// Weight of the built parcels around a point and their weighted floors. The
// distance runs in cells from each parcel centre.
vec2 terraces(vec2 xy,float core,float reach){
 vec2 q=xy*36.+po;
 vec2 c=floor(q);
 vec2 o=q-(c+.5);
 vec2 s=step(0.,o)*2.-1.;
 vec2 sum=vec2(0.);
 for(int a=0;a<2;a++)for(int b=0;b<2;b++){
  vec2 e=vec2(float(a),float(b))*s;
  vec4 p=parcel(ivec2(c+e));
  vec2 gap=abs(o-e-p.zw);
  float dist=mix(max(gap.x,gap.y),length(gap),.33);
  sum+=p.xy*(1.-smoothstep(core,reach,dist));
 }
 return sum;
}
// A built parcel is level at its own floor and eases back to the natural
// slope within 1.2 cells, so homes sit on terraces instead of podiums.
float graded(vec2 xy,float h){
 vec2 t=terraces(xy,.40,.60);
 return mix(h,t.y/max(t.x,1e-5),clamp(t.x,0.,1.));
}
// The surface that is drawn: the crust, level on built parcels, never under the sea.
float floorAt(vec2 p){return max(sea,graded(p,crust(p)));}
// Height and slope of that surface at a point, read across a stance of half-width e.
vec3 footing(vec2 p,float e){
 float h=floorAt(p);
 return vec3(h,(floorAt(p+vec2(e,0.))-h)/e,(floorAt(p+vec2(0.,e))-h)/e);
}
// Turn a posed body so that its up follows ground of gradient g. An animal on
// a slope stands in the tangent plane there. Kept upright, it could only meet
// the ground by sinking to the lowest point around it, and on a mountainside
// that buries most of a body .008 tall.
vec3 tilt(vec3 v,vec2 g){
 float s=length(g);
 if(s<1e-4)return v;
 vec3 a=vec3(g.y,-g.x,0.)/s;
 float c=inversesqrt(1.+s*s);
 return v*c+cross(a,v)*(s*c)+a*dot(a,v)*(1.-c);
}
float nearHouse(vec2 xy,float cells){return clamp(terraces(xy,cells*.5-.25,cells*.5).x,0.,1.);}
// Worn lanes run only along edges that two built parcels share.
float lanes(vec2 xy){
 vec2 q=xy*36.+po;
 ivec2 c=ivec2(floor(q));
 vec2 f=fract(q);
 float p=parcel(c).x;
 float v=parcel(c+ivec2(f.x<.5?-1:1,0)).x;
 float u=parcel(c+ivec2(0,f.y<.5?-1:1)).x;
 vec2 d=.5-abs(f-.5);
 float w=.03+(hash(vec2(c))-0.5)*.012;
 float lane=max(p*v*(1.-smoothstep(w*.24,w,d.x)),p*u*(1.-smoothstep(w*.24,w,d.y)));
 return lane*(1.-smoothstep(.02,.07,max(fwidth(d.x),fwidth(d.y))));
}
uniform vec3 light,solarDir,lunarDir;
uniform float sunshine;
vec3 illumination(){
 float edge=1.-smoothstep(.02,.38,abs(solarDir.z));
 return mix(vec3(.235,.34,.535),mix(vec3(1.),vec3(1.18,.69,.43),edge),sunshine);
}
uniform sampler2D daylight;
vec3 skyLight(vec3 d){
 // Align the sun in the Kloofendal panorama with the world light.
 vec2 t=vec2(atan(d.y,d.x)*.15915494+1.03,asin(clamp(d.z,-1.,1.))*.31830989+.5);
 t.y=max(.508,t.y);
 t.x+=(-2.696-atan(solarDir.y,solarDir.x))*.15915494+.009*sin(time*.045)+.012*wind.x;
 vec3 sky=textureLod(daylight,t,.12).rgb;
 float glow=pow(max(0.,dot(light,d)),7.);
 vec3 horizon=mix(vec3(.666,.755,.826),vec3(.94,.87,.78),glow);
 vec3 clear=mix(horizon,sky*vec3(1.17,1.27,1.32)+.035,smoothstep(-.04,.235,d.z));
 vec2 uv=d.xy/max(.075,d.z+.08)*2.5-drift*1.5;
 float clouds=.53*strata(uv.x,uv.y)+.29*strata(uv.x*2.4,uv.y*2.4)+.18*strata(uv.x*5.1,uv.y*5.1);
 vec3 grey=mix(vec3(.51,.58,.63),vec3(.235,.295,.355)+.14*clouds+.16*(sky.r-.5),smoothstep(0.,.5,d.z));
 vec3 skyDay=mix(clear,grey,cloud*.90);
 float sunset=(1.-smoothstep(.0,.34,abs(solarDir.z)))*(1.-smoothstep(.0,.74,d.z));
 vec3 hueDusk=mix(vec3(.41,.245,.382),vec3(1.22,.53,.205),pow(max(.0,dot(d,solarDir)),2.4));
 return mix(mix(vec3(.08,.14,.222),vec3(.006,.015,.054),smoothstep(.0,.49,d.z)),skyDay,sunshine)
     +sunset*(hueDusk-.46*skyDay*sunshine)*(.88-.34*cloud);
}
vec3 hue(){return law==1?vec3(.17,1,.77):law==2?vec3(.77,.38,1):law==3?vec3(.22,.74,1):vec3(.35,.78,1);}
"""
SKY_V = """#version 330
out vec2 v;
void main(){v=vec2(gl_VertexID==1?3:-1,gl_VertexID==2?3:-1);gl_Position=vec4(v,.99999,1);}
"""
SKY_F = COMMON+"""
uniform mat4 inv;
uniform sampler2D stars;
in vec2 v;
out vec4 color;
void main(){
 vec4 a=inv*vec4(v,1,1);
 vec3 d=normalize(a.xyz/a.w-eye);
 vec3 air=skyLight(d);
 d.yz=mat2(.966,-.259,.259,.966)*d.yz;
 vec2 uv=vec2(atan(d.y,d.x)*.1591549+.02,asin(d.z)*.31831+.5);
 vec2 dx=dFdx(uv),dy=dFdy(uv);
 dx.x-=round(dx.x);dy.x-=round(dy.x);
 vec3 c=textureGrad(stars,uv,dx,dy).rgb;
 air+=c*(1.-sunshine)*(.44-.37*cloud)*smoothstep(-.04,.34,d.z);
 color=vec4(mix((c*.84+vec3(.009,.027,.05))*(1.-dot(v,v)*.21),air,day),1);
}
"""
# Depth-tested analytic spheres inside the round firmament. At human scale
# the sky becomes directional, just like the panorama and the shadow pass.
ORB_F=COMMON+"""
in vec2 v;
uniform mat4 inv;
uniform bool moon;
out vec4 color;
void main(){
 vec4 farPoint=inv*vec4(v,1.,1.);
 vec3 ray=normalize(farPoint.xyz/farPoint.w-eye);
 vec3 dir=moon?lunarDir:solarDir;
 float span=moon?1.37:1.48;
 vec3 target=span*radius*dir+eye*day;
 vec3 delta=target-eye;
 float limit=dot(delta,ray);
 if(limit<=0.)discard;
 float scale=radius*mix(moon?.072:.088,moon?.062:.054,day);
 vec3 off=(ray*limit-delta)/scale;
 float r=length(off);
 if(r>5.)discard;
 float z=sqrt(max(0.,1.-r*r));
 vec3 n=off-ray*z;
 vec3 hit=eye+ray*(limit-scale*z);
 vec4 clip=vp*vec4(hit,1.);
 gl_FragDepth=clip.z/clip.w*.5+.5;
 float width=clamp(fwidth(r),.002,.25);
 float disc=1.-smoothstep(1.-width,1.+width,r);
 float halo=exp(-1.22*max(0.,r-1.))*(1.-smoothstep(3.,5.,r));
 float trans=1.-day*cloud*.81;
 float a=disc;
 vec3 col;
 if(moon){
    float lit=smoothstep(-.11,.18,dot(n,solarDir));
    vec2 p=vec2(n.x+n.y*.44,n.z+n.y*.28);
    float terrain=.48*strata(p.x*4.,p.y*4.)+.25*strata(p.x*11.,p.y*11.)+.27*strata(p.x*28.,p.y*28.);
    col=mix(vec3(.055,.093,.155),vec3(.86,.939,1.08)*(.74+.50*terrain)*(.77+.23*z),lit);
    col=mix(vec3(.36,.59,.89),col,disc);
    a+=.23*halo*(1.-disc)*(.55-.45*dot(solarDir,lunarDir));
    a*=1.-day*sunshine*.67;
 }else{
    vec3 edge=mix(vec3(1.,.49,.13),vec3(1.,.78,.35),smoothstep(-.07,.45,dir.z));
    col=mix(vec3(1.,.46,.086),mix(edge,vec3(1.5,1.23,.89),z),disc);
    a+=halo*.50*(1.-disc);
 }
 color=vec4(col,clamp(a*trans,0.,1.));
}
"""
STAR_V = COMMON+"""
in vec3 direction;
in vec3 flux;
out vec3 tint;
void main(){
 vec4 p=vp*vec4(eye+direction*24.,1);
 gl_Position=p;
 gl_PointSize=2.+flux.x*5.;
 tint=(1.-day*(sunshine+(1.-sunshine)*(.36+.64*cloud)))*flux*(.86+.14*sin(time*.7+direction.z*300.));
}
"""
STAR_F = """#version 330
in vec3 tint;out vec4 color;
void main(){
 vec2 d=gl_PointCoord*2.-1.;
 float r=length(d);
 color=vec4(tint*(exp(-5.*r)+.15*exp(-36.*abs(d.x*d.y))*(1.-r)),1);
}
"""
GROUND_V = COMMON+"""
in vec3 base;
out vec3 pos;
out vec2 uv;
out float wall;
out vec3 mountainNormal;
uniform int water;
uniform vec2 origin;
uniform int lod;
uniform vec4 neighbours;
void main(){
 vec2 xy=base.xy+origin;
 // Collapse fine edge vertices onto the neighbouring coarser grid. Both
 // sides then sample identical positions, including the relief at the join.
 if(lod>1){
   float r=base.x<.00001?neighbours.x:base.x>.33332?neighbours.y:0.;
   float t=base.y<.00001?neighbours.z:base.y>.33332?neighbours.w:0.;
   if(r>0. && r<float(lod))xy.y=round(xy.y*72.*r)/(72.*r);
   if(t>0. && t<float(lod))xy.x=round(xy.x*72.*t)/(72.*t);
 }
 uv=xy*(.5/radius)+.5;
 wall=base.z;
 float h=sampleWorld(uv).x;
 if(water==1) h=sea;
 if(wall==0.) h=max(h,sea);
 float depth=max(0.,wall-1.);
 if(depth>0.) h=mix(h,-.31+.043*sin(xy.x*37.+xy.y*23.)+.028*sin(xy.y*72.-xy.x*57.),depth);
 if(water==0 && depth==0.){
   h+=relief(xy,h);
   if(lod>0)h=graded(xy,h);
   else h=max(sea,h);
 }
 mountainNormal=vec3(0.);
 if(lod>=1 && h>sea+.05 && (day>.001||lod>=4)){
   float e=.75/(72.*max(float(lod),2.));
   vec2 dx=vec2(e,0.),dy=dx.yx;
   mountainNormal=normalize(vec3(crust(xy-dx)-crust(xy+dx),crust(xy-dy)-crust(xy+dy),2.*e));
 }
 pos=vec3(xy,h);
 if(depth>0.) pos.xy*=1.-depth*(.145+.037*hash(xy))/radius;
 gl_Position=vp*vec4(pos,1);
}
"""
GROUND_F = COMMON+"""
in vec2 uv;
in vec3 pos;
in float wall;
in vec3 mountainNormal;
uniform int water;
uniform sampler2D stone,grass,sand,life,groves,zone,florac,grassNormal,stoneNormal;
out vec4 color;
float canopy(vec2 xy){
 ivec2 size=textureSize(groves,0);
 ivec2 cell=ivec2((xy-vec2(.003,.0015)+radius)*vec2(size)/(2.*radius));
 float dark=0.;
 for(int i=-1;i<=1;i++) for(int j=-1;j<=1;j++){
    ivec2 q=cell+ivec2(i,j);
    if(any(lessThan(q,ivec2(0)))||any(greaterThanEqual(q,size)))continue;
    vec4 point=texelFetch(groves,q,0);
    if(point.z==0.||point.w<.01) continue;
    if(nearHouse(point.xy,1.3)>0.) continue;
    vec4 base=sampleWorld(point.xy*(.5/radius)+.5);
    if(base.x<sea+.003) continue;
    vec4 zs=texture(zone,fieldUV(point.xy*(.5/radius)+.5));
    float scale=treeScale(point.xy,base,zs,point.z,point.w);
    if(scale==0.)continue;
    vec2 d=(xy-point.xy)/scale;
    vec2 ellipse=vec2(dot(d,vec2(.9,.435))-.015,dot(d,vec2(-.435,.9)))*vec2(46.,77.);
    dark=max(dark,.57*exp(-dot(ellipse,ellipse))+.4*exp(-dot(d,d)*24000.));
 }
 return dark;
}
float H(vec2 t){return sampleWorld(t).x;}
void main(){
 vec4 state=sampleWorld(uv);
 vec4 reg=texture(zone,fieldUV(uv));
 vec3 view=normalize(eye-pos);
 float h=pos.z;
 vec2 st=pos.xy;
 float shift=1./(144.*radius);
 vec3 n=normalize(vec3(H(uv-vec2(shift,0))-H(uv+vec2(shift,0)), H(uv-vec2(0,shift))-H(uv+vec2(0,shift)),4.*shift*radius));
 vec3 face=normalize(cross(dFdx(pos),dFdy(pos)));
 if(face.z<0.)face=-face;
 float alpine=smoothstep(.055,.22,h-sea);
 if(length(mountainNormal)>.2)face=normalize(mix(face,mountainNormal,.89));
 if(wall<0. && water==0)n=normalize(mix(n,face,.12+.76*alpine));
 float diffuse=clamp(dot(n,light),0.,1.);
 vec3 c;
 float shadow=1.;
 for(int i=1;i<=9;i++){
    float r=float(i*i)*.006;
    vec2 q=uv+light.xy*r*.5/radius;
    if(all(lessThan(abs(q-.5),vec2(.5)))) shadow=min(shadow,1.-.52*smoothstep(.003,.036,H(q)-h-r*light.z));
 }
 if(water==1){
   float depth=sea-state.x;
   if(depth<-.0005) discard;
   vec2 waveUV=st*vec2(8.,25.)-drift*.54;
   vec2 slope=(texture(stoneNormal,waveUV+vec2(.07,.18)*time).xy+
               texture(stoneNormal,waveUV.yx*.61-vec2(.14,.04)*time).yx-1.)*.17;
   slope+=.012*sin(vec2(st.x*120.+time,st.y*193.-time*.91));
   slope*=.61+length(wind)*1.15;
   vec2 drop=fract(st*440.)-.5;
   float age=fract(time*2.+hash(floor(st*440.)));
   slope+=drop*shower*.56*exp(-abs(length(drop)-.48*age)*39.)*(1.-age);
   float waves=slope.x+slope.y;
   n=normalize(vec3(slope,1));
   vec3 ray=reflect(-view,n);
   vec3 sky=skyLight(ray);
   float fres=.04+.96*pow(1.-clamp(dot(n,view),0.,1.),4.);
   vec3 bed=texture(sand,st*25.).rgb*vec3(.83,.97,.87);
   c=mix(bed,vec3(.044,.207,.215),smoothstep(-.002,.029,depth));
   // Reflected far bank: march above the lake against the evolving height field.
   if(day>.01 && ray.z<.75){
     for(int k=1;k<=16;k++){
        float t=.004*float(k*k);
        vec2 q=uv+ray.xy*t*(.5/radius);
        if(max(abs(q.x-.5),abs(q.y-.5))>.5)break;
        vec4 bank=sampleWorld(q);
        if(bank.x>sea+max(.0,ray.z)*t+.002){
           vec3 slopeColor=mix(vec3(.28,.25,.21),vec3(.115,.21,.125),bank.b);
           sky=mix(sky,slopeColor,day*(1.-.43*t));
           break;
        }
     }
   }
   c=mix(c,sky,.115+.78*fres);
   c+=vec3(1.,.94,.82)*pow(max(0.,dot(ray,light)),480.)*.89;
   c=mix(c,vec3(.66,.81,.84)+waves*.16,1.-smoothstep(-5.,1.,heat));
   c=mix(c,vec3(.68,.81,.9),clamp(reg.r,0.,1.)*.86);
   c*=shadow;
 }else if(wall>=.0){
   vec2 side=vec2(abs(st.x)>abs(st.y)?st.y:st.x,h);
   vec3 stoneC=texture(stone,side*vec2(1.33,.8)).rgb;
   float seam=sin(h*95.+sin(side.x*12.)*1.2+stoneC.r*4.);
   vec3 slope=normalize(cross(dFdx(pos),dFdy(pos)));
   float lit=.54+.59*max(dot(slope,light),0.);
   c=(stoneC*vec3(.98,1.,1.05)+.042*seam)*lit*(.28+.72*smoothstep(-.37,.04,h));
   if(wall<1.) c=vec3(.025,.21,.27);
 }else{
   vec3 rock=mix(texture(stone,st*2.9).rgb,texture(stone,st.yx*3.7+11.3).rgb,texture(sand,st*1.3+3.9).g*.7);
   // Stone grain follows the cliff faces instead of stretching vertically.
   vec3 weights=n*n;
   vec3 grain=texture(stone,pos.yz*vec2(8.,11.)).rgb*weights.x
             +texture(stone,pos.xz*vec2(9.,12.)).rgb*weights.y
             +texture(stone,st*10.7).rgb*weights.z;
   float crag=texture(stone,pos.xy*37.+pos.z*11.).r;
   rock=mix(rock,grain*vec3(.79,.83,.9),.82*alpine);
   rock*=.72+.59*crag;
   float close=1.-smoothstep(.06,.62,length(eye-pos));
   vec3 grit=mix(texture(sand,st*4.).rgb,texture(sand,st*92.).rgb,.73*close);
   vec3 moss=texture(grass,st*3.).rgb;
   vec3 detail=texture(grass,st*67.).rgb;
   moss=mix(moss,detail,.70*close);
   vec2 microN=texture(grassNormal,st*67.).xy-.5;
   vec3 rockN=(texture(stoneNormal,pos.yz*26.).zxy-.5)*weights.x
              +(texture(stoneNormal,pos.xz*26.).xzy-.5)*weights.y
              +(texture(stoneNormal,st*26.).rgb-.5)*weights.z;
   float exposure=smoothstep(.08,.6,1.-n.z+.74*alpine);
   vec3 bump=mix(vec3(microN,0.)*.85*close,(rockN-n*dot(n,rockN))*.90,exposure);
   diffuse=max(0.,dot(normalize(n+bump),light));
   float surface=rock.r+.3*grit.r;
   float cliff=smoothstep(.25,.64,1.-n.z+.34*surface+.51*h+.35*alpine+.36*(crag-.44));
   c=mix(grit*vec3(1.17,1.1,.93),rock,cliff);
   float microbes=texture(life,fieldUV(uv)).r;
   c=mix(c,vec3(.38,.41,.25)*(grit.r+.58),microbes*.57);
   c=mix(c,moss*vec3(.9,.995,.88),smoothstep(.01,.56,state.b)*(1.-cliff*.75));
   // Each plant kind leaves its own tint on the ground it covers.
   vec4 flora_=texture(florac,fieldUV(uv));
   c=mix(c,c*flora_.rgb,flora_.a*smoothstep(.02,.3,state.b)*(1.-cliff*.85));
   c*=.69+surface*.57;
   if(town>0. && state.a>.015){
      float wear=nearHouse(st+vec2(grit.g-.5,detail.b-.5)*.004,1.55);
      c=mix(c,grit*vec3(.91,.83,.71),(.77*wear+.22*lanes(st))*smoothstep(.03,.24,state.a));
   }
   float farView=smoothstep(2.,4.,length(eye-pos));
   float grove=texture(grass,st*8.3).r;
   c=mix(c,vec3(.08,.26,.125)*(.55+grove*.83),farView*forest*smoothstep(.2,.63,state.b)*(1.-cliff));
   vec3 roofs=mix(vec3(.26,.18,.12),vec3(.82,.58,.35),grit.r);
   c=mix(c,roofs,farView*town*smoothstep(.03,.38,state.a)*(1.-cliff));
   // Snow settles on gentler ground with a broken, soft edge; cliffs stay rock.
   float patchy=texture(stone,st*3.1+5.7).b-.5;
   float frost=smoothstep(.8,7.,h*55.-heat+surface*3.+patchy*5.)*smoothstep(.40,.82,n.z+patchy*.25);
   c=mix(c,vec3(.78,.83,.91)*(.72+.29*grain.r+.12*grit.r),frost);
   // Player-authored climate zones reshape the ground itself: glaciers,
   // deserts and rainforests each read as their own material.
   float ice=clamp(reg.r,0.,1.),dry=clamp(reg.g,0.,1.),trop=clamp(reg.b,0.,1.);
   vec3 iceC=mix(vec3(.74,.83,.92),vec3(.97,.99,1.),.55*rock.r+.45*grit.r)*(.93+.14*(1.-n.z));
   float warp=2.5*sin(st.y*23.+st.x*9.)+1.7*sin(st.x*17.-st.y*5.);
   iceC*=1.-.15*smoothstep(.86,.98,abs(sin(st.x*34.+st.y*21.+warp)))*(.5+.5*sin(st.y*53.+st.x*29.));
   c=mix(c,mix(iceC*.87,rock*1.12,smoothstep(.42,.68,1.-n.z)),ice*.93);
   c=mix(c,vec3(.82,.68,.43)*(.72+.4*grit.r),dry*.88);
   c=mix(c,vec3(.20,.49,.27)*(.68+.55*grit.r),trop*.82);
   c*=mix(vec3(.45,.53,.65),vec3(.32,.41,.53),alpine)+vec3(.83,.72,.59)*diffuse*shadow;
   c*=.83+.25*shadow;
   c*=1.-.23*shower*day;
   c+=shower*day*.16*pow(1.-max(0.,dot(view,n)),4.)*max(n.z,0.);
   if(town>0. && state.a>.015) c*=1.-.37*nearHouse(st-vec2(.003,.0015),1.0);
   if(forest>0. && state.b>.04 && length(eye-pos)<1.)
      c*=1.-canopy(st)*(1.-smoothstep(.45,1.,length(eye-pos)));
   float near=smoothstep(2.4,1.0,length(eye-pos));
   if(law==1){
     float ley=abs(sin(h*42.+sin(st.y*14.)+st.x*9.+sin(time*.34)*.4));
     c+=hue()*power*.085*exp(-ley*19.)*(.38+.62*state.b)*(.18+.82*near)*(1.-.78*alpine)*(1.-smoothstep(.03,.23,state.a));
   }
   if(law==2) c+=hue()*power*.63*exp(-abs(h-sea-.015)*46.)*(.74+.25*sin(time*1.7+st.y*20.))*(.3+.7*near);
   if(law==3 && town>0.) c+=hue()*power*.5*state.a*lanes(st);
 }
 c=mix(c,vec3(.27,.43,.58),.13*smoothstep(2.,7.,length(eye-pos)));
 c*=illumination();
 if(town>.5 && state.a>.12 && h>sea && water==0){
   float lights=hash(floor(st*290.));
   c+=vec3(1.,.586,.193)*(1.-sunshine)*smoothstep(.14,.78,state.a)*smoothstep(.27,1.1,length(eye-pos))*(.14+.77*smoothstep(.74,.96,lights));
 }
 color=vec4(c,1);
}
"""
TREE_V=COMMON+"""
uniform sampler2D zone;
in vec3 vertex,normal,point;
in vec2 twigUV;
in vec4 tint;
in float material;
out vec2 uv;
out vec3 shade;
out float leaf;
out vec3 stem;
uniform vec4 uvrect;
uniform vec3 bark;
void main(){
 vec4 state=sampleWorld(point.xy*(.5/radius)+.5);
 vec4 reg=texture(zone,fieldUV(point.xy*(.5/radius)+.5));
 float r=point.z;
 float scale=treeScale(point.xy,state,reg,r,tint.w);
 if(state.x<sea+.003||scale==0.||max(abs(point.x),abs(point.y))>radius-.012
    ||nearHouse(point.xy,1.3)>0.){
    gl_Position=vec4(2,2,2,1);return;
 }
 float a=r*6.283;
 mat2 rot=mat2(cos(a),sin(a),-sin(a),cos(a));
 float variety=fract(17.7*r);
 stem=vertex;
 vec3 p=vertex;
 float height=clamp(p.z/.054,0.,1.);
 p.xy=rot*p.xy*(.78+.51*variety);
 p.z*=.81+.32*fract(r*29.);
 p.xy+=.002*height*vec2(sin(52.*r+height*6.),cos(412.*r+height*7.));
 p.xy+=vec2(sin(6.*r),cos(8.*r))*.003*height*height;
 // Shared traveling gusts carry branches; fine leaves flex additionally
 // about their own twig. Root motion stays zero on bare and sloped ground.
 float wave=dot(point.xy,normalize(wind+vec2(.0001)))*82.-time*2.85;
 float gust=.66+.45*sin(wave)+.22*sin(wave*.49-1.6*time)+.15*cos(4.5*time+r*27.);
 vec2 bend=wind*(.009*gust*height*height);
 if(material>.5){
    float flutter=sin(wave*1.9+time*12.8+dot(vertex,vec3(460.,330.,211.))+r*31.);
    bend+=vec2(-wind.y,wind.x)*flutter*.00073*height;
    p.z+=length(wind)*flutter*.00068*height;
 }
 p.xy+=bend;
 p*=scale;
 vec3 n=normalize(vec3(rot*normal.xy,normal.z));
 float sunlit=material>.5?abs(dot(n,light)):max(dot(n,light),0.);
 // tint holds a stem's colour and, in w, how tall its kind grows.
 vec3 variety_=mix(vec3(.59,.76,.95),vec3(1.09,1.03,.87),variety)*tint.xyz;
 shade=(vec3(.31,.37,.42)+vec3(.86,.75,.49)*sunlit)*(.50+.66*height)*variety_;
 if(material<.5) shade=bark*(.61+.81*sunlit);
 if(material>1.5) shade=vec3(.27,.50,.22)*(.55+.6*sunlit)*tint.xyz;
 shade*=illumination();
 uv=uvrect.xy+twigUV*uvrect.zw;
 leaf=material;
 float base=graded(point.xy,state.x+relief(point.xy,state.x));
 float clearance=length(eye-vec3(point.xy,clamp(eye.z,base,base+.072*scale)));
 if(!walking&&clearance<.005+.024*scale){gl_Position=vec4(2,2,2,1);return;}
 gl_Position=vp*vec4(point.xy+p.xy,base+p.z-.00013,1);
}
"""
TREE_F="""#version 330
in vec2 uv;
in vec3 shade;
in float leaf;
in vec3 stem;
uniform sampler2D timber;
uniform sampler2D needles;
uniform sampler2D mask;
uniform bool atlas;
out vec4 color;
void main(){
 if(leaf<.5){
    vec2 barkUV=vec2(stem.z*86.,(stem.x+.73*stem.y)*420.);
    vec3 pattern=texture(timber,barkUV).rgb;
    float groove=texture(timber,barkUV*vec2(.34,2.15)).r;
    color=vec4(shade*(.33+1.35*pattern+.53*groove),1);
    return;
 }
 if(leaf>1.5){color=vec4(shade,1);return;}
 vec4 twig=texture(needles,uv,-.65);
 float alpha=texture(mask,uv,-.65).r;
 if(alpha<(atlas?.39:.27)) discard;
 // Generated leaf colours are premultiplied before mip generation.
 // Recover the covered colour so small crowns don't acquire a black rim.
 vec3 rgb=atlas?twig.rgb/max(alpha,.32):twig.rgb;
 float value=dot(rgb,vec3(.25,.55,.20));
 color=vec4(mix(rgb,value*vec3(.95,1.05,.64),.47)*shade*vec3(.98,.96,.91),1.);
}
"""
PROP_V=COMMON+"""
uniform sampler2D zone;
in vec3 vertex,normal;
in float material;
in vec4 base;
in vec3 variant;
out vec3 local,n;
flat out float mat,r;
flat out vec4 climate;
void main(){
 r=variant.x;
 mat=material;
 local=vertex;
 float angle=floor(r*4.)*1.57079633+.36*sin(r*52.);
 mat2 rot=mat2(cos(angle),sin(angle),-sin(angle),cos(angle));
 n=vec3(rot*normal.xy,normal.z);
 float scale=variant.y*.01;
 vec2 at=base.xy+rot*vertex.xy*scale;
 float h=base.z+vertex.z*scale*(.98+.13*sin(r*138.));
 // The climate the parcel stands in: frost, dust, jungle and the ground's
 // own wetness. The whole house shares the reading at its centre.
 vec2 cuv=base.xy*(.5/radius)+.5;
 climate=vec4(texture(zone,fieldUV(cuv)).rgb,sampleWorld(cuv).y);
 if(vertex.z<0.){
  // The skirt follows the rendered ground a little below it. Far tiles have
  // no graded terrain and still reach the lowest corner of the parcel.
  float ground=sampleWorld(at*(.5/radius)+.5).x;
  h=base.w;
  if(variant.z>.5)h=graded(at,ground+relief(at,ground));
  h-=.0012;
 }
 gl_Position=vp*vec4(at,h,1);
}
"""
PROP_F=COMMON+"""
uniform sampler2D timber,slates;
in vec3 local,n;
flat in float mat,r;
flat in vec4 climate;
out vec4 color;
void main(){
 bool side=abs(n.x*cos(floor(r*4.)*1.57079633)+n.y*sin(floor(r*4.)*1.57079633))>.5;
 float u=side?local.y:local.x;
 float z=local.z;
 vec3 wood=law==1?vec3(.27,.153,.096):vec3(.28,.165,.10);
 vec3 slate=law==1?mix(vec3(.17,.206,.22),vec3(.31,.34,.34),r):
            law==2?vec3(.32,.22,.4):law==3?vec3(.26,.35,.45):mix(vec3(.25,.22,.18),vec3(.52,.23,.13),r);
 bool windowPane=false;
 vec3 c=wood;
 if(mat<.5){
   vec2 brick=vec2(u*2.6+mod(floor(z*6.),2.)*.5,z*6.);
   c=vec3(.41,.39,.345)*(.78+.26*hash(floor(brick)));
   if(min(fract(brick.x),fract(brick.y))<.06)c*=.7;
 }else if(mat==2.){
   c=mix(vec3(.47,.29,.13),vec3(.74,.56,.29),r)*(.88+.12*hash(floor(local.xy*26.)));
 }else if(mat==15.){
   c=vec3(.65,.43,.27);
 }else if(mat==3.||mat==8.||mat==7.||mat==14.||mat==16.||mat==17.||mat==18.||mat==19.){
   float floorZ=mat>=18.?.54:.12;
   float y=mod(z-floorZ+.0001,1.02);
   c=mat==7.?vec3(.54,.36,.19):mix(vec3(.78,.69,.51),vec3(.98,.925,.78),r);
   if(law==1&&mat!=7.) c=vec3(.91,.86,.73);
   if(mat==14.) c=mix(vec3(.73,.50,.32),vec3(.94,.79,.55),r);
   if(mat==16.) c=vec3(.46,.29,.16)*(.74+.26*smoothstep(.04,.22,fract(z*8.)));
   if(mat==17.) c=vec3(.55,.51,.455)*(.75+.32*hash(floor(vec2(u*4.+floor(z*7.)*.5,z*7.))));
   bool door=mat!=8.&&z<floorZ+.94&&!side&&abs(u)<.184&&y<.665;
   if(door)c=wood*(abs(u)<.013?.46:.87);
   else if(mat!=7.&&y>.235&&y<.65&&(side?abs(u)<.245:(abs(u)>.30&&abs(u)<.61))){
     c=mix(vec3(.24,.22,.17),vec3(.95,.67,.34),.20+.79*r);
     if(fract(u*12.)<.20||fract(y*8.)<.16)c=wood;
     else windowPane=true;
   }
   if(y<.075||y>.72)c=wood;
   c*=1.-.29*smoothstep(.43,.93,y);
 }else if(mat==4.){
   float across=side?local.y:local.x;
   float tiles=across*15.;
   float detail=1.-smoothstep(.25,.8,fwidth(tiles));
   c=slate*(1.+detail*(.19*cos(tiles*6.283)-.16*step(.83,fract(z*15.))));
 }else if(mat==5.)c=law==1?vec3(.44,.31,.17):wood;
 else if(mat==6.||mat>=9.)c=vec3(.64,.59,.49);
 vec3 grain=texture(timber,vec2(u*.84,z*.41)+r).rgb;
 vec3 blocks=texture(slates,vec2(u*.51,z*.88)+r).rgb;
 if(mat==4.)c*=.55+blocks*1.41;
 else if(mat==0.||mat==17.)c*=.6+blocks*1.2;
 else if(mat==1.||mat==5.||mat==16.)c*=.62+grain;
 else c*=.83+.36*grain.r;
 c*=.73+.27*smoothstep(.0,.53,z);
 // The climate dresses what the walls are made of: lime wash and a snow
 // load in the frost, clay and dust in the dry, straw tones and moss in
 // the wet jungle. The stone course ages with the ground's own wetness.
 float frost=smoothstep(.2,1.,climate.x),dust=smoothstep(.2,1.,climate.y),
       jungle=smoothstep(.2,1.,climate.z),damp=smoothstep(.42,.9,climate.w);
 if(frost>0.){
  c=mix(c,mix(c,vec3(.93,.94,.985),.62),frost);
   if(mat==2.||mat==4.)c=mix(c,vec3(.81,.85,.91),frost*smoothstep(.25,.85,n.z));
 }
 if(dust>0.){
  c=mix(c,vec3(.78,.60,.40),.38*dust);
  if(mat==4.)c=mix(c,vec3(.83,.66,.45),.65*dust);
 }
 if(jungle>0.){
  c=mix(c,c*vec3(.88,1.,.85),.35*jungle);
  if(mat==4.)c=mix(c,vec3(.66,.55,.26),.7*jungle);
 }
 if(mat==0.)c=mix(c,c*vec3(.72,.85,.7),.6*damp);
 if(mat==2.||mat==4.)c=mix(c,c*vec3(.72,.82,.74),.35*damp);
 float sun=max(0.,dot(light,n));
 vec3 lit=c*(vec3(.53,.60,.69)+vec3(.73,.65,.54)*sun);
 if(abs(n.z)<.2&&mat==4.)lit*=.55;
 lit*=illumination();
 if(windowPane && r>.18)lit+=vec3(1.,.60,.21)*(.56+.43*r)*(1.-sunshine);
 color=vec4(lit,1);
}
"""
SHELL_V=COMMON+"""
in vec3 vertex;
out vec3 n;
void main(){n=vertex;gl_Position=vp*vec4(vertex*1.62*radius,1);}
"""
SHELL_F=COMMON+"""
in vec3 n;
out vec4 color;
void main(){
 float f=abs(dot(normalize(n),normalize(eye-n*1.62*radius)));
 float rim=pow(max(0.,1.-f),5.);
 float clouds=.5+.5*cos(n.z*22.+n.x*5.+time*.23);
 vec3 c=mix(vec3(.18,.62,1.),hue(),min(power*.5,.82));
 color=vec4((1.-day)*(c*(.028+.26*rim+.085*clouds*pow(1.-f,2.))+vec3(.35)*pow(1.-f,24.)),1.);
}
"""
FAUNA_V=COMMON+"""
// One row of the pose texture holds the joint angles of one animal, in
// degrees. The joints texture gives each bone its pivot, axis and parent.
// A vertex carries two bone influences; each chain folds from the vertex toward the root, so a
// child's pivot follows its parent, and the two results are blended.
uniform sampler2D poses;
uniform sampler2D joints;
uniform int row;
uniform bool biped;
uniform float lift;
in vec3 vertex,normal,fur;
in vec4 skin;
in float surface;
in vec4 site,look;
out vec3 tint,n,local,at;
out float shine,finish;
flat out int poseIndex;
void main(){
 tint=fur*look.rgb;
 shine=look.w;
 finish=surface;
 vec3 p=vec3(0.),m=vec3(0.);
 float applied=0.;
 int r=row+gl_InstanceID;
 poseIndex=r;
 for(int inf=0;inf<2;inf++){
  float w=inf==0?skin.y:skin.w;
  if(w<=0.)continue;
  int b=int(inf==0?skin.x:skin.z+.5);
  int chain[4];
  int k=0;
  for(int i=0;i<4;i++){
   if(b<0)break;
   chain[k++]=b;
   // Parents are exact integer floats. Adding .5 would truncate -1 to 0.
   b=int(texelFetch(joints,ivec2(b,0),0).w);
  }
  vec3 q=vertex,vn=normal;
  for(int i=0;i<k;i++){
   int c=chain[i];
   float a=radians(texelFetch(poses,ivec2(c,r),0).r);
   vec3 pivot=texelFetch(joints,ivec2(c,0),0).xyz;
   vec3 u=texelFetch(joints,ivec2(c,1),0).xyz;
   float ca=cos(a),sa=sin(a);
   vec3 d=q-pivot;
   q=pivot+d*ca+cross(u,d)*sa+u*dot(u,d)*(1.-ca);
   d=vn;
   vn=d*ca+cross(u,d)*sa+u*dot(u,d)*(1.-ca);
  }
  p+=q*w;
  m+=vn*w;
  applied+=w;
 }
 p+=vertex*max(0.,1.-applied);
 m+=normal*max(0.,1.-applied);
 if(dot(m,m)>0.)m=normalize(m);
 p+=vec3(texelFetch(poses,ivec2(28,r),0).r,texelFetch(poses,ivec2(29,r),0).r,texelFetch(poses,ivec2(30,r),0).r);
 float yaw=site.z;
 mat2 rot=mat2(cos(yaw),sin(yaw),-sin(yaw),cos(yaw));
 vec3 q=vec3(rot*p.xy,p.z);
 // The slope is read across the animal's own stance. Flyers keep level and
 // only need the ground beneath them. Feet take up the remaining slope.
 vec3 f=footing(site.xy,site.w*.6);
 vec2 g=(biped||lift>0.)?vec2(0.):f.yz*min(1.,0.48/max(length(f.yz),1e-5));
 if(!biped && lift<=0.)q=tilt(q,g);
 float h=f.x;
 vec3 off=q*site.w;
 vec2 spot=site.xy+off.xy;
 // Feet meet the ground where they land, within a third of a model unit of
 // the plane the body rests on, so a leg is never stretched or swallowed.
 // The rotated stance already includes its tangent plane. Only apply
 // the residual to the feet or an uphill hoof will rise twice.
 float own=clamp(floorAt(spot)-h-dot(g,off.xy),-.3*site.w,.3*site.w);
 // A person balances over the hips. Adapt only the lower legs to the
 // two local sole heights, fading out before the pelvis.
 float z=h+lift+off.z+(biped?.000045:.000012)+own*(1.-smoothstep(.04,biped?.37:.60,p.z));
 n=tilt(vec3(rot*m.xy,m.z),g);
 local=biped?p:vertex;
 at=vec3(spot,z);
 gl_Position=vp*vec4(at,1.);
}
"""
FAUNA_F=COMMON+"""
flat in int poseIndex;
uniform bool picking;
in vec3 tint,n,local,at;
in float finish,shine;
uniform float ghost;
uniform int coatType;
out vec4 color;
void main(){
 vec3 view=normalize(eye-at);
 if(picking){color=vec4(float(poseIndex+1),-8.,0.,1.);return;}
 float sun=max(0.,dot(light,n));
 float rim=pow(clamp(1.-dot(view,n),0.,1.),2.5);
 vec3 c;
 if(ghost>.5){
  c=tint*(.42+.5*sun+.9*rim)*(.45+.75*shine);
 }else{
  c=tint*(vec3(.40,.46,.56)+vec3(.26,.30,.36)*(.5+.5*n.z)+vec3(.90,.80,.64)*sun)+rim*vec3(.15,.16,.17);
  if(coatType>0 && finish<.5){
   // Anchor markings in bind space. Filter individual locks at a distance.
   vec2 p=vec2(local.x+.57*local.y,local.z+.27*local.y);
   float warp=strata(p.x*13.,p.y*11.);
   float grain=strata(p.x*169.+warp*1.4,p.y*65.);
   float coverage=1.-smoothstep(.004,.017,length(fwidth(p)));
   float flank=smoothstep(.27,.57,local.z)*(1.-smoothstep(.45,.67,local.x));
   float pattern=1.;
   if(coatType==2){
    float bands=sin(47.*p.x+3.*warp+3.*sin(p.y*5.));
    pattern-=flank*.81*smoothstep(.36,.76,bands);
   }else if(coatType==3 || coatType==5){
    vec2 cell=p*10.+.18*warp;
    float radius=length(fract(cell)-.5+.23*(hash(floor(cell))-.5));
    if(coatType==3)pattern-=flank*.69*smoothstep(.08,.2,radius)*(1.-smoothstep(.26,.34,radius));
    else pattern+=flank*.59*(1.-smoothstep(.1,.23,radius));
   }
   float tufts=(coatType==4?.24:.16)*grain*coverage+.093*warp;
   c=(c-rim*vec3(.12,.13,.135))*max(.12,pattern)*(1.+tufts)
      +tint*(.12+.22*rim)+vec3(.04,.034,.024)*rim;
  }
  if(finish>.5&&finish<1.5)c=vec3(.035,.03,.028)+vec3(1.,.98,.9)*pow(max(0.,dot(reflect(-light,n),view)),70.);
  else if(finish>1.5)c*=1.05+.25*pow(max(0.,dot(reflect(-light,n),view)),30.);
  else if(shine>.5&&local.z>.95){
   // A fawn wears pale dapples on its flank.
   vec2 cell=local.xy*9.;
   float blob=smoothstep(.34,.22,length(fract(cell)-.5-(hash(floor(cell))-.5)*.35));
   c=mix(c,tint*1.5+.08,blob*.7);
  }
 }
 color=vec4(c*illumination(),1.);
}
"""
SHADOW_V=COMMON+"""
uniform float lift,strength;
uniform bool biped;
in vec2 corner;
in vec4 site,look;
out float fade;
void main(){
 float a=site.z;
 mat2 rot=mat2(cos(a),sin(a),-sin(a),cos(a));
 vec2 p=site.xy+rot*(corner*vec2(1.,.55)+vec2(.12,0.))*site.w*(1.+lift*8.);
 if(biped){
  p=site.xy+(corner*vec2(.38,.29)+vec2(.10,.06))*site.w;
  fade=max(0.,1.-dot(corner,corner))*strength;
  gl_Position=vp*vec4(p,floorAt(p)+.00011,1.);
  return;
 }
 vec3 f=footing(site.xy,site.w*.6);
 vec2 g=lift>0.?vec2(0.):f.yz*min(1.,0.48/max(length(f.yz),1e-5));
 fade=max(0.,1.-dot(corner,corner))*strength;
 // The shadow lies in the plane the feet stand on.
 gl_Position=vp*vec4(p,f.x+dot(g,p-site.xy)+.0004,1.);
}
"""
SHADOW_F="""#version 330
in float fade;
out vec4 color;
void main(){color=vec4(0.,0.,0.,fade*fade);}
"""

# One point per stable world-space cell. Rejection and the terrain lookup
# happen once per tuft, not per blade. No simulated state is created here.
COVER_V=COMMON+"""
out vec4 plant;
out float dice;
uniform float seedJitter;
uniform sampler2D zone;
void main(){
 plant=vec4(0.);
 gl_Position=vec4(0.,0.,0.,1.);
 float spacing=.00045;
 vec2 cell=floor(eye.xy/spacing)+vec2(gl_VertexID%256,gl_VertexID/256)-128.;
 vec3 h=fract(vec3(cell.xyx)*vec3(.1031,.1030,.0973)+seedJitter);
 h+=dot(h,h.yzx+33.33);
 vec3 rnd=fract((h.xxy+h.yzz)*h.zyx);
 vec2 xy=(cell+rnd.xy)*spacing;
 dice=rnd.z;
 if(max(abs(xy.x),abs(xy.y))>=radius-.0005)return;
 vec2 uv=xy*(.5/radius)+.5;
 vec4 s=sampleWorld(uv);
 if(s.x<sea-.003)return;
 float z=graded(xy,s.x+relief(xy,s.x));
 float dist=length(vec3(xy,z)-eye);
 float fade=1.-smoothstep(.47,.95,dist/(spacing*128.));
 if(fade<=0.||z<sea)return;
 vec4 clip=vp*vec4(xy,z,1.);
 if(clip.w<0.||max(abs(clip.x),abs(clip.y))>clip.w*1.26+.005)return;
 float yard=nearHouse(xy,1.23);
 if(yard>.48)return;
 float clump=strata(xy.x*124.,xy.y*124.);
 float wet=clamp(s.y+.15*clump,0.,1.);
 {
    float ice=texture(zone,fieldUV(uv)).r;
    float density=smoothstep(.019,.24,s.b)*(.84+.25*clump)*(1.-ice)*(1.-.78*s.a);
    if(dice>density||z<sea+.00015)return;
    plant=vec4(wet,clump,s.b,fade*(.37+.88*rnd.x)*(.71+.42*clump)*(.95-.54*s.a));
 }
 gl_Position=vec4(xy,z,1.);
}
"""
COVER_G="""#version 330
layout(points) in;
layout(triangle_strip,max_vertices=40) out;
in vec4 plant[];
in float dice[];
uniform mat4 vp;
uniform float time;
uniform vec2 wind;
out vec3 tint;

void pointAt(vec3 p,vec3 c){
 gl_Position=vp*vec4(p,1.);
 tint=c;
 
 EmitVertex();
}
void main(){
 vec4 info=plant[0];
 if(info.w<=0.)return;
 vec3 p=gl_in[0].gl_Position.xyz;
 float r=dice[0];
 float wave=sin(p.x*145.+p.y*76.+time*1.76)+.55*sin(p.x*226.-time*2.4);
 vec3 blade=mix(vec3(.58,.52,.28),vec3(.32,.42,.158),smoothstep(.14,.68,info.x+.4*info.z));
 blade*=.86+.22*info.y+.39*fract(89.*r);
 for(int i=0;i<8;i++){
    float a=2.39996*float(i)+r*34.;
    vec3 d=vec3(cos(a),sin(a),0.);
    float l=.00105*info.w*(.51+.75*fract(a*4.42));
    vec3 w=vec3(-d.y,d.x,0.)*(.000034*info.w);
    vec3 root=p+d*l*.18;
    vec3 bend=(d*.64+vec3(wind*(.65+.38*wave),0.))*l;
    vec3 mid=root+bend*.28+vec3(0.,0.,l*.56);
    vec3 tip=root+bend+vec3(0.,0.,l);
    vec3 base=root-vec3(0.,0.,l*.41);
    vec3 col=blade*(.88+.21*cos(a));
    pointAt(base-w,col*.52);pointAt(base+w,col*.52);
    pointAt(mid-w*.69,col);pointAt(mid+w*.69,col);
    pointAt(tip,col*1.55+vec3(.05,.04,.0));
    EndPrimitive();
 }
}
"""
COVER_F=COMMON+"""
in vec3 tint;
out vec4 color;
void main(){color=vec4(tint*illumination(),1.);}
"""
