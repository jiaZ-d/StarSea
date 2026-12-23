import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
import time
import numpy as np
import advisor
import council
from simulation import World,FARMS
from game import Session


def village(w):
    w.viable=w.year=FARMS
    w.height[:]=w.sea+.05
    w.moist[:]=.45
    w.plants[:]=.56
    w.micro[:]=.9
    n=w.size//2
    w.people[n-4:n+5,n-4:n+5]=.45
    w.step()
    return w


class LocalCouncil(unittest.TestCase):
    def test_restraint(self):
        w=World(12)
        self.assertIsNone(council.location(w))
        w=village(w)
        xy=council.location(w)
        self.assertEqual(3,len(council.inspect(w,xy)['可选行动']))
        w.moist[:]=.14
        self.assertEqual(['覆土保墒'],council.inspect(w,xy)['可选行动'])
        with self.assertRaises(ValueError):council.start(w,xy,'传授技艺')
        council.start(w,xy,'覆土保墒')
        w.laws['heat']=-20
        w.step()
        self.assertIsNone(w.project)
        self.assertIn('条件已改变',w.log[0][1])

    def test_project_cannot_cross_a_channel(self):
        w=village(World(12))
        n=w.size//2
        w.height[:,n+1]=w.sea-.02
        sl,mask=council.area(w,(0,0))
        self.assertTrue(mask[:,0:5].any())
        self.assertFalse(mask[:,6:].any())

    def test_bounded_effects(self):
        for action,field in zip(council.ACTIONS,['moist','plants','knowledge']):
            w,control=village(World(11)),village(World(11))
            xy=(0,0)
            council.start(w,xy,action)
            with self.assertRaises(ValueError):council.start(w,xy,action)
            # Compare the project's own footprint before citizens harvest.
            # Changed vegetation can also change where gatherers live.
            import civic
            before={}
            advance=civic.advance
            def observe(world,dt):
                before[id(world)]=world.plants.copy()
                advance(world,dt)
            with patch('civic.advance',side_effect=observe):
                w.step()
                control.step()
            a,b=getattr(w,field),getattr(control,field)
            if field=='plants':
                for world in (w,control):
                    cut=before[id(world)]-world.plants
                    self.assertTrue((cut>=0).all())
                    self.assertAlmostEqual(float(cut.sum()),.002*sum(t['output'][2] for t in world.civic['towns']),places=5)
                self.assertGreater(float(a.sum()),float(b.sum()))
                a,b=before[id(w)],before[id(control)]
            if field=='knowledge':
                self.assertGreater(a,b)
                self.assertLessEqual(a-b,.181)
            else:
                sl,mask=council.area(w,xy)
                diff=a-b
                self.assertGreater(diff.max(),0)
                self.assertTrue((diff>=0).all())
                self.assertEqual((diff>0).sum(),(diff[sl][mask]>0).sum())
            for _ in range(11):w.step()
            self.assertIsNone(w.project)

    def test_local_only_and_parse(self):
        with self.assertRaises(ValueError):
            advisor.request(dict(advisor.CONFIG,url='https://example.org/v1'),'','council',{})
        for bad in ('{"action":"造城","reason":"好"}','{"action":"封山育林","reason":"<a>"}',
                    '{"action":"覆土保墒","reason":"好","x":1}','{"action":"封山育林","reason":"好","reason":"坏"}'):
            with self.assertRaises(ValueError):advisor.parse(bad,'council')

    def test_compact_ballot(self):
        info=council.inspect(village(World(11)),(0,0))
        info['可选行动']=['覆土保墒']
        self.assertEqual(advisor.read_ballot('A',info)[0],{'action':'覆土保墒'})
        for invalid in ('a','B','A B','<b>A','A解释',None):
            with self.assertRaises(ValueError):advisor.read_ballot(invalid,info)
        self.assertNotIn('居民',str(advisor.ballot(info)))

    def test_order_persistence(self):
        with tempfile.TemporaryDirectory() as root:
            game=Session(root)
            w=village(game.world)
            old=game.capture('决策前')
            game.resolve_council((0,0),'封山育林')
            game.paused=True
            game.step()
            self.assertEqual(12,w.project['left'])
            game.paused=False
            game.step()
            game.save()
            restored=World.load(Path(root)/'world.npz')
            self.assertEqual(restored.project,w.project)
            self.assertEqual(11,restored.project['left'])
            game.resolve_council(None,None)
            self.assertIsNone(game.world.project)
            game.council_auto=True
            game.rewind(old['key'])
            self.assertIsNone(game.world.project)
            self.assertFalse(game.council_auto)

    def test_async_approval(self):
        with tempfile.TemporaryDirectory() as root:
            g=Session(root)
            w=village(g.world)
            xy=council.location(w)
            def wait():
                limit=time.monotonic()+2
                while g.answers.empty() and time.monotonic()<limit:time.sleep(.01)
                return g.result()
            with patch('advisor.request',return_value=({'action':'封山育林'},'建议育林')) as mock:
                g.ask('council','private','private',xy=xy)
                self.assertEqual('council',wait()[0])
                self.assertIsNone(w.project)
                self.assertNotIn('private',str(mock.call_args))
                self.assertNotIn('建议',mock.call_args.args[3])
                g.council_auto=True
                g.ask('council',automatic=True,xy=xy)
                g.paused=True
                self.assertEqual('notice',wait()[0])
                self.assertIsNone(w.project)
                g.paused=False
                w.steps=6
                g.step()
                self.assertEqual('notice',wait()[0])
                self.assertEqual(w.project['action'],'封山育林')
                g.resolve_council(None,None)
            with patch('advisor.request',side_effect=ValueError('超时')):
                g.ask('council',automatic=True,xy=xy)
                self.assertEqual('notice',wait()[0])
                self.assertFalse(g.council_auto)
                self.assertIsNone(w.project)

    def test_no_far_settlers(self):
        w=village(World(15))
        w.steps=30
        w.people[:]=0
        w.people[3,3]=.45
        w.step()
        self.assertEqual(w.people[6:,6:].max(),0)
        w.people[:]=0
        w.step()
        self.assertEqual(w.population,0)
        w.plants[:]=0
        w.micro[:]=.0002
        self.assertEqual(w.age,1)
