from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import firmament as f
import palace
from simulation import DEFAULT,World
from game import Session


class Firmament(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=TemporaryDirectory()
        cls.path=Path(cls.temp.name)/'court.npz'
        w=World(42,dict(DEFAULT,mode='仙侠'))
        for _ in range(650):
            w.step()
            if f.active(w):break
        w.save(cls.path)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_sky_and_phases(self):
        self.assertGreater(f.sky(.5)[0][2],.8)
        self.assertGreater(f.sky(.25)[0][0],.9)
        self.assertLess(f.sky(.75)[0][0],-.9)
        self.assertLess(f.sky(15)[0][2],0)
        self.assertGreater(f.sky(15)[1][2],.8)
        self.assertIn('满月',f.clock(15))
        self.assertIn('朔月',f.clock(0))
        for t in np.arange(0,30,.17):
            sun,moon,light,b=f.sky(t)
            self.assertGreater(light[2],0)
            self.assertTrue(0<=b<=1)
            for a in (sun,moon,light):self.assertAlmostEqual(np.linalg.norm(a),1)

    def test_pause_and_save(self):
        with TemporaryDirectory() as root:
            g=Session(root)
            g.advance(.2)
            t=g.world.sky_days
            self.assertGreater(t,f.START)
            g.paused=True
            g.advance(.25)
            g.save()
            self.assertEqual(Session(root).world.sky_days,t)
            self.assertFalse(g.world.dao['sects'])
            with self.assertRaises(ValueError):g.set_path(0,'结阵护法')

    def test_first_island(self):
        w=World.load(self.path)
        self.assertTrue(f.active(w))
        self.assertNotIn('court',w.dao)
        a,=w.dao['islands']
        self.assertEqual(a['owner'],next(e['actor'] for e in w.events if e['id']==a['event']))
        self.assertLess(w.steps,460)
        w.expand()
        self.assertEqual(a,f.site(w,-a['soul']))
        w.laws['power']=0
        self.assertFalse(f.active(w))
        w.laws['power']=100
        w.people[:]=0
        for _ in range(13):w.step()
        self.assertFalse(w.dao['sects'])
        self.assertTrue(f.active(w))

    def test_policies_and_rewind(self):
        with TemporaryDirectory() as root:
            w=World.load(self.path)
            a=w.dao['islands'][0]
            a['years']=a['span']-1
            w.save(Path(root)/'world.npz')
            g=Session(root)
            node=g.capture('仙陨前')
            g.set_path(0,'避世静修')
            g.paused=False
            g.step()
            self.assertEqual(g.world.area_km2,w.area_km2+10000)
            self.assertFalse(g.world.dao['islands'])
            self.assertEqual(g.world.dao['wheel'][0]['soul'],a['soul'])
            g.rewind(node['key'])
            self.assertTrue(g.paused)
            self.assertEqual(g.world.dao,w.dao)
            self.assertEqual(g.world.area_km2,w.area_km2)
            g.paused=False
            g.step()
            restored=Path(root)/'merged.npz'
            g.world.save(restored)
            after=World.load(restored)
            self.assertEqual(after.fringe,g.world.fringe)
            after.step()
            self.assertEqual(after.area_km2,w.area_km2+10000)
            self.assertEqual(sum(e['id'].startswith('dao-merge-') for e in after.events),1)

    def test_lives_and_duels(self):
        w=World.load(self.path)
        for _ in range(132):w.step()
        for key in ('dao-contest-','dao-death-','dao-failed-','dao-rebirth-'):
            self.assertTrue(any(e['id'].startswith(key) for e in w.events),key)
        for e in w.events:
            if e['id'].startswith('dao-rebirth-'):
                death=next(x for x in w.events if x.get('soul')==e['soul'] and
                            x.get('life')==e['life']-1 and x['id'].startswith('dao-death-'))
                self.assertGreaterEqual(e['year']-death['year'],36)
                self.assertNotEqual(death['actor'],e['actor'])

    def test_immediate_save_after_return_keeps_ecology_and_households(self):
        with TemporaryDirectory() as folder:
            w=World.load(self.path)
            w.dao['islands'][0]['years']=w.dao['islands'][0]['span']-1
            w.step()
            self.assertTrue(w.fringe)
            path=Path(folder)/'annexed.npz'
            w.save(path)
            copy=World.load(path)
            for _ in range(4):
                w.step()
                copy.step()
                np.testing.assert_array_equal(w.field(),copy.field())
                np.testing.assert_array_equal(w._citizens,copy._citizens)
                self.assertEqual(w.civic,copy.civic)

    def test_local_attachment(self):
        import territory
        w=World.load(self.path)
        old=w.height.copy()
        before=territory.tiles(w)
        a=w.dao['islands'][0]
        old_area=w.area_km2
        f.return_islands(w,a['span'])
        self.assertEqual(len(territory.tiles(w)-before),1)
        self.assertTrue(before<territory.tiles(w))
        np.testing.assert_array_equal(old,w.height[24:-24,24:-24])
        self.assertEqual(w.area_km2-old_area,10000)
        x,y=w.events[-1]['xy']
        self.assertTrue(territory.contains(w,x/72,y/72))
        self.assertFalse(territory.contains(w,-x/72,-y/72))
        for vs,idx in territory.boundary(w):
            self.assertTrue(idx.flags.c_contiguous)
            self.assertLess(idx.max(),len(vs))
        active=~w._void
        before=w.height[active].copy()
        w.expand()
        self.assertFalse(w.fringe)
        np.testing.assert_array_equal(w.height[active],before)

    def test_no_power_no_court(self):
        w=World.load(self.path)
        w.dao=f.initial()
        w.laws['power']=0
        for _ in range(50):f.step(w,10)
        self.assertEqual(w.dao,f.initial())

    def test_geometry(self):
        for key in [(True,2,0),(False,0,0),(False,2,2)]:
            verts=palace.architecture(*key)
            self.assertEqual(len(verts)%3,0)
            self.assertTrue(np.isfinite(verts).all())
            self.assertLess(abs(verts[:,:3]).max(),.4)
