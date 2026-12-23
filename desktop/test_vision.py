import copy
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
import advisor
import construct
import creation
import vision
from game import Session
from simulation import World, DEFAULT, FARMS
from view import lens_factor

WISH='世界中央生长一棵通天神树，为天人通道'

def proposal():
    return dict(name='云松',region='西方',scale=65,action='',destination='',
        parts=[dict(kind='枝叶',color='#316943',x=0,y=0,z=0,radius=24,height=80,count=12)],
        rules=[],stages=[
            dict(title='扎根',process='生长',years=40,need='水分',minimum=30,effect='植被',delta=8,radius=4),
            dict(title='通天',process='超凡',years=40,need='无',minimum=0,effect='无',delta=0,radius=1)],
        unsupported='')


def environment():
    w=World(42,dict(DEFAULT,mode='仙侠'))
    w.viable=FARMS+1
    w.energy=38.
    w.moist[:]=.53
    w.plants[:]=.66
    w.height[:]=.04
    w.people[35:56,45:69]=.6
    return w


class TestVision(unittest.TestCase):
    def test_conditions_stop_and_resume(self):
        w=environment()
        p=vision.compile_plan(proposal(),WISH)
        self.assertEqual((p['name'],p['region'],p['destination']),('通天神树','中部','天界'))
        o=creation.create(w,p,WISH)
        k=w.size//2
        w.moist[k,k]=.15
        self.assertIn('水分',vision.status(w,o))
        creation.advance(w,1000000)
        self.assertEqual(vision.fraction(o),0)
        self.assertEqual(vision.visible_stage(o),-1)
        w.moist[k,k]=.40
        creation.advance(w,1000000)
        self.assertAlmostEqual(w.plants[k,k],.68,places=6)
        self.assertAlmostEqual(w.plants[k+5,k],.66,places=6)
        self.assertEqual(vision.visible_stage(o),0)
        w.laws['mode']='自然'
        for _ in range(10):creation.advance(w,10)
        self.assertAlmostEqual(w.plants[k,k],.74,places=6)
        self.assertIn('自然',vision.status(w,o))
        self.assertEqual(vision.fraction(o),.5)
        self.assertEqual(vision.visible_stage(o),0)
        w.laws['mode']='仙侠'
        for _ in range(5):creation.advance(w,10)
        self.assertTrue(creation.ready(o))
        self.assertEqual(sum(e['id'].startswith('formed-') for e in w.events),1)
        w.energy=0
        self.assertIn('能量',vision.barrier(w,o))
        old=copy.deepcopy(o)
        creation.advance(w,10)
        self.assertEqual(old,o)

    def test_geology_before_life(self):
        w=World(18)
        p=proposal()
        p['stages'].insert(0,dict(title='积土',process='地质',years=10,need='无',
                                minimum=0,effect='地势',delta=12,radius=3))
        o=creation.create(w,vision.compile_plan(p,WISH),WISH)
        self.assertFalse(vision.parts_at(p,0))
        k=w.size//2
        w.height[k,k]=-.01
        for _ in range(5):creation.advance(w,10)
        self.assertAlmostEqual(w.height[k,k],.002,places=6)
        self.assertIn('植被',vision.status(w,o))
        self.assertEqual(vision.visible_stage(o),0)

    def test_credit_persists(self):
        with tempfile.TemporaryDirectory() as folder:
            p=proposal()
            p['stages'][0]['years']=101
            w=environment()
            o=creation.create(w,vision.compile_plan(p,WISH),WISH)
            creation.advance(w,1)
            self.assertEqual(o['elapsed'],0)
            self.assertGreater(vision.fraction(o),0)
            path=folder+'/world.npz'
            w.save(path)
            other=World.load(path)
            self.assertEqual(other.creations,w.creations)
            for dt in [7,13,11,13,20,23,9,4]:
                for a in (w,other):creation.advance(a,dt)
            self.assertEqual(other.creations,w.creations)
            np.testing.assert_equal(other.plants,w.plants)
            self.assertEqual(vision.fraction(o),.5)
            o['credit']=500
            with self.assertRaises(ValueError):creation.restore(w,[o])

    def test_auto_and_rewind(self):
        with tempfile.TemporaryDirectory() as folder:
            game=Session(folder)
            game.paused=True
            p=vision.compile_plan(proposal(),WISH)
            with patch.object(game,'capture',return_value=None):
                with self.assertRaises(ValueError):game.realize(p,WISH)
            self.assertEqual(game.world.creations,[])
            o=game.realize(p,WISH)
            game.step()
            self.assertTrue(game.paused)
            self.assertEqual(vision.fraction(o),0.)
            with self.assertRaises(ValueError):game.realize(p,WISH)
            before=game.world.nodes[-2]
            self.assertIn('愿景前',before['title'])
            game.rewind(before['key'])
            self.assertEqual(game.world.creations,[])

    def test_constraints_on_non_strict_replies(self):
        text='西方长出一棵青松'
        snap=dict(laws=DEFAULT,每步年数=10)
        fmt=advisor.schema('vision')
        vision.constrain(fmt,snap,text)
        self.assertEqual(fmt['properties']['destination']['enum'],[''])
        raw=proposal()
        raw.update(destination='西方',action='触发',rules=[dict(when='每步',target='知识',delta=10)])
        with self.assertRaises(ValueError):vision.compile_plan(raw,text,snap)
        raw['stages'][1]['process']='生长'
        p=vision.compile_plan(raw,text,snap)
        self.assertEqual((p['action'],p['destination'],p['rules']),('','',[]))
        self.assertEqual(p['stages'][0]['need'],'无')
        self.assertEqual(raw['stages'][0]['need'],'水分')
        self.assertNotIn('enum',advisor.schema('vision')['properties']['destination'])

    def test_interaction_is_not_a_construction_requirement(self):
        text='北方建造一座名为望星楼的楼阁，每步积累2点星辉，星辉达到4时，点击观星增加3点知识'
        w=environment()
        snap=dict(laws=w.laws,每步年数=10)
        raw=proposal()
        raw['parts'][0]['kind']='楼阁'
        raw['stages'][0].update(need='海拔',minimum=800,delta=-10)
        raw['stages'][1]['process']='营造'
        raw['rules']=[dict(when='有人时',target='知识',delta=3)]
        p=vision.compile_plan(raw,text,snap)
        self.assertEqual(p['stages'][0]['need'],'无')
        self.assertEqual(p['stages'][0]['delta'],0)
        self.assertEqual(p['action'],'观星')
        self.assertEqual(len(p['rules']),2)
        self.assertFalse(vision.parts_at(p,0))
        o=creation.create(w,p,text)
        for _ in range(8):creation.advance(w,10)
        self.assertFalse(creation.ready(o))
        self.assertIn('居民',vision.barrier(w,o))
        x,y=(v+w.size//2 for v in o['xy'])
        w.people[y,x]=.6
        for _ in range(8):
            if creation.ready(o):break
            creation.advance(w,10)
        k=w.knowledge
        creation.trigger(w,o,'使用')
        self.assertEqual(w.knowledge,k)
        creation.advance(w,10)
        creation.trigger(w,o,'使用')
        self.assertEqual((w.knowledge,o['values']['星辉']),(k+3,4))

    def test_rejections(self):
        for field,value in [('delta',99),('radius',0),('years',False),('need','未定义'),
                            ('effect','知识'),('process','代码'),('unknown',7)]:
            raw=proposal()
            raw['stages'][0][field]=value
            with self.assertRaises(ValueError):vision.compile_plan(raw,WISH)
        with self.assertRaises(ValueError):vision.compile_plan(dict(proposal(),unsupported='新宇宙'),WISH)
        with self.assertRaises(ValueError):vision.compile_plan(proposal(),'点击它来暂停时间')

    def test_render_phases(self):
        p=vision.compile_plan(proposal(),WISH)
        sapling=construct.geometry(p,42,0,False)
        tree=construct.geometry(p,42,1,False)
        final=construct.geometry(p,42,2,True)
        self.assertLess(len(sapling),len(tree))
        self.assertLess(len(tree),len(final))
        np.testing.assert_equal(final,construct.geometry(p,42))

    def test_camera_transition(self):
        z=np.linspace(.028,.35,501)
        lens=np.array([lens_factor(x) for x in z])
        self.assertGreater(lens[0],1.4)
        self.assertTrue(np.all(lens[z>=.105]==1.))
        self.assertTrue(np.all(np.diff(z*lens)>0))

    def test_stale(self):
        with tempfile.TemporaryDirectory() as folder:
            g=Session(folder)
            token=('vision',g.revision,g.world.steps,False,g.world.rings)
            g.busy=token
            g.answers.put((token,(vision.compile_plan(proposal(),WISH),'测试'),None))
            g.set_laws(dict(DEFAULT,rain=104))
            self.assertEqual(g.result()[0],'notice')
            self.assertFalse(g.world.creations)
