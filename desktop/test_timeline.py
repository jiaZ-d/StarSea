"""Player pause, branching and lossless rewind tests using isolated saves."""
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import numpy as np
import intent
from game import Session
from simulation import World, DEFAULT


class TimelineTests(unittest.TestCase):
    def setUp(self):
        directory=TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.g=Session(directory.name)

    def test_pause_and_new_laws(self):
        g=self.g
        g.busy=('plan',0,0,True)
        g.auto=True
        g.paused=True
        g.answers.put((g.busy,({'focus':'求知'},'old'),None))
        g.result()
        self.assertEqual(g.world.focus,'均衡')
        g.advance(120)
        g.step()
        g.set_laws(dict(DEFAULT,mode='仙侠',rain=145))
        g.transform(intent.parse('北方冰原千里冰封人迹罕至'))
        g.transform(intent.parse('北方出现一群雪狼'))
        g.save()
        loaded=Session(g.folder)
        self.assertTrue(loaded.paused)
        loaded.advance(10)
        self.assertEqual(loaded.world.steps,0)
        loaded.paused=False
        loaded.speed=5
        loaded.advance(.2)
        self.assertEqual(loaded.world.steps,1)
        self.assertEqual(loaded.world.laws['rain'],145)
        self.assertEqual(loaded.world.zones['北方']['left'],7)
        self.assertEqual(loaded.world.wildlife[0]['name'],'雪狼')

    def test_event_branch_backup_and_stale_reply(self):
        g=self.g
        for _ in range(36):
            g.step()
        event=next(n for n in g.world.nodes if 'life' in n['events'])
        g.transform(intent.parse('世界出现一个新的物种种群'))
        self.assertEqual(g.world.wildlife[0]['name'],'星原鹿')
        g.direct('拓土')
        g.save_async()
        original=g.world
        g.auto=True
        token=g.busy=('plan',g.revision,g.world.steps,True)
        g.rewind(event['key'])
        self.assertFalse(g.auto)
        self.assertEqual(g.world.steps,event['steps'])
        self.assertEqual(g.world.events[-1]['id'],'life')
        self.assertFalse(g.world.wildlife)
        self.assertTrue(Session(g.folder).paused)
        g.answers.put((token,({'focus':'求知'},'old'),None))
        self.assertIsNone(g.result())
        g.set_laws(dict(DEFAULT,mode='科技'))
        g.save()
        g=Session(g.folder)
        backup=next(g.timeline.branches())
        g.rewind(backup['key'],True)
        self.assertEqual(original.events,g.world.events)
        self.assertEqual(original.wildlife,g.world.wildlife)
        self.assertEqual(original.focus,g.world.focus)
        self.assertEqual(original.nodes,g.world.nodes)
        self.assertEqual(len(list(g.timeline.branches())),2)
        np.testing.assert_array_equal(original.field(),g.world.field())

    def test_transition_survives_expansion_and_rewind(self):
        g=self.g
        g.set_laws(dict(DEFAULT,mode='仙侠'))
        g.shape_terrain(1.55)
        g.transform(intent.parse('北方冰原千里冰封人迹罕至'))
        g.world.frontier=.98
        for _ in range(4):
            g.step()
        self.assertEqual(g.world.rings,1)
        target=g.capture('test')
        for _ in range(10):
            g.step()
        reference=g.world
        g.rewind(target['key'])
        self.assertEqual(g.world._shape_left,8)
        g.paused=False
        for _ in range(10):
            g.step()
        for field in World.arrays+('regional','rock'):
            np.testing.assert_array_equal(getattr(g.world,field),getattr(reference,field))

    def test_corrupt_missing_or_unwritable(self):
        g=self.g
        key=g.world.nodes[0]['key']
        g.step()
        g.save()
        original=g.savefile.read_bytes()
        old=g.world
        with patch.object(World,'save',side_effect=OSError):
            with self.assertRaises(OSError):
                g.rewind(key)
        g.timeline.path(key).write_bytes(b'broken')
        for invalid in [key,'../world','0'*32]:
            with self.assertRaises(ValueError):
                g.rewind(invalid)
        self.assertIs(g.world,old)
        self.assertEqual(original,g.savefile.read_bytes())

    def test_legacy_and_new_world(self):
        g=self.g
        w=World(17)
        for _ in range(36):
            w.step()
        w.save(g.savefile)
        g=Session(g.folder)
        node,=g.world.nodes
        self.assertTrue(g.world.events)
        self.assertEqual(node['events'],[])
        self.assertEqual(node['title'],'旧档接续')
        g.reset(DEFAULT)
        self.assertFalse(list(g.timeline.branches()))
        with self.assertRaises(ValueError):
            g.rewind(node['key'])
