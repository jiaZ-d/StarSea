"""Adaptive geological and historical clocks. No rendering or inference here."""
import json
import math
import os
from pathlib import Path
import queue
import re
import threading
import numpy as np
import chronicle
import civic
import residents
import genealogy
import zipfile
import ecology
import council
import firmament
import territory
import intent
import landform
import scenery
import creation
import weather
import wishes
import dynamics
import morph

import rules
from rules import (TILE,UNIT,KM_PER_TILE,CELL_KM,MAX_RINGS,ISLAND_RINGS,MODES,FOCUS,
                   AGES,MICROBES,PLANTS,WOODS,HUMANS,FARMS,CLOCK,duration,LIMITS,
                   DEFAULT,LABELS,valid_laws,clip,mean4)


def interpret(text, current):
    text = text.strip()
    out = current.copy()
    if re.search('恢复默认|回归自然|现实物理|自然法则|现实世界', text):
        out = DEFAULT.copy()
    for mode, words in zip(MODES[1:], ('灵气|修仙|修真|仙侠|灵脉', '魔法|玄幻|奇幻|魔力', '科学|科技|机械|工业')):
        if re.search(words, text):
            out['mode'] = mode
            break
    for words, k, v in [('干旱|少雨', 'rain', 35), ('多雨|雨水充沛|多下雨', 'rain', 165),
                        ('冰封|严寒', 'heat', -8), ('炎热|酷暑','heat', 36),
                        ('低重力','gravity',50), ('灵气复苏|灵气充沛|高魔','power',170)]:
        if re.search(words, text):
            out[k] = v
    for k, words in [('heat','气温|温度'),('rain','降雨量?|雨量'),('gravity','重力'),('power','强度|灵气|魔力|科技')]:
        match = re.search(r'(?:'+words+r')\s*(?:为|设为|=|：|:)?\s*(-?\d+(?:\.\d+)?)\s*([倍gG]?)', text)
        if match:
            out[k] = round(float(match[1]) * (100 if match[2] else 1))
    if not valid_laws(out):
        raise ValueError('数值超出范围，请用滑块调整')
    return out


def noise(rng, cells, axis):
    # World coordinates never depend on the current map width.
    p = axis * (cells/2)
    i = np.floor(p).astype(np.int64)
    t = (p-i)**2 * (3-2*(p-i))
    i-=i.min()
    offset=int(np.floor(p.min()))
    j=np.arange(i.max()+2,dtype=np.int64)+offset
    a=(j[None,:]*374761393+j[:,None]*668265263+int(rng.integers(0,2**31))) & 0xffffffff
    a=((a^(a>>13))*1274126177)&0xffffffff
    a=((a^(a>>16))/2147483648.-1)
    a = a[:,i]*(1-t) + a[:,i+1]*t
    return (a[i]*(1-t[:, None]) + a[i+1]*t[:, None]).astype('f')


OLD_EXPAND = re.compile(r'^疆域向四方延展，现有 (\d+) 个地块。$')


def migrate_log(w):
    """Rewrite legacy expansion records that still spoke in blocks."""
    for row in w.log:
        match=OLD_EXPAND.match(row[1])
        if match:
            km=round(math.isqrt(int(match[1]))*KM_PER_TILE)
            row[1]=f'大地向四方延展，方圆 {km:,} 公里。'


def base(seed, rings, mode='自然', terrain=1.0):
    """Pure terrain layers for one frontier size, system and terrain tendency.

    Depends only on the seed, the number of rings, the system and the terrain
    factor, so it can be evaluated on a worker thread ahead of the expansion
    that will consume it. The result is identical to calling generate()
    synchronously at that size.
    """
    size=(3+rings)*2*TILE+1
    k=size//2
    axis=np.arange(-k,k+1,dtype='f')/UNIT
    X,Y=axis[None,:],axis[:,None]
    latitude=(np.sin(Y*1.4)**2).astype('f')
    radius=(3+rings)/3
    border=np.maximum(abs(X),abs(Y))/radius
    rng=np.random.default_rng(seed)
    ridges = sum(noise(rng,f,axis)*v for f,v in [(3,.58),(7,.24),(14,.11),(28,.055),(56,.028),(96,.014)])
    rock = np.exp(-abs(noise(rng,5,axis)+.13*noise(rng,23,axis))*4)
    sources = clip((noise(rng,9,axis)+.35)*.8)
    ridges*=3.3
    height = np.clip(.053 + ridges*.108 + rock*.075
                     - .115*np.exp(-5*(X**2+Y**2)), -.16,.39).astype('f')
    if mode!='自然':
        # The same underlying continent, expressed through a different
        # cosmology. Heights are shaped only where rock already rises, so the
        # coastline and habitability of lowlands stay comparable.
        crest = 1-np.abs(noise(rng,37,axis))
        high = clip((height-.005)/.2)
        if mode=='仙侠':
            height = (height + .128*high**1.6*crest**2 + .018*high*crest
                      - .010*clip((.02-height)/.2)*crest)
        elif mode=='玄幻':
            plateau = np.round(height/.04)*.04
            height = height*.55 + plateau*.45 + .034*high*crest
        else:
            height = mean4(mean4(height))*.55 + height*.45 - .008*crest*high
        height = np.clip(height,-.18,.48).astype('f')
        if mode=='仙侠':
            # Spirit veins concentrate where rock already gathers.
            rock = np.clip(rock*1.12,0,1).astype('f')
    if terrain!=1.0:
        # A world-wide tendency the player can command. About the same mean
        # elevation, but flatter or more rugged. 1.0 leaves the continent
        # bit-for-bit identical to the untouched generator.
        mean=float(height.mean())
        height=(mean+(height-mean)*terrain).astype('f')
        if terrain>1:
            crest=1-np.abs(noise(rng,53,axis))
            high=clip((height-.02)/.22)
            height=(height+.085*(terrain-1)*high**1.2*crest**2).astype('f')
        height=np.clip(height,-.2,.55).astype('f')
    # Folded ranges: ridged detail where the land already rises, so mountains
    # read as ranges rather than smooth domes. Coasts and lowlands untouched.
    folded=clip((height-.055)/.10)
    rf=clip(1.25-np.abs(noise(rng,17,axis)+.6*noise(rng,31,axis)+.3*noise(rng,59,axis)))
    height=(height+.058*folded**1.3*rf**2).astype('f')
    moist = clip(.23-height*1.8)
    if mode=='玄幻':
        # Mana saturates the ground and every water system.
        moist = clip(moist+.02).astype('f')
    zero = np.zeros_like(height)
    return dict(latitude=latitude,border=border,rock=rock,sources=sources,height=height,
                moist=moist,micro=zero.copy(),plants=zero.copy(),people=zero.copy())


class World:
    arrays = ('height','moist','micro','plants','people')

    def __init__(self, seed, laws=None):
        self.seed = seed
        self.laws = (DEFAULT if laws is None else laws).copy()
        if not valid_laws(self.laws):
            raise ValueError('无效法则')
        self.year = 0
        self.viable = self.steps = 0
        self.project = None
        self.civic=civic.initial()
        self._citizens=residents.empty()
        self._kin=genealogy.Register()
        self.fringe=[]
        self._edge=set()
        self._void=None
        self.dao=firmament.initial()
        self.sky_days=firmament.START
        self.focus = '均衡'
        self.goal = ''
        self.custom = None
        self.terrain_mode = self.laws['mode']
        self.terrain = 1.0
        self.scale = .55
        self.frontier=0.
        self.rings=0
        self.knowledge = self.energy = 0.
        self.log = []
        self.events = []
        self.paused = False
        self.timeline = ''
        self.nodes = []
        self.schools = {}
        self.zones = {}
        self.wildlife = []
        # Which plant kind holds each cell (0 none), the kinds themselves, and
        # a counter the view reads to know the map has changed.
        self.flora = None
        self.flora_kinds = []
        self.flora_version = 0
        self._climate = None
        self._aura = None
        self.regional = None
        self.regional_version = 0
        self._pending = None
        self._token = 0
        self.relief_rules = {}
        self.relief_jobs = {}
        self.scenery=self._sculpt=None
        self.creations=[]
        self.wish_path=None
        self.physics={}
        self._fields={}
        self.next_creation_id=0
        self._masks = {}
        self._shape_to = None
        self._shape_left = 0
        self.generate()
        self.prefetch()
        self.record('方地初凝，岩层在虚空中隆起。')

    @property
    def radius(self):
        return (3+self.rings)/3

    @property
    def size(self):
        return (3+self.rings)*2*TILE+1

    @property
    def extent_km(self):
        """Side length of the square world, in kilometres."""
        if self.fringe:
            k=self.rings+2
            width=max(int(any(p[i]==k for p in self.fringe))+int(any(p[i]==-k-1 for p in self.fringe)) for i in range(2))
            return (2*k+width)*KM_PER_TILE
        return (6+2*self.rings)*KM_PER_TILE

    @property
    def area_km2(self):
        core=6+2*self.rings-2*bool(self.fringe)
        return (core*core+len(self.fringe))*KM_PER_TILE**2

    def generate(self):
        for key,value in base(self.seed,self.rings,self.terrain_mode,self.terrain).items():
            setattr(self,key,value)

        self._bed=self.height.copy()
        self._masks.clear()

    def prefetch(self):
        """Compute the next frontier's base layers off the simulation thread.

        The result depends only on the seed, target size and system, so using
        it later changes neither the outcome nor its reproducibility; it only
        moves the heavy array work away from the frame that expands the world.
        """
        target=self.rings+1
        mode=self.terrain_mode
        terrain=self.terrain
        pending=self._pending
        if target>ISLAND_RINGS or (target>MAX_RINGS and not self.dao['islands']):
            self._pending=None
            return
        if pending is not None and pending[:3]==(target,mode,terrain):
            return
        self._token+=1
        slot=queue.SimpleQueue()
        seed=self.seed
        def work():
            try:
                slot.put(base(seed,target,mode,terrain))
            except Exception:
                slot.put(None)
        threading.Thread(target=work,daemon=True).start()
        self._pending=(target,mode,terrain,self._token,slot)

    def expand(self,from_island=False):
        if self.fringe:
            if not from_island and self.rings<=MAX_RINGS:territory.fill(self)
            return
        if self.rings>=(ISLAND_RINGS if from_island else MAX_RINGS):
            return
        old={k:getattr(self,k) for k in self.arrays}
        target=self.rings+1
        layers=None
        pending=self._pending
        if (pending is not None and pending[0]==target and pending[1]==self.terrain_mode
                and pending[2]==self.terrain):
            try:
                layers=pending[4].get_nowait()
            except queue.Empty:
                layers=None
        if layers is None:
            layers=base(self.seed,target,self.terrain_mode,self.terrain)
        self.rings=target
        for name,v in self._fields.items():self._fields[name]=np.pad(v,TILE)
        if self.scenery:
            self._sculpt=np.pad(self._sculpt,TILE)
        bed=layers['height'].copy()
        bed[TILE:-TILE,TILE:-TILE]=self._bed
        self._bed=bed
        self._masks.clear()
        if self._shape_left:
            self._shape_to=layers['height'].copy()
        for key,value in layers.items():
            setattr(self,key,value)
        for k,a in old.items():
            getattr(self,k)[TILE:-TILE,TILE:-TILE]=a
        if self.flora is not None:
            self.flora=np.pad(self.flora,TILE)
            self.flora_version+=1
        # Fields read from the old width are worked out again at the next round.
        self._climate=self._aura=None
        self._pending=None
        for zone in self.zones.values():
            zone['extent']=self.size//2
        intent.rebuild(self)
        self.prefetch()
        if not from_island:self.record(f'大地向四方延展，方圆 {self.extent_km:,} 公里。')

    def reshape(self, mode):
        """Blend the continent toward the terrain implied by a new system.

        Called when the player changes the world system mid-game. The height
        field eases to the new baseline over twelve steps instead of snapping,
        so settlements and forests are not torn apart in one frame.
        """
        if mode==self.terrain_mode:
            return
        target=base(self.seed,self.rings,mode,self.terrain)
        self.terrain_mode=mode
        # Spirit concentration is derived from the current system, including
        # during the height transition. Loading reconstructs this same field.
        self.rock=target['rock']
        self._shape_to=target['height'].copy()
        self._shape_left=12
        self._pending=None
        self.prefetch()
        self.record('山河回应法则 · 地势渐与'+mode+'相合。')

    def recast(self, terrain):
        """Ease the continent toward a player-commanded terrain tendency.

        1.0 is the untouched generator, lower values flatten the land and
        higher values raise ridges and peaks. Like a system change, the blend
        runs over twelve steps and keeps the same sea and ecosystems.
        """
        if abs(terrain-self.terrain)<1e-6:
            return
        target=base(self.seed,self.rings,self.terrain_mode,terrain)
        self.terrain=terrain
        self._shape_to=target['height'].copy()
        self._shape_left=12
        self._pending=None
        self.prefetch()
        self.record(f'地势重定 · 起伏调整为 {round(terrain*100)}%。')

    def record(self, text):
        self.log.insert(0, [self.year,str(text)[:140]])
        del self.log[80:]

    @property
    def population(self):
        return rules.residents(self.people)

    @property
    def age(self):
        return rules.age(self)

    @property
    def interval(self):
        return rules.interval(self)

    @property
    def sea(self):
        return float(np.clip((territory.mean(self,self.moist)-.45)*.14,-.067,.065))

    def field(self):
        return np.stack((self.height, self.moist, self.plants, self.people), axis=-1).astype('f')

    def step(self):
        from evolution import advance
        advance(self)

    def terrain_changed(self):
        """Apply the same shoreline guard to player and model changes."""
        self._climate=None
        territory.clear(self)
        self.update_shore(self.height<=self.sea)

    def update_shore(self,submerged):
        """Submerged ground loses terrestrial plants and permanent settlements."""
        self.plants[submerged]=0.
        if self.flora is not None and self.flora_kinds:
            lost=submerged & (self.flora!=0)
            if lost.any():
                removed=np.bincount(self.flora[lost])
                self.flora[lost]=0
                for code in np.flatnonzero(removed):
                    kind=self.flora_kinds[code-1]
                    kind['area']=max(0,kind['area']-int(removed[code]))
                    x,y=kind['xy']
                    if lost[y+self.size//2,x+self.size//2]:
                        ecology.centre(self,kind,code)
                self.flora_version+=1
        # Displaced residents can escape to adjacent shore, not across a sea.
        a=self.people
        y,x=np.nonzero(submerged & (a>0))
        if not len(x):return
        i=y[:,None]+np.array([-1,0,1,0])
        j=x[:,None]+np.array([0,-1,0,1])
        i=i.clip(0,self.size-1)
        j=j.clip(0,self.size-1)
        room=np.where(submerged[i,j],0.,1.-a[i,j])
        move=room*(a[y,x,None]/np.maximum(room.sum(axis=1,keepdims=True),1.e-8))
        np.add.at(a,(i,j),move)
        np.minimum(a,1.,out=a)
        a[y,x]=0.
        self._settlements=None

    def strengths(self):
        if self.focus=='自定义':
            return self.custom.copy()
        return [100 if key==self.focus else 0 for key in intent.DRIVES]

    def summary(self):
        return dict(年=self.year,纪元=AGES[self.age],体系=self.laws['mode'],方向=self.focus,方圆=self.extent_km,
                    土壤水分=round(float(territory.mean(self,self.moist))*100),
                    植被覆盖=round(float(territory.mean(self,self.plants>.22))*100),
                    人口=self.population,知识=round(self.knowledge),能量=round(self.energy))

    def snapshot(self):
        """Serializable save payload, taken on the simulation thread.

        The metadatum is encoded here because lists such as the log keep
        changing; the writer thread must never read live simulation state.
        """
        meta={k:v for k,v in vars(self).items()
              if not k.startswith('_') and not isinstance(v,np.ndarray)}
        meta['rules_version']=rules.RULE_VERSION
        meta['ecosystem_version']=1
        arrays={k:getattr(self,k).copy() for k in self.arrays}
        arrays['bed']=self._bed.copy()
        for i,n in enumerate(self.physics):arrays['physics'+str(i)]=self._fields[n].copy()
        self._kin.snapshot(arrays)
        if len(self._citizens):arrays['citizens']=self._citizens.copy()
        if self.scenery:
            arrays['sculpt']=self._sculpt.copy()
        if self.flora is not None:
            arrays['flora']=self.flora.copy()
        if self._shape_left:
            meta['shape_left']=self._shape_left
        return json.dumps(meta,ensure_ascii=False),arrays

    @staticmethod
    def write(snapshot, path):
        text,arrays=snapshot
        path = Path(path)
        tmp = path.with_suffix('.tmp')
        with tmp.open('wb') as f:
            with zipfile.ZipFile(f,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=1) as archive:
                for key,value in dict(meta=np.asarray(text),**arrays).items():
                    info=zipfile.ZipInfo(key+'.npy')
                    if key.startswith('kin_'):info=key+'.npy'
                    with archive.open(info,'w',force_zip64=True) as out:
                        np.lib.format.write_array(out,value,allow_pickle=False)
        os.replace(tmp,path)

    def save(self, path):
        self.write(self.snapshot(),path)

    @classmethod
    def load(cls,path):
        with np.load(path,allow_pickle=False) as data:
            meta = json.loads(str(data['meta']))
            version=meta.get('rules_version',0)
            if type(version)!=int or not 0<=version<=rules.RULE_VERSION:
                raise ValueError('存档规则版本不兼容，请使用对应版本打开')
            w = cls(meta['seed'],meta['laws'])
            w.rings=meta.get('rings',0)
            w.frontier=meta.get('frontier',0.)
            if not 0<=w.rings<=ISLAND_RINGS:
                raise ValueError('无效疆域')
            w.goal=meta.get('goal','')
            if not isinstance(w.goal,str) or len(w.goal)>500:
                raise ValueError('无效演进方向')
            if meta['focus']=='自定义':
                w.custom=meta.get('custom')
                if intent.focus_name(w.custom)!='自定义':
                    raise ValueError('无效演进方向')
            elif meta['focus'] not in FOCUS:
                raise ValueError('无效方向')
            for key in ('year','steps','viable','scale','focus','energy','knowledge','log'):
                setattr(w,key,meta[key])
            zones=meta.get('zones',{})
            wildlife=meta.get('wildlife',[])
            if isinstance(zones,dict):
                w.zones=zones
            if isinstance(wildlife,list):
                w.wildlife=wildlife
                # Saves made before naming give their creatures names on load.
                for s in w.wildlife:
                    if not s.get('leader') and s.get('origin')=='baseline':
                        s['leader']=intent.proper_name(w)
                    if s.get('kind')=='生灵' and s.get('species') and s['name']==s['species']:
                        s['name']=intent.proper_name(w)
            w.regional_version=meta.get('regional_version',0)
            w.terrain_mode=meta.get('terrain_mode','自然')
            try:
                w.terrain=float(meta.get('terrain',1.0))
            except (TypeError,ValueError):
                w.terrain=1.0
            w.paused=meta.get('paused',False) is True
            w.timeline=meta.get('timeline','')
            w.nodes=meta.get('nodes',[])
            w.generate()
            landform.restore(w,meta)
            creation.restore(w,meta.get('creations',[]),meta.get('next_creation_id',0))
            w.wish_path=meta.get('wish_path')
            wishes.validate(w.wish_path)
            if meta.get('scenery'):
                w.scenery=meta['scenery']
                scenery.validate(w.scenery['plan'])
                w._sculpt=data['sculpt']
                if (type(w.scenery['left'])!=int or not 1<=w.scenery['left']<=scenery.STEPS
                        or w._sculpt.shape!=w.height.shape or not np.isfinite(w._sculpt).all()
                        or np.max(abs(w._sculpt))>.04):
                    raise ValueError('无效的造景进度')
            if 'bed' in data:
                w._bed=data['bed']
                if w._bed.shape!=w.height.shape or w._bed.dtype!=w.height.dtype or not np.isfinite(w._bed).all():
                    raise ValueError('地势基线无效')
            if meta.get('shape_left'):
                w._shape_left=meta['shape_left']
                if type(w._shape_left)!=int or not 1<=w._shape_left<=12:
                    raise ValueError('无效地势过渡')
                w._shape_to=w.height
                if 'bed' not in data:
                    start=data['shape_from']
                    if start.shape!=w.height.shape or not np.isfinite(start).all():
                        raise ValueError('无效旧地势过渡')
                    w._bed=w.height+(start-w.height)*(w._shape_left/12)
            for key in cls.arrays:
                a = data[key]
                if a.shape != (w.size,w.size) or not np.isfinite(a).all():
                    raise ValueError('无效网格')
                setattr(w,key,a)
            w.fringe=meta.get('fringe',[])
            if not isinstance(w.fringe,list):raise ValueError('无效的界外疆域')
            territory.refresh(w)
            intent.rebuild(w)
            w.flora_version=int(meta.get('flora_version',0))
            legacy=not meta.get('ecosystem_version')
            ecology.restore(w,data['flora'] if 'flora' in data else None,meta.get('flora_kinds',[]),legacy)
            ecology.upgrade(w)
            dynamics.restore(w,data,meta)
            for s in w.wildlife:
                if 'morph' in s:morph.validate(s['morph'])
            migrate_log(w)
            chronicle.restore(w,meta)
            firmament.restore(w,meta)
            import foodweb
            foodweb.restore(w)
            civic.restore(w,data,meta)
            w._kin.restore(w,data,version)
            if w.terrain_mode!=w.laws['mode']:
                w.reshape(w.laws['mode'])
            if legacy:
                # Only older saves need hollow repair and relocation.
                landform.settle(w)
                for s in w.wildlife:
                    ecology.avoid_homes(w,s)
            ecology.aura(w)
            job=meta.get('project')
            if council.valid(job) and council.allowed(w,job['xy'],job['action']):
                w.project=job
        w.prefetch()
        return w
