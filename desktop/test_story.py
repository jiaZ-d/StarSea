"""Player-facing chronicle filters and event-driven starts."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import numpy as np
from game import Session
from simulation import World,DEFAULT
import storage


class Story(TestCase):
    def setUp(self):
        d=TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base=Path(d.name)
        self.g=Session(self.base/'g')

    def test_life_start_replay_and_isolation(self):
        with patch('storage.secrets.randbelow',side_effect=[11,149]):
            slot=storage.create_slot(self.base,'新世界',life_start=True)
            other=storage.create_slot(self.base,'新世界',life_start=True)
        self.assertNotEqual(slot.path,other.path)
        self.assertEqual(Session(other.path).world.seed,149)
        g=Session(slot.path)
        self.assertTrue(g.paused)
        self.assertEqual(g.world.seed,11)
        self.assertEqual(g.world.laws['mode'],'自然')
        self.assertEqual((g.world.events[-1]['id'],g.world.events[-1]['year']),('life',g.world.year))
        steps=g.world.steps
        self.assertTrue(all(g.timeline.path(n['key']).is_file() for n in g.world.nodes))
        self.assertFalse(slot.tour)
        expected=g.world.field().copy()
        g.rewind(g.world.nodes[0]['key'])
        self.assertEqual(g.world.steps,0)
        g.paused=False
        for _ in range(steps):g.step()
        np.testing.assert_array_equal(expected,g.world.field())

    def test_life_start_does_not_publish_an_empty_slot(self):
        with patch.object(Session,'step') as step:
            with self.assertRaisesRegex(ValueError,'暂未孕育生命'):
                storage.create_slot(self.base,'寒土',life_start=True)
        self.assertTrue(step.called)
        self.assertEqual(list((self.base/'saves').iterdir()),[])

    def test_life_start_aborts_if_history_cannot_be_written(self):
        with patch('game.Timeline.capture',side_effect=OSError('disk')):
            with self.assertRaisesRegex(OSError,'纪事保存失败'):
                storage.create_slot(self.base,'新世界',life_start=True)
        self.assertEqual(list((self.base/'saves').iterdir()),[])

    def test_fast_pause_exactly_once(self):
        g=self.g
        g.speed=20
        g.wait_for_event('史诗',' 生命 ')
        for _ in range(29):g.step()
        g.advance(.25)
        self.assertTrue(g.paused)
        self.assertEqual(g.world.steps,30)
        self.assertEqual(g.event_hit['id'],'life')
        self.assertIsNone(g.event_watch)
        g.paused=False
        g.advance(.25)
        self.assertEqual(g.world.steps,32)
        self.assertIsNone(g.event_hit)

    def test_wait_does_not_invent_or_replay_events(self):
        g=self.g
        g.wait_for_event('传奇','不存在的人物')
        for _ in range(31):g.step()
        self.assertFalse(g.paused)
        g.wait_for_event('史诗')
        g.step()
        self.assertFalse(g.paused)
        g.wait_for_event()
        self.assertIsNone(g.event_watch)
        with self.assertRaises(ValueError):g.wait_for_event('未支持')

    def test_match_actor_in_batch_and_clear_on_rewind(self):
        g=self.g
        g.wait_for_event('传奇','松隐')
        event=dict(kind='传奇',actor='松隐',title='振翅',story='飞向远方')
        g.observe_events([dict(kind='史诗'),event,dict(event,title='远行')])
        self.assertIs(g.event_hit,event)
        g.rewind(g.world.nodes[0]['key'])
        self.assertIsNone(g.event_hit)
        self.assertIsNone(g.event_watch)

    def test_travel_clock_also_pauses(self):
        g=self.g
        g.wait_for_event('人间','商队')
        event=dict(kind='史诗',theme='贸易',story='商队抵达',id='test',title='抵达')
        with patch('game.journeys.active',return_value=[{}]), patch('game.journeys.tick',side_effect=lambda *a,**k:g.world.events.append(event)):
            g.travel_hour()
        self.assertTrue(g.paused)
        self.assertIs(g.event_hit,event)

    def test_anchors_survive_long_histories(self):
        g=self.g
        for _ in range(30):g.step()
        origin=g.world.nodes[0]['key']
        first=next(n['key'] for n in g.world.nodes if 'life' in n['events'])
        for i in range(45):g.capture('纪事 '+str(i))
        self.assertEqual(len(g.world.nodes),40)
        self.assertTrue(all(g.timeline.path(n['key']).exists() for n in g.world.nodes))
        g.rewind(first)
        self.assertEqual(g.world.steps,30)
        g.rewind(origin)
        self.assertEqual(g.world.steps,0)
