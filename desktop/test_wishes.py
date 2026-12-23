import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import numpy as np
from game import Session
from simulation import World
from test_vision import proposal,environment,WISH
import advisor,creation,intent,vision,wishes


def flux(n=3):
    return dict(kind='生态',text='让北方林间蓄水',plan=dict(name='林间蓄水',region='北方',steps=n,floor=0,ceiling=90,
                rules=[dict(read='邻地植被',low=20,high=100,write='水分',delta=3,period=1)]))


def birth():
    return dict(kind='生灵',text='再让一群名为苍翎的飞鸟诞生',plan=dict(intent.DEFAULTS,region='北方',kind='种群',
            name='苍翎',form='飞鸟',count=36,effect='自带'))


def install(w,*actions):
    w.wish_path=wishes.new('；'.join(a['text'] for a in actions),list(actions))


class TestWish(unittest.TestCase):
    def test_spatial_feedback_and_order(self):
        w=environment()
        w.height[-6:,:]=.23
        install(w,flux(),birth())
        old=w.moist.copy()
        for _ in range(3):wishes.advance(w)
        self.assertTrue(np.array_equal(old[:w.size//2],w.moist[:w.size//2]))
        self.assertTrue(np.array_equal(old[-6:],w.moist[-6:]))
        self.assertGreater(w.moist[-8].mean(),old[-8].mean())
        self.assertEqual(len(w.wildlife),0)
        wishes.advance(w)
        self.assertEqual((w.wildlife[-1]['name'],w.wildlife[-1]['count']),('苍翎',36))
        self.assertFalse(wishes.active(w))

    def test_cannot_advance_without_suitable_site(self):
        w=environment()
        w.plants[:]=0
        install(w,flux(1),birth())
        wishes.advance(w)
        self.assertIn('尚无',w.wish_path['note'])
        w.plants[:]=.8
        wishes.advance(w)
        self.assertEqual(w.wish_path['index'],1)

    def test_pause_and_early_life(self):
        w=World(42)
        install(w,birth())
        w.paused=True
        w.step()
        self.assertEqual(w.wish_path['note'],'等待开始')
        w.paused=False
        w.step()
        self.assertIn('等待陆生',w.wish_path['note'])
        self.assertFalse(w.wildlife)

    def test_custom_creation_wait_and_deletion(self):
        w=environment()
        p=vision.compile_plan(proposal(),WISH)
        install(w,dict(kind='造物',text=WISH,plan=p),birth())
        for _ in range(4):wishes.advance(w)
        self.assertEqual(len(w.creations),1)
        w.creations.clear()
        wishes.advance(w)
        self.assertTrue(w.wish_path['stopped'])
        self.assertFalse(w.wildlife)

    def test_persist_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            w=environment()
            install(w,flux(),birth())
            wishes.advance(w)
            path=Path(tmp)/'world.npz'
            w.save(path)
            z=World.load(path)
            self.assertEqual(z.wish_path,w.wish_path)
            for _ in range(3):
                for world in (z,w):wishes.advance(world)
            self.assertEqual(z.wish_path,w.wish_path)
            np.testing.assert_array_equal(z.moist,w.moist)
            self.assertEqual(z.wildlife[-1]['xy'],w.wildlife[-1]['xy'])

    def test_rollback_kept(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Session(tmp)
            g.timeline.NODE_LIMIT=3
            g.accept_wish(wishes.new('保水',[flux()]))
            key=g.world.nodes[-1]['key']
            for i in range(6):g.capture(str(i))
            self.assertEqual(len(g.world.nodes),3)
            g.stop_wish()
            self.assertFalse(wishes.active(g.world))
            g.rewind(key)
            self.assertIsNone(g.world.wish_path)

    def test_reject_extra_or_bad_effects(self):
        for key,v in [('delta',100),('delta',True),('period',0),('write','人口'),('read','植被+1'),('high',-50)]:
            a=flux()
            a['plan']['rules'][0][key]=v
            with self.assertRaises(ValueError):install(environment(),a)

    def test_mixed_input_retains_all_clauses(self):
        a,b=flux(),birth()
        plan=dict(steps=[dict(text=x['text'],kind=x['kind'],region='北方',group='') for x in [a,b]])
        text=a['text']+'，'+b['text']
        self.assertEqual(len(wishes.split(plan,text)),2)
        with self.assertRaises(ValueError):wishes.split(plan,text+'之后破坏地貌')
        context=wishes.context(environment(),text)
        a['plan']['rules'].append(dict(read='任意',low=0,high=100,write='地势',delta=-1,period=1))
        with patch.object(advisor,'request',side_effect=[(plan,''),(a['plan'],''),(b['plan'],'')]):
            path,_=wishes.compile_request({},'',context,text,'',lambda s:None)
        self.assertEqual(len(path['actions'][0]['plan']['rules']),1)
        self.assertEqual(path['actions'][1]['plan']['name'],'苍翎')

    def test_stale_reply(self):
        with tempfile.TemporaryDirectory() as tmp:
            g=Session(tmp)
            token=g.busy=('wish',g.revision,0,False,0)
            g.world.steps=1
            g.answers.put((token,({},''),None))
            self.assertEqual(g.result()[0],'notice')
            self.assertIsNone(g.world.wish_path)

    def test_zone_and_laws(self):
        w=World(42)
        install(w,dict(kind='风土',text='北方冰原',plan=dict(intent.DEFAULTS,region='北方',biome='冰原')),
                dict(kind='法则',text='降雨120%',plan=dict(w.laws,rain=120)))
        for _ in range(10):w.step()
        self.assertEqual(w.zones['北方']['left'],0)
        self.assertEqual(w.laws['rain'],120)
        self.assertFalse(wishes.active(w))
