"""Bake continuous quadruped skins for StarSea. Run in Blender background mode.
blender -b --factory-startup --python herds.py -- [mesh names...]
The body volumes are fused before skin binding. Hooves, eyes, horns and
tails remain distinct. Mesh coordinates are in units of adult shoulder height.
"""
from pathlib import Path
import sys, math, types
import bpy
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'desktop'))
sys.modules['simulation']=types.SimpleNamespace(UNIT=72,TILE=24)
sys.modules['ecology']=types.SimpleNamespace()
import fauna

# Hip, shoulder, depth, width, poll position and muzzle, limb girth, coat.
profiles={
 '野牛':(.66,.78,.312,.251,(.781,.813),(1.036,.542),.092,(.365,.235,.142)),
 '野马':(.78,.77,.251,.185,(.858,1.31),(1.103,1.009),.068,(.43,.235,.117)),
 '林鹿':(.79,.80,.212,.174,(.835,1.324),(1.121,1.15),.053,(.536,.355,.211)),
 '岩羊':(.728,.732,.247,.196,(.712,1.056),(.974,.862),.067,(.429,.394,.338)),
 '藏羚':(.805,.81,.192,.14,(.766,1.24),(1.019,1.069),.049,(.578,.458,.32)),
 '雪兔':(.49,.421,.278,.205,(.507,.706),(.72,.54),.06,(.71,.66,.603)),
 '棕熊':(.66,.735,.339,.264,(.716,.885),(1.017,.725),.12,(.298,.213,.155)),
 '灰狼':(.635,.68,.215,.16,(.789,.94),(1.135,.787),.065,(.437,.422,.384)),
 '赤狐':(.64,.645,.184,.143,(.775,.874),(1.109,.775),.05,(.648,.313,.11)),
 '虎':(.703,.718,.268,.207,(.762,.898),(1.014,.744),.084,(.689,.405,.167)),
 '雪豹':(.684,.692,.249,.193,(.739,.854),(.996,.699),.081,(.66,.631,.575)),
}

def fuse(volumes):
    v,f=volumes.mesh()
    mesh=bpy.data.meshes.new('musculature')
    mesh.from_pydata(v[:,:3].tolist(),[],f.tolist())
    obj=bpy.data.objects.new('musculature',mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active=obj
    obj.select_set(True)
    mesh.remesh_voxel_size=.012
    bpy.ops.object.voxel_remesh()
    smooth=obj.modifiers.new('Blend muscles','SMOOTH')
    smooth.factor=.77
    smooth.iterations=6
    cut=obj.modifiers.new('Silhouette','DECIMATE')
    cut.ratio=min(1.,5000/len(obj.data.vertices))
    result=obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).data
    result.calc_loop_triangles()
    verts=np.array([p.co[:] for p in result.vertices],dtype='f')
    norm=np.array([p.normal[:] for p in result.vertices],dtype='f')
    faces=np.array([p.vertices[:] for p in result.loop_triangles],dtype='i4')
    bpy.data.objects.remove(obj,do_unlink=True)
    return verts,norm,faces


def ramp(a,b,x):
    t=np.clip((x-a)/(b-a),0.,1.)
    return t*t*(3.-2.*t)


def build(name):
    hip,shoulder,depth,width,(hx,hz),(mx,mz),girth,base=profiles[name]
    bull=name=='野牛'
    horse=name=='野马'
    rabbit=name=='雪兔'
    bear=name=='棕熊'
    fox=name=='赤狐'
    cat=name in ('虎','雪豹')
    paw=cat or rabbit or bear or name in ('灰狼','赤狐')
    mass=fauna.Skin()
    skin=fauna.Skin()
    def shape(x,y,z,a,b,c):mass.ball((x,y,z),(a,b,c),base,0,sides=22,rings=13)
    def bridge(a,b,r,s):
        mass.loft([a,b],[r,s],[r,s],base,0,sides=16)
        shape(*a,r,r,r)
        shape(*b,s,s,s)
    front=.39 if not rabbit else .275
    rear=-.422 if not rabbit else -.234
    shape(-.04,0,(hip+shoulder)*.5-.031,.541 if not rabbit else .389,width,depth)
    shape(rear,0,hip,.257,width*(1.04 if not bull else .78),depth*(1.08 if rabbit else .93))
    shape(front-.064,0,shoulder,.308 if not rabbit else .205,width*1.04,depth*1.02)
    if bull:
        # Sloping shoulder hump, broad brisket and woolly forequarters.
        shape(.226,0,.88,.374,.235,.299)
        shape(.408,0,.729,.303,.264,.36)
        shape(.51,0,.549,.177,.177,.202)
    neck=(front-.011,0,shoulder+.034)
    head=(hx,0,hz)
    snout=(mx,0,mz)
    cheek=.174 if bull else .138 if bear or rabbit or cat else .112 if horse else .097
    nose=.097 if bull else .074 if horse or bear else .048 if not cat else .065
    middle=((front+hx)*.5,0,(hz+shoulder)*.5+(.078 if horse else .04))
    bridge(neck,middle,width*.92,cheek*(1.24 if bull or horse else 1.06))
    bridge(middle,head,cheek*(1.24 if bull or horse else 1.06),cheek*.86)
    shape(hx,0,hz,.169 if bull else cheek*1.16,cheek,cheek*1.12)
    bridge(head,snout,cheek*.91,nose)
    if horse:
        # Fuse the crest to the neck so the mane shares its exact skinning.
        for q in np.linspace(0.,1.,12):
            shape(.32+.46*q,0,1.005+.363*q,.111,.052,.076)
        shape(.939,0,1.226,.109,.106,.112)
    if bull:
        shape(hx+.018,0,hz+.077,.168,.184,.151)
        shape(hx+.04,0,hz-.12,.137,.141,.191)
        shape(mx-.072,0,mz+.037,.12,.121,.109)
    # Separate muscular thighs at the sides of the pelvis, short pasterns.
    legs=[]
    for i in range(4):
        fore=i<2
        sign=1 if i%2==0 else -1
        x,z=(front,shoulder) if fore else (rear,hip)
        y=sign*width*(.63 if fore else .66)
        r=girth*(1.12 if fore and bull else 1.)
        knee=x+(-.041 if fore else .099)
        ankle=x+(.006 if fore else -.035)
        pivots=[(x,y,z),(knee,1.09*y,z*.527),(ankle,1.09*y,.117 if not rabbit else .085)]
        legs.append(pivots)
        thigh=r*(1.31 if fore else 1.59)
        shape(x,y,z*.87,thigh*1.31,thigh*.91,z*.286)
        bridge(pivots[0],pivots[1],thigh,r*.76)
        bridge(pivots[1],pivots[2],r*.75,r*.50)
        bridge(pivots[2],(ankle+.03,1.09*y,.05),r*.50,r*.49)
        dark=(.095,.076,.061)
        foot=(ankle+.057,1.09*y,.036)
        if paw:
            skin.ball(foot,(r*1.18,r*.85,.037),np.array(base)*.65,i+9)
        else:
            for side in (-1,1):
                skin.ball((foot[0],foot[1]+side*r*.24,.035),(r*.79,r*.33,.037),dark,i+9,2)
    v,n,f=fuse(mass)
    x,y,z=v.T
    # Select smoothly blended weights along each leg, rather than assigning
    # the belly to whichever pair of knees is closest.
    a=np.zeros(len(x),'f')
    b=a.copy()
    weight=np.ones_like(a)
    lower=(((x>front-.19)|(x<rear+.218))&(z<np.where(x>0,shoulder,hip)*.84))
    h=np.where(x>0,shoulder,hip)
    leg=1+(x<0)*2+(y<0)
    a[lower]=leg[lower]
    weight[lower]=ramp(.84,.60,z/h)[lower]
    for offset,pivot,r in [(4,h*.527,.094),(8,np.full_like(z,.085 if rabbit else .117),.057)]:
        m=lower&(z<pivot+r)
        b[m]=leg[m]+offset-4
        a[m]=leg[m]+offset
        weight[m]=ramp(pivot+r,pivot-r,z)[m]
    # Follow the neck in its own coordinate system, including lowered heads.
    neck_axis=np.array(head)-neck
    along=((v-neck)@neck_axis)/np.dot(neck_axis,neck_axis)
    upper=~lower & (x>front-.16)
    if bull or bear:
        upper|=x>front+.211
    a[upper]=13
    b[upper]=0
    weight[upper]=ramp(.12,.68,along)[upper]
    skull=upper&((along>.72)|(x>hx-.04))
    a[skull]=14
    b[skull]=13
    weight[skull]=ramp(.72,.997,along)[skull]
    weight[skull]=np.maximum(weight[skull],ramp(hx-.04,hx+.045,x)[skull])
    colour=np.tile(base,(len(x),1))
    colour*=((.99+.10*n[:,2])*(.73+.27*ramp(.12,.53,z)))[:,None]
    if bull:
        colour*=(1.-.52*ramp(.041,.619,x)+.12*ramp(.957,1.166,z))[:,None]
    elif name in ('灰狼','林鹿','赤狐','藏羚','岩羊','雪兔','雪豹'):
        belly=ramp(0.,-.8,n[:,2])*ramp(.3,.55,z)
        colour=colour*(1.-.58*belly[:,None])+np.array([.83,.795,.69])*.58*belly[:,None]
        colour*=(1.-.24*ramp(.75,1.,z)*(x<front))[:,None]
    if horse or fox:
        colour*=(.42+.58*ramp(.16,.54,z))[:,None]
    if horse:
        mane=ramp(.93,1.,z-.79*(x-.32))*ramp(.09,.042,abs(y))*ramp(.23,.33,x)
        colour*=1.-.78*mane[:,None]
    # Material finish is also used for a fine directional coat in the shader.
    body=np.column_stack([v,n,colour,a,weight,b,1.-weight,np.zeros(len(x))]).astype('f')
    dark=(.095,.069,.051)
    bone=(.69,.591,.438)
    eye=(hx+cheek*.61,cheek*.84,hz+.017)
    ear=(hx-.043,cheek*.60,hz+cheek*.69)
    skin.ball(snout,(nose*1.08,nose*1.1,nose*.83),dark,14,2,sides=16)
    rng=np.random.default_rng(113)
    for sign,j in ((1,15),(-1,16)):
        ex,ey,ez=eye
        skin.ball((ex,ey*sign,ez),(.028,.019,.024),np.array(base)*.48,14)
        skin.ball((ex+.004,sign*(ey+.009),ez+.002),(.017,.013,.014),dark,14,1)
        skin.ball((ex+.01,sign*(ey+.018),ez+.008),(.0043,)*3,(.98,.91,.79),14,2)
        skin.ball((mx+.75*nose,sign*.63*nose,mz+.017),(.21*nose,.16*nose,.16*nose),(.02,.017,.012),14)
        ex,ey,ez=ear
        rise=.33 if rabbit else .036 if bull else .062 if cat or bear else .149
        span=.18 if bull else .105 if not horse else .044
        skin.loft([(ex,sign*ey,ez),(ex-.029,sign*(ey+span*.65),ez+.57*rise),
                   (ex-.062,sign*(ey+span),ez+rise)],[.024,.05,.011],[.021,.031,.009],np.array(base)*.73,j,ref=(1,0,0))
        def horn(path,radii):
            skin.loft([(hx+dx,sign*dy,hz+dz) for dx,dy,dz in path],radii,radii,bone,14,ref=(1,0,0),sides=12,finish=2)
        if bull:
            horn([(.018,.116,.075),(.024,.197,.09),(.044,.245,.15),(.063,.249,.225),(.076,.213,.30)],[.056,.045,.034,.018,.001])
        if name=='岩羊':
            horn([(0,.04,.065),(-.08,.133,.184),(-.18,.187,.171),(-.254,.238,.06),(-.261,.261,-.012)],[.045,.05,.036,.022,.002])
        if name=='藏羚':
            horn([(0,.04,.069),(-.076,.078,.21),(-.089,.092,.32),(-.047,.111,.506)],[.028,.019,.012,.001])
    if name=='林鹿':fauna.antler(skin,(hx,0,hz+.075),14,bone,2,.87)
    if bull:
        for k in range(134):
            # Fringe under jaw and long guard hairs down the front of the chest.
            angle=rng.uniform(-1.42,1.42)
            x0,y0,z0,r0,j=(.83,.105,.632,.088,14) if k<53 else (.46,.173,.511,.129,0)
            pos=np.array([x0+math.cos(angle)*r0*rng.uniform(.2,1.),math.sin(angle)*y0,z0])
            end=pos+[rng.uniform(-.071,.017),rng.uniform(-.016,.016),-rng.uniform(.12,.253)]
            skin.loft([pos,end],[.023,.001],[.021,.001],np.array(base)*rng.uniform(.31,.63),j,sides=5)
    tail=(-.59,0,hip+.106)
    mid=(-.715,0,hip-.117)
    end=(-.764,0,hip-.46)
    if rabbit:
        skin.ball((-.46,0,.55),(.109,.099,.109),(.9,.88,.78),17)
    elif name in ('林鹿','岩羊','藏羚','棕熊'):
        skin.loft([tail,(-.679,0,hip+.03),(-.726,0,hip-.044)],[.056,.049,.01],[.051,.04,.014],base,17)
    else:
        bush=fox or name=='灰狼'
        if bush or cat:
            mid=(-.935,0,hip-.064)
            end=(-1.265,0,hip-.283)
        r=.093 if bush else .054 if horse else .036 if cat else .023
        col=base if bush or cat else dark
        skin.loft([tail,(-.678,0,hip+.054),mid],[.043,r,r],[.047,r,r],col,17)
        skin.loft([mid,tuple((np.array(mid)+end)*.5),end],[r,r if not bull else .041,.009],[r,r,.012],col,18)
    detail,tri=skin.mesh()
    joints=dict(neck=neck,head=head,earL=ear,earR=(ear[0],-ear[1],ear[2]),tail=tail,tailTip=mid,legs=legs)
    pivot,axis=fauna.quad_rig(joints,[])
    pivot[19]=head
    axis[19]=[0,0,1,13]
    axis[14,3]=19
    combined=np.vstack([body,detail])
    # Procedural detail with a single joint may leave a residual root weight.
    missing=combined[:,10]+combined[:,12]<.9999
    combined[missing,12]=1.-combined[missing,10]
    np.savez_compressed(HERE/'fauna'/(name+'.npz'),verts=combined,faces=np.vstack([f,tri+len(v)]).astype('i4'),pivot=pivot,axis=axis)
    print(name,len(combined),flush=True)


if __name__=='__main__':
    bpy.ops.wm.read_factory_settings(use_empty=True)
    names=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else []
    for name in names or profiles:build(name)
