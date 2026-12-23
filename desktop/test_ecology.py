"""Species, their climates, their coming and going, and what they work on the land."""
import json
import tempfile
import time
import unittest
from pathlib import Path
import numpy as np
import ecology
import intent
from simulation import World, DEFAULT, TILE, WOODS, FARMS
from game import Session


def world(seed=3,mode='自然',rings=2,**laws):
    w=World(seed,dict(DEFAULT,mode=mode,**laws))
    w.rings=rings
    w.generate()
    w.prefetch()
    return w


def grown(seed,plants=.5,moist=.45,mode='自然',rings=2,**laws):
    """A world already in its woodland age, with vegetation everywhere."""
    w=world(seed,mode,rings,**laws)
    w.viable=WOODS+1
    w.micro[:]=.7
    w.plants[:]=plants
    w.moist[:]=moist
    return w


def arrive(w,rounds=1):
    """Give newcomers their chances, one arrival window each."""
    for _ in range(rounds):
        w.steps+=23-w.steps%23
        ecology.arrive(w)


def seat(w,sp,count=300,origin='player'):
    """A herd of one species set down on the best ground the world offers it."""
    c=ecology.climate(w)
    good=ecology.suited(c,sp['niche'])*(~c['water'])
    good[:8]=0.;good[-8:]=0.;good[:,:8]=0.;good[:,-8:]=0.
    y,x=divmod(int(good.argmax()),w.size)
    s=ecology.record(w,sp,origin,'甲')
    s.update(count=count,stock=float(count),xy=[x-w.size//2,y-w.size//2],seen=0)
    return s


class Bestiary(unittest.TestCase):
    def test_every_species_is_well_formed_and_uniquely_named(self):
        names=[sp['name'] for sp in ecology.SPECIES]
        self.assertEqual(len(names),len(set(names)))
        self.assertEqual(len({sp['key'] for sp in ecology.SPECIES}),len(names))
        self.assertGreaterEqual(len([sp for sp in ecology.SPECIES if sp['kind']=='动物']),40)
        self.assertGreaterEqual(len([sp for sp in ecology.SPECIES if sp['kind']=='植物']),25)
        for sp in ecology.SPECIES:
            self.assertIn(sp['kind'],('动物','植物'),sp['name'])
            self.assertIn(sp['origin'],('现实','神话'),sp['name'])
            self.assertTrue(set(sp['modes'])<=set(ecology.REAL),sp['name'])
            if sp['origin']=='现实':
                self.assertEqual(sp['modes'],ecology.REAL,sp['name'])
            else:
                self.assertEqual(len(sp['modes']),1,sp['name'])
            self.assertTrue(0<sp['common']<=1,sp['name'])
            self.assertTrue(all(e in ecology.FUNCTIONS for e in sp['effect']),sp['name'])
            for axis in ecology.AXES:
                self.assertLess(sp['niche'][axis][0],sp['niche'][axis][1],(sp['name'],axis))
            self.assertTrue(0<=sp['niche']['people']<=1,sp['name'])
            self.assertTrue(sp['lore'],sp['name'])
            if sp['kind']=='植物':
                self.assertIn(sp['look'],ecology.LOOKS,sp['name'])
                self.assertGreaterEqual(len(sp['hue']),3)
            else:
                self.assertIn(sp['form'],intent.FORMS,sp['name'])
                self.assertIn(sp['guild'],ecology.GUILDS,sp['name'])
                self.assertGreater(sp['scale'],0,sp['name'])
                self.assertGreater(sp['pop']['capacity'],0,sp['name'])
                self.assertGreater(sp['pop']['founders'],0,sp['name'])
        # Each cosmology's own creatures lead the legendary beasts of that cosmology.
        for mode,table in intent.MODE_FAUNA.items():
            own=[sp['name'] for sp in ecology.SPECIES if sp['modes']==(mode,)]
            self.assertEqual([name for name,_,_ in table],own[:len(table)])
            for name,form,_ in table:
                self.assertEqual(ecology.BY_NAME[name]['form'],form)

    def test_fitness_is_a_bell_that_moves_with_the_species(self):
        self.assertAlmostEqual(ecology.suits(5,0,10),1.)
        self.assertGreater(ecology.suits(5,0,10),ecology.suits(9,0,10))
        self.assertGreater(ecology.suits(9,0,10),ecology.suits(13,0,10))
        self.assertLess(ecology.suits(25,0,10),.01)
        # A drifted species is at its best where it has moved to.
        far=ecology.SHIFT['temp']
        self.assertGreater(ecology.suits(13,0,10,far),ecology.suits(5,0,10,far))
        home=ecology.niche((0,10),(.3,.7),(.3,.7),(.01,.11))
        c=dict(temp=np.full((3,3),5,'f'),moist=np.full((3,3),.5,'f'),plants=np.full((3,3),.5,'f'),
               land=np.full((3,3),.05,'f'),people=np.zeros((3,3),'f'))
        np.testing.assert_allclose(ecology.suited(c,home),1.,atol=1e-2)
        c['people'][:]=.5
        np.testing.assert_allclose(ecology.suited(c,home),0.)
        # A species thins out beyond its tolerance, each on the same scale.
        c['people'][:]=.2
        np.testing.assert_allclose(ecology.suited(c,dict(home,people=.3)),1.,atol=1e-2)
        np.testing.assert_allclose(ecology.suited(c,home)/ecology.suited(c,dict(home,people=.3)),.2,rtol=1e-5)
        c['people'][:]=.5
        np.testing.assert_allclose(ecology.suited(c,dict(home,people=.3)),.2,atol=1e-6)
        # Kinds that live among people keep a settlement's heart.
        c['people'][:]=.7
        np.testing.assert_allclose(ecology.suited(c,dict(home,people=ecology.TAME)),1.)
        # Land is a shelf: a kind is as at home by the shore as inland, and
        # thins out only past the top of its range. The map and the cell agree.
        c['people'][:]=0
        for height,expected in ((.012,1.),(.1,1.),(.16,.135),(.3,0.),(-.03,.44)):
            c['land'][:]=height
            got=ecology.suited(c,home)[1,1]
            self.assertAlmostEqual(got,expected,places=2)
            self.assertAlmostEqual(got,ecology.shelf(height,.01,.11),places=6)
        for name in ('槐树','榆树','银杏','桃树'):
            self.assertEqual(ecology.BY_NAME[name]['niche']['people'],ecology.TAME,name)
        # The map form and the single-cell form agree.
        w=grown(5)
        w.step()
        c=ecology.climate(w)
        for name in ('梅花鹿','玄武','灰狼'):
            sp=ecology.BY_NAME[name]
            f=ecology.suited(c,sp['niche'])
            i,j=w.size//2,w.size//2-7
            self.assertAlmostEqual(float(f[i,j]),ecology.fitness(w,dict(ecology.record(w,sp,'wild','甲'),count=5),i,j),places=5)

    def test_climate_matches_the_simulation_and_is_cached(self):
        w=grown(5)
        w.step()
        c=ecology.climate(w)
        self.assertIs(ecology.climate(w),c)
        land=w.height-w.sea
        np.testing.assert_allclose(c['temp'],w.laws['heat']-land*47-7*w.latitude,rtol=1e-5)
        self.assertEqual(c['temp'].shape,w.height.shape)
        self.assertEqual(c['water'].dtype,bool)
        w.steps+=1
        self.assertIsNot(ecology.climate(w),c)


class Arrivals(unittest.TestCase):
    def test_each_climate_receives_its_own_species(self):
        def fauna(mode,heat,moist,rounds=14):
            w=grown(21,plants=.6,moist=moist,mode=mode,heat=heat)
            w.energy=60
            arrive(w,rounds)
            return {s['name'] for s in w.wildlife if s['count']}
        cool=fauna('自然',15,.45)
        warm=fauna('自然',32,.75)
        cold=fauna('自然',-6,.55)
        self.assertTrue(cool and warm and cold)
        for names in (cool,warm,cold):
            self.assertFalse([n for n in names if ecology.BY_NAME[n]['origin']=='神话'])
        self.assertIn('梅花鹿',cool)
        self.assertIn('驼鹿',cold)
        self.assertIn('白鹭',warm)
        self.assertNotIn('白鹭',cold)
        self.assertNotIn('驼鹿',warm)
        self.assertTrue({'凤凰','麒麟','九尾狐','青鸾','白泽'}&fauna('仙侠',15,.45,40))
        self.assertTrue({'独角兽','狮鹫','巨龙'}&fauna('玄幻',15,.45,40))

    def test_a_systems_own_creatures_come_first_but_do_not_block_the_rest(self):
        w=grown(8,plants=.6,mode='仙侠')
        w.energy=60
        arrive(w,3)
        self.assertEqual({s['name'] for s in w.wildlife},{'玄鹿','灵鹤','山魈'})
        self.assertTrue(all(s['origin']=='baseline' for s in w.wildlife))
        # The fox keeps to dry country, so it does not hold up the rest of the world.
        arrive(w)
        self.assertEqual(len(w.wildlife),4)
        self.assertNotIn(w.wildlife[-1]['name'],{'玄鹿','灵鹤','玉面狐','山魈'})
        # A hot xianxia world suits none of them, so others take their turn.
        hot=grown(8,plants=.6,mode='仙侠',heat=40)
        hot.energy=60
        arrive(hot,3)
        self.assertTrue(1<=len(hot.wildlife)<=3)
        self.assertFalse({s['name'] for s in hot.wildlife}&{'玄鹿','灵鹤','玉面狐','山魈'})
        for s in hot.wildlife:
            self.assertGreater(ecology.fitness(hot,s,s['xy'][1]+hot.size//2,s['xy'][0]+hot.size//2),.4)
        self.assertEqual(len({e['id'] for e in hot.events}),len(hot.events))

    def test_a_herd_dies_out_when_its_land_fails_and_returns_when_it_recovers(self):
        w=grown(6,.55,mode='仙侠')
        deer=seat(w,ecology.BY_NAME['玄鹿'],count=200,origin='baseline')
        w.wildlife=[deer]
        for _ in range(30):
            intent.advance_fauna(w)
            w.steps+=1
        self.assertGreater(deer['count'],200)
        # An ice age over the whole world, by the player's own command.
        intent.apply(w,intent.parse('全境化为冰原'))
        for _ in range(500):
            w.step()
        self.assertEqual(deer['count'],0)
        self.assertLess(deer['gone'],w.steps)
        self.assertTrue(any(e['id'].startswith('extinct-0-') and e['title']=='玄鹿消亡' for e in w.events))
        self.assertEqual(ecology.status(w,deer),'已消亡')
        # The ice lifts. The woods have to grow back before the deer of the deep
        # woods come back on their old record.
        intent.apply(w,intent.parse('解除冰封'))
        self.assertLess(float(w.plants.max()),.1)
        for _ in range(40):
            w.step()
        self.assertEqual(deer['count'],0)
        # In time the woods return; a recovered forest is given here outright,
        # for the wait is long and is the plants' story, not the deer's.
        w.plants[:]=.55
        w.micro[:]=.7
        w.energy=12.          # 仙侠's own gate: its qi has returned as well
        w._climate=None
        for _ in range(4):
            arrive(w)
            if deer['count']:
                break
        again=next(s for s in w.wildlife if s['name']=='玄鹿')
        self.assertIs(again,deer)
        self.assertGreater(again['count'],0)
        self.assertNotIn('gone',deer)
        self.assertEqual(ecology.status(w,deer),'重现')
        self.assertTrue(any(e['title']=='玄鹿重现' for e in w.events))
        self.assertEqual(sum(1 for s in w.wildlife if s['name']=='玄鹿'),1)
        self.assertEqual(len({e['id'] for e in w.events}),len(w.events))

    def test_hunters_press_grazers_and_thrive_near_them(self):
        def run(fox):
            w=grown(12,.55,.4)
            deer=seat(w,ecology.BY_NAME['梅花鹿'],count=300)
            w.wildlife=[deer]
            hunter=None
            if fox:
                hunter=seat(w,ecology.BY_NAME['赤狐'],count=60)
                hunter['xy']=[deer['xy'][0]+2,deer['xy'][1]]
                w.wildlife.append(hunter)
            hold=ecology.hunt(w,w.wildlife)
            for _ in range(60):
                intent.advance_fauna(w)
            return deer,hunter,hold
        alone,_,none=run(False)
        pressed,hunter,hold=run(True)
        self.assertEqual(none,{})
        self.assertEqual((hold[id(pressed)][0],hold[id(hunter)][1]),(.5,1.))
        self.assertLess(pressed['stock'],alone['stock']*.8)
        self.assertGreater(hunter['count'],45)

    def test_a_thriving_herd_branches_and_never_exceeds_three(self):
        w=grown(17,.7,.5)
        deer=seat(w,ecology.BY_NAME['梅花鹿'],count=1200)
        w.wildlife=[deer]
        c=ecology.climate(w)
        herds=1
        for _ in range(6):
            herds+=ecology.split(w,c,deer,herds)
        hers=[s for s in w.wildlife if s['name']=='梅花鹿']
        self.assertEqual(len(hers),3)
        self.assertEqual(len({s['leader'] for s in hers}),3)
        self.assertAlmostEqual(sum(s['stock'] for s in hers),1200.)
        for s in hers[1:]:
            self.assertGreater(max(abs(s['xy'][0]-deer['xy'][0]),abs(s['xy'][1]-deer['xy'][1])),20)
            self.assertEqual(s['niche'],deer['niche'])
            self.assertIsNot(s['niche'],deer['niche'])
            self.assertEqual(s['how'],'分群')
            self.assertEqual(ecology.status(w,s),'新分群')
        self.assertTrue(w.log[0][1].startswith('分群 · '))
        self.assertEqual(ecology.split(w,c,hers[1],ecology.MAX_HERDS),0)

    def test_life_at_the_edge_of_its_range_leaves_a_mark_then_makes_a_new_species(self):
        w=grown(9,.55)
        sp=ecology.BY_NAME['梅花鹿']
        deer=seat(w,sp,count=200)
        w.wildlife=[deer]
        c=ecology.climate(w)
        i,j=deer['xy'][1]+w.size//2,deer['xy'][0]+w.size//2
        # Colder than the deer's range: it adapts, round by round.
        c['temp'][i,j]=sp['niche']['temp'][0]-ecology.PRESS['temp']
        for _ in range(3):
            self.assertFalse(ecology.drift(w,c,deer,True))
        self.assertEqual(ecology.markers(deer),[])
        for _ in range(4):
            ecology.drift(w,c,deer,True)
        self.assertEqual(ecology.markers(deer),['耐寒'])
        self.assertIn('梅花鹿·耐寒',ecology.called(deer))
        self.assertIn('梅花鹿·耐寒',intent.title(deer))
        self.assertEqual(deer['name'],'梅花鹿')
        for _ in range(20):
            ecology.drift(w,c,deer,True)
        self.assertEqual(deer['name'],'霜·梅花鹿')
        self.assertEqual((deer['origin'],deer['parent']),('split','梅花鹿'))
        self.assertAlmostEqual(deer['niche']['temp'][0],sp['niche']['temp'][0]-ecology.SHIFT['temp'])
        self.assertEqual(ecology.markers(deer),[])
        self.assertEqual([e['title'] for e in w.events],['新种分化 · 霜·梅花鹿'])
        self.assertTrue(w.events[0]['id'].startswith('split-1-'))
        # A herd not cut off from its kind drifts but never becomes another species.
        twin=seat(w,sp,count=200)
        w.wildlife.append(twin)
        for _ in range(30):
            ecology.drift(w,c,twin,False)
        self.assertEqual(twin['name'],'梅花鹿')
        # The same new species twice over is named apart.
        for _ in range(30):
            ecology.drift(w,c,twin,True)
        self.assertNotEqual(twin['name'],deer['name'])
        self.assertIn('梅花鹿',twin['name'])

    def test_a_herd_whose_land_fails_moves_toward_better_country_over_dry_land(self):
        w=grown(4,.55)
        herd=seat(w,ecology.BY_NAME['梅花鹿'],count=150)
        w.wildlife=[herd]
        c=ecology.climate(w)
        k=w.size//2
        home=(herd['xy'][1]+k,herd['xy'][0]+k)
        # Freeze everything but a patch some way off, where the herd's kind does well too.
        rows,cols=np.indices(w.height.shape)
        away=(rows-home[0])**2+(cols-home[1])**2
        good=ecology.suited(c,herd['niche'])*(away>18**2)*(away<30**2)*(~c['water'])
        a,b=divmod(int(good.argmax()),w.size)
        c['temp'][:]=-40.
        c['temp'][max(0,a-2):a+3,max(0,b-2):b+3]=float(np.mean(herd['niche']['temp']))
        self.assertGreater(good[a,b],.3)
        self.assertGreater(abs(a-home[0])+abs(b-home[1]),17)
        for _ in range(14):
            ecology.migrate(w,c,herd)
        i,j=herd['xy'][1]+k,herd['xy'][0]+k
        self.assertLessEqual(abs(i-a)+abs(j-b),4)
        self.assertFalse(c['water'][i,j])
        self.assertGreater(float(c['temp'][i,j]),0.)
        # With nothing better within reach, a herd stays where it is.
        c['temp'][:]=-40.
        still=list(herd['xy'])
        ecology.migrate(w,c,herd)
        self.assertEqual(herd['xy'],still)

    def test_what_lives_is_capped_and_the_lost_fold_away(self):
        from unittest.mock import patch
        w=grown(13,.55)
        w.energy=60
        with patch.object(ecology,'MAX_SPECIES',3),patch.object(ecology,'MAX_HERDS',3):
            arrive(w,90)
        living=[s for s in w.wildlife if s['count']]
        self.assertEqual(len({s['name'] for s in living}),3)
        self.assertEqual(len(living),3)
        self.assertEqual(ecology.counts(w),(3,0))
        for s in w.wildlife:
            s['count']=0
            s['gone']=w.steps
        recent,folded=ecology.lost(w)
        self.assertEqual(len(recent),min(ecology.SHOW_LOST,len(w.wildlife)))
        self.assertEqual(folded,max(0,len(w.wildlife)-ecology.SHOW_LOST))
        self.assertEqual(ecology.counts(w),(0,0))
        # Every arrival has its own event, pointing at its own record.
        self.assertEqual(len({e['id'] for e in w.events}),len(w.events))
        for e in w.events:
            self.assertTrue(e['id'].split('-')[1].isdigit())

    def test_a_player_may_introduce_a_bestiary_species_with_a_function_of_their_choice(self):
        w=grown(2,.5)
        plan=intent.parse('北方出现一群灰狼')
        self.assertEqual((plan['effect'],plan['form']),('狩猎','狼'))
        intent.apply(w,plan)
        wolf=w.wildlife[0]
        self.assertEqual(wolf['niche'],ecology.home_of(ecology.BY_NAME['灰狼']['niche']))
        self.assertEqual(wolf['scale'],ecology.BY_NAME['灰狼']['scale'])
        self.assertEqual((wolf['count'],wolf['effect'],wolf['origin']),(plan['count'],['狩猎'],'player'))
        self.assertTrue(wolf['leader'])
        plan=intent.parse('南方出现一群野马')
        self.assertEqual(plan['effect'],'无')
        plan['effect']='润泽'
        intent.apply(w,plan)
        horse=w.wildlife[1]
        self.assertEqual((horse['name'],horse['effect']),('野马',['润泽']))
        made=intent.parse('西方出现一群斑纹兽')
        made['effect']='播绿'
        intent.apply(w,made)
        beast=w.wildlife[2]
        self.assertEqual((beast['name'],beast['effect']),('斑纹兽',['播绿']))
        self.assertEqual(beast['niche'],ecology.home_of(ecology.LEGACY['广适']))
        # An individual called after a species of the bestiary shares its look and gifts.
        intent.apply(w,intent.parse('出现一只麒麟'))
        one=w.wildlife[3]
        self.assertEqual((one['kind'],one['count'],one['form']),('生灵',1,'鹿'))
        self.assertEqual(one['scale'],ecology.BY_NAME['麒麟']['scale'])
        self.assertIn('启智',one['effect'])
        self.assertEqual(ecology.status(w,one),'栖居')
        # Nothing outside the list of functions, and no name twice.
        with self.assertRaises(ValueError):
            intent.validate(dict(intent.parse('北方出现一群灰狼'),effect='腾云'))
        with self.assertRaises(ValueError):
            intent.apply(w,intent.parse('东方出现一群灰狼'))

    def test_size_and_colour_follow_the_record(self):
        import fauna
        def first_row(text):
            w=grown(2,.5)
            intent.apply(w,intent.parse(text))
            s=w.wildlife[0]
            still=type('Still',(),{'advance':lambda *a:0.})()
            return s,fauna.layout(w,np.array(s['xy'])/72.,.3,None,still,0.,0.,steps=w.steps)[0][fauna.appearance(s)][0][0]
        bear,bear_row=first_row('北方出现一群棕熊')
        wolf,wolf_row=first_row('南方出现一群雪狼')
        np.testing.assert_allclose(bear_row[4:7],bear['hue'],rtol=1e-5)
        np.testing.assert_allclose(wolf_row[4:7],fauna.tint('雪狼'),rtol=1e-5)
        self.assertGreater(bear_row[3],wolf_row[3]*1.4)

    def test_mythic_species_need_the_worlds_own_power(self):
        plain=world(1,'自然')
        self.assertFalse(ecology.allowed(plain,ecology.BY_NAME['麒麟']))
        self.assertTrue(ecology.allowed(plain,ecology.BY_NAME['灰狼']))
        xian=world(1,'仙侠')
        xian.energy=0.
        self.assertFalse(ecology.allowed(xian,ecology.BY_NAME['麒麟']))
        xian.energy=6.
        self.assertTrue(ecology.allowed(xian,ecology.BY_NAME['麒麟']))
        self.assertFalse(ecology.allowed(xian,ecology.BY_NAME['独角兽']))
        magic=world(1,'玄幻',power=0)
        self.assertFalse(ecology.allowed(magic,ecology.BY_NAME['独角兽']))
        magic.laws=dict(magic.laws,power=100)
        self.assertTrue(ecology.allowed(magic,ecology.BY_NAME['独角兽']))


class Rounds(unittest.TestCase):
    def test_the_same_world_holds_the_same_species(self):
        def run():
            w=grown(31,.5,mode='仙侠')
            w.energy=60
            for _ in range(160):
                w.step()
                w.energy=max(w.energy,60)
            return ([(s['name'],s['count'],tuple(s['xy'])) for s in w.wildlife],
                    [(k['name'],k['area']) for k in w.flora_kinds],w.flora.copy(),w.snapshot())
        a,b=run(),run()
        self.assertEqual(a[0],b[0])
        self.assertEqual(a[1],b[1])
        np.testing.assert_array_equal(a[2],b[2])
        text,arrays=a[3]
        self.assertEqual(sorted(arrays),sorted(World.arrays+('bed','flora','citizens','kin_year','kin_parent','kin_end')))
        np.testing.assert_array_equal(arrays['citizens'],b[3][1]['citizens'])
        meta=json.loads(text)
        self.assertFalse([k for k in meta if k.startswith('_') or k=='flora'])
        self.assertGreater(meta['flora_version'],0)
        self.assertTrue(3<=len([k for k in meta['flora_kinds'] if k['area']])<=ecology.MAX_PLANTS)

    def test_plants_follow_the_climate_and_spread_no_faster_than_a_round_allows(self):
        w=grown(24,.5,.45)
        for _ in range(ecology.EVERY):
            w.step()
        kinds=ecology.living(w)
        self.assertTrue(3<=len(kinds)<=ecology.FIRST,[k['name'] for k in kinds])
        for k in kinds:
            self.assertGreaterEqual(k['area'],25)
            self.assertEqual(k['area'],int((w.flora==w.flora_kinds.index(k)+1).sum()))
        names={k['name'] for k in kinds}
        self.assertTrue(names&{'杨树','栎树','桦树','针茅草'},names)
        self.assertFalse([n for n in names if ecology.BY_NAME[n]['origin']=='神话'])
        self.assertTrue(any('草木初分 · ' in line for _,line in w.log))
        before=w.flora.copy()
        for _ in range(ecology.EVERY):
            w.step()
        for code in range(1,len(w.flora_kinds)+1):
            new=(w.flora==code)&(before!=code)
            old=before==code
            if not new.any() or not old.any():
                continue
            ys,xs=np.nonzero(old)
            near=np.zeros(w.height.shape,bool)
            near[max(0,ys.min()-ecology.SPREAD):ys.max()+ecology.SPREAD+1,max(0,xs.min()-ecology.SPREAD):xs.max()+ecology.SPREAD+1]=True
            self.assertFalse((new&~near).any(),w.flora_kinds[code-1]['name'])
        self.assertLessEqual(len(ecology.living(w)),ecology.MAX_PLANTS)

    def test_a_dry_world_grows_dry_plants_and_a_cold_one_conifers(self):
        dry=grown(40,.35,.15,heat=24,rain=35)
        ecology.cycle(dry)
        dry_names={k['name'] for k in ecology.living(dry)}
        cold=grown(40,.55,.4,heat=-4)
        ecology.cycle(cold)
        cold_names={k['name'] for k in ecology.living(cold)}
        self.assertTrue(dry_names&{'针茅草','荒漠灌木','胡杨'},dry_names)
        self.assertTrue(cold_names&{'冷杉','云杉','落叶松'},cold_names)
        self.assertFalse(dry_names&{'冷杉','云杉','芦苇'},dry_names)
        self.assertFalse(cold_names&{'蒲葵','樟树','毛竹'},cold_names)
        self.assertIn(1,{ecology.LOOKS[k['look']] for k in ecology.living(cold)})
        tone=ecology.flora_tone(cold)
        self.assertEqual(tone.shape,cold.height.shape+(4,))
        self.assertGreater(float(tone[...,3].max()),0.)

    def test_a_plant_kind_lost_from_the_world_waits_before_it_returns(self):
        w=grown(18,.5,.45)
        for _ in range(ecology.EVERY):
            w.step()
        victim=w.flora_kinds[0]
        w.flora[w.flora==1]=0
        for _ in range(ecology.EVERY):
            w.step()
        self.assertEqual((victim['area'],victim['faint']),(0,1))
        self.assertNotIn('gone',victim)
        for _ in range(ecology.FAINT-1):
            self.assertEqual(ecology.plant_status(w,victim),'已绝迹')
            for _ in range(ecology.EVERY):
                w.step()
        self.assertEqual((victim['area'],victim['gone']),(0,w.steps))
        self.assertTrue(any(e['id'].startswith('flora-gone-') and e['title']==victim['name']+'绝迹' for e in w.events))
        self.assertEqual(ecology.plant_status(w,victim),'已绝迹')
        self.assertEqual(int((w.flora==1).sum()),0)
        for _ in range(ecology.EVERY):
            w.step()
        self.assertNotIn(victim['name'],{k['name'] for k in ecology.living(w)})

    def test_a_plant_kind_presses_back_against_a_changing_climate_but_not_a_steady_one(self):
        def oak_forest(heat):
            w=grown(28,.5,.45)
            w.flora=np.zeros(w.height.shape,np.uint8)
            oak=ecology.plant_record(w,ecology.BY_NAME['栎树'])
            w.flora_kinds=[oak]
            c=ecology.climate(w)
            c['temp'][:]=heat
            band=(c['land']<.06)&~c['water']
            w.flora[band]=1
            oak['area']=int(band.sum())
            return w,oak,c
        w,oak,c=oak_forest(9.)
        start=oak['area']
        self.assertGreater(start,5000)
        for _ in range(16):
            c['temp']+=.5
            ecology.flora_round(w,c)
        self.assertIn('耐热',ecology.markers(oak))
        self.assertIn('栎树·耐热',ecology.called(oak))
        self.assertGreater(oak['area'],start*.2)
        steady,calm,c2=oak_forest(9.)
        for _ in range(16):
            ecology.flora_round(w,c2)
        self.assertEqual(ecology.markers(calm),[])

    def test_a_save_without_plants_gets_them_and_a_save_with_them_keeps_them(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'world.npz'
            w=grown(7,.5,mode='仙侠')
            w.wildlife=[dict(name='玄鹿',count=12,kind='种群',form='鹿',habitat='林栖',region='全境',
                             xy=[3,-4],born=0,stock=12.,origin='baseline')]
            from save_fixtures import save_legacy
            save_legacy(w,path)
            with np.load(path,allow_pickle=False) as data:
                self.assertNotIn('flora',data)
            first=World.load(path)
            self.assertEqual(first.flora.shape,first.height.shape)
            # Such a world's woods are read the moment it is opened, alike every time.
            self.assertTrue(ecology.living(first))
            self.assertTrue(any('草木初分 · ' in line for _,line in first.log))
            again=World.load(path)
            np.testing.assert_array_equal(again.flora,first.flora)
            self.assertEqual([k['name'] for k in again.flora_kinds],[k['name'] for k in first.flora_kinds])
            deer=first.wildlife[0]
            self.assertEqual((deer['name'],deer['count'],deer['leader'] is not None),('玄鹿',12,True))
            self.assertEqual(deer['scale'],ecology.BY_NAME['玄鹿']['scale'])
            self.assertEqual(deer['niche'],ecology.home_of(ecology.BY_NAME['玄鹿']['niche']))
            for _ in range(ecology.EVERY):
                first.step()
            self.assertTrue(ecology.living(first))
            first.save(path)
            second=World.load(path)
            np.testing.assert_array_equal(second.flora,first.flora)
            self.assertEqual([k['name'] for k in second.flora_kinds],[k['name'] for k in first.flora_kinds])
            self.assertEqual(second.wildlife,first.wildlife)
            self.assertEqual(second.flora_version,first.flora_version)
            # A map that does not match its kinds is not trusted.
            with np.load(path,allow_pickle=False) as data:
                meta=json.loads(str(data['meta']))
                arrays={k:data[k] for k in data.files if k!='meta'}
            arrays['flora']=np.full_like(arrays['flora'],200)
            np.savez(path,meta=json.dumps(meta),**arrays)
            # Such a world is read afresh, as one saved before plants had kinds.
            third=World.load(path)
            self.assertEqual(int((third.flora>len(third.flora_kinds)).sum()),0)
            self.assertTrue(ecology.living(third))
            self.assertTrue(all(k['name'] in ecology.BY_NAME for k in third.flora_kinds))

    def test_expansion_keeps_the_plant_map_the_size_of_the_world(self):
        w=grown(19,.5)
        for _ in range(ecology.EVERY):
            w.step()
        self.assertEqual(w.flora.shape,(w.size,w.size))
        ecology.aura(w)
        before=w.flora.copy()
        w.expand()
        self.assertEqual(w.flora.shape,(w.size,w.size))
        np.testing.assert_array_equal(w.flora[TILE:-TILE,TILE:-TILE],before)
        self.assertEqual(int(w.flora[:TILE].max()),0)
        self.assertEqual(int(w.flora[:, -TILE:].max()),0)
        self.assertIsNone(w._aura)
        self.assertIsNone(w._climate)
        for _ in range(3):
            w.step()
        self.assertTrue(all(k['area']>0 for k in ecology.living(w)))
        self.assertEqual(ecology.living(w)[0]['area'],int((w.flora==1).sum()))

    def test_what_lives_works_on_the_ground_about_it(self):
        from unittest.mock import patch
        def run(effect,people=False):
            w=grown(11,.5)
            w.viable=FARMS
            sp=dict(ecology.BY_NAME['貔貅'],effect=[effect] if effect else [])
            s=seat(w,sp,count=100)
            w.wildlife=[s]
            if people:
                w.people[s['xy'][1]+w.size//2,s['xy'][0]+w.size//2]=.3
            ecology.aura(w)
            start=w.field()
            # Nothing else may settle, take root, branch or wander off here:
            # one herd, one gift, each run measured on the same ground.
            with patch.object(ecology,'arrive',lambda world:None),patch.object(ecology,'flora_round',lambda *a:None),\
                 patch.object(ecology,'first_growth',lambda *a:None),patch.object(ecology,'split',lambda *a:0),\
                 patch.object(ecology,'migrate',lambda *a:None),patch.object(intent,'advance_fauna',lambda world:None):
                for _ in range(60):
                    w.step()
            return w,s,start
        def near(w,field,s,axis=None):
            i,j=s['xy'][1]+w.size//2,s['xy'][0]+w.size//2
            patch=field[i-5:i+6,j-5:j+6]
            return float(patch.mean() if axis is None else patch[...,axis].mean())
        plain,beast,base=run(None)
        self.assertIsNone(plain._aura)
        for effect,axis,least in (('润泽',1,.004),('播绿',2,.002)):
            w,s,start=run(effect)
            self.assertIsNotNone(w._aura)
            self.assertEqual(s['xy'],beast['xy'])
            gain=near(w,w.field(),s,axis)-near(w,start,s,axis)
            self.assertGreater(gain,near(plain,plain.field(),beast,axis)-near(plain,base,beast,axis)+least,effect)
        warm,hot,_=run('温养')
        cool,chill,_=run('寒息')
        gap=near(warm,ecology.climate(warm)['temp'],hot)-near(cool,ecology.climate(cool)['temp'],chill)
        self.assertGreater(gap,2.)
        self.assertAlmostEqual(near(plain,ecology.climate(plain)['temp'],beast)-near(cool,ecology.climate(cool)['temp'],chill),gap/2,delta=.5)
        self.assertGreater(run('聚灵')[0].energy,plain.energy+1.)
        self.assertGreater(run('启智',people=True)[0].knowledge,run(None,people=True)[0].knowledge+.5)

    def test_plant_functions_reach_the_ground_they_cover(self):
        def run(name):
            w=grown(26,.6,.6,mode='仙侠')
            w.flora=np.zeros(w.height.shape,np.uint8)
            k=ecology.plant_record(w,ecology.BY_NAME[name])
            w.flora[w.plants>.12]=1
            k['area']=int((w.flora==1).sum())
            w.flora_kinds=[k]
            ecology.aura(w)
            return w
        self.assertGreater(float(run('毛竹')._aura['hold'].max()),0.)
        folk=run('桃树')._aura['folk']
        self.assertGreater(float(folk.max()),0.)
        bare=grown(26,.6,.6,mode='仙侠')
        ecology.aura(bare)
        self.assertIsNone(bare._aura)
        herb=run('灵芝')
        ecology.aura(herb)
        self.assertIsNone(herb._aura)


class Pace(unittest.TestCase):
    def test_an_ecology_round_costs_little_against_a_step(self):
        w=grown(55,.5,mode='仙侠',rings=4)
        w.energy=60
        for _ in range(60):
            w.step()
            w.energy=max(w.energy,60)
        plain=[]
        for _ in range(40):
            t=time.perf_counter()
            w.step()
            plain.append(time.perf_counter()-t)
            w.energy=max(w.energy,60)
        rounds=[]
        for _ in range(4):
            while w.steps%ecology.EVERY:
                w.step()
            t=time.perf_counter()
            w.step()
            rounds.append(time.perf_counter()-t)
        step=float(np.median(plain))
        self.assertLess(step,.25)
        self.assertLess(float(np.median(rounds)),step*4+.25)


if __name__=='__main__':
    unittest.main()
