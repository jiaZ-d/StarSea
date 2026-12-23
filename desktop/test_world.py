import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from simulation import World, DEFAULT, TILE, interpret, FARMS, HUMANS
from game import Session
from stream import instances
import advisor


class Simulation(unittest.TestCase):
    def test_frontier_does_not_replace_interior(self):
        w=World(27)
        for _ in range(55):
            w.step()
        before=w.field().copy()
        w.expand()
        np.testing.assert_array_equal(before,w.field()[TILE:-TILE,TILE:-TILE])
        self.assertGreater(w.height[:TILE].std(),.01)
        self.assertFalse(np.array_equal(w.height[:TILE],w.height[-TILE:]))
        self.assertEqual(w.people[:TILE].sum(),0)

    def test_seed_and_address(self):
        for tree in [True,False]:
            a=instances(43,-5,2,tree)
            np.testing.assert_array_equal(a,instances(43,-5,2,tree))
            self.assertFalse(np.array_equal(a,instances(43,-4,2,tree)))

    def test_save_and_resume(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            for _ in range(89):
                g.step()
            g.save()
            restored=Session(folder)
            g.step()
            restored.step()
            np.testing.assert_array_equal(g.world.field(),restored.world.field())
            np.testing.assert_allclose(g.space.lights(),restored.space.lights())
            self.assertEqual(restored.world.year,g.world.year)

    def test_freeze_blocks_life(self):
        w=World(42,dict(DEFAULT,heat=-20))
        for _ in range(196):
            w.step()
        self.assertGreater(w.year,FARMS)
        self.assertEqual(w.viable,0)
        self.assertEqual(w.population,0)

    def test_history(self):
        w=World(42)
        for _ in range(480):
            w.step()
            if w.year<HUMANS:
                self.assertEqual(w.population,0)
            if w.year<FARMS:
                self.assertEqual(w.knowledge,0.)
        self.assertGreater(w.population,0)
        self.assertGreater(w.knowledge,30)
        self.assertEqual(w.summary()['方圆'],w.extent_km)
        self.assertEqual(w.extent_km,1000)

    def test_mode_effects(self):
        worlds=[World(54,dict(DEFAULT,mode=m)) for m in ('自然','仙侠','玄幻','科技')]
        for w in worlds:
            w.viable=FARMS
            w.micro[:]=.8
            w.plants[:]=.5
            w.people[:]=.2
            w.step()
        natural,qi,magic,tech=worlds
        # The two generators have different coastlines. Compare growth on
        # land: submerged cells no longer retain the artificial initial .5.
        for w in worlds:self.assertFalse(w.plants[w.height<=w.sea].any())
        self.assertGreater(qi.plants[qi.height>qi.sea].mean(),natural.plants[natural.height>natural.sea].mean())
        self.assertGreater(magic.moist.mean(),natural.moist.mean())
        self.assertGreater(tech.knowledge,natural.knowledge)

    def test_rule_boundaries(self):
        law=interpret('仙侠，灵气 160%，降雨125%，重力0.8g', DEFAULT)
        self.assertEqual(law,dict(DEFAULT,mode='仙侠',power=160,rain=125,gravity=80))
        self.assertEqual(interpret('恢复默认',law),DEFAULT)
        with self.assertRaises(ValueError):
            interpret('气温600',law)

    def test_isolation(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            old=g.space.lights()
            g.set_laws(dict(DEFAULT,mode='玄幻'))
            np.testing.assert_array_equal(old,g.space.lights())
            self.assertGreater(g.space.rate.std(),.2)
            g.step()
            self.assertFalse(np.array_equal(old,g.space.lights()))

    def test_model_boundaries(self):
        self.assertEqual(advisor.endpoint('https://example.org/v1/'),'https://example.org/v1/chat/completions')
        with self.assertRaises(ValueError):
            advisor.endpoint('http://example.org/')
        for d in [dict(focus='造物',reason='未知'),dict(focus='拓土',reason='覆盖',year=23)]:
            with self.assertRaises(ValueError):
                advisor.parse(json.dumps(d),'plan')

    def test_late_model_cannot_overwrite_player(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            g.busy=('plan',0,0,True)
            g.auto=True
            g.answers.put((g.busy,({'focus':'拓土'},'建议'),None))
            g.direct('求知')
            g.result()
            self.assertEqual(g.world.focus,'求知')


if __name__=='__main__':
    unittest.main()
