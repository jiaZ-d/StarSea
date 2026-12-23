"""A bounded grid equation interpreter. No Python code evaluation."""
import ast
from functools import lru_cache
import re
import numpy as np
import rules
import intent

LIMIT=6
INPUTS=('水分','植被','岩性','海拔','水源','微生物','人口','光照','经度','纬度','周期')
OUTPUTS=('水分','植被','地势')
FUNCTIONS={'邻均':1,'扩散':1,'绝对值':1,'正弦':1,'较大':2,'较小':2,'上坡':1,'下坡':1}
PROMPT="""设计一个随时间演化的新物理量，name 为玩家指定名字，initial是初始百分数。分开描述三个过程。source 为形成条件的数学表达式，例如植被*(1-光照) 表示夜间依附植物形成；loss 为消散条件表达式，例如光照表示白天消散。两个表达式只填0至1左右的相对强度，不写等号或系数，始终成立用1，不发生用0。sourceRate 是每步生成百分数，lossRate是已有量每步消散百分数。diffusion是向四周扩散的百分数。target 选最终影响，amount 是每步反馈的千分数，增加取正，侵蚀或减少取负，不能为0。游戏会自动乘以新量，不需手写反馈公式。可用输入为水分、植被、岩性、水源、微生物、人口、光照（0到1）、海拔（相对海面）、经度、纬度（-1到1）、周期（0到6.28）及已有物理量。允许四则运算和 邻均(x)、扩散(x)、上坡(x)、下坡(x)、绝对值(x)、正弦(x)、较大(x,y)、较小(x,y)，请勿使用其他变量。"""


def design():
    def num(a,b):return dict(type='integer',minimum=a,maximum=b)
    base=fields()
    return dict(name=base['name'],initial=base['initial'],source=base['rate'],sourceRate=num(1,15),
                loss=base['rate'],lossRate=num(0,40),diffusion=num(0,45),target=base['target'],amount=num(-30,30))


def compile_law(raw,region,phrase,available):
    require(type(raw)==dict and raw.keys()==design().keys())
    for key,spec in design().items():
        if spec['type']=='integer':require(type(raw[key])==int and spec['minimum']<=raw[key]<=spec['maximum'])
        else:require(type(raw[key])==str and len(raw[key])<=140)
    n=raw['name']
    def term(k):
        v=raw[k].translate(str.maketrans('，（）×÷',',()*/')).strip()
        require(len(v)<=70)
        return v
    src,loss=term('source'),term('loss')
    rate=f"{raw['sourceRate']/100:g}*({src})"
    if raw['lossRate']:rate+=f"-{raw['lossRate']/100:g}*({loss})*{n}"
    if raw['diffusion']:rate+=f"+{raw['diffusion']/100:g}*扩散({n})"
    amount=raw['amount']
    require(amount!=0,'物理量缺少实际反馈，请重试')
    if raw['target']=='地势':amount=max(-5,min(5,amount))
    p=dict(name=n,initial=raw['initial'],region=region,rate=rate,target=raw['target'],effect=f'{amount/1000:g}*{n}')
    validate(p,available)
    return p


def fields():
    return dict(name=dict(type='string',minLength=1,maxLength=12),initial=dict(type='integer',minimum=0,maximum=100),
                rate=dict(type='string',minLength=1,maxLength=140),target=dict(type='string',enum=list(OUTPUTS)),
                effect=dict(type='string',minLength=1,maxLength=140))


def require(ok,msg='新物理量格式无效'):
    if not ok:raise ValueError(msg)


@lru_cache(maxsize=128)
def parse(text):
    require(type(text)==str and 0<len(text)<=140 and re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9_ .()+*/,\-]+',text),'公式仅支持数值、变量、四则运算和指定函数')
    try:root=ast.parse(text.strip(),mode='eval').body
    except (ValueError,SyntaxError,RecursionError):raise ValueError('物理公式语法有误') from None
    names=set()
    def visit(node,depth):
        require(depth<=10,'物理公式过深')
        if isinstance(node,ast.Constant) and type(node.value) in (int,float) and abs(node.value)<=100:return
        if isinstance(node,ast.Name):
            names.add(node.id)
            return
        if isinstance(node,ast.BinOp) and type(node.op) in (ast.Add,ast.Sub,ast.Mult,ast.Div):
            visit(node.left,depth+1)
            visit(node.right,depth+1)
            return
        if isinstance(node,ast.UnaryOp) and type(node.op) in (ast.UAdd,ast.USub):
            visit(node.operand,depth+1)
            return
        if (isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and not node.keywords
            and FUNCTIONS.get(node.func.id)==len(node.args)):
            for child in node.args:visit(child,depth+1)
            return
        raise ValueError('公式包含不支持的运算')
    require(sum(1 for _ in ast.walk(root))<=80,'物理公式过长')
    visit(root,0)
    return root,frozenset(names)


def validate(p,available=None):
    require(type(p)==dict and set(p)==set(fields())|{'region'} and p['target'] in OUTPUTS and p['region'] in intent.REGIONS)
    n=p['name']
    require(type(n)==str and re.fullmatch(r'[\u3400-\u9fffA-Za-z][\u3400-\u9fffA-Za-z0-9_]{0,11}',n)
            and n not in INPUTS+OUTPUTS and n not in FUNCTIONS,'新物理量必须有独立名称')
    require(type(p['initial'])==int and 0<=p['initial']<=100)
    for k in ('rate','effect'):
        require(type(p[k])==str)
        names=parse(p[k])[1]
        if available is not None:
            missing=names-set(available)-set(INPUTS)-{n}
            require(not missing,'未定义物理量 '+'、'.join(sorted(missing)))
    require(n in parse(p['effect'])[1],'反馈公式需包含新物理量自身')


def compute(w,text,values):
    def calc(node):
        if isinstance(node,ast.Constant):return float(node.value)
        if isinstance(node,ast.Name):return values[node.id]
        if isinstance(node,ast.UnaryOp):
            v=calc(node.operand)
            return -v if isinstance(node.op,ast.USub) else v
        if isinstance(node,ast.BinOp):
            a,b=calc(node.left),calc(node.right)
            if isinstance(node.op,ast.Add):v=a+b
            elif isinstance(node.op,ast.Sub):v=a-b
            elif isinstance(node.op,ast.Mult):v=a*b
            else:v=np.divide(a,np.where(np.abs(b)<1.e-6,1.,b))*np.greater_equal(np.abs(b),1.e-6)
            return np.clip(v,-1000.,1000.)
        f=node.func.id
        a=calc(node.args[0])
        if f=='较大':return np.maximum(a,calc(node.args[1]))
        if f=='较小':return np.minimum(a,calc(node.args[1]))
        if f=='正弦':return np.sin(a)
        if f=='绝对值':return np.abs(a)
        if np.ndim(a)<2:a=np.broadcast_to(np.float32(a),w.height.shape)
        if f in ('邻均','扩散'):
            avg=rules.neighbours(w,a)
            return avg if f=='邻均' else avg-a
        # Sample locally higher or lower cells, weighted by the head difference.
        z=w.height
        sign=1 if f=='上坡' else -1
        result=np.zeros_like(z)
        weight=np.zeros_like(z)
        for axis in (0,1):
            for shift in (-1,1):
                dh=np.maximum(0,(np.roll(z,shift,axis)-z)*sign)
                edge=0 if shift==1 else -1
                if axis:dh[:,edge]=0
                else:dh[edge,:]=0
                if w._void is not None:dh[np.roll(w._void,shift,axis)]=0
                weight+=dh
                result+=dh*np.roll(a,shift,axis)
        return np.where(weight>0,result/np.maximum(weight,1.e-8),a)
    return calc(parse(text)[0])


def install(w,p):
    validate(p,w.physics)
    require(len(w.physics)<LIMIT,'最多同时保留六个新物理量')
    require(p['name'] not in w.physics,'同名物理量已存在')
    w.physics[p['name']]=dict(p,enabled=True)
    w._fields[p['name']]=np.asarray(intent.mask(w,p['region'],w.size//2)*(p['initial']*.01),dtype='f')


def restore(w,data,meta):
    fields=meta.get('physics',{})
    require(type(fields)==dict and len(fields)<=LIMIT)
    for i,(n,p) in enumerate(fields.items()):
        require(type(p)==dict and type(p.get('enabled'))==bool and p.get('name')==n)
        validate({k:v for k,v in p.items() if k!='enabled'},fields)
        a=data['physics'+str(i)]
        require(a.shape==w.height.shape and a.dtype==np.float32 and np.all((0<=a)&(a<=1)))
        w._fields[n]=a
    w.physics=fields


def advance(w):
    active=[p for p in w.physics.values() if p['enabled']]
    if not active:return
    import ecology
    axis=np.linspace(-1,1,w.size,dtype='f')
    values=dict(水分=w.moist,植被=w.plants,海拔=w.height-w.sea,岩性=w.rock,水源=w.sources,
                微生物=w.micro,人口=w.people,光照=max(0.,float(np.sin(2*np.pi*(w.sky_days%1-.25)))),
                经度=np.broadcast_to(axis[None,:],w.height.shape),纬度=np.broadcast_to(axis[:,None],w.height.shape),
                周期=float(w.steps%100)*np.pi/50,**w._fields)
    # Double-buffer all quantities. Cross-coupled rates see the same old state.
    updates={}
    weights={}
    for p in active:
        n=p['name']
        weights[n]=intent.mask(w,p['region'],w.size//2)
        rate=compute(w,p['rate'],values)
        v=np.clip(values[n]+weights[n]*np.clip(rate,-.25,.25),0.,1.).astype('f')
        if w._void is not None:v[w._void]=0
        updates[n]=v
    w._fields.update(updates)
    values.update(updates)
    effects={}
    for p in active:
        field=p['target']
        effects[field]=effects.get(field,0.)+weights[p['name']]*compute(w,p['effect'],values)
    for key,dst in [('植被',w.plants),('水分',w.moist),('地势',w.height)]:
        if key not in effects:continue
        delta=effects[key]
        if key=='地势':
            dst+=np.clip(delta,-.005,.005)
            np.clip(dst,-.2,.55,out=dst)
            w.terrain_changed()
        else:
            delta=np.clip(delta,-.05,.05)*(values['海拔']>0)
            if key=='植被':
                f=rules.fertility(w,rules.habitat(values['海拔'],ecology.climate(w)['temp'],w.moist),w.micro)
                delta=np.where(delta>0,delta*f,delta)
            dst+=delta
            np.clip(dst,0,1,out=dst)
    w._climate=None


def describe(p):
    n=p['name']
    yield f"{p['region']} · {n} · 初值 {p['initial']}% · 持续生效"
    yield f"每步 Δ{n} = {p['rate']}"
    yield f"反馈 Δ{p['target']} = {p['effect']}"
