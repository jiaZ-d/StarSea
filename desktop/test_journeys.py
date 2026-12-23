"""Checks for unscripted trade, marches, conflict and multi-generation steps."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import civic
import economy
import expedition_view
import journeys
import residents as r
from game import Session
from simulation import World
from test_civic import pair
from test_council import village


def market():
    w=pair()
    a,b=w.civic['towns']
    w.civic['ties']={}
    a.update(food=0.,ore=200.,fuel=0.,hunger=0.)
    b.update(food=600.,ore=0.,fuel=300.,hunger=0.)
    return w,[(a['id'],b['id'])]


def mobilized(w,edge):
    import skirmish
    x,y=edge[0]
    w.civic['ties']={f'{x}-{y}':dict(pair=[x,y],war=skirmish.HOURS,truce=0,tension=0,goods=0.,state='行军')}
    civic.diplomacy(w,edge)


def stock(w):
    return np.array([[t[k] for k in economy.STOCKS] for t in w.civic['towns']])


class Journeys(unittest.TestCase):
    def test_no_early_delivery_and_replay(self):
        w,edge=market()
        original=stock(w)
        civic.diplomacy(w,edge)
        trip,=journeys.active(w)
        self.assertEqual(trip['kind'],'商队')
        cargo=np.array(trip['cargo'])
        self.assertTrue((cargo.sum(axis=1)>0).all())
        np.testing.assert_allclose(stock(w)+cargo,original)
        self.assertIn('商队启程',w.civic['first'])
        civic.diplomacy(w,edge)
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/'mid.npz'
            w.save(p)
            replay=World.load(p)
        for _ in range(trip['duration']-1):
            np.testing.assert_allclose(stock(w)+cargo,original)
            for world in (w,replay):civic.diplomacy(world,edge)
            self.assertEqual(w.civic,replay.civic)
        self.assertFalse(journeys.active(w))
        np.testing.assert_allclose(stock(w),original-cargo+cargo[::-1])
        self.assertEqual(sum(e['id']=='civic-互市' for e in w.events),1)

    def test_refund_only_once(self):
        w,edge=market()
        original=stock(w)
        civic.diplomacy(w,edge)
        self.assertTrue(journeys.active(w))
        w.height[:,w.size//2]=-.2
        w.terrain_changed()
        for _ in range(2):
            civic.diplomacy(w,edge)
            self.assertFalse(journeys.active(w))
            np.testing.assert_allclose(stock(w),original)

    def test_detour_and_barrier(self):
        w=pair()
        n=w.size//2
        dry=journeys.ground(w)
        dry[n-1:n+2,n]=False
        path=journeys.route(w,[-4,0],[4,0],dry)
        self.assertGreater(len(path),9)
        self.assertTrue(journeys.possible(w,dict(path=path),dry))
        dry[:,n]=False
        self.assertFalse(journeys.route(w,[-4,0],[4,0],dry))

    def test_invalid_route_rejected(self):
        w,edge=market()
        civic.diplomacy(w,edge)
        trip,=journeys.active(w)
        trip['path'].pop(1)
        with self.assertRaises(ValueError):journeys.validate(w)

    def test_watch_and_pause(self):
        w,edge=market()
        civic.diplomacy(w,edge)
        trip,=journeys.active(w)
        with TemporaryDirectory() as tmp:
            w.save(Path(tmp)/'world.npz')
            g=Session(tmp)
            g.watch='商队'
            g.speed=20
            g.advance(.2)
            self.assertTrue(g.paused)
            self.assertEqual(g.encounter,trip['id'])
            self.assertEqual(g.world.steps,w.steps)
            g.advance(.2)
            self.assertEqual(g.world.steps,w.steps)
            self.assertEqual(g.phase,0)

    def test_no_double_mobilization_and_no_instant_reinforcements(self):
        w,edge=market()
        a,b=w.civic['towns']
        booked=np.zeros(len(w._citizens),bool)
        first=journeys.mobilize(w,a,b,booked)
        self.assertIsNotNone(first)
        self.assertIsNone(journeys.mobilize(w,a,b,booked))
        booked.fill(False)
        self.assertEqual([len(v) for v in journeys.mobilize(w,a,b,booked,[1,2])],[1,2])

    def test_contact_and_casualties(self):
        w,edge=market()
        mobilized(w,edge)
        trip,=journeys.active(w)
        self.assertEqual(trip['kind'],'军队')
        initial=expedition_view.focus(trip,0.)
        original=trip['forces'][:]
        w._citizens[:,r.JOB]=6
        for _ in range(trip['duration']):
            self.assertFalse(w.civic['casualties'])
            civic.diplomacy(w,edge)
        self.assertIn('两军交锋',w.civic['first'])
        self.assertEqual(original,trip['forces'])
        self.assertEqual(trip['casualties'],[0,0])
        for _ in range(6):
            journeys.tick(w,civic.note)
            if sum(trip['casualties'])>=2:break
        self.assertEqual(trip['forces'],[n-k-f for n,k,f in zip(original,trip['casualties'],trip['routed'])])
        self.assertFalse(np.allclose(initial,expedition_view.focus(trip,0.)))
        ids=set(map(int,w.civic['casualties']))
        self.assertEqual(len(ids),sum(trip['casualties']))
        self.assertGreaterEqual(len(ids),2)
        self.assertTrue(ids.issubset(set(w._citizens[:,r.ID])))
        w.year+=1
        r.reconcile(w,np.zeros_like(w.height,dtype=int),1)
        self.assertFalse(ids.intersection(w._citizens[:,r.ID]))
        self.assertTrue(ids.issubset({uid for uid,_,_,why in w.civic['departed'] if why=='战殁'}))

    def test_long_period_includes_transient_lives(self):
        w=village(World(12))
        old=len(w._citizens)
        d=w.civic
        births,deaths=d['total_births'],d['total_deaths']
        w.year+=6000
        r.reconcile(w,np.zeros_like(w.height,dtype=int),6000)
        self.assertGreater(d['births'],old*10)
        self.assertEqual(old+d['total_births']-births,w.population+d['total_deaths']-deaths)
        self.assertEqual(w.population,len(w._citizens))
        self.assertEqual(len(d['lineage']),96)
        self.assertTrue(all(0<parent<child for _,child,parent in d['lineage']))
        self.assertTrue(all(age<94 for _,_,age,_ in d['departed']))

    def test_isolated_last_resident_dies_without_replacement(self):
        w=World(17)
        w.year=100
        n=w.size//2
        w.height.fill(.1)
        w.people[n,n]=1/6
        regions=np.zeros_like(w.height,dtype=int)
        r.reconcile(w,regions,0,True)
        self.assertEqual(len(w._citizens),1)
        w.year+=100
        r.reconcile(w,regions,100)
        self.assertEqual(w.population,0)
        self.assertEqual(w.civic['total_deaths'],1)
        self.assertEqual(w.civic['total_births'],0)

    def test_no_birth_across_water(self):
        w=World(17)
        w.year=100
        n=w.size//2
        w.height.fill(.1)
        w.height[:,n]=-.2
        w.people[n,n-1]=1/6
        regions=np.zeros_like(w.height,dtype=int)
        r.reconcile(w,regions,0,True)
        w._citizens[0,r.BORN]=75
        w.people[n,n+1]=1/6
        w.year+=10
        r.reconcile(w,regions,10)
        self.assertEqual(w.population,1)
        self.assertEqual(w.civic['total_births'],0)
