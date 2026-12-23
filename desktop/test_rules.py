"""Cross-system invariants collected from player reports."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import numpy as np

import advisor
import chronicle
import council
import creation
import intent
import landform
import planning
import rules
import territory
from game import Session, ModelProfile
from simulation import World, FARMS, WOODS, DEFAULT
from test_council import village


def attach(w,x,y):
    return territory.attach(w,dict(direction=(x,y),style=1))


class RuleTests(unittest.TestCase):
    def test_disconnected_people_and_remote_outpost(self):
        w=World(1)
        w.viable=FARMS
        w.knowledge=60
        w.height[:]=.05
        n=w.size//2
        w.height[:,n]=-.16
        w.people[n,n-1]=w.people[n,n+1]=1
        self.assertEqual(w.population,12)
        chronicle.observe(w,WOODS,FARMS)
        self.assertEqual(w.age,4)
        self.assertNotIn('tribe',[e['id'] for e in w.events])
        w.people[n+10:n+13,n+10]=.8
        chronicle.observe(w,WOODS,FARMS)
        self.assertEqual(w.age,6)
        for key in ('city','tribe'):
            e,=[e for e in w.events if e['id']==key]
            self.assertEqual(e['xy'],[10,10])

    def test_frozen_pass_blocks_traffic(self):
        w=village(World(8))
        n=w.size//2
        w.people[:]=0
        w.people[n,n+2]=.6
        self.assertTrue(rules.nearby(w,(0,0)))
        w.regional=np.zeros((*w.height.shape,4),'f')
        w.regional[:,n+1,0]=1
        self.assertFalse(rules.nearby(w,(0,0)))

    def test_missing_terrain_is_neither_land_nor_ocean(self):
        w=World(4)
        attach(w,1,0)
        self.assertEqual(w.area_km2,370000)
        w.height[~w._void]=.12
        w.moist[~w._void]=.45
        self.assertFalse(intent.mask(w,'全境',w.size//2)[w._void].any())
        np.testing.assert_allclose(rules.neighbours(w,w.height)[~w._void],.12,atol=1e-6)
        for row in landform.summary(w).values():self.assertEqual(row,[.12,.45,0.,0.])
        with self.assertRaisesRegex(ValueError,'尚未生成'):
            creation.place(w,dict(xy=[-100,-100]))
        for _ in range(3):w.step()
        self.assertFalse(w.moist[w._void].any())
        w._masks['全境']=intent.mask(w,'全境',w.size//2)
        xy=attach(w,-1,0)
        self.assertFalse(w._masks)
        self.assertTrue(rules.exists(w,xy))
        w.expand()
        self.assertIsNone(w._void)
        self.assertEqual(w.area_km2,640000)

    def test_layout_can_change_with_same_ring_count(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            w=g.world
            attach(w,1,0)
            with patch('game.threading.Thread'):
                g.ask('plan')
            ring=w.rings
            attach(w,-1,0)
            self.assertEqual(ring,w.rings)
            g.answers.put((g.busy,({'focus':'拓土'},'旧建议'),None))
            self.assertIn('过期',g.result()[1])
            self.assertIsNone(g.busy)
            self.assertEqual(w.focus,'均衡')

    def test_paused_kernel_and_hostile_environment(self):
        w=World(12,dict(DEFAULT,heat=-20))
        w.paused=True
        w.step()
        self.assertEqual((w.steps,w.year,w.viable),(0,0,0))
        w.paused=False
        w.step()
        self.assertTrue(w.year>0 and w.viable==0)
        self.assertIn('适生度',rules.facts(w)['适生限制'])

    def test_offline_forecast_and_authority(self):
        with TemporaryDirectory() as folder,patch.object(advisor,'request',side_effect=AssertionError) as call:
            g=Session(folder)
            w=village(g.world)
            config=dict(g.config,council_model=planning.ID)
            g.configure(config,'',False,council_auto=True)
            self.assertEqual(ModelProfile(g.settings).config['council_model'],planning.ID)
            xy=council.location(w)
            fields=w.field()
            knowledge=w.knowledge
            forecast=planning.compare(w,xy,council.inspect(w,xy)['可选行动'])
            self.assertEqual(set(forecast),set(council.ACTIONS))
            self.assertTrue(all(x>0 for x,_ in forecast.values()))
            np.testing.assert_array_equal(w.field(),fields)
            self.assertEqual(w.knowledge,knowledge)
            w.moist[:]=.13
            g.ask('council',xy=xy)
            self.assertEqual(g.result()[1][1],'覆土保墒')
            self.assertFalse(w.project)
            g.paused=True
            g.ask('council',xy=xy,automatic=True)
            self.assertFalse(w.project)
            g.paused=False
            g.ask('council',xy=xy,automatic=True)
            self.assertEqual(w.project['action'],'覆土保墒')
            call.assert_not_called()

    def test_rule_version_and_legacy_roundtrip(self):
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'save.npz'
            w=World(4)
            attach(w,0,1)
            raw,data=w.snapshot()
            m=json.loads(raw)
            self.assertEqual(m.pop('rules_version'),rules.RULE_VERSION)
            World.write((json.dumps(m),data),path)
            old=World.load(path)
            w.step()
            old.step()
            np.testing.assert_array_equal(w.field(),old.field())
            m['rules_version']=999
            World.write((json.dumps(m),data),path)
            with self.assertRaisesRegex(ValueError,'版本不兼容'):World.load(path)
