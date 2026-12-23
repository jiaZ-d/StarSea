"""World-system terrain, player region commands and living wildlife."""
import unittest
from tempfile import TemporaryDirectory
import numpy as np
import intent
from simulation import World, DEFAULT, MODES, base
from game import Session


def grown(seed,mode='自然',rings=4):
    w=World(seed,dict(DEFAULT,mode=mode))
    w.rings=rings
    w.generate()
    w.prefetch()
    return w


class Terrain(unittest.TestCase):
    def test_mode_terrain_is_pure_and_distinct(self):
        for mode in MODES:
            a,b=base(7,2,mode),base(7,2,mode)
            for key in a:
                np.testing.assert_array_equal(a[key],b[key])
        natural=base(7,2,'自然')['height']
        xianxia=base(7,2,'仙侠')['height']
        self.assertGreater(xianxia.std(),natural.std())
        self.assertGreater(xianxia.max(),natural.max())

    def test_mode_reshape_is_gradual_and_deterministic(self):
        def run():
            w=grown(23)
            start=w.height.copy()
            w.laws=dict(DEFAULT,mode='仙侠')
            w.reshape('仙侠')
            peaks=[]
            for _ in range(12):
                w.step()
                peaks.append(float(w.height.mean()))
            return start,w,peaks
        start,a,pa=run()
        _,b,pb=run()
        np.testing.assert_array_equal(a.height,b.height)
        self.assertLess(pa[0],pa[-1])
        self.assertGreater(pa[-1],float(start.mean()))


class Commands(unittest.TestCase):
    def test_parse_separates_regions_from_laws(self):
        plan=intent.parse('北境化为冰原，人迹罕至')
        self.assertEqual((plan['region'],plan['biome'],plan['density']),('北方','冰原','人迹罕至'))
        self.assertIsNone(intent.parse('仙侠，灵气 160%'))
        self.assertIsNone(intent.parse('下雨'))

    def test_region_eases_in_and_splits_north_south(self):
        w=grown(3)
        plan=intent.parse('北境化为冰原，人迹罕至')
        intent.apply(w,plan)
        self.assertIn('北方',w.zones)
        self.assertIsNone(w.regional)
        for _ in range(8):
            w.step()
        self.assertIsNotNone(w.regional)
        half=w.size//2
        self.assertGreater(float(w.regional[half:,:,0].mean()),.5)
        self.assertLess(float(w.regional[:half//2,:,0].mean()),.05)

    def test_wildlife_arrives(self):
        w=grown(5)
        intent.apply(w,intent.parse('北方出现一群霜角鹿'))
        self.assertEqual(w.wildlife[0]['name'],'霜角鹿')
        self.assertEqual(w.wildlife[0]['form'],'鹿')
        for _ in range(40):
            w.step()
        self.assertGreaterEqual(w.wildlife[0]['count'],0)

    def test_baseline_fauna_follows_habitat_and_is_deterministic(self):
        # Emergence is open-ended: which creatures appear depends on what the
        # world actually offers, and the same world always yields the same fauna.
        def run(plants):
            w=grown(8,'仙侠')
            w.viable=6_000_000_000
            w.micro[:]=.7
            w.plants[:]=plants
            w.energy=60
            for _ in range(90):
                w.step()
                w.energy=max(w.energy,60)
            return [(s['name'],tuple(s['xy'])) for s in w.wildlife if s.get('origin')=='baseline']
        forest=run(.6)
        self.assertTrue(forest)
        names={n for n,_ in forest}
        self.assertIn('灵鹤',names)          # woods raised, so woodland birds came
        self.assertEqual(forest,run(.6))     # deterministic
        # The emergence decision itself reads the habitat: a desert world
        # offers nothing to woodland species, so only the generalist comes.
        w=grown(8,'仙侠')
        w.viable=6_000_000_000
        w.micro[:]=.7
        w.plants[:]=.12
        w.moist[:]=.05
        w.energy=60
        for _ in range(23):
            intent.baseline(w)
        names=[s['name'] for s in w.wildlife]
        self.assertIn('玉面狐',names)
        self.assertNotIn('灵鹤',names)
        self.assertNotIn('玄鹿',names)

    def test_save_keeps_regions_and_creatures(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            g.world.rings=3
            g.world.generate()
            intent.apply(g.world,intent.parse('东域化为荒漠，人迹罕至'))
            intent.apply(g.world,intent.parse('西方出现一群赤狼'))
            for _ in range(9):
                g.step()
            g.save()
            restored=Session(folder)
            self.assertEqual([s['name'] for s in restored.world.wildlife],['赤狼'])
            self.assertIn('东方',restored.world.zones)
            np.testing.assert_array_equal(restored.world.regional,g.world.regional)
            self.assertGreaterEqual(restored.world.regional_version,g.world.regional_version)

    def test_terrain_tendency_parsing(self):
        self.assertEqual(intent.terrain('崇山峻岭'),1.55)
        self.assertEqual(intent.terrain('地势平坦'),.45)
        self.assertEqual(intent.terrain('地形起伏 120%'),1.2)
        self.assertEqual(intent.terrain('山势为 0.8'),.8)
        self.assertEqual(intent.terrain('恢复自然地形'),1.0)
        self.assertIsNone(intent.terrain('仙侠，灵气 160%'))

    def test_terrain_factor_is_pure_and_flat_vs_mountain(self):
        np.testing.assert_array_equal(base(7,2,'自然',1.0)['height'],base(7,2)['height'])
        natural=base(7,2)['height']
        self.assertLess(base(7,2,'自然',.45)['height'].std(),natural.std())
        self.assertGreater(base(7,2,'自然',1.55)['height'].std(),natural.std())
        for factor in (.45,1.55):
            a,b=base(7,2,'仙侠',factor),base(7,2,'仙侠',factor)
            for key in a:
                np.testing.assert_array_equal(a[key],b[key])

    def test_recast_is_gradual_and_deterministic(self):
        def run():
            w=grown(31)
            before=w.height.std()
            w.recast(.45)
            tracks=[]
            for _ in range(12):
                w.step()
                tracks.append(float(w.height.std()))
            return before,w,tracks
        before,a,ta=run()
        _,b,tb=run()
        np.testing.assert_array_equal(a.height,b.height)
        target=base(a.seed,a.rings,a.terrain_mode,.45)['height'].std()
        self.assertLess(abs(ta[-1]-target),abs(before-target)*.5)
        self.assertLess(ta[-1],ta[0])

    def test_terrain_factor_survives_save(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            g.world.rings=3
            g.world.generate()
            g.world.recast(1.55)
            for _ in range(12):
                g.step()
            g.save()
            restored=Session(folder)
            self.assertAlmostEqual(restored.world.terrain,1.55)
            np.testing.assert_array_equal(restored.world.height,g.world.height)

    def test_legacy_expansion_log_is_rewritten(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            g.world.log=[[1,'疆域向四方延展，现有 900 个地块。']]
            g.save()
            restored=Session(folder)
            self.assertEqual(restored.world.log[0][1],'大地向四方延展，方圆 3,000 公里。')


if __name__=='__main__':
    unittest.main()
