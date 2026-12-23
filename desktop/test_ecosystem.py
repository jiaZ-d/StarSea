"""Regressions at the boundaries between terrain, species, UI and history."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
import ecology
import fauna
import intent
import weather
from simulation import World, FARMS, UNIT


class EcosystemTests(unittest.TestCase):
    def setUp(self):
        self.w=w=World(42)
        self.k=w.size//2
        w.moist.fill(.52)
        w.height.fill(w.sea+.055)
        w.viable=FARMS
        w.plants.fill(.61)
        w.micro.fill(.82)
        w.steps=230
        w.laws['heat']=12

    def herd(self,name,x,y):
        return ecology.settle(self.w,ecology.BY_NAME[name],[x,y],'wild')[0]

    def test_coast_excludes_residents_and_land_plants(self):
        w,k=self.w,self.k
        w.height[:,:k]=-.18
        w.people[k,k-1]=.35
        w.people[k,k]=.25
        w.update_shore(w.height<=w.sea)
        self.assertAlmostEqual(float(w.people.sum()),.6,places=5)
        # Keep a supporting community on the dry bank. Three isolated people
        # need not sustain an entire lineage through five centuries.
        w.people[k-2:k+3,k+1:k+4]=.55
        for _ in range(5):
            w.step()
            water=w.height<=w.sea
            self.assertFalse(w.people[water].any())
            self.assertFalse(w.plants[water].any())
        self.assertTrue(w.people.any())

    def test_same_tick_frost_and_recovery_under_extreme_heat(self):
        w,k=self.w,self.k
        w.laws.update(heat=55,rain=250)
        intent.apply(w,intent.parse('南方千里冰封，人迹罕至'))
        for _ in range(8):w.step()
        self.assertEqual(w.zones['南方']['left'],0)
        at=weather.observe(w,[0,-55/UNIT],UNIT)
        self.assertLess(at.temperature,0.)
        self.assertEqual((at.rain,at.storm),(0.,0.))
        self.assertLess(ecology.climate(w)['temp'][k-55,k],0.)
        self.assertGreater(ecology.climate(w)['temp'][k+55,k],30.)
        intent.apply(w,intent.parse('南方解除冰封'))
        for _ in range(8):w.step()
        self.assertGreater(weather.observe(w,[0,-55/UNIT],UNIT).temperature,30.)

    def test_cold_herd_seeks_refuge_and_moves_in_stages(self):
        w,k=self.w,self.k
        w.plants.fill(.3)
        w.moist.fill(.4)
        s=self.herd('野马',0,-61)
        intent.apply(w,intent.parse('南方冰原'))
        for _ in range(8):intent.advance_regions(w)
        w._climate=None
        self.assertNotIn(fauna.schedule(w,0)[0],('嬉戏','觅食','休憩'))
        for _ in range(3):
            old=s['xy'][:]
            ecology.migrate(w,ecology.climate(w),s)
            self.assertLessEqual(sum(abs(a-b) for a,b in zip(old,s['xy'])),6)
            self.assertGreater(s['xy'][1],old[1])
            self.assertEqual(fauna.schedule(w,0)[0],'迁徙')
        with TemporaryDirectory() as folder:
            file=Path(folder)/'world.npz'
            w.save(file)
            copy=World.load(file)
            self.assertEqual(fauna.schedule(w,0),fauna.schedule(copy,0))
            self.assertEqual(copy.wildlife[0]['xy'],s['xy'])

    def test_thin_channel_blocks_ground_migration_and_splits(self):
        w,k=self.w,self.k
        s=self.herd('梅花鹿',-2,0)
        w.height[:,k]=-.09
        c=ecology.climate(w)
        c['temp'].fill(-38.)
        c['temp'][k-2:k+3,k+1:k+5]=8.
        ecology.migrate(w,c,s)
        self.assertEqual(s['xy'],[-2,0])
        c['temp'][k,k-2]=8.
        c['temp'][:,k+1:]=8.
        s.update(count=1300,stock=1300.)
        self.assertEqual(ecology.split(w,c,s,1),0)
        # Open a pass: the herd must go around the end of the channel.
        c['water'][k+4,k]=False
        c['temp'][k,k-2]=-38.
        for _ in range(6):
            ecology.migrate(w,c,s)
            self.assertFalse(c['water'][k+s['xy'][1],k+s['xy'][0]])
        self.assertGreater(s['xy'][0],0)

    def test_predation_needs_a_hunter_and_a_route(self):
        w,k=self.w,self.k
        wolf=self.herd('灰狼',-2,0)
        deer=self.herd('梅花鹿',2,0)
        self.assertEqual(fauna.schedule(w,0)[0],'追猎')
        self.assertEqual(fauna.schedule(w,1)[0],'警觉')
        wolf['effect']=[]
        self.assertNotEqual(fauna.schedule(w,0)[0],'追猎')
        wolf['effect']=['狩猎']
        w.height[:,k]=-.14
        w.terrain_changed()
        self.assertEqual(ecology.hunt(w,w.wildlife),{})
        self.assertNotEqual(fauna.schedule(w,0)[0],'追猎')
        self.assertNotEqual(fauna.schedule(w,1)[0],'警觉')
        self.assertEqual(ecology.hunt_field(w,w.height.shape)[k,k+2],1.)

    def test_no_teleport_to_distant_mainland(self):
        w,k=self.w,self.k
        s=self.herd('野马',0,0)
        before=s['stock']
        w.height[:,:k+40]=-.09
        intent.advance_fauna(w)
        self.assertEqual(s['xy'],[0,0])
        self.assertLess(s['stock'],before)

    def test_fantasy_rules_and_caps_apply_to_native_species(self):
        w=self.w
        w.laws.update(mode='仙侠',power=0)
        w.energy=70
        ecology.arrive(w)
        self.assertTrue(w.wildlife)
        self.assertFalse(any(ecology.BY_NAME[s['name']]['origin']=='神话' for s in w.wildlife))
        w.laws.update(power=100)
        w.steps+=23
        with patch.object(ecology,'MAX_HERDS',1):
            ecology.arrive(w)
        self.assertEqual(len(w.wildlife),1)

    def test_plant_markers_and_counts_remain_on_claimed_ground(self):
        w,k=self.w,self.k
        w.flora=np.ones_like(w.height,dtype='uint8')
        plant=ecology.plant_record(w,ecology.BY_NAME['桃树'])
        plant.update(area=w.flora.size,xy=[0,0])
        w.flora_kinds=[plant]
        w.height[k-3:k+4,k-3:k+4]=-.13
        w.terrain_changed()
        x,y=plant['xy']
        self.assertEqual(w.flora[k+y,k+x],1)
        self.assertEqual(plant['area'],np.count_nonzero(w.flora))
        self.assertFalse(w.flora[w.height<=w.sea].any())

    def test_gifts_and_herd_locations_survive_reload_between_ecology_rounds(self):
        w=self.w
        s=self.herd('梅花鹿',0,0)
        s['effect']=['寒息','润泽','播绿']
        w.step()
        self.assertIsNotNone(w._aura)
        with TemporaryDirectory() as folder:
            file=Path(folder)/'world.npz'
            w.save(file)
            copy=World.load(file)
        self.assertEqual(w.wildlife,copy.wildlife)
        self.assertIsNotNone(copy._aura)
        for field in ecology.AURAS:
            np.testing.assert_array_equal(w._aura[field],copy._aura[field])
        for _ in range(ecology.EVERY+1):
            w.step()
            copy.step()
        for field in World.arrays:
            np.testing.assert_array_equal(getattr(w,field),getattr(copy,field))
        self.assertEqual(w.wildlife,copy.wildlife)
