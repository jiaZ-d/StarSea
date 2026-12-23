"""Assemble skinned animal meshes and motion curves from saved morphology."""
from functools import lru_cache
import json
import re
import numpy as np

PROMPT="""按描述设计一种新动物骨架。躯体沿背脊延伸，spine从臀到肩依次给4至8个截面，每项为两个整数[半宽,半高]，常用10到28。length是躯干长，单位厘米。legPairs是腿的对数（六足为3，蛇为0），legLength是足到躯干中心的高度。wingPairs是翅膀对数，span单翼长，horns是角总数，tails是尾巴总数，tailLength为尾长，neck为颈长。body主色、accent装饰色用#RRGGBB。食性diet根据需求填写。形态数字必须服从原文。"""


def fields():
    def num(a,b):return dict(type='integer',minimum=a,maximum=b)
    colour=dict(type='string',pattern='^#[0-9a-fA-F]{6}$')
    return dict(length=num(45,260),spine=dict(type='array',minItems=4,maxItems=8,items=dict(type='array',minItems=2,maxItems=2,items=num(5,45))),
                legPairs=num(0,4),legLength=num(10,150),wingPairs=num(0,2),span=num(15,210),
                horns=num(0,6),tails=num(0,5),tailLength=num(10,200),neck=num(8,120),
                body=colour,accent=colour,diet=dict(type='string',enum=['食草','捕食']))


def validate(p):
    def check(ok):
        if not ok:raise ValueError('骨架参数无效，请核对脊柱、肢体数量和尺寸')
    spec=fields()
    check(type(p)==dict and set(p)==set(spec))
    for key,r in spec.items():
        v=p[key]
        if r['type']=='integer':check(type(v)==int and r['minimum']<=v<=r['maximum'])
        elif key=='spine':
            check(type(v)==list and 4<=len(v)<=8 and all(type(t)==list and len(t)==2 and all(type(x)==int and 5<=x<=45 for x in t) for t in v))
        elif key=='diet':check(v in r['enum'])
        else:check(type(v)==str and re.fullmatch(r'#[a-fA-F0-9]{6}',v))


def reconcile(p,text):
    validate(p)
    # User-specified counts take precedence over the model's symmetry convention.
    for k,unit in [('legPairs','足|条腿'),('wingPairs','翼|翅膀'),('tails','尾|条尾巴'),('horns','角|根角')]:
        m=re.search(r'([零一二两双三四五六七八九]|[0-9]+)\s*(?:'+unit+')',text)
        if not m:continue
        token=m[1].replace('两','二').replace('双','二')
        n=int(token) if token.isdigit() else '零一二三四五六七八九'.index(token)
        if k.endswith('Pairs'):
            if n%2:raise ValueError('当前成对生成腿和翅，请使用偶数')
            n//=2
        p[k]=n
    validate(p)
    return p


def key(p):
    return '@'+json.dumps(p,sort_keys=True,ensure_ascii=False,separators=(',',':'))


def colour(code):
    return np.array([int(code[j:j+2],16) for j in (1,3,5)],float)/255.


@lru_cache(maxsize=32)
def assemble(mesh):
    from fauna import Skin,blank,ROOT
    from sweep import sample
    p=json.loads(mesh[1:])
    validate(p)
    skin=Skin()
    piv,axes=blank()
    moves=[]
    def joint(at,axis,kind,phase=0.,parent=-1):
        j=len(moves)
        assert j<ROOT
        piv[j]=at
        axes[j]=[*axis,parent]
        moves.append((kind,phase))
        return j
    coat=colour(p['body'])
    mark=colour(p['accent'])
    belly=.38*coat+.62*np.array([.91,.84,.68])
    dark=coat*.34
    length=p['length']*.01
    radius=sample(p['spine'],25).clip(5,45)*.01
    along=np.linspace(0,1,25)
    # Taper into the neck and tail while retaining the generated silhouette.
    radius*=np.interp(along,[0,.15,.47,.74,1],[.56,1.04,.92,1.06,.59])[:,None]
    width,tall=radius.T
    height=max(p['legLength']*.01 if p['legPairs'] else 0.,tall.max()+.04)
    x=np.linspace(-.5,.5,25)*length
    spine=np.stack((x,x*0,height+.045*np.cos(x/length*2*np.pi)),axis=1)
    def hide(c,s,i):
        light=np.clip(.15-.85*s,0,1)[...,None]
        stripe=(.5+.5*np.sin(i*1.92+2*c))**7*np.clip(s+.2,0,1)
        rgb=coat*(1-light)+belly*light
        return rgb*(1-.45*stripe[...,None])+mark*.45*stripe[...,None]
    skin.loft(spine,width,tall,hide,-1,sides=20)
    for i in (0,-1):
        skin.ball(spine[i],[min(width[i],.16),width[i],tall[i]],coat,-1,sides=16)
    # A travelling wave through the hips. Each knee follows its own parent.
    for pair in range(p['legPairs']):
        i=12 if p['legPairs']==1 else round(3+18*pair/(p['legPairs']-1))
        for side in (-1,1):
            hip=spine[i]+[0,side*width[i]*.62,0]
            phase=pair*np.pi*.83+(side==1)*np.pi
            knee=hip+[(-1 if i<12 else 1)*height*.135,side*height*.14,-hip[2]*.47]
            foot=np.array([hip[0]+.02,knee[1]+side*.03,.042])
            j=joint(hip,[0,1,0],'stride',phase)
            k=joint(knee,[0,1,0],'knee',phase,j)
            r=min(.12,tall[i]*.65,length/(4*p['legPairs']))
            skin.loft([hip,(hip+knee)*.5,knee],[r,r*.86,.043],[r*1.3,r,.052],coat,j,ref=(1,0,0))
            skin.ball(knee,[.05,.045,.052],coat,k)
            skin.loft([knee,knee*.4+foot*.6,foot],[.041,.027,.032],[.045,.033,.034],dark,k,ref=(1,0,0))
            skin.ball(foot+[.027,0,0],[.083,.043,.042],dark,k)
    neck=p['neck']*.01
    shoulder=spine[-1].copy()
    head=shoulder+[.16+neck*.5,0,.08+neck*.79]
    j=joint(shoulder,[0,1,0],'head')
    r=min(.19,max(.095,width[-1]*.74))
    skin.loft([shoulder,shoulder*.42+head*.58+[-.05,0,0],head],[r*1.15,r*.71,r*.69],[r*1.3,r*.88,r*.85],coat,j,weight=[0.,.85,1.])
    skin.ball(head,[1.38*r,r,1.06*r],coat,j,sides=16,rings=10)
    snout=head+[r*1.26,0,-r*.33]
    skin.ball(snout,[r*.87,r*.66,r*.55],belly,j)
    skin.ball(snout+[r*.67,0,.011],[.04,.055,.034],dark,j)
    for side in (-1,1):
        eye=head+r*np.array([.64,side*.85,.18])
        skin.ball(eye,[.028,.021,.031],[.059,.038,.019],j)
        skin.ball(eye+[.014,side*.014,.012],[.009]*3,[1.,.98,.85],j)
        ear=head+[0,side*r*.54,r*.57]
        skin.loft([ear,ear+[-.05,side*.07,.08],ear+[-.12,side*.13,.14]],[.035,.048,.003],[.04,.042,.004],mark,j)
    for i in range(p['horns']):
        offset=(i-.5*(p['horns']-1))/max(1.,p['horns']*.5)
        base=head+[.01,r*offset,r*.75]
        skin.loft([base,base+[-.04,offset*.1,.18],base+[.02,offset*.14,.31]],[.042,.025,.002],[.039,.019,.002],mark,j)
    for i in range(p['tails']):
        fan=(i-(p['tails']-1)*.5)*.43
        rest=spine[0]
        j=joint(rest,[0,0,1],'tail',i*.85)
        t=np.linspace(0,1,13)
        path=rest+p['tailLength']*.01*np.stack((-t*np.cos(fan),t*np.sin(fan),.28*t*t-.14*np.sin(4*t)),axis=1)
        path[:,2]=np.maximum(path[:,2],.11)
        r=.08*(1-t)+.045*np.sin(t*np.pi)**2+.004
        skin.loft(path,r,r*.84,coat[None,None,:]*(1-t[:,None,None])+mark*t[:,None,None],j)
    for pair in range(p['wingPairs']):
        i=17-10*pair
        for side in (-1,1):
            root=spine[i]+[0,side*width[i]*.7,tall[i]*.5]
            j=joint(root,[side,0,0],'wing',pair*.32)
            span=p['span']*.01
            for layer,count in ((0,14),(1,11),(2,8)):
                for feather in range(count):
                    u=feather/(count-1)
                    ratio=1.-.22*layer
                    stub=root+span*np.array([.06,side*.14,.075])
                    tip=root+span*np.array([.18-u*.68,side*(1-.76*u*u),.21+.11*u])*ratio
                    angle=np.linspace(0,1,7)
                    path=stub+(tip-stub)*angle[:,None]
                    path[:,0]+=span*.095*np.sin(angle*np.pi)
                    path[:,2]+=span*(.068*np.sin(angle*np.pi)+layer*.023)
                    c=mark*(1-.66*u)+coat*.66*u
                    c*=.95+.06*np.cos(feather*3.)-.13*layer
                    radius=np.array([.022,.043,.055,.061,.059,.045,.002])*span
                    skin.loft(path,radius,radius*.23,c,j,sides=7)
            skin.loft([root,stub,stub+[0,side*.06,.03]],[.083,.076,.053],[.07,.077,.04],coat,j)
    verts,faces=skin.mesh()
    return (verts,faces),(piv,axes),moves,float(verts[:,2].max())


def pose(mesh,action,clock,step,reach,air):
    from fauna import BONES,ROOT
    out=np.zeros((len(clock),BONES),'f')
    for j,(kind,phase) in enumerate(assemble(mesh)[2]):
        wave=np.sin(step+phase)
        if kind=='stride':out[:,j]=reach*86*wave
        elif kind=='knee':out[:,j]=-reach*120*np.maximum(0.,np.cos(step+phase))
        elif kind=='head':out[:,j]=4*np.sin(clock*1.9)+(38 if action in ('觅食','饮水') else -9 if action=='警觉' else 0)
        elif kind=='tail':out[:,j]=14*np.sin(clock*2.35+phase)+4*wave
        elif kind=='wing':out[:,j]=(-6+39*np.sin(clock*7.+phase)) if air else 42+4*np.sin(clock*1.42+phase)
    out[:,ROOT+2]=.007*np.sin(clock*2.1)+.02*reach*abs(np.cos(step))
    return out
