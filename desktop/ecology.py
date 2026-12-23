"""Species and their ways of living.

A bestiary of real and mythical animals and plants, each with the climate it
needs; the rounds in which newcomers settle, herds migrate and branch, traits
drift until an isolated population has become a new species, and plant ranges
spread, retreat and die out; and the special functions some species work on the
land about them.

Nothing here reads or writes the screen, and nothing is left to chance in the
moment: every outcome is a pure function of the world's fields and its step
count, so the same world at the same step holds the same species.
"""
import math
import numpy as np
import chronicle
import weather

UNIT=72
EVERY=20                 # steps between ecology rounds
MAX_SPECIES=16           # animal species alive at once
MAX_HERDS=24             # animal populations alive at once
MAX_PLANTS=16            # plant species alive at once
MAX_SPLIT=8              # species that arose by differentiation, alive at once
LEAVE=20                 # cells a branch puts between itself and every other herd
SHOW_LOST=24             # extinct populations spelled out in the chronicle before they fold away
STRIDE=4                 # coarse grid, in cells, on which newcomers are scored
ARRIVE=.45               # fitness a newcomer's best ground must reach
NATIVE=.30               # the bar for a system's own creatures, as it always was
SPREAD=3                 # cells a plant range may advance in a round
HOLD=30                  # cells a plant kind needs to keep a range; fewer for three rounds and it is lost
FOOTHOLD=60              # cells of good ground a newcomer needs before it takes root
FAINT=3                  # poor rounds in a row before a kind is lost
MYTH=.85                 # how much of its fitness a legendary plant counts in competition
TAKE=.6                  # fitness a plant newcomer's best ground must reach; .7 to return
FIRST=10                 # plant kinds a world's first reading may settle, so long as ground is left unclaimed
DRIFT=.12                # trait shift one round of life in a strange climate adds
PLANT_DRIFT=.13          # rooted ranges adapt to gradual warming or cooling in place
MARK=.5                  # shift at which a name shows what a species has endured
REAL=('自然','仙侠','玄幻','科技')
XIAN=('仙侠',)
XUAN=('玄幻',)

# The four things a niche is read against, the reach of one step of drift
# pressure along each, and the distance a trait may drift in all. A niche is a
# range on every axis: full fitness in the middle of it, ebbing toward either
# end. Height above the sea is read as a shelf instead, a kind as much at home
# anywhere inside its range, since a lowland tree is no better off inland than
# by the shore. People are read apart: a species carries a tolerance, and thins
# out where settlements are denser than that.
AXES=('temp','moist','plants','land')
PRESS=dict(temp=8.,moist=.2,plants=.25,land=.04)
SHIFT=dict(temp=8.,moist=.2,plants=.2,land=.04,people=.4)
ZERO=dict(temp=0.,moist=0.,plants=0.,land=0.,people=0.)
ENDURED=dict(temp=('耐寒','耐热'),moist=('耐旱','喜湿'),plants=('原栖','林栖'),land=('滨栖','山栖'))
BECAME=dict(temp=('霜','炎'),moist=('旱','泽'),plants=('原','林'),land=('滨','山'))

FUNCTIONS=dict(狩猎='捕食周边的食草种群，自身的承载随猎物增多',
               威慑='临近聚落的人口承载下降',
               润泽='周边土壤水分缓缓上升',
               播绿='周边植被更易生长',
               聚灵='在世一日，灵气便累积一分',
               启智='有人定居时，知识缓缓增长',
               兴人='临近聚落的人口承载上升',
               固土='周边土壤不易被侵蚀',
               温养='周边气温略升',
               寒息='周边气温略降')
# How strongly each function weighs on the ground it touches.
AURA=dict(润泽=('wet',1.),播绿=('green',1.),兴人=('folk',1.),威慑=('fear',1.),固土=('hold',1.),温养=('warm',2.),寒息=('warm',-2.))
AURAS=('wet','green','folk','fear','hold','warm')

# What a plant looks like: 0 ground cover only, then the meshes the view knows.
LOOKS=dict(草木=0,苔原=0,芦苇=0,针叶=1,阔叶=2,棕榈=3,竹=4,灌木=5)
# The tint each look leaves on the ground where it grows, and how tall it stands.
GROUND={0:(.93,1.10,.62),1:(.80,1.02,.84),2:(.90,1.14,.78),3:(.78,1.16,.72),4:(.86,1.22,.66),5:(1.02,1.06,.78)}
STATURE={0:0.,1:1.,2:1.,3:1.,4:1.,5:.42}

# How close to settlements each kind of animal lives, and how far past that it
# thins out: full fitness up to its tolerance, none FOLK_FADE beyond it.
WILD=.05         # shies away from the first farms, gone by .30
SHY=.3           # tolerates hamlets, gone by .55
TAME=.8          # at home among crowds
FOLK_FADE=.25


def niche(temp,moist,plants,land,people=0.):
    return dict(temp=tuple(temp),moist=tuple(moist),plants=tuple(plants),land=tuple(land),people=people)


def beast(key,name,form,home,**kw):
    return dict(key=key,name=name,kind='动物',form=form,scale=kw.get('scale',1.),hue=kw.get('hue'),guild=kw.get('guild','食草'),
                niche=home,pop=dict(founders=kw.get('founders',12),capacity=kw.get('capacity',500),rate=kw.get('rate',1.)),
                common=kw.get('common',.5),effect=list(kw.get('effect',())),modes=kw.get('modes',REAL),
                origin=kw.get('origin','现实'),lore=kw.get('lore',''))


def plant(key,name,look,home,hue=(1.,1.,1.),size=1.,**kw):
    """A plant: how it looks, where it thrives, and `size`, how tall it stands
    beside the others of its look."""
    return dict(key=key,name=name,kind='植物',look=look,hue=list(hue),size=size,niche=home,common=kw.get('common',.5),
                effect=list(kw.get('effect',())),modes=kw.get('modes',REAL),origin=kw.get('origin','现实'),lore=kw.get('lore',''))


HUNT=dict(effect=('狩猎',))
# Niches are belts. Each is a range on four axes - warmth, soil moisture,
# vegetation cover and height above the sea - read as a bell: a species is at
# its best in the middle of its range and yields to a better-suited neighbour
# elsewhere, so one climate holds several kinds side by side. With the laws at
# their defaults the land runs from about -6 C on the high ground to 14 C on
# the coast, so a temperate world holds the cold, cool and mild belts; a warmer
# or colder law brings in the belts beyond. Trees keep to dense cover, ground
# plants to sparse.
SPECIES=[
    # ---- grazing animals, on the deer rig ----
    beast('sika','梅花鹿','鹿',niche((3,13),(.3,.75),(.35,.9),(.004,.12),SHY),scale=.9,hue=(1.15,.95,.75),common=.6,lore='温带林缘的鹿群，随草木荣枯。'),
    beast('moose','驼鹿','鹿',niche((-15,-3),(.4,.85),(.3,.9),(.01,.15),WILD),scale=1.35,hue=(.9,.95,1.),lore='北方针叶林与湿地的巨鹿。'),
    beast('chiru','藏羚','鹿',niche((-16,-4),(.08,.5),(.02,.4),(.15,.4),0.),hue=(1.15,1.15,1.2),lore='高原寒漠上的行者。'),
    beast('horse','野马','鹿',niche((2,14),(.15,.5),(.08,.45),(.004,.1),.1),scale=1.15,hue=(1.2,1.,.7),founders=14,capacity=420,rate=1.1,common=.6,lore='草原上游荡的马群。'),
    beast('bison','野牛','鹿',niche((0,12),(.2,.6),(.15,.55),(.004,.12),WILD),scale=1.4,hue=(1.05,.95,.85),founders=16,capacity=560,rate=.9,lore='温带草甸上的大群。'),
    beast('bharal','岩羊','鹿',niche((-14,-2),(.1,.55),(0,.5),(.15,.4),0.),hue=(.95,1.,1.05),lore='崖壁间跳跃的羊群。'),
    beast('hare','雪兔','鹿',niche((-12,0),(.25,.7),(.15,.8),(.01,.25),.2),scale=.55,hue=(1.3,1.3,1.34),founders=20,capacity=700,rate=1.5,common=.7,lore='寒带林下的小兽，毛色随雪。'),
    # ---- hunters, on the wolf rig ----
    beast('wolf','灰狼','狼',niche((-8,4),(.15,.75),(0,.8),(.004,.25),WILD),scale=1.05,hue=(.95,.95,1.),guild='猛兽',founders=12,capacity=260,rate=.8,common=.6,lore='成群巡游，紧随猎物。',**HUNT),
    beast('fox','赤狐','狼',niche((0,14),(.05,.7),(0,.7),(.004,.15),SHY),scale=.8,hue=(1.32,.74,.52),guild='猛兽',founders=10,capacity=300,rate=1.2,common=.6,lore='田野与林缘的独行猎手。',**HUNT),
    beast('bear','棕熊','狼',niche((-10,2),(.35,.85),(.35,.95),(.03,.25),0.),scale=1.5,hue=(1.,.85,.65),guild='猛兽',founders=8,capacity=160,rate=.6,effect=('狩猎','威慑'),common=.3,lore='北方林中的大兽。'),
    beast('tiger','东北虎','狼',niche((-8,4),(.4,.9),(.5,1),(.01,.15),0.),scale=1.45,hue=(1.32,.74,.52),guild='猛兽',founders=6,capacity=120,rate=.5,effect=('狩猎','威慑'),common=.15,lore='寒温带密林中的王。'),
    beast('ounce','雪豹','狼',niche((-16,-4),(.05,.55),(0,.5),(.15,.4),0.),hue=(1.25,1.3,1.34),guild='猛兽',founders=8,capacity=140,rate=.6,common=.2,lore='高山岩地上的幽灵。',**HUNT),
    # ---- birds ----
    beast('crane','丹顶鹤','飞鸟',niche((4,14),(.6,1),(.1,.6),(.002,.03),SHY),hue=(1.25,1.25,1.25),guild='水禽',lore='湿地浅滩上的鹤群。'),
    beast('egret','白鹭','飞鸟',niche((14,30),(.6,1),(.05,.7),(.002,.05),SHY),scale=.8,hue=(1.3,1.3,1.34),guild='水禽',lore='水田与河湾的白影。'),
    beast('eagle','金雕','飞鸟',niche((-12,2),(0,.6),(0,.5),(.15,.4),0.),scale=.95,hue=(.9,.85,.75),guild='猛禽',founders=8,capacity=140,rate=.7,common=.3,lore='山地上空的猎手。',**HUNT),
    beast('owl','雪鸮','飞鸟',niche((-20,-6),(.05,.65),(0,.5),(.004,.3),0.),scale=.85,hue=(1.3,1.3,1.34),guild='猛禽',founders=8,capacity=160,rate=.8,common=.3,lore='苔原上的白色猎手。',**HUNT),
    beast('ibis','朱鹮','飞鸟',niche((8,18),(.55,.95),(.25,.8),(.002,.04),SHY),scale=.85,hue=(1.3,1.1,1.05),guild='水禽',founders=10,capacity=220,rate=.9,common=.2,lore='水畔疏林里的朱色鹭。'),
    beast('goose','大雁','飞鸟',niche((0,16),(.45,.95),(.05,.7),(.002,.05),SHY),scale=.85,hue=(.95,.95,.95),guild='水禽',founders=16,capacity=520,rate=1.1,common=.7,lore='随季往来于水泽。'),
    beast('raven','渡鸦','飞鸟',niche((-10,18),(0,.8),(0,.7),(.004,.3),TAME),scale=.75,hue=(.6,.6,.65),founders=10,capacity=320,effect=('播绿',),common=.3,lore='四处游荡，播下林间的种子。'),
    # ---- the creatures of each cosmology's own lore; the first four are its natives ----
    beast('crane_x','灵鹤','飞鸟',niche((-2,12),(.4,.85),(.35,1),(.002,.15),SHY),scale=1.05,guild='水禽',effect=('润泽',),modes=XIAN,origin='神话',lore='仙侠原生的林间灵禽，栖处水土润泽。'),
    beast('deer_x','玄鹿','鹿',niche((-3,11),(.25,.75),(.4,1),(.01,.2),SHY),scale=1.15,modes=XIAN,origin='神话',lore='仙侠原生的深林之鹿。'),
    beast('fox_x','玉面狐','狼',niche((-4,14),(0,.4),(0,.45),(0,.3),SHY),scale=.9,modes=XIAN,origin='神话',lore='仙侠原生的四野灵狐，耐得旱地。'),
    beast('ape_x','山魈','灵体',niche((-8,4),(.2,.7),(.35,1),(.1,.4),.2),guild='灵',effect=('聚灵',),modes=XIAN,origin='神话',lore='仙侠原生的山中灵体，聚拢灵气。'),
    beast('yinglong','应龙','灵体',niche((-2,12),(.5,1),(0,.8),(.03,.4),SHY),scale=1.8,hue=(1.,1.25,1.4),guild='灵',founders=6,capacity=120,rate=.5,effect=('润泽',),common=.12,modes=XIAN,origin='神话',lore='振翅行雨，所过之处土地润泽。'),
    beast('fenghuang','凤凰','飞鸟',niche((20,36),(.3,.8),(.3,.95),(.004,.12),SHY),scale=1.3,hue=(1.4,.85,.5),guild='灵',founders=6,capacity=110,rate=.5,effect=('温养',),common=.12,modes=XIAN,origin='神话',lore='栖于暖木，一方草木不凋。'),
    beast('qilin','麒麟','鹿',niche((2,16),(.3,.75),(.3,.9),(.004,.12),TAME),scale=1.25,hue=(1.,1.35,1.05),guild='灵',founders=6,capacity=130,rate=.5,effect=('启智',),common=.12,modes=XIAN,origin='神话',lore='仁兽出没，人心开明。'),
    beast('baize','白泽','鹿',niche((2,16),(.3,.75),(.15,.8),(.004,.2),TAME),scale=1.35,hue=(1.3,1.3,1.34),guild='灵',founders=6,capacity=120,rate=.5,effect=('启智',),common=.12,modes=XIAN,origin='神话',lore='通晓万物，为人解惑。'),
    beast('jiuwei','九尾狐','狼',niche((2,16),(.2,.7),(.1,.8),(.004,.12),TAME),scale=1.05,hue=(1.3,1.15,1.25),guild='灵',founders=8,capacity=150,rate=.6,effect=('兴人',),common=.15,modes=XIAN,origin='神话',lore='栖于聚落之侧，人丁随之兴旺。'),
    beast('xuanwu','玄武','鹿',niche((4,16),(.8,1),(0,.6),(.0,.03),SHY),scale=1.3,hue=(.75,.9,1.1),guild='灵',founders=6,capacity=150,rate=.5,effect=('固土','润泽'),common=.15,modes=XIAN,origin='神话',lore='镇守水岸，堤土不溃。'),
    beast('qingluan','青鸾','飞鸟',niche((4,14),(.4,.85),(.45,1),(.004,.12),SHY),scale=1.1,hue=(.74,1.22,.98),guild='灵',founders=8,capacity=140,rate=.6,effect=('播绿',),common=.2,modes=XIAN,origin='神话',lore='飞过之处林木更盛。'),
    beast('pixiu','貔貅','狼',niche((0,12),(.15,.65),(.05,.7),(.03,.3),SHY),scale=1.45,hue=(1.3,1.06,.6),guild='灵',founders=6,capacity=130,rate=.5,effect=('聚灵',),common=.15,modes=XIAN,origin='神话',lore='吞金纳宝，灵气汇聚。'),
    beast('firewolf','焰狼','狼',niche((24,44),(0,.45),(0,.6),(.004,.3),SHY),scale=1.1,guild='猛兽',founders=12,capacity=260,rate=.8,modes=XUAN,origin='神话',lore='玄幻原生的炽热之狼。',**HUNT),
    beast('crystaldeer','晶角鹿','鹿',niche((-18,-4),(.1,.7),(.1,.85),(.004,.3),SHY),scale=1.15,modes=XUAN,origin='神话',lore='玄幻原生的寒地之鹿。'),
    beast('wingbird','幻翼鸟','飞鸟',niche((-6,10),(.1,.85),(0,.85),(.004,.3),SHY),scale=1.05,guild='水禽',modes=XUAN,origin='神话',lore='玄幻原生的四野之鸟。'),
    beast('unicorn','独角兽','鹿',niche((4,14),(.35,.8),(.45,1),(.004,.12),WILD),scale=1.2,hue=(1.3,1.3,1.34),guild='灵',founders=6,capacity=130,rate=.5,effect=('播绿',),common=.15,modes=XUAN,origin='神话',lore='所触之地草木复苏。'),
    beast('griffin','狮鹫','飞鸟',niche((0,12),(0,.6),(0,.6),(.15,.4),.05),scale=1.25,hue=(1.25,1.,.6),guild='猛禽',founders=6,capacity=130,rate=.5,effect=('狩猎','兴人'),common=.15,modes=XUAN,origin='神话',lore='据守山隘，庇护山下聚落。'),
    beast('wyvern','巨龙','灵体',niche((0,30),(0,.8),(0,.8),(.1,.4),.05),scale=2.2,hue=(1.15,.85,1.3),guild='灵',founders=4,capacity=90,rate=.4,effect=('威慑','温养'),common=.08,modes=XUAN,origin='神话',lore='盘踞高山，热风随翼。'),
    beast('moonwolf','月影狼','狼',niche((-12,2),(.2,.75),(.2,.85),(.004,.25),WILD),scale=1.1,hue=(.86,1.02,1.38),guild='猛兽',founders=12,capacity=240,rate=.8,common=.25,modes=XUAN,origin='神话',lore='雪夜巡行的猎手。',**HUNT),
    beast('wooddeer','森灵鹿','鹿',niche((4,16),(.45,.9),(.55,1),(.004,.12),WILD),scale=1.2,hue=(.74,1.22,.98),guild='灵',founders=10,capacity=220,rate=.7,effect=('播绿',),common=.2,modes=XUAN,origin='神话',lore='林中生灵，所居之处树冠更密。'),
    beast('firebird','炎雀','飞鸟',niche((22,40),(.15,.75),(.05,.8),(.004,.2),SHY),scale=.8,hue=(1.4,.74,.5),guild='灵',founders=10,capacity=200,rate=.8,effect=('温养',),common=.2,modes=XUAN,origin='神话',lore='尾羽如火，烘暖一方。'),
    # ---- plants ----
    plant('fir','冷杉','针叶',niche((-16,-6),(.3,.7),(.45,.95),(.15,.4),WILD),(.82,1.,.96),size=1.1,common=.7,lore='高寒之地的深绿林带。'),
    plant('spruce','云杉','针叶',niche((-14,-2),(.3,.7),(.4,.9),(.08,.3),WILD),(.86,1.05,.9),size=1.0,common=.7,lore='寒温带常见的塔形针叶树。'),
    plant('larch','落叶松','针叶',niche((-19,-7),(.15,.55),(.25,.8),(.1,.4),WILD),(.6,1.05,.8),size=1.05,common=.6,lore='极寒之地冬季落叶的松。'),
    plant('cedar','雪松','针叶',niche((-4,8),(.25,.6),(.3,.8),(.15,.4),WILD),(.78,1.,.92),size=1.15,common=.5,lore='山地向阳坡的雪松。'),
    plant('pine','油松','针叶',niche((-4,12),(.12,.4),(.3,.9),(.02,.3),SHY),(.9,1.02,.78),size=1.12,common=.6,lore='向阳干燥山坡上的松林。'),
    plant('juniper','侧柏','针叶',niche((2,18),(.08,.33),(.2,.8),(.03,.35),WILD),(.78,.98,.9),size=0.8,common=.5,lore='石坡上耐旱的柏。'),
    plant('oak','栎树','阔叶',niche((4,14),(.35,.7),(.45,1),(.01,.1),.2),(.92,1.12,.72),size=1.1,common=.7,lore='温带阔叶林的主力。'),
    plant('birch','桦树','阔叶',niche((-5,5),(.3,.65),(.3,.85),(.03,.2),.15),(1.02,1.14,.86),size=0.78,common=.7,lore='寒温带洁白的先锋树。'),
    plant('camphor','樟树','阔叶',niche((13,23),(.45,.85),(.45,1),(.004,.08),TAME),(.78,1.16,.7),size=1.15,common=.6,lore='暖地常绿的浓荫。'),
    plant('poplar','杨树','阔叶',niche((2,14),(.3,.6),(.3,.8),(.01,.1),TAME),(.96,1.14,.8),size=1.28,common=.6,lore='田野与河岸速生的杨。'),
    plant('peach','桃树','阔叶',niche((7,15),(.3,.65),(.3,.6),(.004,.08),TAME),(1.35,.86,.9),size=0.68,common=.4,effect=('兴人',),lore='聚落四周的桃林，花期如霞。'),
    plant('locust','槐树','阔叶',niche((6,17),(.25,.6),(.35,.9),(.004,.12),TAME),(.82,1.08,.7),size=1.05,common=.55,effect=('兴人',),lore='村口树冠如盖的老槐，树下是人聚谈之处。'),
    plant('elm','榆树','阔叶',niche((0,12),(.16,.42),(.2,.7),(.004,.15),TAME),(1.,1.1,.74),size=1.,common=.55,lore='耐旱的榆，旱地的田边屋后常见。'),
    plant('maple','枫树','阔叶',niche((3,13),(.3,.65),(.45,1),(.01,.15),SHY),(1.9,.62,.45),size=.95,common=.5,lore='秋来满山红的枫。'),
    plant('ginkgo','银杏','阔叶',niche((5,15),(.38,.68),(.55,1),(.004,.12),TAME),(1.75,1.05,.3),size=1.15,common=.35,effect=('启智',),lore='凉爽湿润的密林中的古树，金叶落下时书声琅琅。'),
    plant('palm','蒲葵','棕榈',niche((24,38),(.5,.9),(.35,1),(.002,.05),SHY),(.8,1.2,.7),size=1.0,common=.5,lore='暖地水边的棕榈。'),
    plant('bamboo','毛竹','竹',niche((13,25),(.5,.9),(.4,1),(.004,.1),TAME),(.86,1.3,.62),size=0.92,common=.5,effect=('固土',),lore='成片扎根，竹鞭固住坡土。'),
    plant('shrub','荒漠灌木','灌木',niche((10,34),(.03,.25),(.02,.25),(.004,.25),.1),(.86,.98,.84),size=1.0,common=.5,lore='旱地稀疏的灌丛。'),
    plant('desertpoplar','胡杨','阔叶',niche((10,30),(.1,.4),(.2,.6),(.002,.05),.05),(1.3,1.15,.6),size=1.0,common=.3,lore='荒漠河岸的金色林。'),
    plant('steppe','针茅草','草木',niche((-4,14),(.15,.45),(.05,.4),(.004,.2),TAME),(1.1,1.1,.66),common=.8,lore='草原上的针茅。'),
    plant('meadow','高山草甸','草木',niche((-14,-2),(.2,.6),(.05,.45),(.15,.4),.2),(.9,1.12,.78),common=.6,lore='高山短暂的绿茵。'),
    plant('tundra','地衣苔原','苔原',niche((-22,-8),(.05,.6),(.02,.3),(.05,.4),0.),(.9,1.,.98),common=.6,lore='寒原上贴地的地衣与苔。'),
    plant('reed','芦苇','芦苇',niche((4,20),(.75,1),(.05,.6),(-.002,.012),SHY),(.88,1.16,.6),common=.5,lore='水岸连片的芦苇荡。'),
    plant('lingzhi','灵芝','草木',niche((2,14),(.4,.75),(.2,.6),(.004,.15),.2),(.95,1.25,1.),common=.18,effect=('聚灵',),modes=XIAN,origin='神话',lore='仙山灵草，聚拢灵气。'),
    plant('ginseng','人参','草木',niche((-2,8),(.35,.7),(.25,.6),(.02,.15),WILD),(1.1,1.08,.9),common=.2,effect=('启智',),modes=XIAN,origin='神话',lore='深林老参，服之开智。'),
    plant('snowlotus','雪莲','草木',niche((-22,-10),(.1,.5),(.01,.25),(.2,.45),0.),(1.2,1.25,1.34),common=.25,effect=('寒息',),modes=XIAN,origin='神话',lore='雪线之上的圣洁之花。'),
    plant('jianmu','建木','阔叶',niche((8,20),(.4,.8),(.45,1),(.004,.15),.2),(1.,1.3,1.),size=1.5,common=.15,effect=('聚灵',),modes=XIAN,origin='神话',lore='通天之木，灵气自根而上。'),
    plant('bodhi','菩提','阔叶',niche((12,24),(.4,.8),(.35,.95),(.004,.1),TAME),(.9,1.22,.86),size=1.2,common=.2,effect=('启智',),modes=XIAN,origin='神话',lore='树下悟道之地。'),
    plant('fusang','扶桑','阔叶',niche((24,40),(.35,.8),(.3,.9),(.004,.12),.3),(1.3,1.,.66),size=1.3,common=.2,effect=('温养',),modes=XIAN,origin='神话',lore='日出之木，烘暖四周。'),
    plant('taodu','桃都','阔叶',niche((6,18),(.3,.7),(.3,.9),(.004,.1),TAME),(1.4,.84,.92),size=1.08,common=.15,effect=('兴人',),modes=XIAN,origin='神话',lore='巨桃满枝，居者安泰。'),
    plant('forgetful','忘忧草','草木',niche((4,16),(.3,.7),(.1,.6),(.004,.15),TAME),(1.15,1.2,.8),common=.25,effect=('兴人',),modes=XIAN,origin='神话',lore='食之忘忧，人烟渐聚。'),
    plant('moongrass','月光草','草木',niche((-6,6),(.3,.7),(.15,.55),(.02,.3),.2),(.8,1.05,1.4),common=.25,effect=('聚灵',),modes=XUAN,origin='神话',lore='夜下发光的魔力草。'),
    plant('worldtree','世界树','阔叶',niche((0,14),(.4,.85),(.5,1),(.004,.2),.2),(1.,1.25,.9),size=1.6,common=.12,effect=('启智','固土'),modes=XUAN,origin='神话',lore='贯通诸界的巨木。'),
    plant('emberflower','火焰花','草木',niche((20,38),(.1,.6),(.05,.6),(.004,.2),.3),(1.4,.8,.5),common=.25,effect=('温养',),modes=XUAN,origin='神话',lore='花瓣如焰的魔法植物。'),
    plant('thorn','暗影荆棘','灌木',niche((-4,8),(.25,.6),(.08,.4),(.01,.25),0.),(.7,.72,.95),size=1.0,common=.12,effect=('威慑',),modes=XUAN,origin='神话',lore='驱赶生灵的带刺灌丛。'),
]
BY_NAME={sp['name']:sp for sp in SPECIES}
# The old four habitat classes, as niches: a species brought in by hand keeps its class.
LEGACY=dict(广适=niche((-12,32),(.05,.85),(0,.8),(0,.3),.4),耐寒=niche((-28,4),(.05,.8),(0,.8),(0,.4),.05),
            林栖=niche((-10,30),(.3,.95),(.35,1),(0,.25),.2),耐旱=niche((5,48),(.03,.3),(0,.35),(0,.3),.2))
GUILDS=('食草','猛兽','猛禽','水禽','灵')


def home_of(home):
    """A niche as a record keeps it: lists, so what is saved reads back the same."""
    return {a:(list(v) if isinstance(v,tuple) else v) for a,v in home.items()}


def roll(*parts):
    """A stable draw from the given numbers, for choices that must replay alike."""
    return (math.sin(sum((i+1)*float(p)*12.9898 for i,p in enumerate(parts)))*43758.5453)%1


def disc(shape,i,j,r):
    """A window and its soft disc: 1 at the centre, falling linearly to 0 at r."""
    top,left,stop,right=max(0,i-r),max(0,j-r),min(shape[0],i+r+1),min(shape[1],j+r+1)
    ys,xs=slice(top,stop),slice(left,right)
    dy,dx=np.ogrid[top-i:stop-i,left-j:right-j]
    return ys,xs,np.maximum(0.,1.-(dx*dx+dy*dy)/(r+.5)**2)


def climate(w):
    """The fields a niche is read against, worked out once a step."""
    kept=getattr(w,'_climate',None)
    if kept is not None and kept[0]==w.steps:
        return kept[1]
    land=w.height-w.sea
    zones=w.regional
    ice=dry=np.zeros_like(land)
    if zones is not None:
        ice,dry=zones[...,0],zones[...,1]
    # The season's swing is weather; a niche is read against the climate.
    aura=getattr(w,'_aura',None)
    warm=2.5*aura['warm'] if aura and aura['warm'].any() else 0.
    temp=weather.temperature(w.laws['heat'],land,w.latitude,ice,warm)
    c=dict(temp=temp.astype('f'),moist=w.moist,plants=w.plants,people=w.people,land=land.astype('f'),water=w.height<=w.sea+.004)
    if getattr(w,'_void',None) is not None:
        c['water'][w._void]=False
        c['temp'][w._void]=-500.
    w._climate=(w.steps,c)
    return c


def window(c,y0,y1,x0,x1):
    return {k:v[y0:y1,x0:x1] for k,v in c.items()}


def coarse(c):
    return {k:v[::STRIDE,::STRIDE] for k,v in c.items()}


def suited(c,home,shift=None):
    """Fitness of a niche over a map or a window, 0 to 1: how well each thing
    suits, multiplied."""
    shift=shift or ZERO
    f=np.ones(c['temp'].shape,'f')
    for axis in AXES:
        lo,hi=home[axis]
        d=SHIFT[axis]*shift[axis]
        f*=shelf(c[axis],lo,hi,d) if axis=='land' else bells(c[axis],lo,hi,d)
    f*=np.clip((home.get('people',0.)+SHIFT['people']*shift.get('people',0.)-c['people'])/FOLK_FADE+1.,0.,1.)
    return f


def suits(v,lo,hi,d=0.):
    """How well one reading suits a species on one axis, 0 to 1: a bell with a
    broad top about the middle of its range, so each species is at its best in
    its own country and yields to a better-suited neighbour elsewhere."""
    h=max((hi-lo)*.5,1e-6)
    z=(v-(lo+hi)*.5-d)/h
    return math.exp(-2.*z*z*z*z)


def bells(v,lo,hi,d=0.):
    """`suits` over a map, worked in place so a round over a large world is cheap."""
    z=(v-((lo+hi)*.5+d))*(1./max((hi-lo)*.5,1e-6))
    return faint(z)


def faint(z):
    """exp(-2 z^4), in place: how fast a bell eases away from its top."""
    z*=z
    z*=z
    z*=-2.
    return np.exp(z,out=z)


def shelf(v,lo,hi,d=0.):
    """How well one reading of height above the sea suits a kind: level
    inside its range, a bell beyond either end."""
    h=max((hi-lo)*.5,1e-6)
    if isinstance(v,np.ndarray):
        z=np.clip((v-hi-d)*(1./h),0.,None)
        z+=np.clip((lo+d-v)*(1./h),0.,None)
        return faint(z.astype('f'))
    v=float(v)-d
    z=(v-hi)/h if v>hi else (lo-v)/h if v<lo else 0.
    return math.exp(-2.*z*z*z*z)


def fitness(w,s,i,j):
    """How well one cell suits one population: the niche it carries when it
    has one, its old habitat class otherwise."""
    if not s.get('niche'):
        import intent
        return float(intent.habitat_fitness(w,s['habitat'])[i,j])
    c=climate(w)
    shift=s.get('shift') or ZERO
    f=1.
    for axis in AXES:
        lo,hi=s['niche'][axis]
        d=SHIFT[axis]*shift[axis]
        v=float(c[axis][i,j])
        f*=shelf(v,lo,hi,d) if axis=='land' else suits(v,lo,hi,d)
    return f*(1.-min(1.,max(0.,(float(c['people'][i,j])-s['niche'].get('people',0.)-SHIFT['people']*shift['people'])/FOLK_FADE)))


def where_of(home):
    """A word for the country a species keeps to."""
    if home['temp'][1]<=4:return '雪原'
    if home['land'][1]<=.03:return '水岸'
    if home['land'][0]>=.1:return '山地'
    if home['plants'][0]>=.3:return '林间'
    if home['moist'][1]<=.3:return '旱地'
    if home['plants'][1]<=.6:return '草原'
    return '四野'


def habitat_of(home):
    """The old four-part class a niche reads as, for the record and the list."""
    if home['plants'][0]>=.3:return '林栖'
    if home['temp'][1]<=6:return '耐寒'
    if home['moist'][1]<=.3:return '耐旱'
    return '广适'


def markers(s):
    """What a population has endured, read off its drifted traits."""
    shift=s.get('shift') or {}
    return [ENDURED[a][shift[a]>0] for a in AXES if abs(shift.get(a,0.))>=MARK]


def called(s):
    """A species' name with what it has endured appended."""
    marks=markers(s)
    return s['name']+('·'+'·'.join(marks) if marks else '')


def status(w,s):
    """One word for how a population is faring."""
    if not s['count']:
        return '已消亡'
    if s['kind']=='生灵':
        return '栖居'
    if w.steps-s.get('seen',0)<3*EVERY:
        return {'分群':'新分群','分化':'新分化','重现':'重现'}.get(s.get('how'),'新诞生')
    x,y=s['xy']
    i,j=y+w.size//2,x+w.size//2
    if s['count']<30:
        return '濒危'
    if fitness(w,s,i,j)<.3:
        return '衰退'
    return '繁盛' if s['stock']>1.5*capacity(w,s,i,j) else '稳定'


def capacity(w,s,i,j):
    """The stock one population's ground can hold, by its own kind."""
    pop=s.get('pop') or {}
    return (40+500*fitness(w,s,i,j)+200*w.plants[i,j])*(pop.get('capacity',500)/500.)


def counts(w):
    """Living species of each kind, for the panel."""
    return len({s['name'] for s in w.wildlife if s['count']}),len(living(w))


def lost(w,limit=SHOW_LOST):
    """Extinct populations: the recent ones to spell out, and how many more there are."""
    gone=sorted((s for s in w.wildlife if not s['count']),key=lambda s:-s.get('gone',0))
    return gone[:limit],max(0,len(gone)-limit)


def restore(w,saved,kinds,legacy=True):
    """Give a world its plant map: the one it saved or, for a world saved
    before plants had kinds, a first reading of its climate there and then, so
    the woods do not change under the player a few rounds after loading."""
    # Records of kinds long lost stay in the list, so it may hold more than live at once.
    ok=(saved is not None and getattr(saved,'shape',None)==w.height.shape and saved.dtype==np.uint8
        and isinstance(kinds,list) and len(kinds)<=200 and int(saved.max(initial=0))<=len(kinds)
        and all(isinstance(k,dict) and isinstance(k.get('name'),str) and k.get('look') in LOOKS and isinstance(k.get('niche'),dict)
                and all(a in k['niche'] and len(k['niche'][a])==2 for a in AXES) for k in kinds))
    if not legacy and saved is None and not kinds:
        w.flora=None
        w.flora_kinds=[]
        return
    w.flora=saved if ok else np.zeros(w.height.shape,np.uint8)
    w.flora_kinds=[]
    if ok:
        for code,k in enumerate(kinds,1):
            for key,value in (('shift',dict(ZERO)),('effect',[]),('hue',[1.,1.,1.]),('lore',''),('common',.5),
                              ('origin','现实'),('xy',[0,0]),('seen',w.steps),('born',w.year),('size',1.)):
                k.setdefault(key,value)
            k['area']=int((w.flora==code).sum())
            if legacy or type(k.get('was'))!=int:k['was']=k['area']
            x,y=k['xy']
            half=w.size//2
            if legacy or not (-half<=x<=half and -half<=y<=half and w.flora[y+half,x+half]==code):
                centre(w,k,code)
            w.flora_kinds.append(k)
    if (legacy or not ok) and not living(w):
        first_growth(w)


def inherit(s,sp):
    """Give a population saved before species had traits those of its species."""
    s['niche']=home_of(sp['niche'])
    s['pop']=dict(sp['pop'])
    s.update(shift=dict(ZERO),scale=float(sp.get('scale',1.)),hue=list(sp['hue']) if sp.get('hue') else None,
             guild=sp.get('guild','食草'),effect=list(sp.get('effect',())),key=sp['key'])


def upgrade(w):
    """Populations from earlier saves take on the traits of their species, or
    of the habitat class they were given, the first time they are loaded."""
    for s in w.wildlife:
        sp=BY_NAME.get(s.get('name',''))
        if not s.get('niche') and sp is not None:
            inherit(s,sp)
        elif not s.get('niche') and s.get('kind')=='种群':
            adopt(s)
        s.setdefault('effect',list(sp.get('effect',())) if sp else [])
        s.setdefault('scale',float(sp.get('scale',1.)) if sp else 1.)
        s.setdefault('hue',list(sp['hue']) if sp and sp.get('hue') else None)
        s.setdefault('shift',dict(ZERO))


# ------------------------------------------------------------------ animals
def adopt(s):
    """Give a population brought in by hand the traits a species carries."""
    s.setdefault('niche',home_of(LEGACY.get(s.get('habitat'),LEGACY['广适'])))
    s.setdefault('shift',dict(ZERO))
    s.setdefault('scale',1.)
    s.setdefault('hue',None)
    s.setdefault('pop',dict(founders=12,capacity=500,rate=1.))
    s.setdefault('effect',[])
    s.setdefault('guild',{'狼':'猛兽','鹿':'食草','飞鸟':'水禽'}.get(s.get('form'),'灵'))
    s.setdefault('key',None)
    return s


def record(w,sp,origin,leader):
    """A living population of a bestiary species."""
    return dict(name=sp['name'],count=0,kind='种群',form=sp['form'],habitat=habitat_of(sp['niche']),region='全境',
                xy=[0,0],born=w.year,stock=0.,origin=origin,leader=leader,key=sp['key'],niche=home_of(sp['niche']),
                shift=dict(ZERO),scale=float(sp.get('scale',1.)),hue=list(sp['hue']) if sp.get('hue') else None,
                guild=sp.get('guild','食草'),effect=list(sp.get('effect',())),pop=dict(sp['pop']),seen=w.steps)


def settle(w,sp,xy,origin):
    """A species takes its place on the world's list of populations. One lost
    from the world returns on its old record, so its history stays with it."""
    import intent
    slot=next((s for s in w.wildlife if s['name']==sp['name'] and not s['count'] and s.get('key')==sp['key']),None)
    back=slot is not None
    if slot is None:
        slot=record(w,sp,origin,intent.proper_name(w))
        w.wildlife.append(slot)
    n=sp['pop']['founders']+int(roll(w.seed,len(w.wildlife),sp['pop']['founders'])*7)
    slot.update(count=n,stock=float(n),xy=xy,born=w.year,seen=w.steps,how='重现' if back else '诞生',niche=home_of(sp['niche']),shift=dict(ZERO),
                effect=list(sp.get('effect',())),scale=float(sp.get('scale',1.)),pop=dict(sp['pop']))
    slot.pop('habit',None)
    slot.pop('clan',None)
    slot.pop('insight',None)
    slot.pop('gone',None)
    slot.pop('moved',None)
    return slot,back


def allowed(w,sp):
    """Whether this world's cosmology admits a species here and now."""
    if w.laws['mode'] not in sp['modes']:
        return False
    if sp['origin']=='神话':
        return w.laws['power']>0 and (w.laws['mode']!='仙侠' or w.energy>=6)
    return True


def hunt_field(w,shape):
    """Where hunters would find prey: 1 within reach of a grazing or water herd."""
    f=np.zeros(shape,'f')
    k=w.size//2
    stride=1 if shape==w.height.shape else STRIDE
    for s in w.wildlife:
        if s['count'] and s['kind']=='种群' and s.get('guild','食草') in ('食草','水禽'):
            x,y=s['xy']
            ys,xs,m=disc(shape,(y+k)//stride,(x+k)//stride,12//stride)
            f[ys,xs]=np.maximum(f[ys,xs],m)
    return f


# A home covers two simulation cells. Reserve space for the yard and for
# the loose formation around a herd's centre, including the young at the rear.
HOME_CLEARANCE=5
FOOT_CLEARANCE=2


def settlements(w):
    """Dense residential areas and candidate house lots, independent of camera."""
    import housing
    from simulation import FARMS
    token=(w.steps,w.size,id(w.people),w.viable>=FARMS)
    cached=getattr(w,'_settlements',None)
    if cached is not None and cached[0]==token:
        return cached[1]
    k=w.size//2
    y,x=np.ogrid[-k+1:k:2,-k+1:k:2]
    r=housing.parcel_seed(x,y,w.seed)
    occupied=w.people>.12
    p=w.people[1::2,1::2]
    if w.viable>=FARMS:
        occupied[1::2,1::2]|=p>.035+.26*r
    else:
        p=np.maximum.reduce((p,w.people[:-1:2,1::2],w.people[1::2,:-1:2],w.people[:-1:2,:-1:2]))
        occupied[1::2,1::2]|=p>.025+.12*r
    w._settlements=token,occupied
    return occupied


def clear_land(occupied,r=HOME_CLEARANCE):
    """Cells with no occupied parcel within r cells on either axis."""
    for axis in (0,1):
        src=occupied.swapaxes(0,axis)
        out=src.copy()
        for d in range(1,r+1):
            out[d:]|=src[:-d]
            out[:-d]|=src[d:]
        occupied=out.swapaxes(0,axis)
    return ~occupied


def near_people(occupied,i,j,r=FOOT_CLEARANCE):
    return occupied[max(0,i-r):i+r+1,max(0,j-r):j+r+1].any()


def avoid_homes(w,s):
    """Recover an encroached home without moving its historical birth site."""
    if s['kind']!='种群' or not s['count'] or s['form']=='灵体':
        return
    k=w.size//2
    i,j=s['xy'][1]+k,s['xy'][0]+k
    occupied=settlements(w)
    if not near_people(occupied,i,j,HOME_CLEARANCE):
        return
    # Prefer a nearby patch with food over the first empty cell on the road.
    reach=96
    margin=reach+HOME_CLEARANCE
    i0,j0=max(0,i-margin),max(0,j-margin)
    local=window(climate(w),i0,i+margin+1,j0,j+margin+1)
    yy,xx=np.ogrid[:local['land'].shape[0],:local['land'].shape[1]]
    dist=np.hypot(yy+i0-i,xx+j0-j)
    free=clear_land(occupied[i0:i+margin+1,j0:j+margin+1])&~local['water']&(dist<=reach)
    if s['form']!='飞鸟' and free.any():
        # An encroached home is itself occupied. Allow an exit through the
        # settlement, but never teleport a herd onto a different island.
        free&=distances(~local['water'],i-i0,j-j0,reach)>=0
    if not free.any():
        return
    fit=suited(local,s['niche'],s.get('shift'))
    score=(.01+fit+.06*local['plants'])/(1.+dist/26.)
    # Prefer room for a whole herd over a single superb shoreline cell.
    if s['form']!='飞鸟':
        room=boxsum((~local['water']).astype('f'),2)/25.
        from simulation import UNIT
        dy,dx=np.gradient(local['land'])
        score*=(.12+.88*room**3)/(1.+UNIT**2*(dx*dx+dy*dy))
    for other in w.wildlife:
        if other is s or not other['count']:
            continue
        a,b=other['xy'][1]+k-i0,other['xy'][0]+k-j0
        if -8<a<len(score)+8 and -8<b<score.shape[1]+8:
            score[max(0,a-7):a+8,max(0,b-7):b+8]*=.08
    a,b=np.unravel_index(np.argmax(score*free),score.shape)
    s['xy']=[int(b+j0-k),int(a+i0-k)]
    s['moved']=w.steps


def arrive(w):
    """Newcomers settle where the land suits them.

    A system's own creatures come first and in their own order, as they always
    have. When none of them can live here yet, every species the bestiary and
    this world's cosmology admit scores the land with its own niche, and the
    best-suited one that is not living here settles at its richest spot. A
    species lost from the world may return once its country suits it again.
    """
    import intent
    mode=w.laws['mode']
    if w.steps%23 or w.age<2 or w.plants.max()<=.1:
        return
    c=climate(w)
    ground=~c['water']&clear_land(settlements(w))
    if not ground.any():
        return
    far=coarse(c)
    open_=ground[::STRIDE,::STRIDE]
    if not open_.any():
        return
    living={s['name'] for s in w.wildlife if s['count']}
    herds=sum(1 for s in w.wildlife if s['count'] and s['kind']=='种群')
    if len(living)>=MAX_SPECIES or herds>=MAX_HERDS:
        return
    def eligible(sp):
        if not sp or sp['name'] in living or not allowed(w,sp):return False
        gone=[s for s in w.wildlife if s['name']==sp['name'] and not s['count']]
        return not gone or (all(s.get('key')==sp['key'] for s in gone)
                            and w.steps-max(s.get('gone',0) for s in gone)>=3*EVERY)
    natives={name for name,_,_ in intent.MODE_FAUNA.get(mode,())}
    best=None
    for name,form,home in intent.MODE_FAUNA.get(mode,()):
        sp=BY_NAME.get(name)
        if not eligible(sp):
            continue
        f=suited(far,sp['niche'])*open_
        flat=f[open_]
        score=float(flat.mean())*.4+float(np.quantile(flat,.85))*.6
        if score>NATIVE and (best is None or score>best[0]):
            best=(score,sp,None)
    if best is None:
        prey=hunt_field(w,open_.shape)
        for sp in SPECIES:
            if sp['kind']!='动物' or not eligible(sp):
                continue
            f=suited(far,sp['niche'])*open_
            if '狩猎' in sp['effect']:
                f=f*(.35+.65*prey)
            if float(f.max())<=ARRIVE:
                continue
            flat=f[open_]
            score=float(flat.mean())*.5+float(np.quantile(flat,.85))*.5
            weight=(score+.25)*sp['common']*(.75+.5*roll(w.seed,w.steps,len(sp['name'])))
            if best is None or weight>best[0]:
                best=(weight,sp,None)
    if best is None:
        return
    sp,f=best[1],best[2]
    if f is None:
        f=suited(c,sp['niche'])*ground
        if '狩猎' in sp['effect']:
            f=f*(.35+.65*hunt_field(w,f.shape))
    if not f.any():
        return
    slot,back=settle(w,sp,middle(f,world=True),'baseline' if sp['name'] in natives else 'wild')
    name,place=called(slot),where_of(slot['niche'])
    story=(f'环境恢复后，{place}再次孕育出{name}。' if back else f'本世界的第一群{name}在{place}诞生。')
    chronicle.emit(w,f'arrival-{w.wildlife.index(slot)+1}-{w.steps}',slot['xy'],name+('重现' if back else '诞生'),
                   story+sp['lore'])
    w.record(f'物种{"重现" if back else "诞生"} · {story}首领为{slot["leader"]}。')


def grown(mask,steps=SPREAD):
    """A range advanced by a few cells on all sides."""
    for _ in range(steps):
        m=mask.copy()
        m[1:]|=mask[:-1];m[:-1]|=mask[1:]
        m[:,1:]|=mask[:,:-1];m[:,:-1]|=mask[:,1:]
        mask=m
    return mask


def distances(open_cells,i,j,limit):
    """Shortest four-neighbour routes in a bounded window, with no corner cuts."""
    dist=np.full(open_cells.shape,-1,dtype=np.int16)
    if not open_cells[i,j]:return dist
    dist[i,j]=0
    reached=dist==0
    for length in range(1,limit+1):
        frontier=grown(reached,1)
        frontier&=open_cells
        frontier&=~reached
        if not frontier.any():break
        dist[frontier]=length
        reached|=frontier
    return dist


def reachable(w,win,s,i,j,y0,x0,score,radius):
    """Search connected dry habitat before scoring destinations for walkers."""
    if s['form']=='灵体':return None
    h,b=score.shape
    # Include neighbours just beyond the search window in the settlement mask.
    r=HOME_CLEARANCE
    top,left=max(0,y0-r),max(0,x0-r)
    occupied=settlements(w)[top:y0+h+r,left:x0+b+r]
    free=clear_land(occupied)[y0-top:y0-top+h,x0-left:x0-left+b]
    score[~free]=0.
    if s['form']=='飞鸟' or not score.any():return None
    dist=distances(free & ~win['water'],i-y0,j-x0,2*radius)
    score[dist<0]=0.
    return dist


def migrate(w,c,s):
    """Advance at most six cells on a traversable route to better habitat."""
    k=w.size//2
    x,y=s['xy']
    i,j=y+k,x+k
    R=40
    y0,y1,x0,x1=max(0,i-R),min(w.size,i+R+1),max(0,j-R),min(w.size,j+R+1)
    win=window(c,y0,y1,x0,x1)
    f=suited(win,s['niche'],s['shift'])
    f[f<.45]=0.
    if f.any():
        dist=reachable(w,win,s,i,j,y0,x0,f,R)
    if f.any():
        a,b=middle(f)
    elif w.regional is not None and w.regional[i,j,0]>.5 and s['form'] in ('鹿','狼'):
        # A new ice sheet may be much wider than a herd's local search.
        # The distant refuge is a bearing only. Use the same connected
        # dry-land search for every leg and stop at impassable barriers.
        far=coarse(c)
        good=suited(far,s['niche'],s['shift'])
        uy,ux=np.nonzero((good>.35)&~far['water']&~settlements(w)[::STRIDE,::STRIDE])
        if not len(uy):return
        uy,ux=uy*STRIDE,ux*STRIDE
        nearest=np.argmin((uy-i)**2+(ux-j)**2)
        gy,gx=uy[nearest],ux[nearest]
        dist=reachable(w,win,s,i,j,y0,x0,np.ones_like(f),R)
        if dist is None or dist[i-y0,j-x0]!=0:return
        yy,xx=np.ogrid[y0:y1,x0:x1]
        cost=np.hypot(yy-gy,xx-gx)+.12*dist
        cost[dist<0]=np.inf
        a,b=divmod(int(cost.argmin()),cost.shape[1])
    else:
        return
    if dist is not None:
        # Trace the winning path backwards to the reachable next position.
        while dist[a,b]>6:
            a,b=min(((u,v) for u,v in ((a-1,b),(a+1,b),(a,b-1),(a,b+1))
                     if 0<=u<len(f) and 0<=v<f.shape[1] and dist[u,v]==dist[a,b]-1),
                    key=lambda pos:(pos[0]+y0-i)**2+(pos[1]+x0-j)**2)
        ii,jj=y0+a,x0+b
    else:
        di,dj=y0+a-i,x0+b-j
        far=max(6.,math.hypot(di,dj))
        ii,jj=round(i+6*di/far),round(j+6*dj/far)
        if s['form']!='灵体' and near_people(settlements(w),ii,jj,HOME_CLEARANCE):
            return
    if (i,j)!=(ii,jj):
        s['xy']=[jj-k,ii-k]
        s['moved']=w.steps


def split(w,c,s,herds):
    """A thriving herd sends a branch to good ground far enough away."""
    x,y=s['xy']
    i,j=y+w.size//2,x+w.size//2
    if fitness(w,s,i,j)<.30 or s['stock']<1.3*capacity(w,s,i,j) or herds>=MAX_HERDS:
        return 0
    if sum(1 for o in w.wildlife if o['count'] and o['name']==s['name'])>=3:
        return 0
    k=w.size//2
    R=60
    y0,y1,x0,x1=max(0,i-R),min(w.size,i+R+1),max(0,j-R),min(w.size,j+R+1)
    win=window(c,y0,y1,x0,x1)
    f=suited(win,s['niche'],s['shift'])
    f[f<.5]=0.
    reachable(w,win,s,i,j,y0,x0,f,R)
    for o in w.wildlife:
        if o['count']:
            yy,xx=o['xy'][1]+k-y0,o['xy'][0]+k-x0
            f[max(0,yy-LEAVE):max(0,yy+LEAVE+1),max(0,xx-LEAVE):max(0,xx+LEAVE+1)]=0.
    if not f.any() or float(f.max())<.5:
        return 0
    a,b=middle(f)
    if s['form']!='灵体' and near_people(settlements(w),y0+a,x0+b,HOME_CLEARANCE):
        return 0
    import intent
    branch=dict(s)
    import foodweb
    foodweb.fork(s,branch)
    branch.pop('clan',None)
    if 'insight' in branch:branch['insight']*=.6
    branch.update(xy=[x0+b-k,y0+a-k],born=w.year,leader=intent.proper_name(w),seen=w.steps,how='分群')
    for key in ('niche','shift','effect','pop'):
        branch[key]=dict(s[key]) if isinstance(s[key],dict) else list(s[key])
    branch['hue']=list(s['hue']) if s.get('hue') else None
    moving=s['stock']*.25
    branch['stock']=moving;branch['count']=round(moving)
    s['stock']-=moving;s['count']=round(s['stock'])
    w.wildlife.append(branch)
    w.record(f'分群 · {branch["leader"]}率领{branch["count"]}只{called(branch)}离开{s["leader"]}的种群，另寻栖息地。')
    return 1


def drift(w,c,s,isolated):
    """Life in a climate at the edge of its niche nudges a population's traits
    that way, within the reach of its kind. A herd pushed to the end of that
    reach, and cut off from its kind, has become another species."""
    k=w.size//2
    x,y=s['xy']
    i,j=y+k,x+k
    shift=s['shift']
    for axis in AXES:
        lo,hi=s['niche'][axis]
        d=SHIFT[axis]*shift[axis]
        v=float(c[axis][i,j])
        if v<lo+d:
            shift[axis]=max(-1.,shift[axis]-DRIFT*(.35+.65*min(1.,(lo+d-v)/PRESS[axis])))
        elif v>hi+d:
            shift[axis]=min(1.,shift[axis]+DRIFT*(.35+.65*min(1.,(v-hi-d)/PRESS[axis])))
    if not isolated or not any(abs(shift[a])>=1.-1e-9 for a in AXES):
        return False
    import fauna
    # It is a new species: what it endured becomes its name and its nature.
    axis=max(AXES,key=lambda a:abs(shift[a]))
    up=shift[axis]>0
    base=s.get('parent') or s['name'].split('·')[-1]
    names={o['name'] for o in w.wildlife}
    born=BECAME[axis][up]+'·'+base
    n=2
    while born in names and n<60:
        born=f'{BECAME[axis][up]}{n}·{base}'
        n+=1
    if born in names:
        return False
    old=called(s)
    if not s.get('hue'):
        s['hue']=[float(v) for v in fauna.tint(s['name'])]
    home={a:[s['niche'][a][0]+SHIFT[a]*shift[a],s['niche'][a][1]+SHIFT[a]*shift[a]] for a in AXES}
    home['people']=s['niche'].get('people',0.)
    endured=ENDURED[axis][up]
    s.update(name=born,parent=base,born=w.year,seen=w.steps,how='分化',key=None,origin='split',niche=home,shift=dict(ZERO),habitat=habitat_of(home))
    chronicle.emit(w,f'split-{w.wildlife.index(s)+1}-{w.steps}',s['xy'],'新种分化 · '+born,
                   f'长期隔离于{where_of(home)}，{old}的一支练就{endured}之性，成为新种。')
    return True


def can_hunt(w,p,q):
    """The simulation and the visible chase must agree on accessible prey."""
    if (p is q or not p['count'] or not q['count'] or '狩猎' not in p.get('effect',())
            or p['kind']!='种群' or q['kind']!='种群'
            or q.get('guild','食草') not in ('食草','水禽')):
        return False
    px,py=p['xy']
    x,y=q['xy']
    if math.hypot(px-x,py-y)>12:return False
    if p['form'] in ('飞鸟','灵体'):return True
    k=w.size//2
    water=climate(w)['water']
    if not water[k+min(y,py):k+max(y,py)+1,k+min(x,px):k+max(x,px)+1].any():
        return True
    top,left=max(0,k+py-12),max(0,k+px-12)
    land=~water[top:k+py+13,left:k+px+13]
    return distances(land,k+py-top,k+px-left,17)[k+y-top,k+x-left]>=0


def hunt(w,herds):
    """What hunters take from grazers, and what grazers mean to hunters, this step."""
    out={}
    for p in herds:
        if '狩猎' not in p.get('effect',()):
            continue
        for q in herds:
            if not can_hunt(w,p,q):
                continue
            from foodweb import overlap
            encounter=overlap(p,q)
            a,b=out.get(id(q),(0.,0.))
            out[id(q)]=(a+encounter*min(1.,p['count']/120.),b)
            a,b=out.get(id(p),(0.,0.))
            out[id(p)]=(a,b+encounter*min(1.,q['count']/150.))
    return out


# ------------------------------------------------------------------ plants
def plant_record(w,sp):
    return dict(key=sp['key'],name=sp['name'],look=sp['look'],hue=list(sp['hue']),niche=home_of(sp['niche']),
                shift=dict(ZERO),effect=list(sp.get('effect',())),origin=sp['origin'],lore=sp['lore'],
                common=sp['common'],size=float(sp.get('size',1.)),born=w.year,area=0,was=0,seen=w.steps,xy=[0,0])


def living(w):
    """Plant kinds with ground under them. A kind lost from the world keeps
    its record and its place in the list, as a lost animal does."""
    return [k for k in w.flora_kinds if k['area']]


def centre(w,k,code):
    """Where a plant kind holds: the middle of its range."""
    ys,xs=np.divmod(np.flatnonzero(w.flora==code),w.size)
    if len(xs):
        # A range may wrap around a lake or consist of separate islands.
        nearest=int(np.argmin((xs-xs.mean())**2+(ys-ys.mean())**2))
        k['xy']=[int(xs[nearest])-w.size//2,int(ys[nearest])-w.size//2]


def middle(f,world=False):
    """The row and column, or the spot on the world, where a field has the most
    about it: the middle of a kind's best ground rather than the first of the
    many cells a level range leaves equal."""
    # A ring of good land can surround water or a village. Its centre
    # must itself be a valid site.
    scores=boxsum(f,4)
    scores[f<=0]=-1.
    a,b=divmod(int(scores.argmax()),f.shape[1])
    return [b-f.shape[1]//2,a-f.shape[0]//2] if world else (a,b)


def boxsum(a,r):
    """Sum of a over each square window of half-width r."""
    n,m=a.shape

    def ends(size):
        return np.clip(np.arange(size)+r+1,0,size),np.clip(np.arange(size)-r,0,size)

    hi,lo=ends(n)
    p=np.zeros((n+1,m),'f')
    np.cumsum(a,axis=0,out=p[1:])
    v=p[hi]-p[lo]
    hi,lo=ends(m)
    q=np.zeros((n,m+1),'f')
    np.cumsum(v,axis=1,out=q[:,1:])
    return q[:,hi]-q[:,lo]


def candidates(w,far):
    """Plant species that could take a place here now, each with how well it
    suits the coarse map. One lost from the world waits a while before it may
    return."""
    have={k['name']:k for k in w.flora_kinds}
    room=(far['plants']>.12)&~far['water']
    out=[]
    for sp in SPECIES:
        k=have.get(sp['name'])
        if sp['kind']!='植物' or not allowed(w,sp) or (k is not None and k['area']):
            continue
        # A kind fading out finishes fading first, and one lost waits a while.
        if k is not None and not k['area'] and ('gone' not in k or w.steps-k['gone']<3*EVERY):
            continue
        f=suited(far,sp['niche'])*room
        # Not a sweet spot alone: enough good ground about it to stand on.
        if float(f.max())<=(TAKE if k is None else .7) or int((f>.5).sum())*STRIDE**2<FOOTHOLD:
            continue
        out.append((sp,f))
    return out


def first_growth(w):
    """A world that has vegetation but no plant kinds yet gets them read off its
    climate: the kinds with the most ground to their liking, each where it grows best."""
    kinds=w.flora_kinds
    if living(w) or w.plants.max()<.12:
        return
    if w.flora is None:
        w.flora=np.zeros(w.height.shape,np.uint8)
    # Records of kinds lost long ago give way to a fresh reading.
    kinds.clear()
    c=climate(w)
    far=coarse(c)
    chosen=[]
    for _ in range(6 if FIRST>6 else FIRST):
        best=None
        for sp,f in candidates(w,far):
            if any(sp['name']==k['name'] for k,_ in chosen):
                continue
            room=f>0
            score=float(f[room].mean()) if room.any() else 0.
            weight=(score+.05)*sp['common']*(.8+.4*roll(w.seed,len(sp['name'])))
            if best is None or weight>best[0]:
                best=(weight,sp)
        if best is None:
            break
        k=plant_record(w,best[1])
        chosen.append((k,suited(c,k['niche'])))
    veg=(w.plants>.12)&~c['water']
    # A kind with too little ground to its name is not worth a place.
    while chosen:
        stack=np.stack([f for _,f in chosen])
        take=veg&(stack.max(axis=0)>.3)
        code=np.argmax(stack,axis=0)
        areas=np.bincount(code[take],minlength=len(chosen))
        small={i for i,n in enumerate(areas) if n<25}
        if not small:
            break
        chosen=[x for i,x in enumerate(chosen) if i not in small]
    if not chosen:
        return
    kinds[:]=[k for k,_ in chosen]
    w.flora[take]=code[take]+1
    # So long as much vegetated ground is claimed by none of them, a kind that
    # suits what is left is worth a place too.
    while len(chosen)<FIRST:
        left=veg&(w.flora==0)
        spare=left[::STRIDE,::STRIDE]
        best=None
        names={k['name'] for k,_ in chosen}
        for sp,f in candidates(w,far):
            if sp['name'] in names:
                continue
            g=f*spare
            flat=g[spare]
            score=float(flat.mean()) if flat.size else 0.
            weight=(score+.1)*sp['common']*(.8+.4*roll(w.seed,len(sp['name'])))
            if best is None or weight>best[0]:
                best=(weight,sp)
        if best is None:
            break
        k=plant_record(w,best[1])
        fit=suited(c,k['niche'])
        mine=left&(fit>.3)
        if int(mine.sum())<HOLD*2:
            break
        chosen.append((k,fit))
        kinds.append(k)
        w.flora[mine]=len(kinds)
    for n,(k,_) in enumerate(chosen):
        k['area']=k['was']=int((w.flora==n+1).sum())
        centre(w,k,n+1)
    w.flora_version+=1
    w.record('草木初分 · '+'、'.join(k['name'] for k,_ in chosen)+'各安其土。')


def take_root(w,c,holdings=None):
    """A plant species the land suits takes hold where it suits best, on enough
    ground to hold, and where it has the better of whatever grows there now -
    for a newcomer surrounded by rivals that fit as well loses its ground
    again within a few rounds. One lost from the world returns on its record."""
    kinds=w.flora_kinds
    if len(living(w))>=MAX_PLANTS:
        return False
    options=candidates(w,coarse(c))
    best=None
    for sp,f in options:
        weight=(float(f.max())-.4)**2*sp['common']*(.75+.5*roll(w.seed,w.steps,len(sp['name'])))
        if best is None or weight>best[0]:
            best=(weight,sp)
    if best is None:
        return False
    sp=best[1]
    f=suited(c,sp['niche'])*(w.plants>.12)*(~c['water'])
    # `holdings` is how well the present owner of each cell suits it.
    edge=f if holdings is None else np.maximum(f-holdings,.0)
    # Where its edge on its rivals runs thickest, so it takes hold in the middle of it.
    xy=chronicle.position(w,boxsum(edge,5)*((f>.5)&(edge>.03)))
    i,j=xy[1]+w.size//2,xy[0]+w.size//2
    ys,xs,m=disc(w.height.shape,i,j,5)
    patch=np.zeros(w.height.shape,bool)
    patch[ys,xs]=m>0
    patch&=(w.plants>.12)&(f>.5)
    if holdings is not None:
        patch&=edge>.03
    k=next((o for o in kinds if o['name']==sp['name']),None)
    back=k is not None
    if int(patch.sum())<FOOTHOLD:
        return False
    if k is None:
        k=plant_record(w,sp)
        kinds.append(k)
    code=kinds.index(k)+1
    k.update(seen=w.steps,born=w.year,xy=xy,shift=dict(ZERO),niche=home_of(sp['niche']))
    k.pop('gone',None)
    displaced=np.unique(w.flora[patch])
    w.flora[patch]=code
    if holdings is not None:holdings[patch]=f[patch]
    for old in displaced:
        if old and old!=code:
            rival=kinds[old-1]
            rival['area']=int((w.flora==old).sum())
            centre(w,rival,old)
    k['area']=int((w.flora==code).sum())
    chronicle.emit(w,'flora-'+str(w.steps)+'-'+k['key'],xy,k['name']+('重焕' if back else '扎根'),
                   f'{k["name"]}在{where_of(k["niche"])}{"重新" if back else ""}扎根。'+k['lore'])
    return True


def retreat(w,c,k,strain):
    """A plant kind adapts toward the climate that presses on it. The cells of
    its range that are faring worst, and those just lost, tell it which way;
    ground under strain inside the heart of its range teaches nothing, so a
    kind at ease in its climate keeps its nature. A range slides before it
    adapts, so this is felt where the climate changes and there is nowhere to go."""
    if int(strain.sum())<5:
        return
    sh=k.setdefault('shift',dict(ZERO))
    for axis in ('temp','moist'):
        v=float(c[axis][strain].mean())
        lo,hi=k['niche'][axis]
        heart=(hi-lo)*.25
        d=SHIFT[axis]*sh[axis]
        if v<lo+d+heart:
            sh[axis]=max(-1.,sh[axis]-PLANT_DRIFT*(.35+.65*min(1.,(lo+d+heart-v)/PRESS[axis])))
        elif v>hi+d-heart:
            sh[axis]=min(1.,sh[axis]+PLANT_DRIFT*(.35+.65*min(1.,(v-hi-d+heart)/PRESS[axis])))


def plant_status(w,k):
    """One word for how a plant species is faring."""
    if not k['area']:
        return '已绝迹'
    if w.steps-k.get('seen',0)<3*EVERY:
        return '新扎根'
    if k['area']>k.get('was',k['area'])*1.05+20:
        return '扩张'
    return '缩减' if k['area']<k.get('was',k['area'])*.95-20 else '稳定'


def flora_round(w,c):
    """Plant ranges spread where the land suits them, give way to better-suited
    neighbours, retreat where it no longer does, and kinds are lost and gained.

    Only the ground a kind could reach this round is read - every held cell,
    and SPREAD cells about them - for no range moves farther than that, and on
    a large world that is a small part of the map. The read cells are handled
    by flat index: `cells` lists them in row-major order."""
    kinds=w.flora_kinds
    if not kinds:
        return
    owner=w.flora
    flat=owner.ravel()
    veg=((w.plants>.12)&~c['water']).ravel()
    held=owner!=0
    cells=np.flatnonzero(grown(held).ravel())
    del held
    land={a:c[a].ravel()[cells] for a in AXES+('people',)}
    # A kind whose range has just emptied is still read, until it is declared lost.
    read=[k['area'] or 'gone' not in k for k in kinds]
    # A legendary kind keeps to the ground it is made for and does not crowd
    # out the ordinary ones where both would do.
    from foodweb import response
    response(w)
    fits=[suited(land,k['niche'],k.get('shift'))*(1.-.12*k.get('defence',0.))*(MYTH if k.get('origin')=='神话' else 1.) if yes else None
          for k,yes in zip(kinds,read)]
    hold=flat[cells].copy()
    # What the present owner of each cell is worth there, so a newcomer must
    # suit the ground better than the one already on it.
    best=np.zeros(len(cells),'f')
    for n,f in enumerate(fits):
        if f is not None:
            np.maximum(best,np.where(hold==n+1,f,0.),out=best)

    changed=False
    start=hold.copy()
    # Whose turn it is to spread rotates, so no kind always wins a tie.
    turn=(w.steps//EVERY)%len(kinds)
    for t in range(len(kinds)):
        m=(t+turn)%len(kinds)
        f=fits[m]
        if f is None:
            continue
        mine=np.flatnonzero(hold==m+1)
        if not len(mine):
            continue
        # A boolean dilation avoids sorting a separate edge list per species.
        # Read the current owners, including territory taken earlier this turn.
        occupied=np.zeros(owner.shape,bool)
        occupied.ravel()[cells[mine]]=True
        fitter=np.flatnonzero(grown(occupied).ravel()[cells]&(hold!=m+1))
        good=fitter[veg[cells[fitter]]&(f[fitter]>best[fitter]+.03)&(f[fitter]>.30)]
        hold[good]=m+1
        best[good]=f[good]
        lost=mine[(f[mine]<.20)|~veg[cells[mine]]]
        hold[lost]=0
        best[lost]=0.
        changed=changed or bool(len(good)) or bool(len(lost))
    flat[cells]=hold
    for n,k in enumerate(kinds):
        if fits[n] is None:
            continue
        mine=hold==n+1
        k['was']=k['area']
        k['area']=int(mine.sum())
        strain=np.zeros(owner.shape,bool)
        strain.ravel()[cells[((start==n+1)&~mine)|((hold==n+1)&(fits[n]<.35))]]=True
        retreat(w,c,k,strain)
        if k['area']>=HOLD*.8:
            k['faint']=0
        else:
            # A poor round may be weather; a run of them is a range that can no longer hold.
            k['faint']=k.get('faint',0)+1
            if k['faint']<FAINT:
                # Keep the last living location identical before and after a save.
                if k['area']:centre(w,k,n+1)
                continue
            flat[cells[mine]]=0
            best[mine]=0.
            k['area']=k['faint']=0
            k['gone']=w.steps
            changed=True
            chronicle.emit(w,'flora-gone-'+str(w.steps)+'-'+k['key'],k['xy'],k['name']+'绝迹',
                           f'适生之地不再，{k["name"]}从这个世界绝迹。')
            continue
        centre(w,k,n+1)
    # What the owner of each read cell is worth there, as a map for the newcomers.
    worth=np.zeros(owner.shape,'f')
    worth.ravel()[cells]=best
    for _ in range(2 if len(living(w))<6 else 1):
        if not take_root(w,c,worth):
            break
        changed=True
    if changed:
        w.flora_version+=1


def flora_tone(w):
    """The tint plant kinds leave on the ground where they grow, softened so
    the edge of a patch does not cut. Channel 3 is how much of it to take."""
    tone=np.zeros(w.height.shape+(4,),'f')
    if w.flora is None:
        return tone
    for code,k in enumerate(w.flora_kinds,1):
        if not k['area']:
            continue
        mine=w.flora==code
        if not mine.any():
            continue
        look=LOOKS.get(k.get('look'),0)
        hue=k.get('hue') or [1.,1.,1.]
        r,g,b=(GROUND[look][i]*hue[i] for i in range(3))
        tone[mine]=[r,g,b,.9 if look==0 else .45]
    # Premultiplied, then softened, so bare ground does not darken a patch's edge.
    tone[...,:3]*=tone[...,3:]
    for _ in range(3):
        s=np.zeros_like(tone)
        s[1:]+=tone[:-1];s[:-1]+=tone[1:]
        s[:,1:]+=tone[:,:-1];s[:,:-1]+=tone[:,1:]
        tone=(tone*1.6+s)/5.6
    tone[...,:3]/=np.maximum(tone[...,3:],1e-4)
    return tone


# ------------------------------------------------------------------ the ground
def aura(w):
    """What the living work on the ground they occupy, as fields the world step reads."""
    fields=None
    k=w.size//2
    for s in w.wildlife:
        if not s['count']:
            continue
        x,y=s['xy']
        for e in s.get('effect',()):
            if e in AURA:
                name,strength=AURA[e]
                fields=fields or {f:np.zeros(w.height.shape,'f') for f in AURAS}
                ys,xs,m=disc(w.height.shape,y+k,x+k,8)
                fields[name][ys,xs]+=m*strength*min(1.,s['count']/60.)
    if w.flora is not None and w.flora_kinds:
        for code,sp in enumerate(w.flora_kinds,1):
            for e in sp.get('effect',()):
                if e in AURA:
                    name,strength=AURA[e]
                    fields=fields or {f:np.zeros(w.height.shape,'f') for f in AURAS}
                    fields[name]+=np.where(w.flora==code,w.plants,0.)*strength
    for f in (fields or {}).values():
        np.clip(f,-1.,1.5,out=f)
    w._aura=fields
    w._climate=None


def step(w):
    """The functions that work on the world as a whole rather than on a patch of ground."""
    from simulation import FARMS
    for s in w.wildlife:
        if not s['count']:
            continue
        weight=min(1.,s['count']/80.)
        if '聚灵' in s.get('effect',()):
            w.energy=min(100.,w.energy+.03*weight)
        if '启智' in s.get('effect',()) and w.population and w.viable>=FARMS:
            w.knowledge+=.04*weight
    if w.flora is not None:
        for sp in w.flora_kinds:
            weight=min(1.,sp.get('area',0)/2000.)
            if not weight:
                continue
            if '聚灵' in sp.get('effect',()):
                w.energy=min(100.,w.energy+.03*weight)
            if '启智' in sp.get('effect',()) and w.population and w.viable>=FARMS:
                w.knowledge+=.04*weight


def cycle(w):
    """One ecology round: herds drift, branch and move; plants spread, retreat,
    take hold and die out; then the ground is read again for what lives on it."""
    c=climate(w)
    alive=[s for s in w.wildlife if s['count'] and s['kind']=='种群' and s.get('niche')]
    splits=sum(1 for s in alive if s.get('origin')=='split')
    for s in alive:
        x,y=s['xy']
        alone=sum(1 for o in alive if o['name']==s['name'] and math.hypot(o['xy'][0]-x,o['xy'][1]-y)<60)==1
        if alone and s['count']>=50 and splits<MAX_SPLIT and drift(w,c,s,True):
            splits+=1
    herds=sum(1 for s in w.wildlife if s['count'] and s['kind']=='种群')
    for s in alive:
        herds+=split(w,c,s,herds)
    for s in alive:
        x,y=s['xy']
        if fitness(w,s,y+w.size//2,x+w.size//2)<.30:
            migrate(w,c,s)
    if not w.flora_kinds:
        first_growth(w)
    if w.flora is not None:
        flora_round(w,c)
    aura(w)
