"""Bounded, model-composed terrain fields. No model code is evaluated."""
import hashlib
import math
import re
import numpy as np
import intent

SHAPES=('峰','环','脊','波','散点','断层')
STEPS=24
BOUNDS=dict(x=(0,100),y=(0,100),width=(2,150),depth=(2,150),angle=(0,180),height=(-180,180))
PROMPT="""你是沙盒世界地貌设计师。根据玩家任意描述和区域数据创造地貌，返回参数，不要代码。
region为指定方位，name是简短地名。water是核心区域预期水面百分比0到95。
layers为1到6个有正负高度的地貌场，相加得到最终地形。用不同尺度组合。x和y为区域内中心坐标0至100，西南为0,0，东北为100,100。width和depth为两个方向尺度占该区域的百分比，angle是旋转角度。height为整数高度，负值下凹，显著地貌绝对值建议40到120。
shape可选峰(椭圆山体)、环(椭圆环带)、脊(狭长山岭)、波(平行波纹)、散点(遍布区域的随机起伏，width和depth表示单块尺寸，数值越小越密)、断层(阶梯)。
严格遵循形状语义。封闭的环一定要用正高度的环，中央湖泊用同心负高度的峰，不能用正峰填平湖心。许多分离的小块用正高度散点，宽深取6至16。水域为主时water取65到85。主体高度绝对值必须显著高于装饰层。reason简述方案。"""


def region_of(text):
    region=next((k for k in intent.REGIONS[6:] if k in text),None)
    return region or next((k for k,v in intent.DIRECTIONS.items() if re.search(v,text)),None)


def schema():
    def number(lo,hi):
        return dict(type='integer',minimum=lo,maximum=hi)
    layer=dict(shape=dict(type='string',enum=list(SHAPES)),**{k:number(*v) for k,v in BOUNDS.items()})
    return dict(name=dict(type='string',minLength=1,maxLength=16),
                region=dict(type='string',enum=list(intent.REGIONS)),water=number(0,95),
                layers=dict(type='array',minItems=1,maxItems=6,items=dict(type='object',
                    properties=layer,required=list(layer),additionalProperties=False)))


def validate(plan):
    if (type(plan)!=dict or set(plan)!=set(schema()) or plan['region'] not in intent.REGIONS
        or not isinstance(plan['name'],str) or not re.fullmatch(intent.NAME_RE,plan['name'])
        or type(plan['water'])!=int or not 0<=plan['water']<=95 or type(plan['layers'])!=list
        or not 1<=len(plan['layers'])<=6):
        raise ValueError('模型返回的景观范围或名称无效，请换个描述重试')
    for layer in plan['layers']:
        if (type(layer)!=dict or set(layer)!=set(BOUNDS)|{'shape'} or layer['shape'] not in SHAPES
            or any(type(layer[k])!=int or not lo<=layer[k]<=hi for k,(lo,hi) in BOUNDS.items())):
            raise ValueError('模型给出的地貌参数越界，请重试')
    if not any(layer['height'] for layer in plan['layers']):
        raise ValueError('景观没有高度变化，请重试')


def noise(rng,u,v):
    # Smooth random lattice, sampled in each layer's rotated coordinates.
    x,y=np.floor(u).astype(int),np.floor(v).astype(int)
    a,b=u-x,v-y
    a*=a*(3-2*a)
    b*=b*(3-2*b)
    grid=rng.uniform(-1,1,(int(y.max()-y.min())+2,int(x.max()-x.min())+2))
    x-=x.min()
    y-=y.min()
    return ((1-b)*((1-a)*grid[y,x]+a*grid[y,x+1])+b*((1-a)*grid[y+1,x]+a*grid[y+1,x+1]))


def elevation(w,plan):
    validate(plan)
    weight=intent.mask(w,plan['region'],w.size//2)
    iy,ix=np.nonzero(weight>.5)
    # Blend the outermost few rows too, so expanding the world during a
    # transition never leaves a sheer rectangular cut around the old border.
    edge=np.minimum(np.arange(w.size),np.arange(w.size)[::-1])
    fade=np.minimum(1.,np.minimum(edge[:,None],edge[None,:])/(w.size*.045))
    weight=weight*(fade*fade*(3-2*fade))
    core=weight>.9
    # Extend the coordinate frame through the feathered edges.
    axis=np.arange(w.size,dtype='f')
    sx,sy=int(np.ptp(ix)),int(np.ptp(iy))
    unit=min(sx,sy)*.01
    x=(axis-ix.min())[None,:]
    y=(axis-iy.min())[:,None]
    rng=np.random.default_rng([w.seed,int.from_bytes(hashlib.sha256(plan['name'].encode()).digest()[:4],'little')])
    field=np.zeros_like(w.height)
    for d in plan['layers']:
        angle=math.radians(d['angle'])
        a,b=math.cos(angle),math.sin(angle)
        dx,dy=(x-sx*d['x']*.01)/unit,(y-sy*d['y']*.01)/unit
        u=(a*dx+b*dy)/d['width']
        v=(a*dy-b*dx)/d['depth']
        s=d['shape']
        if s=='散点':
            f=noise(rng,u,v)+.29*noise(rng,u*2.5,v*2.5)
        elif s=='峰':
            f=np.exp(-2*(u*u+v*v))
        elif s=='环':
            f=np.exp(-40*(np.hypot(u,v)-1)**2)
        elif s=='波':
            f=np.cos(2*np.pi*u)*np.exp(-v*v)
        elif s=='脊':
            f=np.exp(-u*u-6*abs(v+.08*np.sin(u*5)))
        else:
            f=np.tanh(6*v)*np.exp(-u*u)
        field+=f*(d['height']*.001)
    # Keep fine relief from the actual continent, then choose a waterline.
    spread=float(field[core].std())
    if 0<spread<.023:
        field*=.023/spread
    field+=.065*(w.height-w.sea)
    if plan['water']:
        field-=float(np.percentile(field[core],plan['water']))
    else:
        field+=.027
    target=np.clip(w.sea+field,-.19,.52)
    return np.asarray((target-w.height)*weight,dtype='f')


def begin(w,plan,delta):
    validate(plan)
    if w.scenery:
        raise ValueError('已有景观正在形成，请等待完成或回退')
    if delta.shape!=w.height.shape or not np.isfinite(delta).all():
        raise ValueError('地势已改变，请重新推演')
    w.scenery=dict(plan=plan,left=STEPS,xy=[int(i-w.size//2) for i in np.unravel_index(abs(delta).argmax(),delta.shape)[::-1]])
    w._sculpt=delta/STEPS
    w.record('造景 · '+plan['region']+' · '+plan['name'])


def advance(w):
    if not w.scenery:
        return
    job=w.scenery
    w.height+=w._sculpt
    job['left']-=1
    if not job['left']:
        import chronicle
        plan=job['plan']
        chronicle.emit(w,'wonder-'+str(len(w.events)),job['xy'],plan['name']+'成形',
                       plan['region']+'的山川与水域经历了持续变化，新的地貌已融入世界。')
        w.scenery=w._sculpt=None
