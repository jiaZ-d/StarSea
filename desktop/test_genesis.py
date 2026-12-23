import json
import tempfile
import unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import numpy as np
import creation,construct,dynamics,morph,sweep,fauna,objmesh,wishes
from simulation import World,DEFAULT,TILE
from game import Session


def law(**kw):
    return dict(dict(name='雾珠',region='全境',initial=0,rate='0.1*植被*(1-光照)-0.2*光照*雾珠+0.25*扩散(雾珠)',target='水分',effect='0.02*雾珠'),**kw)


def rig(**kw):
    return dict(dict(spine=[[12,18],[18,20],[18,22],[15,17]],length=120,neck=45,legLength=72,legPairs=3,wingPairs=1,
                span=94,horns=1,tails=3,tailLength=75,body='#A64432',accent='#F6C730',diet='捕食'),**kw)


def surface():
    return dict(points=[[25,0,0,8,5],[25,0,60,6,3],[25,0,120,3,2]],color='#99ccff',copies=2,turns=720,twist=45,glow=True)


def artifact(d):
    return dict(name='流光',region='中部',scale=60,steps=24,destination='',action='',parts=[d],rules=[])


class TestPhysics(unittest.TestCase):
    def test_day_night_spread(self):
        w=World(42)
        w.height.fill(.09)
        w.moist.fill(.4)
        w.plants.fill(0)
        w.plants[8,8]=1
        dynamics.install(w,law())
        w.sky_days=0.
        dynamics.advance(w)
        self.assertAlmostEqual(w._fields['雾珠'][8,8],.1)
        self.assertGreater(w.moist[8,8],.4)
        w.sky_days=.5
        dynamics.advance(w)
        self.assertGreater(w._fields['雾珠'][8,9],0.)
        self.assertLess(w._fields['雾珠'][8,8],.1)

    def test_order_does_not_bias_coupled_fields(self):
        w=World(42)
        dynamics.install(w,law(rate='0.1'))
        dynamics.install(w,law(name='灵潮',rate='雾珠*0.3',effect='0.001*灵潮'))
        dynamics.advance(w)
        self.assertFalse(w._fields['灵潮'].any())
        dynamics.advance(w)
        self.assertAlmostEqual(float(w._fields['灵潮'][2,2]),.03)
        w.physics['灵潮']['enabled']=False
        before=w._fields['灵潮'].copy()
        dynamics.advance(w)
        np.testing.assert_array_equal(before,w._fields['灵潮'])

    def test_edge_growth_replay(self):
        w=World(22)
        dynamics.install(w,law(initial=8,region='南方',rate='较大(雾珠,0.01)*上坡(水分)-下坡(植被)/5'))
        old=w._fields['雾珠'].copy()
        w.expand()
        np.testing.assert_array_equal(w._fields['雾珠'][TILE:-TILE,TILE:-TILE],old)
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'world.npz'
            w.save(path)
            z=World.load(path)
            w.step()
            z.step()
            self.assertEqual(w.physics,z.physics)
            np.testing.assert_array_equal(w._fields['雾珠'],z._fields['雾珠'])
            np.testing.assert_array_equal(w.field(),z.field())

    def test_division_and_clamps(self):
        w=World(1)
        w.height.fill(.13)
        dynamics.install(w,law(rate='0.5+水分/0',target='地势',effect='100*雾珠'))
        dynamics.advance(w)
        self.assertAlmostEqual(w._fields['雾珠'][0,0],.25)
        self.assertAlmostEqual(w.height[0,0],.135)
        self.assertTrue(np.isfinite(w.height).all())

    def test_reject_unsafe_and_undeclared(self):
        for expr in ['水分.shape','True','雾珠**3','未知量','导入(1)','0.5;水分','邻均()','1e9999','水分[1]','__import__(1)']:
            with self.assertRaises(ValueError):dynamics.validate(law(rate=expr),{})
        with self.assertRaises(ValueError):dynamics.validate(law(effect='1.0'),{})

    def test_save_reject_corrupt_field(self):
        with tempfile.TemporaryDirectory() as d:
            w=World(3)
            dynamics.install(w,law())
            w._fields['雾珠'][0,1]=np.nan
            f=Path(d)/'bad.npz'
            w.save(f)
            with self.assertRaises(ValueError):World.load(f)

    def test_rewind(self):
        with tempfile.TemporaryDirectory() as d:
            g=Session(d)
            g.accept_wish(wishes.new('潮气',[dict(kind='物理',plan=law(),text='潮气')]))
            key=g.world.nodes[-1]['key']
            g.step()
            self.assertIn('雾珠',g.world.physics)
            g.rewind(key)
            self.assertFalse(g.world.physics)
            self.assertFalse(g.world._fields)


class TestBodies(unittest.TestCase):
    def test_topology(self):
        for p in [rig(legPairs=0,tails=0,wingPairs=0),rig(),rig(legPairs=4,tails=5,wingPairs=2,horns=6)]:
            (v,f),(pivot,axes),moves,h=morph.assemble(morph.key(p))
            self.assertTrue(np.isfinite(v).all() and f.max()<len(v) and f.min()>=0 and h>0)
            self.assertEqual(len(moves),4*p['legPairs']+1+p['tails']+p['wingPairs']*2)
            self.assertLess(len(moves),fauna.ROOT)
            for j in range(len(moves)):self.assertLess(axes[j,3],j)

    def test_named_counts_and_motion(self):
        p=morph.reconcile(rig(wingPairs=2),'六足双翼三尾')
        self.assertEqual(p['wingPairs'],1)
        mesh=morph.key(p)
        a=np.array([.1,.9])
        pose=morph.pose(mesh,'迁徙',a,a,a,True)
        self.assertFalse(np.allclose(pose[0],pose[1]))
        self.assertTrue(np.isfinite(pose).all())
        with self.assertRaises(ValueError):morph.reconcile(p,'七足')
        with self.assertRaises(ValueError):morph.validate(rig(wingPairs=3))

    def test_mesh_layout_and_restore(self):
        import intent
        w=World(42)
        w.height.fill(.13)
        intent.apply(w,dict(intent.DEFAULTS,kind='种群',name='飞羽',count=6,form='飞鸟'))
        w.wildlife[-1]['morph']=rig()
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/'world.npz'
            w.save(f)
            w=World.load(f)
            self.assertEqual(w.wildlife[-1]['morph'],rig())
        groups,herds=fauna.layout(w,(0.,0.),.12,0,fauna.Motion(),1.,.06)
        self.assertIn(morph.key(rig()),groups)
        self.assertIsNotNone(herds[0]['focus'])


class TestShapes(unittest.TestCase):
    def test_mesh_and_controls(self):
        p=artifact(sweep.wrap(surface()))
        creation.validate(p)
        a=construct.geometry(p,42)
        self.assertGreater(len(a),5000)
        self.assertTrue(np.isfinite(a).all())
        self.assertAlmostEqual(float(a[:,2].min()),0.,places=5)
        p['parts'][0]['surface']['twist']+=5
        self.assertFalse(np.array_equal(a,construct.geometry(p,42)))

    def test_axis_and_turns(self):
        d=surface()
        for pt in d['points']:pt[0]=0
        d['turns']=0
        result=sweep.build(dict(name='光轮',parts=[d],scale=65,years=8,process='地质'),'围绕中心缠绕两圈','中部',dict(laws=DEFAULT,每步年数=10))
        self.assertEqual(d['turns'],720)
        self.assertGreater(d['points'][0][0],0)
        creation.validate(result)
        d['points'][0][3]=0
        with self.assertRaises(ValueError):creation.validate(result)

    def test_local_obj_roundtrip(self):
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/'test.obj'
            f.write_text('mtllib ignored.mtl\nv 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf -4/1 -3/2 -2/3 -1/4')
            p=artifact(objmesh.read(f))
            f.unlink()
            w=World(12)
            creation.create(w,p,'导入')
            a=construct.geometry(p,1)
            w.save(f.with_suffix('.npz'))
            w=World.load(f.with_suffix('.npz'))
            np.testing.assert_array_equal(a,construct.geometry(w.creations[0]['plan'],1))
            self.assertEqual(a.shape,(6,10))

    def test_bad_obj(self):
        with tempfile.TemporaryDirectory() as root:
            f=Path(root)/'test.obj'
            for text in ['f 1 2 3','v nan 1 2\nf 1 1 1','v 0 0 0\nf 1 1 1','v 0 0 0\nf 1 1 0']:
                f.write_text(text)
                with self.assertRaises(ValueError):objmesh.read(f)
