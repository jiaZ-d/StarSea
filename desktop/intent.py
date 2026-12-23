"""Player-authored geographic policy and living populations."""
import re
import math
import unicodedata
import numpy as np
import chronicle
import ecology

REGIONS=('全境','北方','南方','东方','西方','中部','东北','西北','东南','西南')
BIOMES=('保持','冰原','荒漠','雨林','自然')
DENSITY=('保持','人迹罕至','繁盛','自然')
FORMS=('灵体','鹿','狼','飞鸟')
KINDS=('无','生灵','种群')
HABITATS=('广适','耐寒','林栖','耐旱')
EFFECTS=('无','自带')+tuple(ecology.FUNCTIONS)   # 自带: a bestiary species keeps its own gifts
FIELDS=dict(region=REGIONS,biome=BIOMES,density=DENSITY,kind=KINDS,form=FORMS,habitat=HABITATS,effect=EFFECTS)
DEFAULTS={k:v[0] for k,v in FIELDS.items()} | dict(name='',count=1)
# Creatures implied by a world's own cosmology. They appear on their own once
# the world is old enough, and live beside anything the player introduces.
MODE_FAUNA={
    '仙侠':[('灵鹤','飞鸟','林栖'),('玄鹿','鹿','林栖'),('玉面狐','狼','广适'),('山魈','灵体','林栖')],
    '玄幻':[('焰狼','狼','广适'),('晶角鹿','鹿','耐寒'),('幻翼鸟','飞鸟','广适')],
}
DIRECTIONS={'北方':r'北方|北境|北部|北边|北域|极北|北地|北面|北极','南方':r'南方|南境|南部|南边|南域|极南|南地|南面|南极',
            '东方':r'东方|东境|东部|东边|东域|东面','西方':r'西方|西境|西部|西边|西域|西面','中部':'中央|中心|中部|中原'}
NAME_RE=r'[\u3400-\u9fffA-Za-z0-9·_-]{1,16}'

# Independent bonuses on top of the baseline. The same controls drive the
# short presets, free-text preview and saved custom directions.
DRIVES=('拓土','繁育','求知')
DIRECTION_WORDS=(
    r'拓土|扩张|开疆|拓荒|开拓|拓展|扩大(?:世界|领土|版图|疆域|大陆|土地|地图|领地)|扩展|疆域增长',
    r'繁育|繁茂|繁花|绿化|植树|造林|万物生长|草木生长|植被生长|生命繁衍|生机勃勃|(?:优先|发展|促进|加快|加速|增加|繁荣)(?:生态|生命|植被|森林|生物多样性)',
    r'求知|知识|智慧|科研|研究|教育|(?:进化|发展|促进|推动|加快|加速|优先|迈向|走向)(?:人类|部落|人类的)?(?:文明|科技|科学)|文明(?:快速|加快|加速|优先)?(?:进步|发展|演进|兴起|繁荣|进化)|科技(?:进步|发展|优先)',
)


def direction(text):
    text=re.sub(r'\s+','',unicodedata.normalize('NFKC',text))
    if re.search('不想|不要|禁止|停止|取消|不再|避免|别再',text):
        return None
    scores=[]
    for pattern in DIRECTION_WORDS:
        m=re.search('(?:'+pattern+r')(?:(?:强度|设为|为|=|:)?([+-]?\d+(?:\.\d+)?)(%)?)?',text)
        value=round(float(m[1])) if m and m[1] else 100 if m else 0
        if not 0<=value<=100:
            raise ValueError('演进方向的强度范围为 0% 至 100%')
        scores.append(value)
    if any(scores) or re.search('均衡|平衡发展|自然发展|自然演化|自然演进|自由演化|自主演化|拓土|繁育|求知',text):
        return scores


def focus_name(scores):
    if (not isinstance(scores,list) or len(scores)!=3 or
            any(type(v)!=int or not 0<=v<=100 for v in scores)):
        raise ValueError('无效演进强度')
    if not any(scores):
        return '均衡'
    if sum(scores)==100 and 100 in scores:
        return DRIVES[scores.index(100)]
    return '自定义'


def strength_text(values):
    return '  '.join(f'{name} {v}%' for name,v in zip(DRIVES,values) if v) or '均衡'


TERRAIN_RANGE=(.2,2.0)
TERRAIN_WORDS=((r'崇山峻岭|崇山|群山|群峰|峰峦|多山|山地|山脉纵横|高山|险峰|山峦',1.55),
               (r'丘陵|起伏|岗地|坡地|层峦',.8),
               (r'平坦|平缓|平原|一马平川|低地|开阔|坦荡',.45))


def terrain(text):
    """Read a world-wide terrain tendency from free text.

    Returns a factor where 1.0 is the untouched generator, values below 1
    flatten the land and values above 1 raise ridges and peaks. Returns None
    when the text says nothing about terrain.
    """
    text=re.sub(r'\s+','',unicodedata.normalize('NFKC',text))
    if not text:
        return None
    if re.search(r'(?:恢复|回归|还原)[^，,。]{0,4}(?:地形|地势)|(?:地形|地势)(?:恢复|回归|还原)|自然地形|默认地形|原本地形',text):
        return 1.0
    match=re.search(r'(?:地形|地势|山势|起伏)\s*(?:为|设为|=|：|:)?\s*(\d+(?:\.\d+)?)\s*(%|倍)?',text)
    if match:
        value=float(match[1])
        if match[2]=='%':
            value*=.01
        return round(min(max(value,TERRAIN_RANGE[0]),TERRAIN_RANGE[1]),2)
    for pattern,value in TERRAIN_WORDS:
        if re.search(pattern,text):
            return value
    return None


def parse(text):
    text=re.sub(r'\s+','',unicodedata.normalize('NFKC',text))
    plan=DEFAULTS.copy()
    region=next((k for k in REGIONS[6:] if k in text),None)
    if not region:
        region=next((k for k,v in DIRECTIONS.items() if re.search(v,text)),'全境')
    plan['region']=region
    if re.search('解除冰封|恢复自然|撤销区域|取消冰封|冰雪消融',text):
        plan.update(biome='自然',density='自然')
    else:
        for k,pattern in [('冰原','冰原|冰川|冰封|雪原|寒冬|极寒|永冻|终年积雪|冰天雪地|大雪纷飞'),
                          ('荒漠','沙漠|荒漠|寸草不生|干旱|沙化'),('雨林','雨林|森林茂密|草木繁盛|丛林|森林茂盛|多雨')]:
            if re.search(pattern,text):
                plan['biome']=k
                break
        if re.search('人迹罕至|地广人稀|人烟稀少|荒无人烟|无人居住|人烟罕至|人口稀少',text):
            plan['density']='人迹罕至'
        elif re.search('人口稠密|人丁兴旺|人口繁盛|人烟稠密|城镇繁荣',text):
            plan['density']='繁盛'
    generic=re.search('种群|族群|生灵|物种|生物|异兽|动物|兽群|鸟群',text)
    action=re.search('出现|诞生|孕育|创造|引入|降临|生成|新增|召唤|增加|降生|栖息|繁衍|有一',text)
    named=re.search(r'[「“《"]('+NAME_RE+r')[」”》"]|(?:名为|叫做|取名为?|名叫|叫)('+NAME_RE+r')',text)
    amount=re.search(r'(\d+)(?:只|头|匹|条|个|羽)',text)
    if generic or (action and (named or amount or re.search('一[只头匹条群]|鹿|狼|狐|鸟|鹤|龙|凤|精灵',text))):
        group=bool(re.search('种群|族群|物种|一群|成群|鸟群|兽群|繁衍|一批',text)) or (amount and int(amount[1])>1)
        plan['kind']='种群' if group else '生灵'
        plan['count']=int(amount[1]) if amount else 24 if group else 1
        if named:
            name=named[1] or named[2].split('的',1)[0]
        else:
            part=re.split(r'(?:出现|诞生|孕育|创造|引入|降临|生成|新增|召唤|增加|降生|有一)(?:了)?',text)[-1]
            part=re.split(r'[,。;、]|栖息|生活在|繁衍|居住|出没',part)[0]
            part=re.sub(r'^(?:一个|一只|一种|一头|一群|一批|群|一匹|一条|\d+[只头匹条个羽]|新的?|耐寒的?|适应寒冷的?|的)+','',part)
            part=re.sub(r'(?:(?:的?种群|族群|物种|生灵|生物|动物|群))+$','',part)
            name=part if re.fullmatch(NAME_RE,part) and action else ''
        plan['name']=name or ('霜角鹿' if plan['biome']=='冰原' else '星原鹿' if group else '初光')
        cue=plan['name']
        if not group:
            # Keep species separate from the proper name, including “名为…的白鹿”.
            body=text
            if named:
                body=re.sub(r'(?:名为|名叫|取名为?|叫做|叫)?[「“《"]?'+re.escape(name)+r'[」”》"]?的?','',text)
            species=re.search(r'一(?:只|匹|头|条|个|羽)(?:新的?|特殊的?)?([\u3400-\u9fff]{0,9}?(?:鹿|牛|马|羊|兔|熊|狼|狐|犬|虎|豹|鸟|鹤|鹰|凤|凰|雀|灵体|精灵|神兽|灵兽|异兽|龙))(?=[,。；;、]|$)',body)
            if species:
                cue=species[1]
                plan['species']=cue
                if not named:plan['name']=cue
        if re.search('鹿|麋|羊|马|牛|兔|羚',cue): plan['form']='鹿'
        elif re.search('狼|狐|犬|虎|豹|猫|熊',cue): plan['form']='狼'
        elif re.search('鸟|鹤|鹰|雀|鸾|凤|燕|雕',cue): plan['form']='飞鸟'
        if re.search('冰|寒|雪|霜|冻',text+cue): plan['habitat']='耐寒'
        elif re.search('沙漠|荒漠|耐旱',text): plan['habitat']='耐旱'
        elif re.search('林栖|森林|雨林',text): plan['habitat']='林栖'
        # A species out of the bestiary comes with its own look and its first gift.
        if not group and 'species' not in plan:
            found=next((n for n in sorted(ecology.BY_NAME,key=len,reverse=True) if n in text and n!=plan['name']),None)
            if found:
                plan['species']=found
        sp=ecology.BY_NAME.get(plan['name']) or ecology.BY_NAME.get(plan.get('species',''))
        if sp is not None:
            plan['form']=sp['form']
            plan['effect']=sp['effect'][0] if sp['effect'] else '无'
    regional=region!='全境' or re.search('全境|整片|冰原|荒漠|雨林|沙漠|雪原|撤销区域',text)
    if plan['kind']!='无' or plan['density']!='保持' or (regional and plan['biome']!='保持'):
        return plan


def proper_name(w):
    used={s['name'] for s in w.wildlife}|{s.get('leader') for s in w.wildlife}
    for i in range(256):
        key=(w.seed+len(w.wildlife)*71+i*37)%256
        name='云照青霜星月雪岚望听若玄白清浮落'[key//16]+'川遥澜光微辰羽霁璃歌风溪影尘明舒'[key%16]
        if name not in used:return name


def personalize(w,plan):
    if plan['kind']=='生灵' and (plan.get('species')==plan['name'] or plan['name']=='初光'):
        return dict(plan,name=proper_name(w))
    return plan


def title(s,member=0):
    if s.get('leader') and not member:
        return s['leader']+' · '+ecology.called(s)
    return ecology.called(s)+(' · '+s['species'] if s.get('species') else '')


def validate(plan):
    if not isinstance(plan,dict) or plan.keys()-{'species'}!=DEFAULTS.keys() or any(plan[k] not in v for k,v in FIELDS.items()):
        raise ValueError('无法识别区域或物种类型')
    if 'species' in plan and (plan['kind']=='无' or not isinstance(plan['species'],str) or not re.fullmatch(NAME_RE,plan['species'])):
        raise ValueError('请检查生灵种类')
    if plan['kind']=='无':
        if plan['biome']==plan['density']=='保持':
            raise ValueError('请指定气候、定居倾向或生灵')
        return
    if not isinstance(plan['name'],str) or not re.fullmatch(NAME_RE,plan['name']):
        raise ValueError('名称请使用 1 至 16 个汉字、字母或数字')
    if type(plan['count'])!=int or not 1<=plan['count']<=9999 or (plan['kind']=='生灵' and plan['count']!=1):
        raise ValueError('独立生灵数量为 1，种群初始数量为 1 至 9999')


def mask(w,region,start):
    weights=_weights(w,region,start)
    return weights if w._void is None else np.where(w._void,0.,weights)


def _weights(w,region,start):
    axis=np.arange(w.size,dtype='f')-w.size//2
    x,y=axis[None,:],axis[:,None]
    if region=='全境':
        return np.ones_like(w.height)
    def band(a):
        f=np.clip((a/start-.23)/.27,0,1)
        return f*f*(3-2*f)
    if region=='中部':
        return 1-band(np.maximum(abs(x),abs(y)))
    weight=1.
    for d,z in [('北',y),('南',-y),('东',x),('西',-x)]:
        if d in region:
            weight=weight*band(z)
    return np.broadcast_to(weight,w.height.shape)


def rebuild(w):
    w._climate=None
    # Channel order: ice, aridity, tropical growth, settlement suppression.
    w.regional=None
    w.regional_version=getattr(w,'regional_version',0)+1
    if not w.zones:
        return
    field=np.zeros((w.size,w.size,4),'f')
    for region,z in w.zones.items():
        b=mask(w,region,z['extent'])
        for j,value in enumerate(z['current']):
            if value:
                field[:,:,j]+=b*value
    w.regional=field.clip(-1,1)


def advance_regions(w):
    dirty=False
    for region,z in list(w.zones.items()):
        if z['left']:
            z['current']=[a+(b-a)/z['left'] for a,b in zip(z['current'],z['goal'])]
            z['left']-=1
            dirty=True
            if not z['left'] and not any(z['goal']):
                del w.zones[region]
    if dirty:
        rebuild(w)


def apply(w,plan):
    validate(plan)
    plan=personalize(w,plan)
    region=plan['region']
    extent=w.size//2
    xy=None
    if plan['kind']!='无':
        if any(plan['name'] in (s['name'],s.get('leader')) for s in w.wildlife):
            raise ValueError('这个名字已存在，请换个名字')
        # Extinct records stay for their history; only the living take a place.
        if sum(1 for s in w.wildlife if s['count'] and s['kind']=='种群')>=ecology.MAX_HERDS*2:
            raise ValueError(f'在世种群已有 {ecology.MAX_HERDS*2} 个，待有种群消亡后再引入')
        b=mask(w,region,extent)
        livable=(w.height>w.sea+.005)&(b>.5)
        if plan['kind']=='种群' and plan['form']!='灵体':
            occupied=ecology.settlements(w)
            remote=livable&ecology.clear_land(occupied)
            livable=remote if remote.any() else livable&ecology.clear_land(occupied,ecology.FOOT_CLEARANCE)
        if not livable.any():
            raise ValueError('当地没有合适陆地，请换个区域')
        score=b*(.4+w.plants*.45+w.moist*.22+.3*w.sources)*(1.-.9*w.people)
        # A player may introduce a species into a harsh region. Within it,
        # prefer habitat this species can actually use, not the greenest cell.
        species=ecology.BY_NAME.get(plan.get('species') or plan['name'])
        if species and species['kind']=='动物':
            score*=.025+ecology.suited(ecology.climate(w),species['niche'])
        if livable[5:-5,5:-5].any():
            livable[:5]=livable[-5:]=False
            livable[:,:5]=livable[:,-5:]=False
        for other in w.wildlife:
            x,y=other['xy']
            score[max(0,y+extent-6):y+extent+7,max(0,x+extent-6):x+extent+7]*=.05
        xy=chronicle.position(w,score*livable)
    if plan['biome']!='保持' or plan['density']!='保持':
        z=w.zones.setdefault(region,dict(current=[0.]*4,goal=[0.]*4,extent=extent))
        if plan['biome']!='保持':
            z['goal'][:3]=[int(plan['biome']==b) for b in BIOMES[1:4]]
        if plan['density']!='保持':
            z['goal'][3]={'人迹罕至':1,'繁盛':-.55,'自然':0}[plan['density']]
        z['left']=8
        desc=' · '.join(x for x in (region,plan['biome'],plan['density']) if x!='保持')
        w.record(f'地域演化 · {desc}')
    if xy is not None:
        effect=[plan['effect']] if plan['effect'] not in ('无','自带') else []
        sp=ecology.BY_NAME.get(plan['name'])
        if sp is None:
            # A population or an individual named by the player still follows the
            # species it was called after.
            sp=ecology.BY_NAME.get(plan.get('species',''))
        if sp is not None and plan['kind']=='种群':
            # A bestiary species keeps its niche and size; the player's gift replaces
            # its own, and a name given in the dialog is the herd's to go by.
            named=plan['name'] if plan['name']!=sp['name'] else proper_name(w)
            entry=ecology.record(w,sp,'player',named)
            entry.update(xy=xy,count=plan['count'],stock=float(plan['count']),region=region)
            if effect:
                entry['effect']=effect
        elif sp is not None:
            # A named individual of a bestiary species: it shares the look and the gifts.
            entry={k:plan[k] for k in ('name','count','kind','form','habitat','region')}
            entry.update(xy=xy,born=w.year,stock=float(plan['count']),origin='player')
            ecology.inherit(entry,sp)
            if effect:
                entry['effect']=effect
        else:
            entry={k:plan[k] for k in ('name','count','kind','form','habitat','region')}
            if 'species' in plan:entry['species']=plan['species']
            entry.update(xy=xy,born=w.year,stock=float(plan['count']),origin='player')
            ecology.adopt(entry)
            if effect:
                entry['effect']=effect
        entry.update(how='诞生',seen=w.steps)
        w.wildlife.append(entry)
        chronicle.emit(w,'arrival-'+str(len(w.wildlife)),xy,plan['name']+'降生',
                       f'玩家引导下，{region}出现了{plan["count"]}个新生个体。'+(title(entry) if plan['kind']=='生灵' else ''),plan['name'] if plan['kind']=='生灵' else '')
    return xy


def habitat_fitness(w,habitat):
    """Per-cell fitness of a habitat, the one measure that decides both
    where a species settles and how it later fares. Ice and drought come
    from player-authored regions; forests and moisture from the world.
    """
    ice=w.regional[...,0] if w.regional is not None else np.zeros_like(w.height)
    dry=w.regional[...,1] if w.regional is not None else np.zeros_like(w.height)
    if habitat=='耐寒':
        f=.56+.44*ice
        if float(w.laws.get('heat',15))<=0:
            f=f+.12
    elif habitat=='耐旱':
        f=.54+.46*dry
        if float(w.laws.get('heat',15))>=30:
            f=f+.12
    elif habitat=='林栖':
        f=w.plants
    else:
        f=(.52+.42*w.moist)*(1-.89*ice)*(1-.85*dry)
    return np.clip(f,0,1).astype('f')


def baseline(w):
    """Let creatures emerge where the land suits them; see ecology.arrive."""
    ecology.arrive(w)


def advance_fauna(w):
    if not w.wildlife:
        return
    k=w.size//2
    sea=w.sea
    herds=[s for s in w.wildlife if s['count'] and s['kind']=='种群']
    # Hunters press the grazers near them, and thrive where those grazers are.
    pressure=ecology.hunt(w,herds) if any('狩猎' in s.get('effect',()) for s in herds) else {}
    for n,s in enumerate(w.wildlife):
        if s['count']==0:
            continue
        x,y=s['xy']
        i,j=y+k,x+k
        # Seek viable ground nearby when the coast shifts.
        if w.height[i,j]<=sea+.002 and s['form'] not in ('飞鸟','灵体'):
            # A flooded herd can gain nearby shore, not blink across an ocean.
            a,b=max(0,i-6),max(0,j-6)
            patch=w.height[a:i+7,b:j+7]
            dy,dx=np.ogrid[:patch.shape[0],:patch.shape[1]]
            dist=(dy+a-i)**2+(dx+b-j)**2
            refuges=(patch>sea+.004)&(dist<=36)
            if refuges.any():
                u,v=divmod(int(np.where(refuges,dist,37).argmin()),patch.shape[1])
                i,j=a+u,b+v
                s['xy']=[j-k,i-k]
                s['moved']=w.steps
        import foodweb
        if s['kind']=='生灵':
            foodweb.live(w,s,n,0.,0.)
            continue
        ecology.avoid_homes(w,s)
        i,j=s['xy'][1]+k,s['xy'][0]+k
        fitness=ecology.fitness(w,s,i,j)
        if w.height[i,j]<=sea and s['form'] not in ('飞鸟','灵体'):
            fitness=0.
        elif (fitness<.1 and w.regional is not None and w.regional[i,j,0]>.5
              and w.steps%4==0 and w.steps%ecology.EVERY and s.get('niche')):
            ecology.migrate(w,ecology.climate(w),s)
            i,j=s['xy'][1]+k,s['xy'][0]+k
            fitness=ecology.fitness(w,s,i,j)
        pop=s.get('pop') or {}
        pressed,prey=pressure.get(id(s),(0.,0.))
        capacity=40+500*fitness+200*w.plants[i,j]
        capacity*=pop.get('capacity',500)/500.
        if '狩猎' in s.get('effect',()):
            capacity*=.5+.5*min(1.5,prey)
        stock=s['stock']
        nutrition=foodweb.live(w,s,n,pressed,prey)
        rate=nutrition+.065*(fitness-.24)*pop.get('rate',1.)-.035*stock/capacity-.05*pressed
        s['stock']=float(stock*(1+max(-.15,rate)))
        s['count']=round(s['stock'])
        if not s['count']:
            s['gone']=w.steps
            chronicle.emit(w,f'extinct-{n}-{w.steps}',s['xy'],ecology.called(s)+'消亡',
                           '最后一批个体消失，原栖息地仍保留在纪事中。')
