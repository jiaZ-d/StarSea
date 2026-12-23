"""Expansion prefetch and background save: same results, no main-thread stall."""
import json
import time
from tempfile import TemporaryDirectory
import unittest
import numpy as np
from simulation import World, base
from game import Session


class Streaming(unittest.TestCase):
    def test_base_is_pure(self):
        # A prefetched ring must equal a synchronous regenerate, for every size.
        for rings in (0,1,4):
            a,b=base(7,rings),base(7,rings)
            for key in a:
                np.testing.assert_array_equal(a[key],b[key])
            w=World(7)
            w.rings=rings
            w.generate()
            for key,value in a.items():
                np.testing.assert_array_equal(value,getattr(w,key))

    def test_prefetched_expand_matches_synchronous(self):
        seed=19
        quick=World(seed)
        deadline=time.monotonic()+20
        while time.monotonic()<deadline:
            pending=quick._pending
            if pending and pending[0]==1 and not pending[4].empty():
                break
            time.sleep(.01)
        else:
            self.fail('prefetch did not finish')
        slow=World(seed)
        slow._pending=None
        quick.expand()
        slow.expand()
        for key in World.arrays:
            np.testing.assert_array_equal(getattr(quick,key),getattr(slow,key))
        np.testing.assert_array_equal(quick.latitude,slow.latitude)
        self.assertEqual(quick.rings,1)

    def test_async_save_roundtrip(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            for _ in range(45):
                g.step()
            g.save_async()
            self.assertTrue(g.flush())
            self.assertFalse(g.save_error)
            restored=Session(folder)
            np.testing.assert_array_equal(g.world.field(),restored.world.field())
            self.assertEqual(g.world.year,restored.world.year)
            self.assertEqual(g.world.rings,restored.world.rings)
            with np.load(g.savefile,allow_pickle=False) as data:
                meta=json.loads(str(data['meta']))
            # Worker-only bookkeeping must never leak into the save file.
            self.assertNotIn('_pending',meta)
            self.assertNotIn('_token',meta)

    def test_repeated_autosave_keeps_latest(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            for _ in range(30):
                g.step()
                g.save_async()
            self.assertTrue(g.flush())
            restored=Session(folder)
            np.testing.assert_array_equal(g.world.field(),restored.world.field())
            self.assertEqual(restored.world.steps,g.world.steps)



if __name__=='__main__':
    unittest.main()
