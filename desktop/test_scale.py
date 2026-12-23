"""Sub-year timing, historical identity and portable branch integrity."""
from tempfile import TemporaryDirectory
from pathlib import Path
import json
import unittest
import numpy as np
import civic, economy, journeys, rules, residents as r, skirmish
from game import Session
from simulation import World
from test_journeys import market,mobilized
from test_council import village


def battle():
    w,edge=market()
    mobilized(w,edge)
    return w


class Scale(unittest.TestCase):
    def test_map_edges(self):
        w=World(1)
        w.height.fill(.1)
        m=w.size//2
        for x in (-m,m,0):
            for y in (-m,m,0):
                sl,mask=rules.area(w,[x,y])
                self.assertEqual(mask.shape,w.height[sl].shape)
                self.assertTrue(mask.any())

    def test_full_birth_register_and_branch(self):
        with TemporaryDirectory() as d:
            g=Session(d)
            w=village(g.world)
            w.year+=6000
            r.reconcile(w,np.zeros_like(w.height,dtype=int),6000)
            a=w._kin
            self.assertEqual(len(a.years),w.civic['total_births'])
            self.assertGreater(len(a.years),960)
            first=a.get(a.first)
            self.assertEqual(first[-1],'寿终')
            self.assertNotIn(first[1],[x[1] for x in w.civic['lineage']])
            chain=list(a.ancestors(w.civic['next_person']-1))
            self.assertGreater(len(chain),2)
            self.assertTrue(all(x[0]-y[0]>=18 for x,y in zip(chain,chain[1:])))
            key=g.capture('分叉')['key']
            w.year+=90
            r.reconcile(w,np.zeros_like(w.height,dtype=int),90)
            g.rewind(key)
            self.assertEqual(first,g.world._kin.get(a.first))
            self.assertLess(len(g.world._kin.years),len(a.years))
            self.assertEqual(list(g.world._kin.ancestors(chain[0][1])),chain)

    def test_one_hour_and_fractional_save(self):
        with TemporaryDirectory() as d:
            w,edges=market()
            civic.diplomacy(w,edges)
            trip,=journeys.active(w)
            w.save(Path(d)/'world.npz')
            g=Session(d)
            g.advance(.125)
            self.assertEqual(g.travel_phase,.5)
            self.assertEqual(journeys.active(g.world)[0]['tick'],1)
            g.save()
            g=Session(d)
            self.assertEqual(g.travel_phase,.5)
            g.travel_hour(True)
            self.assertTrue(g.paused)
            self.assertEqual(journeys.active(g.world)[0]['tick'],2)
            g.advance(10)
            self.assertEqual(journeys.active(g.world)[0]['tick'],2)
            for _ in range(trip['duration']-2):g.travel_hour(True)
            self.assertFalse(journeys.active(g.world))
            self.assertEqual(g.world.year,w.year)
            self.assertEqual(g.world.steps,w.steps)

    def test_roster_and_deterministic_fighting(self):
        w=battle()
        trip,=journeys.active(w)
        original=[{p[0] for p in side} for side in trip['ranks']]
        journeys.tick(w,civic.note,True)
        self.assertEqual(trip['tick'],trip['duration'])
        self.assertFalse(w.civic['casualties'])
        journeys.tick(w,civic.note)
        self.assertTrue(any(p[skirmish.TARGET] in original[1] for p in trip['ranks'][0]))
        with TemporaryDirectory() as d:
            path=Path(d)/'battle.npz'
            w.save(path)
            copy=World.load(path)
        journeys.finish(w,civic.note)
        while journeys.active(copy):journeys.tick(copy,civic.note)
        self.assertEqual(w.civic,copy.civic)
        for i,side in enumerate(trip['ranks']):
            self.assertTrue({p[0] for p in side}<=original[i])
            self.assertEqual(len(original[i]),len(side)+trip['casualties'][i]+trip['routed'][i])
        w.step()
        copy.step()
        np.testing.assert_array_equal(w._citizens,copy._citizens)

    def test_duplicate_deployment_in_save(self):
        w=battle()
        trip,=journeys.active(w)
        side=trip['ranks'][0]
        side[1][0]=side[0][0]
        with self.assertRaises(ValueError):journeys.validate(w)

    def test_legacy_army_and_registry(self):
        w=battle()
        t,=journeys.active(w)
        for k in ('ranks','round','routed'):del t[k]
        t.update(tick=1,duration=2)
        raw,arrays=w.snapshot()
        meta=json.loads(raw)
        meta['rules_version']=3
        del meta['civic']['hour_fraction']
        arrays={k:v for k,v in arrays.items() if not k.startswith('kin_')}
        with TemporaryDirectory() as d:
            p=Path(d)/'v25.npz'
            World.write((json.dumps(meta),arrays),p)
            old=World.load(p)
            trip,=journeys.active(old)
            self.assertEqual(trip['tick'],trip['duration']//2)
            self.assertEqual(trip['forces'],list(map(len,trip['ranks'])))
            self.assertEqual(len(old._kin.years),len(old.civic['lineage']))
            old.save(p)
            self.assertEqual(old.civic,World.load(p).civic)

    def test_seasonal_hunger_not_erased_by_late_harvest(self):
        w,edges=market()
        t=w.civic['towns'][0]
        idx=np.flatnonzero(w._citizens[:,r.TOWN]==t['id'])
        t.update(food=0.,ore=0.,fuel=10.,output=[float(len(idx)),0.,0.])
        economy.consume(w,t,idx,1,True)
        self.assertLess(t['seasons'][0][0],1)
        self.assertGreater(t['food'],0.)
        self.assertGreater(t['hunger'],0.)
        self.assertAlmostEqual(t['food']+t['used'][0],len(idx))

    def test_fast_and_visible_clock_match(self):
        w=battle()
        with TemporaryDirectory() as d:
            w.save(Path(d)/'world.npz')
            g=Session(d)
            g.speed=20
            for _ in range(1000):
                if not journeys.active(g.world):break
                g.advance(.005)
            self.assertFalse(journeys.active(g.world))
            self.assertEqual(g.world.year,w.year)
            self.assertTrue(any('civic-两军交锋' in n['events'] for n in g.world.nodes))
            w.step()
            g.step()
            self.assertEqual(w.civic,g.world.civic)
            np.testing.assert_array_equal(w._citizens,g.world._citizens)
