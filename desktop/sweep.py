"""Generate indexed sweep surfaces from free-space cross sections."""
import re
import numpy as np

PROMPT="""设计三维曲面。每个parts条目是一条任意空间曲线，沿线截面平滑放样，不能使用预置物件。points 是依次经过的3至10个控制点，每点5个整数[x,y,z,截面半宽,截面半厚]，水平坐标-100到100，z垂直向上0到200，宽厚1到40。曲线通过全部点。turns 是绕竖直轴旋转角度（度），正负都可。螺旋曲线只写一侧由低到高的点，x取离轴距离、y=0、turns决定圈数。twist是截面沿路径自转的角度（度）。copies是绕竖轴均匀排列的副本数，通常1。color是#RRGGBB。glow表示发光。多条曲线可以独立成形。只有玩家要求悬空时整体才可离开地表。name按玩家指定。process为成形原因。years是每段至少多少年。"""


def num(a,b):return dict(type='integer',minimum=a,maximum=b)
def many(item,m,n):return dict(type='array',items=item,minItems=m,maxItems=n)


def fields():
    import creation,vision
    part=creation.obj(dict(points=many(many(num(-100,200),5,5),3,10),copies=num(1,12),turns=num(-1440,1440),
                           twist=num(-1080,1080),color=dict(type='string',pattern='^#[a-fA-F0-9]{6}$'),glow=dict(type='boolean')))
    return dict(name=dict(type='string',minLength=1,maxLength=20),parts=many(part,1,6),scale=num(10,120),
                process=dict(type='string',enum=list(vision.PROCESSES)),years=num(1,1000000000))


def check(ok):
    if not ok:raise ValueError('曲面数据无效，请检查路径、截面尺寸和重复次数')


def validate(d):
    check(type(d)==dict and set(d)=={'points','copies','turns','twist','color','glow'})
    check(type(d['points'])==list and 3<=len(d['points'])<=10 and type(d['glow'])==bool)
    check(type(d['color'])==str and re.fullmatch('#[a-fA-F0-9]{6}',d['color']))
    for key,a,b in [('copies',1,12),('turns',-1440,1440),('twist',-1080,1080)]:
        check(type(d[key])==int and a<=d[key]<=b)
    for p in d['points']:
        check(type(p)==list and len(p)==5 and all(type(v)==int for v in p))
        check(max(abs(p[0]),abs(p[1]))<=100 and 0<=p[2]<=200 and all(1<=v<=40 for v in p[3:]))
    check(len({tuple(p[:3]) for p in d['points']})>=2)


def wrap(d):
    validate(d)
    low=min(p[2] for p in d['points'])
    top=max(p[2]+max(p[3:]) for p in d['points'])
    return dict(kind='曲面',z=low,height=top-low,surface=d)


def build(data,text,region,context):
    import creation,vision
    check(type(data['parts'])==list and 1<=len(data['parts'])<=6)
    for d in data['parts']:
        validate(d)
        turns=re.search(r'([一二三四两1-4])\s*圈',text)
        if turns and ('螺旋' in text or '缠绕' in text):
            n='一二三四'.find(turns[1].replace('两','二'))+1 or int(turns[1])
            d['turns']=360*n*(-1 if d['turns']<0 else 1)
        # A rotation around the spine of a centred path is degenerate.
        # Move that profile off-axis using its cross-sectional clearance.
        points=d['points']
        if d['turns'] and all(x==y==0 for x,y,*_ in points):
            for point in points:point[0]=min(90,max(12,max(point[3:])*2))
        if re.search('变细|收尖|尖端|渐细',text) and max(points[-1][3:])>=max(points[0][3:]):
            for i,point in enumerate(points):
                point[3:]=[max(1,round(v*(1-.94*i/(len(points)-1)))) for v in point[3:]]
    parts=[wrap(d) for d in data['parts']]
    portal,interactive,_,allowed=vision.scope(text,context['laws']['mode'])
    check(data['process'] in allowed and type(data['years'])==int and data['years']>=1)
    if interactive:raise ValueError('曲面成形后可在「我的造物」里追加交互规则')
    specified=creation.specified(text)
    if portal and not specified.get('destination'):raise ValueError('请写明曲面通道的目的地')
    if not re.search('浮空|悬浮|空中|凌空|漂浮|天上|云端|悬空|悬在',text):
        low=min(d['z'] for d in parts)
        for d in data['parts']:
            for point in d['points']:point[2]-=low
        parts=[wrap(d) for d in data['parts']]
    years=data['years']
    if not re.search('年|世纪|万载|漫长|亿载',text):years=min(years,24*context['每步年数'])
    stages=[dict(title=t,process=data['process'],years=years,need='无',minimum=0,effect='无',delta=0,radius=1)
            for t in ('轮廓初生','曲面舒展','结构定形')]
    plan=dict(name=specified.get('name',data['name']),region=region,parts=parts,scale=data['scale'],stages=stages,
              steps=len(stages)*vision.UNITS,action='通行' if portal else '',destination=specified.get('destination',''),rules=[])
    creation.validate(plan)
    return plan


def unit(a):
    return a/np.maximum(1.e-9,np.linalg.norm(a,axis=-1,keepdims=True))


def sample(points,n):
    # Interpolating Catmull-Rom spline, with reflected ends.
    p=np.array(points,float)
    p=np.vstack((2*p[0]-p[1],p,2*p[-1]-p[-2]))
    u=np.linspace(0,len(points)-1,n)
    i=np.minimum(u.astype(int),len(points)-2)
    t=(u-i)[:,None]
    a,b,c,d=(p[i+j] for j in range(4))
    return b+.5*t*((c-a)+t*((2*a-5*b+4*c-d)+t*(-a+3*b-3*c+d)))


def surface(d):
    validate(d)
    n=max(28,len(d['points'])*7,int(abs(d['turns'])/10)+1,int(abs(d['twist'])/10)+1)
    t=np.linspace(0,1,n)
    p=sample(d['points'],n)*.01
    a=np.deg2rad(d['turns'])*t
    path=np.stack((p[:,0]*np.cos(a)-p[:,1]*np.sin(a),p[:,0]*np.sin(a)+p[:,1]*np.cos(a),p[:,2]),axis=-1)
    tangent=unit(np.gradient(path,axis=0))
    for i in range(n):
        if not tangent[i].any():tangent[i]=tangent[i-1] if i else (0,0,1)
    # Parallel transport avoids a roll discontinuity on vertical arcs.
    side=np.empty_like(tangent)
    for i,v in enumerate(tangent):
        u=side[i-1] if i else np.eye(3)[np.argmin(abs(v))]
        u=u-v*np.dot(u,v)
        if np.dot(u,u)<1.e-8:u=np.cross(v,np.eye(3)[np.argmin(abs(v))])
        side[i]=unit(u)
    up=np.cross(tangent,side)
    a=np.deg2rad(d['twist'])*t[:,None]
    side,up=side*np.cos(a)+up*np.sin(a),up*np.cos(a)-side*np.sin(a)
    # Smooth elliptic section with rounded, closed ends.
    radius=np.clip(p[:,3:],.001,.4)
    base=np.arange(16)*np.pi/8
    rings=path[:,None,:]+(side*radius[:,0:1])[:,None]*np.cos(base)[:,None]+(up*radius[:,1:])[:,None]*np.sin(base)[:,None]
    rings=np.concatenate([np.broadcast_to(path[0],(1,16,3)),rings,np.broadcast_to(path[-1],(1,16,3))])
    normals=unit(np.cross(np.roll(rings,-1,axis=1)-np.roll(rings,1,axis=1),np.gradient(rings,axis=0)))
    normals[0]=-tangent[0]
    normals[-1]=tangent[-1]
    ring=np.arange(len(rings)*16).reshape(-1,16)
    a,b=ring[:-1],ring[1:]
    c,e=np.roll(a,-1,axis=1),np.roll(b,-1,axis=1)
    tri=np.stack((a,c,b,c,e,b),axis=-1).reshape(-1,3)
    vertices=rings.reshape(-1,3)[tri]
    face=np.cross(vertices[:,1]-vertices[:,0],vertices[:,2]-vertices[:,0])
    tri=tri[np.linalg.norm(face,axis=1)>1.e-10]
    vertices=rings.reshape(-1,3)[tri]
    vertices[:,:,2]-=vertices[:,:,2].min()-min(p[2] for p in d['points'])*.01
    normals=normals.reshape(-1,3)[tri]
    rgb=[int(d['color'][i:i+2],16)/255. for i in (1,3,5)]
    rows=np.empty((d['copies'],len(tri),3,10),'f')
    for i,angle in enumerate(np.arange(d['copies'])*2*np.pi/d['copies']):
        c,s=np.cos(angle),np.sin(angle)
        rot=np.array([[c,s,0],[-s,c,0],[0,0,1]])
        rows[i,:,:,:3]=vertices@rot
        rows[i,:,:,3:6]=normals@rot
    rows[:,:,:,6:9]=rgb
    rows[:,:,:,9]=float(d['glow'])
    return rows.reshape(-1,10)
