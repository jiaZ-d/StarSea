import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
from simulation import World, DEFAULT, FARMS, MICROBES


class Chronicle(unittest.TestCase):
    def test_first_life_and_sterile_world(self):
        w=World(42)
        while w.year+w.interval<MICROBES:
            w.step()
        self.assertFalse(w.events)
        w.step()
        life=w.events[0]
        self.assertEqual((life['id'],life['year']),('life',w.year))
        w.expand()
        x,y=life['xy']
        self.assertGreater(w.micro[y+w.size//2,x+w.size//2],0)
        cold=World(42,dict(DEFAULT,mode='仙侠',heat=-20))
        for _ in range(80):
            cold.step()
        self.assertEqual(cold.events,[])

    def test_provenance_persistence_and_switches(self):
        w=World(42,dict(DEFAULT,mode='仙侠'))
        while w.viable<FARMS and w.steps<500:
            w.step()
        self.assertIn('tribe',[e['id'] for e in w.events])
        self.assertTrue(0<w.schools['cultivation']['progress']<100)
        w.laws['mode']='自然'
        progress=w.schools['cultivation']['progress']
        for _ in range(10):
            w.step()
        self.assertEqual(w.schools['cultivation']['progress'],progress)
        with TemporaryDirectory() as f:
            path=Path(f)/'world.npz'
            w.save(path)
            copy=World.load(path)
            self.assertEqual(copy.events,w.events)
            self.assertEqual(copy.schools,w.schools)
            for mode in ('仙侠','科技','玄幻','仙侠'):
                copy.laws['mode']=mode
                for _ in range(80):
                    copy.step()
            for i in range(150):
                copy.record(str(i))
            copy.save(path)
            saved=World.load(path)
        self.assertEqual(len(saved.log),80)
        self.assertEqual(saved.events,copy.events)
        # The nine original milestones remain distinct from later civilizations.
        # What settles, splits and
        # dies about it is recorded beside them, each under an id of its own.
        story={e['id'] for e in saved.events if not e['id'].startswith(('arrival-','split-','extinct-','flora-','dao-','civic-'))}
        self.assertEqual(len(story),9)
        self.assertEqual(len({e['id'] for e in saved.events}),len(saved.events))
        self.assertTrue(all(e['xy'] is not None and e['year'] is not None for e in saved.events if e['id'] not in story))
        self.assertEqual(len({e['actor'] for e in saved.events if e['kind']=='传奇' and e['id'] in story}),3)
        self.assertIn('dao-sect-0',{e['id'] for e in saved.events})
        self.assertTrue(all(e['year']>FARMS for e in saved.events if e['kind']=='传奇'))

    def test_older_world(self):
        w=World(42)
        for _ in range(55):
            w.step()
        with TemporaryDirectory() as f:
            path=Path(f)/'old.npz'
            w.save(path)
            with np.load(path) as archive:
                meta=json.loads(str(archive['meta']))
            del meta['events'],meta['schools']
            np.savez(path,meta=json.dumps(meta),**{k:getattr(w,k) for k in w.arrays})
            old=World.load(path)
        old.step()
        self.assertEqual(len(old.events),1)
        e=old.events[0]
        self.assertTrue(e['legacy'])
        self.assertIsNone(e['xy'])
        self.assertIsNone(e['year'])


if __name__=='__main__':
    unittest.main()
