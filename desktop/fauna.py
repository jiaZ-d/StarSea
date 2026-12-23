"""World-scale fauna: skinned meshes, a schedule of actions and a pose per herd."""
import functools
import math
import re
import sys
from pathlib import Path
import numpy as np
from simulation import UNIT
import ecology
import morph

BAKED=Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))/'blender'/'fauna'

FORMS=('鹿','狼','飞鸟','灵体')
# Ecological families in old saves are broader than the render species.
# Keep those families for habitat, predators and reproduction.
SKINS={'鹿':'林鹿','狼':'灰狼','野牛':'野牛','野马':'野马','藏羚':'藏羚',
       '岩羊':'岩羊','雪兔':'雪兔','赤狐':'赤狐','棕熊':'棕熊','虎':'虎','雪豹':'雪豹'}
BREEDS={'bison':'野牛','horse':'野马','bharal':'岩羊','chiru':'藏羚','hare':'雪兔',
        'fox':'赤狐','bear':'棕熊','tiger':'虎','ounce':'雪豹'}
MESHES=(*SKINS,'栖鸟','飞鸟','灵体')
# A villager without a hat is about .006 world units. Scale variations
# carried by each species record are applied exactly once on top of this.
UNITS={'野牛':.00352,'野马':.00454,'鹿':.00339,'狼':.00322,'赤狐':.00252,
       '岩羊':.00316,'藏羚':.00296,'雪兔':.00236,'棕熊':.00329,'虎':.00339,'雪豹':.00297,
       '飞鸟':.0029,'栖鸟':.0029,'灵体':.00394}


def appearance(s):
    family=s['form']
    if family not in ('鹿','狼'):return family
    key=s.get('key')
    if key in BREEDS:return BREEDS[key]
    name=s.get('species') or s.get('name','')
    for pattern,mesh in (('牛','野牛'),('马','野马'),('羚','藏羚'),('羊','岩羊'),('兔','雪兔'),
                         ('狐','赤狐'),('熊','棕熊'),('虎','虎'),('豹','雪豹')):
        if re.search(pattern,name):return mesh
    return family

GHOST='灵体'
FLY={'盘旋','迁徙'}
LIFT={'飞鸟':.045,'灵体':.003}
BONES=32
ROOT=BONES-4          # pose[ROOT:ROOT+3] moves the body, pose[31] breathes or glows
CAPACITY=1024
PERIOD=8              # steps spent on one action before the next
VILLS=('驻立','走','劳作','交谈')   # settlement residents' round of activity
VILL_BUDGET=256       # per-frame render budget; the world decides how many exist
VILL_PACE=.5            # village life runs at half the clock, one to two against real time
VILL_SPEED=.0085        # world units a second of that clock, about a real stroll
VILL_K=16               # the nearest houses a resident may call on
ACTS={
    '鹿':('觅食','游走','休憩','嬉戏','迁徙'),
    '狼':('巡游','游走','休憩','嚎叫','游走'),
    '飞鸟':('盘旋','栖息','觅食','迁徙'),
    '灵体':('游荡','聚灵','显形','游荡'),
}
# A travelling herd moves on an ellipse around its home cell: radius in world
# units and laps a minute. Actions left out stay where they are.
TRAVEL={'寻栖':(.019,1.),'觅食':(.003,1.),'游走':(.016,1.),'休憩':(0,0),'嬉戏':(.02,1.4),'警觉':(0,0),'迁徙':(.052,.8),'饮水':(0,0),
        '巡游':(.02,1.),'追猎':(.048,1.5),'嚎叫':(0,0),'盘旋':(.11,.9),'栖息':(0,0),'游荡':(.016,.8),'聚灵':(.007,.6),'隐没':(.012,.9)}
TOP={'鹿':2.0,'狼':1.3,'灵体':2.6,'飞鸟':1.0,'栖鸟':1.8}   # model units above the feet
TOP.update({'野牛':1.21,'野马':1.56,'藏羚':1.77,'岩羊':1.31,'雪兔':1.15,
            '赤狐':1.12,'棕熊':1.13,'虎':1.16,'雪豹':1.16})
LEVEL={'飞鸟':LIFT['飞鸟'],'灵体':LIFT['灵体']}                # how high each mesh rides
GAITS={  # cycles a second, swing, flex, leg pattern, bob, pitch
    'stand':(0,0,0,0,0,0),'lie':(0,0,0,0,0,0),'sniff':(.8,10,20,0,.008,0),'walk':(1.1,13,24,0,.014,0),
    'trot':(2.0,20,36,0,.026,0),'gallop':(2.5,28,48,1,.06,4),'bound':(2.2,24,48,2,.10,5)}
PATTERN={0:(0,math.pi,math.pi,0),1:(0,0,math.pi*.62,math.pi*.62),2:(0,0,math.pi*.3,math.pi*.3)}
BEAST={
    '鹿':{'觅食':dict(gait='stand',neck=-58,head=14,look=1,tail=.2,ear=.4),
          '饮水':dict(gait='stand',neck=-74,head=26,tail=.1),
          '游走':dict(gait='walk',neck=-14,head=6,tail=.5),
          '休憩':dict(gait='lie',neck=-4,head=6,breath=1,tail=.15,ear=.7),
          '嬉戏':dict(gait='bound',neck=6,head=-8,tail=1.3),
          '警觉':dict(gait='stand',neck=10,head=7,ear=1,tail=.8),
          '迁徙':dict(gait='gallop',neck=-6,head=4,tail=.5)},
    '狼':{'巡游':dict(gait='trot',neck=0,head=0,tail=.25),
          '游走':dict(gait='sniff',neck=-30,head=16,tail=.6),
          '休憩':dict(gait='lie',neck=2,head=2,breath=1,tail=.1,ear=.8),
          '嚎叫':dict(gait='stand',neck=40,head=32,tail=0,drop=-.05),
          '追猎':dict(gait='gallop',neck=-12,head=8,tail=.15,drop=-.06),
          '饮水':dict(gait='stand',neck=-50,head=22,tail=.2)},
    '灵体':{'游荡':dict(gait='walk',neck=-4,head=4,tail=.9,glow=.62),
           '聚灵':dict(gait='stand',neck=12,head=8,glow=1.,wave=1),
           '显形':dict(gait='stand',neck=22,head=14,glow=1.,rise=.5),
           '隐没':dict(gait='walk',neck=-26,head=12,glow=.2,rise=-.22)}}
DROP={'鹿':-.60,'狼':-.44}      # how far the body settles when lying down
HUES=(('玄|墨|乌|黑|夜',(.55,.55,.62)),('霜|雪|白|银|皎|素',(1.3,1.3,1.34)),('赤|红|焰|火|炎|朱|绯',(1.32,.74,.52)),
      ('金|黄|曦|晨|琥珀',(1.3,1.06,.6)),('青|碧|翠|玉|灵|幽|岚',(.74,1.22,.98)),('紫',(1.02,.82,1.34)),
      ('星|晶|蓝|月|幻',(.86,1.02,1.38)))

DEER=dict(
    body=[(-.66,.87,.05,.07),(-.56,.86,.15,.185),(-.40,.845,.185,.215),(-.18,.84,.19,.215),(.06,.845,.185,.21),
          (.30,.86,.175,.215),(.46,.885,.165,.225),(.56,.905,.115,.165)],
    neck=[(.44,0,.92),(.56,0,1.03),(.68,0,1.17),(.77,0,1.30),(.83,0,1.40)],neckWide=[.125,.10,.085,.078,.076],
    neckTall=[.145,.125,.105,.092,.086],
    head=[(.80,0,1.41),(.90,0,1.44),(1.00,0,1.415),(1.09,0,1.37),(1.16,0,1.325),(1.205,0,1.305)],
    headWide=[.072,.092,.088,.066,.048,.038],headTall=[.085,.105,.098,.072,.055,.042],
    nose=(1.215,0,1.305),eye=(.955,.083,1.455),
    ears=[(.815,.065,1.485),(.775,.155,1.575),(.745,.205,1.64)],earWide=[.03,.052,.01],earTall=[.014,.011,.004],
    front=((.42,.145,.84),(.415,.15,.50),(.405,.15,.13)),back=((-.43,.15,.84),(-.35,.155,.45),(-.27,.15,.105)),
    legWide=(.085,.046),tail=[(-.64,0,.94),(-.73,0,.89),(-.79,0,.81)],tailWide=[.045,.04,.018],tailTall=[.05,.045,.02],
    colours=((.62,.32,.12),(.80,.46,.20),(.94,.84,.64)),antler=(.835,0,1.49),antlerScale=1.)
WOLF=dict(
    body=[(-.68,.64,.05,.06),(-.56,.63,.14,.16),(-.38,.625,.165,.18),(-.14,.62,.17,.185),(.12,.62,.168,.185),
          (.34,.63,.16,.19),(.48,.65,.15,.20),(.56,.67,.105,.15)],
    neck=[(.40,0,.64),(.52,0,.72),(.62,0,.785),(.695,0,.83),(.745,0,.862)],neckWide=[.135,.125,.112,.10,.09],
    neckTall=[.16,.145,.13,.115,.104],
    head=[(.72,0,.875),(.80,0,.90),(.90,0,.905),(1.00,0,.885),(1.09,0,.86),(1.17,0,.845),(1.225,0,.838)],
    headWide=[.085,.115,.112,.088,.064,.042,.028],headTall=[.095,.125,.115,.092,.07,.05,.036],
    nose=(1.235,0,.835),eye=(.925,.095,.955),
    ears=[(.755,.075,.975),(.74,.135,1.085),(.725,.17,1.155)],earWide=[.042,.05,.008],earTall=[.014,.01,.003],
    front=((.38,.125,.63),(.37,.128,.34),(.355,.12,.10)),back=((-.44,.125,.63),(-.36,.13,.36),(-.29,.12,.09)),
    legWide=(.08,.05),tail=[(-.66,0,.69),(-.82,0,.60),(-.96,0,.47),(-1.06,0,.34),(-1.12,0,.24)],
    tailWide=[.055,.08,.078,.052,.016],tailTall=[.055,.08,.078,.052,.016],
    colours=((.33,.36,.42),(.52,.55,.60),(.86,.85,.82)),antler=None,antlerScale=1.)


def mirrored(points):
    return [(x,-y,z) for x,y,z in points]


def spirit(deer):
    """The spectral stag: the deer shape raised on longer legs, thinner and taller."""
    up=.12
    out=dict(deer)
    out['body']=[(x,z+up,w*.82,h*.84) for x,z,w,h in deer['body']]
    out['neck']=[(x,y,z+up) for x,y,z in deer['neck']]
    out['head']=[(x,y,z+up+.02) for x,y,z in deer['head']]
    out['nose']=(deer['nose'][0],0,deer['nose'][2]+up+.02)
    out['eye']=(deer['eye'][0],deer['eye'][1]*.9,deer['eye'][2]+up+.02)
    out['ears']=[(x,y,z+up+.02) for x,y,z in deer['ears']]
    out['front']=((deer['front'][0][0],deer['front'][0][1],.96),deer['front'][1],deer['front'][2])
    out['back']=((deer['back'][0][0],deer['back'][0][1],.96),deer['back'][1],deer['back'][2])
    out['tail']=[(x,y,z+up) for x,y,z in deer['tail']]
    out['legWide']=(.072,.04)
    out['antler']=(deer['antler'][0],0,deer['antler'][2]+up+.02)
    out['antlerScale']=1.25
    out['colours']=((.16,.72,.60),(.46,1.,.84),(.9,1.,.94))
    return out


SHAPES={'鹿':DEER,'狼':WOLF,'灵体':spirit(DEER)}


def pump(x):
    """Brief pulses from a sine, for glances, ear flicks and pecks."""
    return np.maximum(0.,np.sin(x))**6


def tint(name):
    """A species reads its own colour from the characters in its name."""
    out=np.ones(3)
    for words,shade in HUES:
        if re.search(words,name):
            out*=shade
    return out


class Skin:
    """Indexed rest mesh. x forward, y left, z up, feet at z=0.

    Every vertex carries its position, normal, colour, the bone it follows
    and how firmly. Triangles share vertices, so a whole herd skins a few
    thousand vertices per animal instead of three per corner.
    """

    def __init__(self):
        self.blocks=[]
        self.faces=[]
        self.count=0

    def push(self,points,normals,colour,bone,finish,weight=1.):
        points=np.asarray(points,'f').reshape(-1,3)
        weight=np.broadcast_to(np.asarray(weight,'f'),(len(points),))
        rows=np.concatenate((points,np.asarray(normals,'f').reshape(-1,3),
                             np.broadcast_to(np.asarray(colour,'f').reshape(-1,3),(len(points),3)),
                             np.stack((np.full(len(points),bone,'f'),weight,
                                       np.zeros(len(points),'f'),np.zeros(len(points),'f'),
                                       np.full(len(points),finish,'f')),axis=1)),axis=1)
        self.blocks.append(rows.astype('f'))
        self.count+=len(points)
        return self.count-len(points)

    def grid(self,base,rings,sides):
        v=base+np.arange(rings*sides).reshape(rings,sides)
        a=v[:-1]
        b=np.roll(a,-1,axis=1)      # the ring closes, the row of rings does not
        c=np.roll(v[1:],-1,axis=1)
        d=v[1:]
        self.faces.append(np.stack((a,b,c,a,c,d),axis=-1).reshape(-1,3))

    def loft(self,path,wide,tall,colour,bone,ref=(0,0,1),sides=12,finish=0,weight=1.):
        """Smooth tube along a path. `wide` and `tall` are the half axes of each ring.

        Each ring turns to stay across the path; `ref` names the direction
        its tall axis follows. `weight` says how firmly each ring follows its
        bone, so a neck can leave the shoulder without a crease.
        """
        path=np.asarray(path,'f')
        k=len(path)
        wide=np.broadcast_to(np.asarray(wide,'f'),(k,))
        tall=np.broadcast_to(np.asarray(tall,'f'),(k,))
        weight=np.repeat(np.broadcast_to(np.asarray(weight,'f'),(k,)),sides)
        tangent=np.empty_like(path)
        tangent[1:-1]=path[2:]-path[:-2]
        tangent[0]=path[1]-path[0]
        tangent[-1]=path[-1]-path[-2]
        tangent/=np.maximum(1e-9,np.linalg.norm(tangent,axis=1))[:,None]
        reference=np.asarray(ref,'f')
        up=reference-tangent*(tangent@reference)[:,None]
        weak=np.linalg.norm(up,axis=1)<1e-3
        if weak.any():
            other=np.array([1.,0.,0.]) if abs(reference[0])<.9 else np.array([0.,1.,0.])
            up[weak]=other-tangent[weak]*(tangent[weak]@other)[:,None]
        up/=np.maximum(1e-9,np.linalg.norm(up,axis=1))[:,None]
        side=np.cross(up,tangent)
        theta=np.arange(sides)*2*np.pi/sides
        p=(path[:,None,:]+side[:,None,:]*(wide[:,None]*np.cos(theta))[...,None]
           +up[:,None,:]*(tall[:,None]*np.sin(theta))[...,None])
        around=np.roll(p,-1,axis=1)-np.roll(p,1,axis=1)
        along=np.empty_like(p)
        along[1:-1]=p[2:]-p[:-2]
        along[0]=p[1]-p[0]
        along[-1]=p[-1]-p[-2]
        n=np.cross(around,along)
        n/=np.maximum(1e-9,np.linalg.norm(n,axis=2))[:,:,None]
        bare=np.linalg.norm(n,axis=2)<.5
        n[bare]=np.broadcast_to(tangent[:,None,:],n.shape)[bare]
        if callable(colour):
            c=colour(np.cos(theta)[None,:],np.sin(theta)[None,:],np.arange(k)[:,None])
        else:
            c=colour
        c=np.broadcast_to(np.asarray(c,'f'),(k,sides,3))
        base=self.push(p,n,c,bone,finish,weight)
        self.grid(base,k,sides)
        for end,direction in ((0,-1.),(k-1,1.)):
            if max(wide[end],tall[end])>.012:
                shade=c[end,0] if isinstance(c,np.ndarray) and c.ndim==3 else c
                at=self.push(path[end][None,:],tangent[end][None,:]*direction,shade,bone,finish)
                ring=base+end*sides+np.arange(sides)
                self.faces.append(np.stack((np.full(sides,at),ring,np.roll(ring,-1)),axis=-1))
        return base

    def ball(self,centre,radii,colour,bone,finish=0,sides=10,rings=6):
        """Smooth ellipsoid with normals taken from its own surface."""
        lat=np.linspace(-np.pi/2,np.pi/2,rings+2)[1:-1]
        theta=np.arange(sides)*2*np.pi/sides
        direction=np.stack((np.cos(lat)[:,None]*np.cos(theta)[None,:],
                            np.cos(lat)[:,None]*np.sin(theta)[None,:],
                            np.broadcast_to(np.sin(lat)[:,None],(rings,sides))),axis=-1)
        radius=np.asarray(radii,'f')
        centre=np.asarray(centre,'f')
        bottom=top=colour
        if callable(colour):
            # A coat is painted by how much of the surface faces up.
            bottom=colour(0.,-1.,None)
            top=colour(0.,1.,None)
            colour=colour(direction[...,0],direction[...,2],np.zeros((rings,1)))
        p=centre+direction*radius
        n=direction/radius
        n/=np.maximum(1e-9,np.linalg.norm(n,axis=2))[:,:,None]
        first=self.push(centre-[0,0,radius[2]],[0,0,-1.],bottom,bone,finish)
        base=self.push(p,n,colour,bone,finish)
        last=self.push(centre+[0,0,radius[2]],[0,0,1.],top,bone,finish)
        self.grid(base,rings,sides)
        ring=base+np.arange(sides)
        self.faces.append(np.stack((np.full(sides,first),np.roll(ring,1),ring),axis=-1))
        top=base+(rings-1)*sides+np.arange(sides)
        self.faces.append(np.stack((np.full(sides,last),top,np.roll(top,-1)),axis=-1))
        return base

    def mesh(self):
        return np.concatenate(self.blocks),np.concatenate(self.faces).astype('i4')


def coat(colours):
    """Fur shaded from a dark back to a pale belly, by how much of a ring faces up."""
    back,flank,belly=(np.asarray(c,'f') for c in colours)
    def paint(cos,sin,k):
        sin=np.asarray(sin)
        low=np.clip((sin+.55)/.9,0,1)
        high=np.clip((sin-.1)/.75,0,1)
        c=belly+(flank-belly)*(low*low*(3-2*low))[...,None]
        return c+(back-flank)*(high*high*(3-2*high))[...,None]
    return paint


def blank():
    """An empty rig: 32 joints, each with a pivot, an axis and a parent."""
    pivot=np.zeros((BONES,3),'f')
    axis=np.zeros((BONES,4),'f')
    axis[:,3]=-1
    return pivot,axis


def limb(s,bone,leg,fur,dark,wide,finish):
    """One leg: shoulder to knee, knee to ankle, ankle to the ground."""
    hip,knee,ankle=leg
    s.loft([hip,(np.array(hip)+knee)/2,knee],(wide,.8*wide,.58*wide),(1.25*wide,1.05*wide,.62*wide),fur,bone,ref=(1,0,0),weight=(0,.75,1))
    s.ball(knee,(.6*wide,)*3,fur,bone+4)
    s.loft([knee,(np.array(knee)+ankle)/2,ankle],(.56*wide,.4*wide,.3*wide),(.6*wide,.42*wide,.31*wide),fur,bone+4,ref=(1,0,0),weight=(0,.8,1))
    s.loft([ankle,(np.array(ankle)+[0,0,-ankle[2]*.5]),(ankle[0]+.02,ankle[1],0.)],
           (.31*wide,.33*wide,.38*wide),(.32*wide,.35*wide,.36*wide),dark,bone+8,ref=(1,0,0),finish=finish,weight=(0,.8,1))


def antler(s,origin,bone,colour,finish,scale):
    """A branched beam with three tines on each side."""
    for side in (1,-1):
        x,y,z=origin
        def path(points):
            return [(x+a*scale,y+side*b*scale,z+c*scale) for a,b,c in points]
        radii=(.027,.022,.017,.012,.004)
        s.loft(path([(0,0,0),(-.035,.055,.11),(-.07,.105,.23),(-.09,.145,.35),(-.08,.17,.46)]),radii,radii,colour,bone,ref=(1,0,0),finish=finish)
        for tine in (((-.02,.03,.07),(.065,.075,.17),(.115,.09,.23)),
                     ((-.053,.08,.175),(.01,.135,.29),(.04,.155,.365)),
                     ((-.08,.125,.29),(-.045,.17,.40),(-.025,.18,.475))):
            s.loft(path(tine),(.017,.01,.003),(.017,.01,.003),colour,bone,ref=(1,0,0),finish=finish)


def ribbon(start,side):
    """Points along a trail of light that streams behind the spectral stag."""
    points=[np.asarray(start,'f')]
    for step in ((-.26,.06,.14),(-.3,.12,.1),(-.32,.1,.2)):
        points.append(points[-1]+np.array(step)*[1,side,1])
    return points


def quad_rig(j,trails):
    """Deer, wolf and the spectral stag: four three-part legs, neck, head, ears, tail."""
    pivot,axis=blank()
    axis[0]=(0,1,0,-1)
    for name,bone in (('neck',13),('head',14),('earL',15),('earR',16),('tail',17),('tailTip',18)):
        pivot[bone]=j[name]
    axis[13]=(0,-1,0,-1)       # negative lowers the head
    axis[14]=(0,-1,0,13)       # positive lifts the muzzle
    axis[15]=(1,0,0,14)
    axis[16]=(-1,0,0,14)
    axis[17]=(0,0,1,-1)
    axis[18]=(0,0,1,17)
    # Legs swing forward at the hip, then flex: a knee bends back, a hock bends forward.
    for i,leg in enumerate(j['legs']):
        front=i<2
        for level in range(3):
            bone=1+i+4*level
            pivot[bone]=leg[level]
            axis[bone]=(0,1 if level and front else -1,0,-1 if level==0 else bone-4)
    for base,points in trails:
        for level,point in enumerate(points[:3]):
            pivot[base+level]=point
            axis[base+level]=(0,1 if level!=1 else 0,0 if level!=1 else 1,-1 if level==0 else base+level-1)
    return pivot,axis


def beast(form):
    """Deer, wolf and the spectral stag share one quadruped rig."""
    d=SHAPES[form]
    ghost=form=='灵体'
    s=Skin()
    fur=coat(d['colours'])
    dark=(.45,1.,.9) if ghost else (.14,.12,.11)
    ivory=(1.,1.,.92) if ghost else (.95,.88,.70)
    keratin=3 if ghost else 2
    s.loft([(x,0,z) for x,z,_,_ in d['body']],[w for _,_,w,_ in d['body']],[h for _,_,_,h in d['body']],fur,0,sides=16)
    s.loft(d['neck'],d['neckWide'],d['neckTall'],fur,13,ref=(0,1,0),weight=(0,.55,1,1,1))
    s.loft(d['head'],d['headWide'],d['headTall'],fur,14,ref=(0,1,0),weight=(0,.6,1,1,1,1,1)[:len(d['head'])])
    for side,bone in ((1,15),(-1,16)):
        s.ball((d['eye'][0],side*d['eye'][1],d['eye'][2]),(.027,)*3,dark,14,3 if ghost else 1)
        if not ghost:
            s.ball((d['eye'][0]+.011,side*(d['eye'][1]+.014),d['eye'][2]+.012),(.008,)*3,(1.,1.,1.),14,0)
        s.loft([(x,side*y,z) for x,y,z in d['ears']],d['earWide'],d['earTall'],fur,bone,ref=(1,0,0),sides=8)
    s.ball(d['nose'],(.03,.04,.035),dark,14,keratin)
    legs=[d['front'],mirrored(d['front']),d['back'],mirrored(d['back'])]
    for i,leg in enumerate(legs):
        limb(s,1+i,leg,fur,dark,d['legWide'][0],keratin)
    tail=d['tail']
    split=len(tail)//2
    s.loft(tail[:split+1],d['tailWide'][:split+1],d['tailTall'][:split+1],fur,17,ref=(1,0,0),weight=(0,.9,1)[:split+1])
    if len(tail)>3:
        s.loft(tail[split:],d['tailWide'][split:],d['tailTall'][split:],fur,18,ref=(1,0,0),weight=(0,.8,1,1)[:len(tail)-split])
    if d['antler']:
        antler(s,d['antler'],14,ivory,keratin,d['antlerScale'])
    trails=[]
    if ghost:
        light=(.62,1.,.9)
        for base,start,side in ((19,(.30,.09,d['body'][5][1]+.2),1),(22,(.30,-.09,d['body'][5][1]+.2),-1),(25,tail[-1],1)):
            points=ribbon(start,side)
            trails.append((base,points))
            for level in range(3):
                a,b=points[level],points[level+1]
                s.loft([a,(a+b)/2,b],(.034,.026,.016),(.005,.004,.003),light,base+level,ref=(0,1,0),sides=8,finish=3,weight=(0,.7,1))
    joints=dict(neck=d['neck'][1],head=d['neck'][-1],earL=d['ears'][0],earR=mirrored(d['ears'][:1])[0],
                tail=tail[0],tailTip=tail[split],legs=legs)
    return s.mesh(),quad_rig(joints,trails)


def crane(perched):
    """A red-crowned crane on the wing, or standing with folded wings."""
    s=Skin()
    white=np.array((.95,.94,.90))
    black=np.array((.12,.11,.10))
    beak=(.46,.45,.38)
    z0=.74 if perched else 0.
    body=[(-.52,.005,.03,.04),(-.38,.02,.085,.095),(-.18,.03,.125,.125),(.05,.03,.13,.13),(.25,.03,.11,.115),(.38,.04,.065,.075)]
    s.loft([(x,0,z+z0) for x,z,_,_ in body],[b[2] for b in body],[b[3] for b in body],white,0,sides=14)
    pivot,axis=blank()
    axis[0]=(0,1,0,-1) if perched else (1,0,0,-1)
    if perched:
        for side in (1,-1):
            wing=[(.16,.105,.075),(-.06,.145,.085),(-.30,.135,.06),(-.50,.085,.02)]
            s.loft([(x,side*y,z+z0) for x,y,z in wing],[.095,.12,.10,.03],[.022,.024,.018,.005],
                   lambda cos,sin,k:white+(black-white)*np.clip((k-1.3)/.7,0,1)[...,None],0,ref=(0,1,0))
        for side,bone in ((1,1),(-1,2)):
            hip,knee,ankle=(-.14,.055,z0-.10),(-.09,.055,z0*.55),(-.055,.055,.105)
            s.loft([hip,(np.array(hip)+knee)/2,knee],[.026,.022,.018],[.026,.022,.018],black,bone,ref=(1,0,0),weight=(0,.7,1))
            s.loft([knee,(np.array(knee)+ankle)/2,ankle],[.017,.014,.012],[.017,.014,.012],black,bone+2,ref=(1,0,0),weight=(0,.8,1))
            s.loft([(ankle[0],side*ankle[1],.02),(.10,side*.06,.01)],[.012,.055],[.009,.003],black,bone+4,ref=(0,0,1),sides=8,weight=(0,1))
            # A bird swings its thigh forward and folds its ankle backwards.
            for level,(point,sign) in enumerate(((hip,-1),(knee,1),(ankle,-1))):
                pivot[bone+2*level]=point
                axis[bone+2*level]=(0,sign,0,-1 if level==0 else bone+2*level-2)
        lower=[(.28,0,z0+.05),(.36,0,z0-.02),(.44,0,z0-.06),(.52,0,z0),(.58,0,z0+.14)]
        upper=[(.52,0,z0),(.58,0,z0+.14),(.64,0,z0+.36),(.70,0,z0+.60),(.76,0,z0+.82),(.80,0,z0+.94)]
        s.loft(lower,(.06,.05,.045,.042,.04),(.06,.05,.045,.042,.04),black,7,ref=(0,1,0),weight=(0,.5,1,1,1))
        s.loft(upper,(.042,.04,.038,.038,.042,.046),(.042,.04,.038,.038,.042,.046),black,8,ref=(0,1,0),weight=(0,.5,1,1,1,1))
        head=(.90,0,z0+.97)
        tip=9
        pivot[7]=(.30,0,z0+.04)
        pivot[8]=(.52,0,z0)
        pivot[9]=(.80,0,z0+.94)
        crown,eye,bill=(.87,0,z0+1.043),(.925,.068,z0+.987),[(.97,0,z0+.968),(1.17,0,z0+.948),(1.36,0,z0+.918)]
        tail=[(-.46,0,z0+.02),(-.72,0,z0-.01),(-.95,0,z0-.05)]
        pivot[10]=(-.45,0,z0+.01)
    else:
        for side,base in ((1,1),(-1,4)):
            inner=[(.02,.09,.05),(0,.35,.07),(-.04,.62,.075)]
            outer=[(-.04,.62,.075),(-.07,.92,.07),(-.10,1.20,.065)]
            s.loft([(x,side*y,z) for x,y,z in inner],[.27,.25,.23],[.014]*3,white,base,ref=(0,0,1))
            s.loft([(x,side*y,z) for x,y,z in outer],[.23,.21,.17],[.012]*3,
                   lambda cos,sin,k:white+(black-white)*np.clip((cos+.3)/.6,0,1)[...,None],base+1,ref=(0,0,1),weight=(0,.8,1))
            for f in range(8):
                a=(-.13-.028*f,side*(1.17+.05*f),.062)
                b=(-.74+.026*f,side*(1.40+.072*f),.05)
                s.loft([a,(np.array(a)+b)/2,b],[.042,.038,.01],[.006]*3,black,base+2,ref=(0,0,1),sides=8,weight=(0,.8,1))
            # Flap about the body axis: the same angle lifts both wings.
            for level,point in enumerate((inner[0],outer[0],outer[-1])):
                pivot[base+level]=(point[0],side*point[1],point[2])
                axis[base+level]=(side,0,0,-1 if level==0 else base+level-1)
        for side,bone in ((1,11),(-1,12)):
            a=(-.16,.05,-.09)
            then=(-.98,.05,-.125)
            mid=[(a[0]-.29,a[1],-.115),(then[0]-.18,then[1],-.125)]
            s.loft([a,mid[0],mid[1],then],[.021,.017,.013,.011],[.021,.017,.013,.011],black,bone,weight=(0,.8,1,1))
            s.loft([then,(then[0]-.15,then[1],-.135)],[.012,.05],[.006,.003],black,bone+2,ref=(0,0,1),sides=8,weight=(0,1))
            pivot[bone]=(a[0],side*a[1],a[2])
            pivot[bone+2]=(then[0],side*then[1],then[2])
            axis[bone]=(0,-1,0,-1)
            axis[bone+2]=(0,-1,0,bone)
        lower=[(.30,0,.07),(.48,0,.12),(.68,0,.17),(.86,0,.21),(1.00,0,.235)]
        s.loft(lower,(.062,.05,.045,.043,.046),(.062,.05,.045,.043,.046),black,7,ref=(0,1,0),weight=(0,.55,1,1,1))
        head=(1.07,0,.245)
        tip=8
        pivot[7]=(.34,0,.085)
        pivot[8]=(1.0,0,.235)
        crown,eye,bill=(1.04,0,.318),(1.095,.068,.262),[(1.14,0,.243),(1.34,0,.238),(1.53,0,.232)]
        tail=[(-.46,0,.02),(-.72,0,0.),(-.96,0,-.035)]
        pivot[10]=(-.45,0,.01)
    for bone,parent in (((7,-1),(8,7),(9,8),(10,-1)) if perched else ((7,-1),(8,7),(10,-1))):
        axis[bone]=(0,-1,0,parent)       # negative lowers the head or the tail
    s.loft(tail,[.05,.14,.21],[.016,.01,.005],white,10,ref=(0,0,1))
    s.ball(head,(.10,.075,.072),black,tip)
    s.ball(crown,(.04,.034,.02),(.86,.17,.10),tip,2)
    for side in (1,-1):
        s.ball((eye[0],side*eye[1],eye[2]),(.014,)*3,(.05,.045,.04),tip,1)
    s.loft(bill,[.028,.02,.003],[.026,.018,.003],beak,tip,finish=2)
    return s.mesh(),(pivot,axis)


def human(gear=''):
    """Upright, +X forward. Arms and head follow the spine, not the knees."""
    s=Skin()
    robe=coat(((.22,.25,.34),(.32,.36,.46),(.58,.57,.52)))
    skin=np.array((.78,.58,.44))
    straw=np.array((.78,.66,.38))
    dark=np.array((.24,.22,.20))
    pivot,axis=blank()
    def hinge(bone,point,parent=-1):
        pivot[bone]=point
        axis[bone]=(0,1,0,parent)
    hinge(0,(0,0,.43))
    hinge(13,(0,0,.787),0)
    hinge(14,(0,0,.85),13)
    s.loft([(0,0,.32),(0,0,.45),(0,0,.60),(0,0,.75),(0,0,.79)],
           (.148,.128,.114,.15,.103),(.105,.096,.095,.099,.075),robe,0,sides=14)
    s.loft([(0,0,.48),(0,0,.515)],(.131,.129),(.102,.101),dark,0)
    s.loft([(0,0,.77),(0,0,.86)],(.07,.056),(.06,.054),skin,13)
    s.ball((0,0,.91),(.074,.072,.085),skin,14)
    s.ball((-.028,0,.939),(.066,.078,.072),dark,14)
    if gear=='军队':
        metal=np.array((.34,.37,.4))
        gold=np.array((.89,.66,.27))
        s.loft([(0,0,.918),(0,0,.95),(0,0,1.01),(0,0,1.047)],
               (.119,.11,.089,.015),(.117,.109,.083,.014),metal,14,sides=16)
        s.ball((0,0,1.064),(.024,.024,.046),gold,14)
        for z in (.52,.59,.66,.73):
            s.loft([(0,0,z),(0,0,z+.056)],(.16,.159),(.115,.115),metal,0,sides=14)
            s.loft([(0,0,z),(0,0,z+.009)],(.161,.161),(.116,.116),gold,0,sides=14)
        # The round shield follows the forearm, the lance pivots with the right hand.
        s.ball((.034,.226,.437),(.169,.035,.192),dark,5,sides=16)
        s.ball((.034,.244,.437),(.156,.033,.174),gold,5,sides=16)
        s.ball((.034,.252,.437),(.137,.031,.153),metal,5,sides=16)
        s.ball((.034,.278,.437),(.04,.024,.04),gold,5)
        s.loft([(-.23,-.19,.375),(.83,-.19,.46)],.013,.013,(.47,.28,.115),6,sides=8)
        s.loft([(.8,-.19,.457),(.87,-.19,.463),(.99,-.19,.473)],
               (.016,.038,.002),(.016,.028,.002),gold,6,sides=8)
    else:
        s.loft([(0,0,.961),(0,0,.974),(0,0,1.03),(0,0,1.055)],
               (.16,.168,.079,.017),(.16,.168,.079,.017),straw,14,sides=16)
    if gear=='商队':
        basket=np.array((.65,.38,.14))
        s.loft([(-.18,0,.405),(-.18,0,.72),(-.18,0,.82)],
               (.087,.108,.114),(.145,.182,.183),basket,0,sides=12)
        for z in (.445,.61,.757,.812):
            s.loft([(-.18,0,z),(-.18,0,z+.021)],.12,.19,dark,0,sides=12)
        for side in (-1,1):
            s.ball((-.18,.078*side,.843),(.104,.075,.071),straw,0)
            s.loft([(-.18,.1*side,.68),(.015,.11*side,.804),(.113,.09*side,.72),(.111,.09*side,.49)],.012,.017,basket,0)
        s.loft([(-.18,0,.58),(-.18,0,1.35)],.012,.012,dark,0,sides=6)
        s.loft([(-.18,0,1.33),(-.38,0,1.306),(-.49,.04,1.28)],
               (.013,.012,.001),(.09,.055,.002),(.95,.37,.064),0,ref=(0,0,1),sides=6)
    for side,arm in ((1,1),(-1,2)):
        leg=arm+2
        shoulder=(0,.133*side,.74)
        elbow=(0,.171*side,.575)
        hand=(0,.19*side,.408)
        hip=(0,.067*side,.43)
        knee=(0,.073*side,.237)
        ankle=(0,.08*side,.052)
        hinge(arm,shoulder,0)
        hinge(arm+4,elbow,arm)
        hinge(leg,hip)
        hinge(leg+4,knee,leg)
        hinge(leg+8,ankle,leg+4)
        s.loft([shoulder,elbow],(.057,.044),(.05,.045),robe,arm,ref=(1,0,0))
        s.ball(elbow,(.044,)*3,robe,arm)
        s.loft([elbow,hand],(.044,.038),(.045,.038),robe,arm+4,ref=(1,0,0))
        s.ball((0,.19*side,.392),(.031,)*3,skin,arm+4)
        s.loft([hip,knee],(.053,.046),(.054,.046),dark,leg,ref=(1,0,0))
        s.ball(knee,(.046,)*3,dark,leg)
        s.loft([knee,ankle],(.046,.035),(.046,.034),dark,leg+4,ref=(1,0,0))
        s.ball((.022,.08*side,.031),(.074,.044,.032),dark,leg+8)
    return s.mesh(),(pivot,axis)


@functools.lru_cache(maxsize=None)
def model(mesh):
    """The rest mesh of one kind: (vertices, triangles) and its (pivots, axes).

    A vertex is position, normal, colour, two bone influences with weights
    and a finish tag. Blender-baked meshes are preferred; the procedural
    loft stands in when they are missing.
    """
    baked=BAKED/(SKINS.get(mesh,mesh)+'.npz')
    if baked.exists():
        data=np.load(baked)
        return ((data['verts'],data['faces']),(data['pivot'],data['axis']))
    if mesh=='人':
        return human()
    if mesh in SHAPES:
        return beast(mesh)
    if mesh in SKINS:raise FileNotFoundError(baked)
    return crane(mesh=='栖鸟')


def rig(mesh):
    return model(mesh)[1]


def schedule(w,n,phase=0.,steps=None):
    """Sample available poses from learned activity without changing the world."""
    s=w.wildlife[n]
    form=s['form']
    x,y=s['xy']
    k=w.size//2
    i,j=int(np.clip(round(y)+k,0,w.size-1)),int(np.clip(round(x)+k,0,w.size-1))
    code=(int(w.seed)*2654435761+n*40503+((j+3)*73856093^(i+5)*19349663))&0xffffffff
    ice=float(w.regional[i,j,0]) if w.regional is not None else 0.
    land=ecology.climate(w)
    shore=ice<.5 and land['land'][max(0,i-1):i+2,max(0,j-1):j+2].min()<=0.
    ground=form in ('鹿','狼')
    seeking=(ground and s['kind']=='种群' and
             ((s.get('niche') and ecology.fitness(w,s,i,j)<.1) or
              (form=='鹿' and (w.plants[i,j]<.03 or ice>.7))))
    if steps is None:steps=w.steps
    moved=0<=steps-s.get('moved',-PERIOD)<PERIOD
    mesh=appearance(s)
    def chosen(block):
        import foodweb
        draw=((code+block*0x9E3779B1)&0xffffffff)/4294967296
        name=foodweb.motion(s,ACTS[form],w.sky_days,draw)
        if ground and moved:return '迁徙'
        if seeking:return '寻栖' if block%3 else '游走'
        if ground and name=='迁徙':name='游走'
        if name=='嚎叫' and mesh!='狼':name='巡游'
        if name=='嬉戏' and mesh=='野牛':name='游走'
        if form=='鹿' and name=='嬉戏' and (ice>.5 or shore):
            return '游走' if ice>.5 else '饮水'
        if form=='狼' and name=='游走' and shore:
            return '饮水'
        if form=='飞鸟' and ice>.6 and name!='迁徙':
            return '迁徙'
        if form==GHOST and name=='聚灵':
            # Rich spiritual energy calls the stag fully into being.
            return '显形' if w.energy>=60 else '隐没' if w.energy<6 else name
        return name
    block=int(steps)//PERIOD
    now,old=chosen(block),chosen(block-1)
    def hunting(p,q):
        if not ecology.can_hunt(w,p,q):return False
        habit=p.get('habit')
        if not habit:return True
        activity=habit['clock'][round(w.sky_days*4)%4]
        return ecology.roll(w.seed,block,*p['xy'])<activity
    if form=='鹿' and any(hunting(o,s) for o in w.wildlife):
        now=old='警觉'
    if form=='狼' and any(hunting(s,o) for o in w.wildlife):
        return '追猎','追猎',1.
    return now,old,min(1.,(steps%PERIOD+phase)/1.5)


class Motion:
    """Gait phase carried from frame to frame. Presentation only, never saved."""

    def __init__(self):
        self.world=None
        # Wildlife takes the low slots, settlement residents start at 64 and
        # may fill a whole 256-row budget.
        self.phase=np.zeros(512)
        self.trails={}

    def advance(self,w,n,dt,speed):
        if self.world is not w:
            self.world=w
            self.phase[:]=0
            self.trails.clear()
        self.phase[n]=(self.phase[n]+dt*speed*2*math.pi)%(2*math.pi)
        return self.phase[n]


    def steer(self,key,x,y,yaw,size,seed,t,dt,action):
        """Follow an action's destination without teleporting on a change of mind.
        One stride covers twice its reach during the planted 62% of the cycle.
        """
        last=self.trails.get(key)
        if last is None or t-last[0]>.65 or t<last[0] or math.hypot(x-last[1],y-last[2])>.1:
            return x,y,yaw,seed*math.tau,0.
        _,ox,oy,heading,phase,stride=last
        if dt<=0:return last[1:]
        dt=min(dt,.09)
        gap=math.hypot(x-ox,y-oy)/size
        if gap>.071:yaw=math.atan2(y-oy,x-ox)
        elif action not in ('警觉','嚎叫'):yaw=heading
        turn=math.remainder(yaw-heading,math.tau)
        limit=dt*(1.6+seed)
        heading+=min(limit,max(-limit,turn))
        run=action in ('追猎','迁徙','嬉戏')
        pace=(1.64 if run else .89)*(.88+.24*seed)
        # Shorten the step before coming to a halt or negotiating a turn.
        reach=min(.19 if run else .133,max(0.,gap-.029)*.59)*max(0.,math.cos(turn))
        stride+=(reach-stride)*min(1.,dt*8.)
        if stride<.002:stride=0.
        distance=min(gap,dt*pace*2.*stride/.62)
        if stride:phase=(phase+distance*.62/(2.*stride)*math.tau)%math.tau
        return ox+size*distance*math.cos(heading),oy+size*distance*math.sin(heading),heading,phase,stride


@functools.lru_cache(maxsize=96)
def trunks(seed,x,y):
    from stream import instances,FIR_GRID
    return instances(seed,x,y,True).reshape(FIR_GRID,FIR_GRID,3).tolist()


def avoid_trees(w,x,y,size,yaw):
    """Keep a capsule around the animal clear of the seeded nearby trunks."""
    from stream import FIR_GRID,SPAN
    step=SPAN/FIR_GRID
    r=.45*size+.00044
    a,b=math.cos(yaw),math.sin(yaw)
    k=w.size//2
    margin=r+size*.83
    for i in range(math.floor((x-margin)/step),math.floor((x+margin)/step)+1):
        for j in range(math.floor((y-margin)/step),math.floor((y+margin)/step)+1):
            tx,ty,rand=trunks(w.seed,i//FIR_GRID,j//FIR_GRID)[i%FIR_GRID][j%FIR_GRID]
            dx,dy=x-tx,y-ty
            along=max(-.83*size,min(size*.56,a*dx+b*dy))
            u,v=dx-a*along,dy-b*along
            dist=math.hypot(u,v)
            if dist>=r or max(abs(tx),abs(ty))>=w.radius-.012:continue
            if w.plants[k+round(ty*UNIT),k+round(tx*UNIT)]<.084+.235*rand:continue
            if dist<1e-8:u,v,dist=-b*1e-8,a*1e-8,1e-8
            x+=u*(r/dist-1.)
            y+=v*(r/dist-1.)
    return x,y


def quad_pose(form,act,t,phi,seed):
    """Joint angles in degrees of one action, for animals at animation time t."""
    table=BEAST[form]
    p=table.get(act) or table[ACTS[form][0]]
    out=np.zeros((len(t),BONES),'f')
    _,swing,knee,pattern,bob,pitch=GAITS[p['gait']]
    turn=t*6.28+seed*6.28
    lying=p['gait']=='lie'
    for i in range(4):
        front=i<2
        if lying:
            out[:,1+i]=42 if front else 38
            out[:,5+i]=118 if front else -124
            out[:,9+i]=-34 if front else 26
            continue
        a=phi+PATTERN[pattern][i]
        lift=knee*np.maximum(0,np.cos(a))
        out[:,1+i]=swing*np.sin(a)
        out[:,5+i]=lift
        out[:,9+i]=-lift*.6
    glance=p.get('look',0)*pump(turn*.42)*46
    out[:,13]=p['neck']+glance+(2*np.sin(phi*2) if pattern else 0)
    out[:,14]=p['head']+glance*.4+2*np.sin(turn*1.9)
    ear=p.get('ear',.5)
    out[:,15]=16*ear*(pump(turn*.37)-pump(turn*.29))
    out[:,16]=16*ear*(pump(turn*.33+2.)-pump(turn*.27+1.))
    sway=22*p.get('tail',.5)
    out[:,17]=sway*np.sin(turn*2.6)
    out[:,18]=sway*1.3*np.sin(turn*2.6+.9)
    out[:,0]=pitch*.9*np.sin(phi*2+.6)
    out[:,ROOT+2]=((DROP[form] if lying else 0.)+p.get('drop',0.)+p.get('rise',0.)
                   +bob*pump(phi*2+.6)+p.get('breath',0)*.02*np.sin(turn*1.5))
    out[:,31]=p.get('glow',0.)
    if form==GHOST:
        wave=13*p.get('wave',.6)
        for w in range(3):
            for level in range(3):
                out[:,19+w*3+level]=wave*np.sin(turn*1.3+w*1.7+level*.9)
        out[:,ROOT+2]+=.1+.05*np.sin(turn*1.1)
    return out


def grounded_pose(mesh,act,t,phase,seeds,reach=None):
    """Plant the supporting hoof and recover the swinging one via two-link IK."""
    pivot,_=rig(mesh)
    out=np.zeros((len(t),BONES),'f')
    grazing=act in ('觅食','饮水')
    still=act in ('休憩','警觉','嚎叫')
    heavy=mesh in ('野牛','棕熊')
    run=act in ('追猎','迁徙','嬉戏') and not heavy
    # Each individual breathes, scans and flicks its ears on its own clock.
    beat=t*(1.12+.31*seeds)+seeds*14.
    scan=pump(.63*beat+.81)
    look=.5+.5*np.sin(.83*beat)
    stand=np.ones_like(t) if still else (scan*.9 if grazing else np.zeros_like(t))
    if grazing:
        # Bind-pose neck and poll angles differ, especially between a bison
        # and a horse. Calibrated against the lowest point of each muzzle.
        feed,poll={'野牛':(-45,-8),'野马':(-71,45),'鹿':(-85,47),'藏羚':(-97,44),
                   '岩羊':(-88,38),'雪兔':(-67,47),'狼':(-68,34),'赤狐':(-66,29),
                   '棕熊':(-73,21),'虎':(-75,30),'雪豹':(-72,29)}[mesh]
        out[:,13]=(feed+2.2*np.sin(beat*1.8))*(1.-.91*stand)
        out[:,14]=poll*(1.-stand)+1.8*np.sin(beat*4.1)
    else:
        angle={'警觉':8,'休憩':-18,'嚎叫':27,'追猎':-10,'游走':-10}.get(act,-4)
        out[:,13]=angle+3.2*np.sin(beat)+1.4*np.sin(2*phase)
        out[:,14]=(24 if act=='嚎叫' else -3)+3*np.cos(beat*1.51)
    out[:,19]=(9+13*scan)*np.sin(.69*beat+seeds)
    out[:,15]=19*pump(beat*1.96)-13*pump(beat*1.26+.54)
    out[:,16]=18*pump(beat*1.41+.91)-12*pump(beat*1.71+2.61)
    out[:,17]=(13+23*scan)*np.sin(beat*1.51)
    out[:,18]=19*np.sin(beat*1.51-.84)
    stride=(.0 if still else .043 if grazing else .178 if run else .121)*(1.-stand)
    lift=(.0 if still else .039 if grazing else .154 if run else .086)*(1.-stand)
    if reach is not None:
        stride=reach
        lift=reach*(.82 if run else .66)
    out[:,ROOT+1]=(.005+.012*(1.-stand))*np.sin(phase)
    out[:,ROOT+2]=-.007+.002*np.sin(beat*2.)-stride**2*.58+stride*.04*np.sin(phase*2.)
    # Four beats in a walk and diagonal pairs in a trot. Positive forward
    # angles rotate around -Y, front knees use the opposite axis.
    for i,lag in enumerate((0.,.50,.50 if run else .71,0. if run else .21)):
        u=(phase/math.tau+lag)%1.
        recovery=np.clip((u-.62)/.38,0.,1.)
        reach=np.where(u<.62,1.-2.*u/.62,-np.cos(math.pi*recovery))
        up=np.sin(math.pi*recovery)**2
        hip,knee,ankle=pivot[[i+1,i+5,i+9]][:,[0,2]]
        v1,v2=knee-hip,ankle-knee
        l1,l2=map(np.linalg.norm,(v1,v2))
        dx=ankle[0]-hip[0]+reach*stride+stand*.008*np.sin(beat*.54+i*1.93)
        dz=hip[1]-ankle[1]+out[:,ROOT+2]-lift*up
        distance=np.clip(np.hypot(dx,dz),abs(l1-l2)+1e-5,l1+l2-1e-5)
        center=np.arctan2(dx,dz)
        side=-1. if i<2 else 1.
        def arc(a,b):
            return np.arccos(np.clip((a*a+distance**2-b*b)/(2*a*distance),-1.,1.))
        one=center+side*arc(l1,l2)-math.atan2(v1[0],-v1[1])
        two=center-side*arc(l2,l1)-math.atan2(v2[0],-v2[1])
        out[:,1+i]=np.degrees(one)
        out[:,5+i]=side*np.degrees(two-one)
        out[:,9+i]=side*(-np.degrees(two)-up*lift*140.)
    return out


def bird_pose(mesh,act,t,seed):
    """A crane on the wing, or standing, for animals at animation time t."""
    out=np.zeros((len(t),BONES),'f')
    turn=t*6.28+seed*6.28
    if mesh=='飞鸟':
        if act=='迁徙':
            flap=34*np.sin(turn*.9)
            out[:,ROOT+2]=.05*np.cos(turn*1.8)
        else:
            burst=np.clip(((t+seed*5.)%8.)/2.,0,1)
            flap=3+6*np.sin(turn*.12)+36*np.sin(np.pi*burst)*np.sin(turn*1.02)*(burst<1)
        for base in (1,4):
            out[:,base]=flap
            out[:,base+1]=flap*.5-4-3*np.sin(turn*.2)
            out[:,base+2]=flap*.3-8-2*np.sin(turn*.17)
        out[:,0]=10+4*np.sin(turn*.2)             # bank into the circle
        out[:,7]=-4+3*np.sin(turn*.5)
        out[:,8]=3*np.sin(turn*.5+.5)
        return out
    feeding=act=='觅食'
    peck=pump(turn*1.1)*(1. if feeding else 0.)
    out[:,9]=12*(pump(turn*.21)-pump(turn*.17))+34*peck
    out[:,8]=-8*pump(turn*.11)-(16. if feeding else 0.)-16*pump(turn*1.1+.4)
    out[:,7]=-(10. if feeding else 0.)-8*peck
    out[:,10]=8*pump(turn*.3)
    if feeding:
        for bone in (1,2):
            a=turn*.55+(0 if bone==1 else math.pi)
            out[:,bone]=9*np.sin(a)
            out[:,bone+2]=14*np.maximum(0,np.cos(a))
    return out


def layout(w,target,zoom,tracked,motion,t,dt,phase=0.,steps=None):
    """Every herd near the target: site, look and pose rows grouped by mesh.

    A herd keeps a loose formation that turns with its line of travel. Each
    action moves it on its own ellipse around the home cell, so herds are seen
    to graze in place, wander, migrate or circle overhead. Ground animals never
    stand in water or beyond the slab. While paused the view passes a real-time
    step count so the action schedule keeps moving.
    """
    k=w.size//2
    groups={mesh:[] for mesh in MESHES}
    herds=[]
    for n,s in enumerate(w.wildlife):
        if s['count']<=0:
            continue
        home=np.array(s['xy'])/UNIT
        if n!=tracked and math.hypot(home[0]-target[0],home[1]-target[1])>zoom*9+.09:
            continue
        act,previous,mix=schedule(w,n,phase,steps)
        form=s['form']
        def speed(action):
            if form not in BEAST:return .6
            if action=='寻栖' or (form=='狼' and action=='迁徙'):return GAITS['walk'][0]
            return GAITS[BEAST[form][action]['gait']][0]
        rate=speed(previous)*(1-mix)+speed(act)*mix
        if form in ('鹿','狼'):
            rate=np.clip(rate*.81,.21,1.65)*(.71 if appearance(s) in ('野牛','棕熊') else 1.)
        phi=motion.advance(w,n,dt,rate)
        mesh=appearance(s)
        height=0.
        if form=='飞鸟':
            # Between standing and flying a crane climbs or descends before
            # its wings open or fold.
            was,flies=previous in FLY,act in FLY
            airborne=flies and (was or mix>0) or was and mix<1
            mesh='飞鸟' if airborne else '栖鸟'
            if airborne and was!=flies:
                height=-LIFT[form]*(1-mix if flies else mix)
        now,old=TRAVEL.get(act,(0,0)),TRAVEL.get(previous,(0,0))
        threat=None
        if act=='警觉':
            foe=min((o for o in w.wildlife if ecology.can_hunt(w,o,s)),key=lambda o:math.hypot(o['xy'][0]-s['xy'][0],o['xy'][1]-s['xy'][1]),default=None)
            if foe is not None:
                threat=math.atan2(foe['xy'][1]-s['xy'][1],foe['xy'][0]-s['xy'][0])
        def place(travel,c,grazing=False):
            """Offset from home, heading when travelling, and the loose formation angle."""
            radius,laps=travel
            angle=n*.94+c*2.39996
            spread=(.0125 if mesh in SKINS else .018)*math.sqrt(c)
            spread*=1.28-.56*s.get("habit",{}).get("cohesion",.5)
            cluster=np.array([spread*math.cos(angle),spread*math.sin(angle)])
            if not radius:
                return cluster,None,angle
            psi=t*laps*2*math.pi/60+n*1.7+c*(2.4 if grazing else .05)
            ahead=np.array([radius*math.cos(psi),radius*.72*math.sin(psi)])
            heading=math.atan2(radius*.72*math.cos(psi),-radius*math.sin(psi))
            turn=np.array([[math.cos(heading),-math.sin(heading)],[math.sin(heading),math.cos(heading)]])
            if mesh in SKINS:
                # Herd members hold separate grazing patches. Rotating the
                # entire formation around its leader made the outer feet slide.
                return ahead*(.49 if mesh in ('野牛','棕熊') else .77)+cluster,heading,angle
            return ahead+turn@cluster,heading,angle
        # A species out of the bestiary wears its own colour and size; one made
        # up on the spot reads both from the characters in its name.
        hue=np.array(s['hue'],'f') if s.get('hue') else tint(s['name'])
        scale=float(s.get('scale') or 1.)
        total=min(10,s['count'])
        sites=[]
        custom=morph.key(s['morph']) if 'morph' in s else None
        if custom:hue=np.ones(3,'f')
        driven=(mesh in SKINS or (custom and mesh!='飞鸟')) and isinstance(motion,Motion)
        for c in range(total):
            seed=math.sin(n*17.13+c*7.31)*43758.5453%1
            (a,ha,_),(b,hb,angle)=place(now,c,act=='觅食'),place(old,c,previous=='觅食')
            at=a*mix+b*(1-mix)
            # Travelling animals face their line of travel. A startled herd
            # turns as one to face the wolf, otherwise each faces its own way.
            facing=[]
            for heading,alarm in ((ha,threat),(hb,threat if previous=='警觉' else None)):
                yaw=heading+(seed-.5)*(.98 if mesh in SKINS else .6) if heading is not None else alarm if alarm is not None else angle+seed*6.28
                facing.append([math.cos(yaw),math.sin(yaw)])
            vector=np.array(facing[0])*mix+np.array(facing[1])*(1-mix)
            east,north=float(home[0]+at[0]),float(home[1]+at[1])
            yaw=math.atan2(vector[1],vector[0])
            young=.72 if total>6 and c>=6 else 1.
            size=(.00345 if custom else UNITS[mesh])*(1.-.108*seed)*young*(1.08 if s['kind']=='生灵' else 1.)*scale
            gait=reach=0.
            if driven:
                key=(n,c,mesh)
                east,north,yaw,gait,reach=motion.steer(key,east,north,yaw,size,seed,t,dt,act)
                east,north=avoid_trees(w,east,north,size,yaw)
                at=np.array([east,north])-home
            # Round as the shader will, in single precision, so the cell checked
            # here is the one sampled on the GPU.
            cell=tuple(int(np.clip(np.rint(np.float32(v)*UNIT)+k,0,w.size-1)) for v in (north,east))
            if mesh not in ('飞鸟','灵体') and s['kind']=='种群':
                # The centre may be safe while an outer member of a large
                # group wanders into someone's yard. Keep it closer to home.
                for frac in (1.,.76,.54,.32,.15):
                    east,north=home+at*frac
                    if max(abs(east),abs(north))>w.radius-.002:
                        continue
                    i,j=int(round(np.float32(north)*UNIT))+k,int(round(np.float32(east)*UNIT))+k
                    if w.height[i,j]<=w.sea+.001 or ecology.near_people(ecology.settlements(w),i,j):
                        continue
                    # Interpolate the actual shoreline: a rounded dry cell
                    # can still have the animal's centre below the waterline.
                    x,y=east*UNIT+k,north*UNIT+k
                    u,v=int(x),int(y)
                    dx,dy=x-u,y-v
                    h=w.height
                    bed=((1.-dx)*h[v,u]+dx*h[v,u+1])*(1.-dy)+((1.-dx)*h[v+1,u]+dx*h[v+1,u+1])*dy
                    if bed>w.sea+.002:
                        break
                else:
                    continue
            elif max(abs(east),abs(north))>w.radius-.002 or (mesh!='飞鸟' and w.height[cell]<=w.sea+.001):
                continue
            if driven and dt>0:motion.trails[key]=(t,east,north,yaw,gait,reach)
            sites.append((east,north,yaw,size,seed,gait,reach))
        if not sites:
            continue
        sites=np.array(sites,'f')
        seeds=sites[:,4]
        clock=t+seeds*10
        step=phi+seeds*math.tau+.31*np.sin(clock*1.33)
        def pose_for(action):
            if custom:
                return morph.pose(custom,action,clock,sites[:,5] if driven else step,sites[:,6] if driven else np.zeros_like(step),mesh=='飞鸟')
            if driven:return grounded_pose(mesh,action,clock,sites[:,5],seeds,sites[:,6])
            if mesh in SKINS:return grounded_pose(mesh,action,clock,step,seeds)
            return quad_pose(form,action,clock,step,seeds)
        # Each animal notices a change at a slightly different time.
        blend=mix
        if mesh in SKINS and 0<mix<1:
            blend=np.clip((mix-.52*seeds[:,None])/.48,0.,1.)
            blend=blend*blend*(3.-2.*blend)
        if custom:
            pose=pose_for(act) if mix>=1 else pose_for(act)*blend+pose_for(previous)*(1-blend)
            pose[:,ROOT+2]+=LEVEL.get(mesh,0.)/sites[:,3]
        else:pose=(pose_for(act) if form in BEAST and (mix>=1 or act==previous)
              else pose_for(act)*blend+pose_for(previous)*(1-blend) if form in BEAST
              else bird_pose(mesh,act,clock,seeds) if mesh!='飞鸟' or previous not in FLY
              else bird_pose(mesh,act,clock,seeds)*mix+bird_pose(mesh,previous,clock,seeds)*(1-mix))
        pose[:,ROOT+2]+=height/sites[:,3]
        rows=np.column_stack((sites[:,:4],np.tile(hue,(len(sites),1)),pose[:,31])).astype('f')
        if mesh in SKINS:rows[:,4:7]*=(1.+.09*np.sin(seeds[:,None]*math.tau))
        groups.setdefault(custom or mesh,[]).append((rows,pose))
        # The formation's centre, for its name; the tallest animal tops the tag.
        herds.append(dict(n=n,mesh=custom or mesh,instances=len(sites),act=act,previous=previous,mix=mix,centre=sites[0,:2],
                          focus=LEVEL.get(mesh,0.)+height+float(sites[0,3])*.5*morph.assemble(custom)[3] if custom else None,
                          top=(morph.assemble(custom)[3] if custom else TOP[mesh])*float(sites[:,3].max())+LEVEL.get(mesh,0.)+height))
    out={}
    for mesh,parts in groups.items():
        if parts:
            out[mesh]=np.vstack([p[0] for p in parts]),np.vstack([p[1] for p in parts])
    return out,herds


def human_pose(act,t,phi,seed):
    """Joint angles in the walking plane, with the spine pivot at the hips."""
    out=np.zeros((len(t),BONES),'f')
    turn=(t+seed)*math.tau
    if act=='走':
        out[:,0]=4.+1.5*np.sin(2*phi)
        for i,sign in enumerate((1,-1)):
            swing=sign*np.sin(phi)
            raised=np.maximum(0.,sign*np.cos(phi))
            out[:,3+i]=-19.*swing-13.*raised
            out[:,7+i]=3.+32.*raised
            out[:,11+i]=-out[:,3+i]-out[:,7+i]
            out[:,1+i]=15.*swing-1.
            out[:,5+i]=-10.-6.*np.maximum(0.,-swing)
        # Drop the pelvis by the shortening of the supporting leg.
        out[:,ROOT+2]=-.022*np.sin(phi)**2
    elif act=='交谈':
        gesture=np.maximum(0.,np.sin(turn*.33+seed*6.))
        out[:,0]=2.+1.4*np.sin(turn*.2)
        out[:,1]=-10.-18.*gesture
        out[:,5]=-16.-35.*gesture
        out[:,2]=2.+5.*np.sin(turn*.27+1.2)
        out[:,6]=-9.
        out[:,13]=-2.5+2.2*np.sin(turn*.3)
        out[:,14]=1.2*np.sin(turn*.24)
    elif act=='劳作':
        # Bend from the waist, keep the knees soft and both soles level.
        lean=24.+9.*np.sin(turn*.78)
        out[:,0]=lean
        out[:,13]=-lean*.35
        out[:,14]=7.
        out[:,1]=-lean-19.-17.*np.sin(turn*1.1)
        out[:,2]=-lean-19.-17.*np.sin(turn*1.1+2.4)
        out[:,5:7]=-13.
        out[:,3:5]=-12.
        out[:,7:9]=24.
        out[:,11:13]=-12.
        out[:,ROOT+2]=-.008
    else:
        out[:,13]=-1.+3.*np.sin(turn*.5)
        out[:,14]=2.*np.sin(turn*.37)
        out[:,1]=3.*np.sin(turn*.3)
        out[:,2]=-3.*np.sin(turn*.3+1.)
        out[:,5:7]=-5.
        out[:,0]=1.5*np.sin(turn*.21)
    return out


def dry(w,x,y):
    """True where the ground stands out of the water."""
    k=w.size//2
    i=np.clip(np.rint(np.asarray(y,'f')*UNIT).astype(int)+k,0,w.size-1)
    j=np.clip(np.rint(np.asarray(x,'f')*UNIT).astype(int)+k,0,w.size-1)
    return w.height[i,j]>w.sea+.0015


def lanes(w,a,b):
    """Which lanes a->b keep land under the walker and under its sway."""
    a=np.array(a,'f').reshape(-1,2); b=np.array(b,'f').reshape(-1,2)
    d=b-a
    span=np.hypot(d[:,0],d[:,1])
    span[span<1e-9]=1
    lean=np.stack((-d[:,1],d[:,0]),axis=1)/span[:,None]*.36/UNIT
    q=np.linspace(0,1,13)
    ok=np.ones(len(a),bool)
    for side in (0.,1.,-1.):
        ok&=dry(w,a[:,0,None]+d[:,0,None]*q+lean[:,0,None]*side,
                  a[:,1,None]+d[:,1,None]*q+lean[:,1,None]*side).all(axis=1)
    return ok


def stroll(a,b,q,sway):
    """Part q of the way from a to b, wandering to either side as a walker does."""
    d=b-a
    return a+d*q+np.array([-d[1],d[0]])/max(math.hypot(*d),1e-9)*math.sin(q*math.pi)*sway


def bearing(a,b):
    d=b-a
    return math.atan2(d[1],d[0])


def shared(lo,hi):
    """One number from a pair of seeds, the same for both of them."""
    return (math.sin(min(lo,hi)*91.7+max(lo,hi)*67.3)*43758.55)%1


def village(w,xs,ys,offset=None):
    """Where the residents of these houses may walk: a yard on dry ground, the
    nearest houses each yard reaches along a dry lane, the spot where paired
    neighbours meet, and the square. It is geography alone, so it is kept on
    the world until the houses, the shore or the ground change."""
    key=(w.steps//25,w.sea,len(xs),xs.tobytes(),ys.tobytes(),offset is not None)
    kept=getattr(w,'_village',None)
    if kept is not None and kept[0]==key:
        return kept[1]
    homes=np.stack((xs/UNIT,ys/UNIT),axis=1).astype('f')
    if offset is not None:
        homes+=offset/UNIT
    count=len(xs)
    seeds=np.array([math.sin(px*17.13+py*7.31)*43758.5453%1 for px,py in zip(xs,ys)])
    middle=homes.mean(axis=0)
    to=middle-homes
    span=np.hypot(to[:,0],to[:,1])
    face=np.divide(to,span[:,None],out=np.zeros((count,2),'f'),where=span[:,None]>1e-6)
    face[span<=1e-6]=[1.,0.]
    side=np.stack((-face[:,1],face[:,0]),axis=1)
    sway=seeds-.5
    # The yard looks toward the middle of the village; a shore house turns its
    # yard to whichever side is dry.
    yard=homes+face*1.15/UNIT+side*sway[:,None]*1.2/UNIT
    hand=np.where(sway<0,-1.,1.)
    for fallback in (face*1.15/UNIT,side*hand[:,None]*.9/UNIT,face*.8/UNIT,np.zeros((count,2))):
        wet=~dry(w,yard[:,0],yard[:,1])
        if not wet.any():
            break
        yard[wet]=(homes+fallback)[wet]
    # The square is the middle of the homes when that is dry land with room
    # about it; a village round a lake meets on the nearest such ground.
    disc=np.array([(i,j) for i in range(-2,3) for j in range(-2,3)],'f')/UNIT
    def room(points):
        return dry(w,points[:,None,0]+disc[None,:,0],points[:,None,1]+disc[None,:,1]).sum(axis=1)
    heart=middle
    if room(heart[None])[0]<25:
        ring=np.array([(i,j) for i in range(-9,10) for j in range(-9,10)],'f')/UNIT
        far=np.hypot(ring[:,0],ring[:,1])
        around=middle+ring
        standing=dry(w,around[:,0],around[:,1])
        if standing.any():
            score=room(around)-far*8
            score[~standing]=-1e9
            heart=around[np.argmax(score)]
        else:
            # A village strung along a shore meets in the roomiest yard.
            heart=yard[np.argmax(room(yard)*dry(w,yard[:,0],yard[:,1]))]
    # Two houses that are each other's nearest neighbour make a talking pair.
    # Calling cards go to the nearest houses, but only where the lane between
    # stays on land.
    buddy=np.zeros(count,int); mutual=np.zeros(count,bool)
    K=max(0,min(VILL_K,count-1))
    near=np.zeros((count,K),int); reach=np.zeros((count,K),bool)
    visits=np.zeros((count,K,2)); aways=np.zeros((count,K,2)); strides=np.zeros((count,K))
    if count>1:
        d2=(homes[:,None,0]-homes[None,:,0])**2+(homes[:,None,1]-homes[None,:,1])**2
        np.fill_diagonal(d2,np.inf)
        buddy=np.argmin(d2,axis=1)
        mutual=(buddy[buddy]==np.arange(count))&(d2[np.arange(count),buddy]<(9./UNIT)**2)
        near=np.argpartition(d2,K,axis=1)[:,:K]
        order=np.argsort(np.take_along_axis(d2,near,axis=1),axis=1)
        near=np.take_along_axis(near,order,axis=1)
        back=homes[:,None,:]-homes[near]              # neighbour house -> this house
        apart=np.hypot(back[...,0],back[...,1])
        apart[apart<1e-9]=1
        aways=back/apart[...,None]
        visits=homes[near]+aways*1.15/UNIT+(side*((seeds*13)%1-.5)[:,None]*.8/UNIT)[:,None,:]
        for fallback in (homes[near]+aways*1.15/UNIT,yard[near]):
            wet=~dry(w,visits[...,0].ravel(),visits[...,1].ravel()).reshape(count,K)
            visits[wet]=np.broadcast_to(fallback,visits.shape)[wet]
            if not wet.any():
                break
        reach=lanes(w,np.broadcast_to(yard[:,None,:],(count,K,2)),visits).reshape(count,K)
        strides=np.hypot(visits[...,0]-yard[:,None,0],visits[...,1]-yard[:,None,1])
    # Paired neighbours meet halfway between their homes, each on own side.
    mate=homes[buddy]
    across=homes-mate
    gap=np.hypot(across[:,0],across[:,1])
    gap[gap<1e-9]=1
    tryst=(homes+mate)*.5+across/gap[:,None]*.45/UNIT
    paired=mutual&lanes(w,yard,tryst)&lanes(w,yard[buddy],tryst[buddy])
    goes=lanes(w,yard,np.broadcast_to(heart,(count,2)))   # who can walk to the square
    # A house no lane leaves still has a promenade: the longest dry way from its yard.
    compass=np.array([(math.cos(a),math.sin(a)) for a in np.linspace(0,2*math.pi,16,endpoint=False)])
    promenade=yard.copy()
    way=np.zeros(count,bool)
    for cells in (6.,4.,3.,2.):
        ways=yard[:,None,:]+compass[None]*cells/UNIT
        ok=lanes(w,np.broadcast_to(yard[:,None,:],(count,16,2)),ways).reshape(count,16)
        take=ok.any(axis=1)&~way
        promenade[take]=ways[take,np.argmax(ok[take],axis=1)]
        way|=take
    out=dict(seeds=seeds,yard=yard,face=face,heart=heart,buddy=buddy,paired=paired,reach=reach,
             visits=visits,aways=aways,strides=strides,tryst=tryst,goes=goes,promenade=promenade)
    w._village=(key,out)
    return out


def villagers(w,found,t,dt,motion,steps=None,target=None,zoom=.1):
    """Settlement residents: open-ended rounds of village life.

    Every occupied house sends out one to three people. A round is one for the
    whole village, so everybody is home when it opens. It opens with the
    market: those a dry lane carries to the square, and back again inside the
    window, walk there, stand about it and walk home. The rest of the round is
    private: yard work, then a call on one of the nearest houses along a dry
    lane; paired neighbours meet halfway between their homes every other
    round. Nobody crosses water — yards, lanes, meeting spots and the square
    all stand on land — and every walk takes the time its length needs at one
    pace, so a call that would not be home in time is not made. All of it is
    a pure function of the house seeds and the observation clocks — world
    steps while running, the paused view's one-step-per-second otherwise — so
    the same moment shows the same round. Village life runs at VILL_PACE of
    the clock. Returns instance rows and pose rows, or None when nobody lives
    here.
    """
    if found is None:
        return None
    valid=found['valid']&(found['lod']>1)
    if not valid.any():
        return None
    xs=found['x'][valid].astype(int); ys=found['y'][valid].astype(int)
    offset=np.column_stack((found['dx'][valid],found['dy'][valid]))
    k=w.size//2
    if target is not None:
        tx,ty=target
        # Keep the residents inside what the camera actually sees: the circle
        # tightens as the view zooms in, loosens on the way out.
        near=np.hypot(xs/UNIT-tx,ys/UNIT-ty)<=max(.045,zoom*2.6)
        if near.any():
            xs,ys,offset=xs[near],ys[near],offset[near]
    if not len(xs):
        return None
    t*=VILL_PACE; dt*=VILL_PACE
    import residents as people
    registered=len(getattr(w,'_citizens',()))>0
    away=set()
    if registered:
        for rel in w.civic['ties'].values():
            for side in rel.get('trip',{}).get('ranks',[]):
                away.update(p[0] for p in side)
        away.update(map(int,w.civic['casualties']))
    plan=village(w,xs,ys,offset)
    seeds=plan['seeds']; yard=plan['yard']; face=plan['face']; heart=plan['heart']
    buddy=plan['buddy']; paired=plan['paired']; reach=plan['reach']
    visits=plan['visits']; aways=plan['aways']; strides=plan['strides']
    tryst=plan['tryst']; goes=plan['goes']; promenade=plan['promenade']
    count=len(xs)
    # Rounds turn on the observation clock: the world's own step count while
    # running, the paused view's one-step-per-second otherwise.
    epoch=int(steps//30) if steps is not None else int(t//90.)
    # The square: one gathering window per round, seen by every house alike.
    town=(math.sin(float(xs[0])*12.9898+float(ys[0])*78.233+count)*43758.55)%1
    period=150.+80.*town
    clock=t+town*period
    opened=clock%period                     # how far this round has gone
    round_=int(clock//period)
    length=36.+24.*((town*7)%1) if count>=3 else 0.
    rows=[];poses=[]
    for p in range(count):
        px,py=int(xs[p]),int(ys[p])
        seed=float(seeds[p])
        crowd=float(w.people[py+k,px+k])
        if crowd<.03:
            continue                      # nobody lives in this house any more
        family=people.household(w,px,py) if registered else None
        household=min(3,len(family)) if registered else 1+(int(seed*7)%2)+(1 if crowd>.3 else 0)
        own=yard[p]
        toward=math.atan2(face[p,1],face[p,0])
        for hh in range(household):
            if len(rows)>=VILL_BUDGET:
                break
            frac=(seed*(hh+1)*7.31)%1
            if registered:
                resident=family[hh]
                if resident[people.ID] in away:continue
                frac=(int(resident[people.ID])*137%997)/997
                job=int(resident[people.JOB])
            slot=64+len(rows)
            speed=VILL_SPEED*(.8+.4*((frac*5)%1))
            sway=((frac*17)%1-.5)*.7/UNIT   # people wander a third of a cell either way
            # -- the market: those who can reach the square and be home again --
            spot=heart+np.array([math.cos(frac*6.283),math.sin(frac*6.283)])*((.7+.9*((frac*5)%1))/UNIT)
            if not dry(w,spot[0],spot[1]):
                spot=heart.copy()
            trip=max(float(np.hypot(*(spot-own)))/speed,1e-6)
            visits_market=(job==5 or (job not in (0,6,8) and frac<.62)) if registered else frac<.62
            goes_there=bool(goes[p]) and visits_market and 2.*trip+8.<=length
            start=length if goes_there else 0.
            yard_act=VILLS[2] if (epoch+int(frac*3))%2 else VILLS[0]
            pos=own; act=VILLS[0]; yaw=toward+(frac-.5)*.4
            if goes_there and opened<length:
                # The market opens for everybody at once, but people set out within moments of each other.
                leave=min(6.,max(0.,length-2.*trip-8.))*((frac*7)%1)
                if opened<leave:
                    pos,act=own,yard_act
                elif opened<leave+trip:
                    pos=stroll(own,spot,(opened-leave)/trip,sway); act=VILLS[1]; yaw=bearing(own,spot)
                elif opened<length-trip:
                    pos=spot; act=VILLS[3] if frac<.6 else VILLS[0]; yaw=bearing(spot,heart)
                else:
                    pos=stroll(spot,own,(opened-length+trip)/trip,sway); act=VILLS[1]; yaw=bearing(spot,own)
            else:
                # -- the private round: yard work and calls on neighbours, over and over.
                # Each keeps an own pace, so the lanes are never empty for long,
                # and a call that would not be home by the next market is not made.
                spare=period-start
                local=opened-start
                met=False
                if hh==0 and paired[p] and round_%2==0:
                    # Every other round opens with the talking pair: neighbours
                    # meet halfway between their homes, on one clock. Each walks
                    # at own pace, so the talk lasts until the one with the
                    # longer way is home again.
                    q=buddy[p]
                    token=shared(seed,float(seeds[q]))
                    mate=(float(seeds[q])*7.31)%1
                    reach_q=max(float(np.hypot(*(tryst[q]-yard[q])))/(VILL_SPEED*(.8+.4*((mate*5)%1))),1e-6)
                    reach_=max(float(np.hypot(*(tryst[p]-own)))/speed,1e-6)
                    talk=max(20.+14.*((token*7)%1),2.*max(reach_,reach_q)+2.)
                    begins=length+10.+20.*token-start
                    sofar=local-begins
                    met=sofar<talk
                    if sofar<0.:
                        pos,act=own,yard_act
                    elif sofar<reach_:
                        pos=stroll(own,tryst[p],sofar/reach_,sway); act=VILLS[1]; yaw=bearing(own,tryst[p])
                    elif sofar<talk-reach_:
                        pos,act=tryst[p],VILLS[3]; yaw=bearing(tryst[p],tryst[q])
                    elif sofar<talk:
                        pos=stroll(tryst[p],own,(sofar-talk+reach_)/reach_,sway); act=VILLS[1]; yaw=bearing(tryst[p],own)
                    else:
                        # The private round starts here: what the meeting took is spent.
                        local-=begins+talk; spare-=begins+talk
                if not met:
                    target=own; out=0.; stay=0.; look=toward; there=VILLS[0]
                    dest=np.flatnonzero(reach[p])
                    for least in (4./UNIT,.02):   # a call is a stroll; at least beyond the doorstep
                        if (strides[p,dest]>=least).any():
                            dest=dest[strides[p,dest]>=least]
                            break
                    if len(dest):
                        pick=dest[int((frac*911.+round_*(1.+3.*((frac*7)%1)))%1.*len(dest))%len(dest)]
                        for cand in (pick,dest[0]):
                            far=max(float(np.hypot(*(visits[p,cand]-own)))/speed,1e-6)
                            if 2.*far+10.<=spare:
                                target=visits[p,cand]; out=far; stay=min(18.+16.*((frac*11)%1),spare-2.*far)
                                look=math.atan2(-aways[p,cand,1],-aways[p,cand,0])
                                there=VILLS[2] if frac<.35 else VILLS[0]
                                break
                    if not out:
                        # No lane reaches a neighbour: a turn out along the longest dry way and back.
                        far_=float(np.hypot(*(promenade[p]-own)))
                        if far_>1e-9:
                            target=promenade[p]; out=max(far_/speed,1e-6)
                            stay=min(8.+8.*((frac*11)%1),max(0.,spare-2.*out))
                            look=bearing(own,target)
                    work=16.+16.*frac           # yard work, before each call
                    rest=4.+24.*((frac*3)%1)    # and a while at home after it
                    cycle=work+2.*out+stay+rest
                    lap=int(local//cycle)
                    gone=local-lap*cycle-work   # time since this call set out
                    if (lap+1)*cycle-rest>spare or gone<0.:
                        pos,act=own,yard_act
                    elif not out or stay<=0.:
                        pos,act=own,yard_act
                    elif gone<out:
                        pos=stroll(own,target,gone/out,sway); act=VILLS[1]; yaw=bearing(own,target)
                    elif gone<out+stay:
                        pos,act=target,there; yaw=look
                    elif gone<2.*out+stay:
                        pos=stroll(target,own,(gone-out-stay)/out,sway); act=VILLS[1]; yaw=bearing(target,own)
                    else:
                        pos=own; act=VILLS[0]
            if act!=VILLS[1]:
                yaw+=.25*math.sin(t*.6+frac*9.)   # idle heads turn
            if max(abs(pos[0]),abs(pos[1]))>w.radius-.002:
                continue
            phi=motion.advance(w,slot,dt,1.1 if act==VILLS[1] else .25)
            tint=(.85+.3*((frac*11)%1),.85+.3*((frac*13)%1),.85+.3*((frac*17)%1))
            size=.006*(0.88+.22*((frac*5)%1))
            if registered:
                age=w.year-int(resident[people.BORN])
                size*=min(1.,.52+age*.032)
            rows.append((pos[0],pos[1],yaw,size,*tint,0.))
            poses.append(human_pose(act,np.array([t+frac*10]),np.array([phi+(frac-.5)],'f'),np.array([frac]))[0])
    if not rows:
        return None
    return np.array(rows,'f'),np.array(poses,'f')
