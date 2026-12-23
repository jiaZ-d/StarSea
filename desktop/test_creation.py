import json
import tempfile
import unittest

import numpy as np

import advisor
import construct
import creation
from game import Session
from simulation import World


def recipe():
    return dict(name='暮星台',region='西方',scale=80,steps=2,action='采星',destination='',
                parts=[dict(kind='晶簇',color='#A692DF',x=0,y=0,z=0,radius=12,height=36,count=5)],
                rules=[dict(when='每步',target='星辉',delta=2),
                       {'when':'使用','target':'知识','delta':3,'if':'星辉','min':4}])


class TestCreation(unittest.TestCase):
    def test_named_passage(self):
        p=recipe()
        p.update(action='',steps=1,rules=[dict(when='使用',target='知识',delta=50)],destination='云端')
        p['parts'][0].update(kind='枝叶',z=25,height=115)
        p,_=advisor.parse(json.dumps(dict(p,reason='测试')),'creation')
        q=creation.reconcile('世界中央 生长一通天神树，为天人通道',p)
        self.assertEqual((q['name'],q['region'],q['destination']),('通天神树','中部','天界'))
        self.assertEqual(q['rules'],[])
        self.assertEqual(q['parts'][0]['z'],0)
        self.assertGreater(creation.landing(q)[2],115)
        self.assertGreater(q['steps'],1)
        self.assertEqual(creation.specified('东北建造一扇门，通往银湾')['destination'],'银湾')

    def test_effects_and_rewind(self):
        with tempfile.TemporaryDirectory() as folder:
            g=Session(folder)
            g.paused=True
            w=g.world
            o=g.create(recipe(),'原文')
            key=w.nodes[-1]['key']
            g.step()
            self.assertEqual(o['elapsed'],0)
            with self.assertRaises(ValueError):g.interact(0)
            g.paused=False
            g.step()
            self.assertFalse(o['values'])
            g.step()
            k=w.knowledge
            g.interact(0)
            self.assertEqual(w.knowledge,k)
            self.assertEqual(o['values'],{'星辉':2})
            g.step()
            k=w.knowledge
            g.interact(0)
            self.assertEqual(w.knowledge,k+3)
            g.save()
            self.assertEqual(Session(folder).world.creations,w.creations)
            g.rewind(key)
            self.assertEqual(g.world.creations[0]['elapsed'],0)
            self.assertFalse(g.world.creations[0]['values'])

    def test_model_omitted_income(self):
        p=recipe()
        p['rules']=p['rules'][1:]
        q=creation.reconcile('东北出现一座名为琉璃的水晶塔，每步增加2点星辉，当星辉达到4点，点击映照增加3点知识',p)
        self.assertEqual((q['name'],q['region']),('琉璃','东北'))
        self.assertEqual(q['rules'],recipe()['rules'])
        p['rules']=[dict(when='成形',target='星辉',delta=2)]
        q=creation.reconcile('每步增加2点星辉，当星辉达到4点，点击映照增加3点知识',p)
        self.assertEqual(q['rules'],recipe()['rules'])
        self.assertEqual(q['action'],'映照')
        self.assertEqual(len(creation.reconcile('初始2点星辉，每步增加2点星辉',p)['rules']),2)
        self.assertEqual(creation.specified('名为“海的彼方”')['name'],'海的彼方')
        self.assertEqual(creation.reconcile('当晴朗时，每步增加2点星辉',p)['rules'],p['rules'])

    def test_model_threshold(self):
        for condition in ('星辉 >= 4','星辉≥4','星辉>3','星辉达到4点'):
            p=recipe()
            p['rules'][1].update({'if':condition,'min':0})
            q,_=advisor.parse(json.dumps(dict(p,reason='测试')),'creation')
            self.assertEqual(q,recipe())
        p['rules'][1].update({'if':'星辉>=5','min':4})
        with self.assertRaises(ValueError):creation.validate_model(p)

    def test_local_effects_and_constraints(self):
        w=World(42)
        p=creation.reconcile('南方，3步成形，每步增加2点月华，每步消耗1点潮声',recipe())
        p['xy']=[100,-100]
        p['rules'].append(dict(when='每步',target='水分',delta=5,every=2,radius=2))
        o=creation.create(w,p,'')
        self.assertEqual(p['steps'],3)
        w.moist.fill(0)
        for _ in range(3):creation.advance(w)
        self.assertEqual(w.moist.max(),0)
        creation.advance(w)
        self.assertEqual(o['values'],{'月华':4,'潮声':-2})
        self.assertAlmostEqual(w.moist[0,-1],.05)
        self.assertEqual(w.moist[0,-4],0)
        xy=o['xy'][:]
        w.expand()
        self.assertEqual(o['xy'],xy)

    def test_independent_and_round_trip(self):
        with tempfile.TemporaryDirectory() as folder:
            g=Session(folder)
            p=recipe()
            p.update(destination='暮光海',steps=1)
            for event in ('成形','抵达','返回','居民往来'):
                p['rules'].append(dict(when=event,target=event,delta=1))
            a=g.create(p,'')
            p['name']='第二台'
            b=g.create(p,'')
            creation.advance(g.world)
            g.interact(0)
            g.interact(0,True)
            self.assertEqual(a['values'],{'成形':1,'星辉':2,'抵达':1,'返回':1})
            self.assertEqual(b['values'],{'成形':1,'星辉':2})
            self.assertEqual(a['trips'],0)
            g.world.people[0,0]=1
            for _ in range(8):creation.advance(g.world)
            self.assertEqual(a['trips'],0)  # The only resident is far away.
            x,y=(v+g.world.size//2 for v in a['xy'])
            g.world.height[y,x]=.09
            g.world.people[y,x]=1
            for _ in range(8):creation.advance(g.world)
            self.assertEqual(a['trips'],1)
            self.assertEqual(a['values']['居民往来'],1)
            self.assertIn('cross-0',[e['id'] for e in g.world.events])
            with self.assertRaises(ValueError):g.create(p,'')

    def test_mesh(self):
        p=recipe()
        p.update(destination='云上')
        p['parts']=[dict(p['parts'][0],kind=k) for k in creation.PRIMITIVES]
        mesh=construct.geometry(p,31)
        self.assertTrue(np.isfinite(mesh).all())
        self.assertEqual(mesh.shape[1],10)
        np.testing.assert_array_equal(mesh,construct.geometry(p,31))

    def test_management_targets(self):
        self.assertEqual(creation.management('删除通天神树'),('delete','通天神树',''))
        self.assertEqual(creation.management('请把「通天神树」移除'),('delete','通天神树',''))
        self.assertEqual(creation.management('修改 暮星台'),('edit','暮星台',''))
        self.assertEqual(creation.management('把暮星台改名为星台'),('rename','暮星台','星台'))
        self.assertIsNone(creation.management('中央生长一棵通天神树'))

    def test_remove_then_recreate(self):
        with tempfile.TemporaryDirectory() as folder:
            g=Session(folder)
            a=g.create(recipe(),'')
            b=g.create(dict(recipe(),name='星核'),'')
            g.change_creation(0)
            pre=g.world.nodes[-2]
            self.assertEqual(pre['title'],'删除前 · 暮星台')
            g.save()
            g=Session(folder)
            self.assertEqual(g.world.creations,[b])
            g.change_creation(0)
            g.save()
            g=Session(folder)
            c=g.create(recipe(),'')
            self.assertGreater(c['id'],max(a['id'],b['id']))
            g.rewind(pre['key'])
            self.assertEqual(g.world.creations,[a,b])

    def test_edit_growth_rules_and_position(self):
        with tempfile.TemporaryDirectory() as folder:
            g=Session(folder)
            p=recipe()
            p['rules']=[dict(when='成形',target='晶石',delta=1),
                        dict(when='每步',target='星火',delta=1,every=3)]
            a=g.create(p,'')
            w=g.world
            creation.advance(w)
            w.expand()
            b=g.change_creation(0,dict(p,name='光塔',steps=4))
            self.assertEqual((b['elapsed'],b['id'],b['xy']),(2,a['id'],a['xy']))
            for _ in range(3):creation.advance(w)
            self.assertEqual(b['values'],{'晶石':1})
            c=g.change_creation(0,dict(p,region='东方',steps=20,rules=p['rules'][::-1]))
            self.assertEqual(c['elapsed'],21)
            self.assertGreater(c['xy'][0],0)
            creation.advance(w)
            self.assertEqual(c['values'],{'晶石':1,'星火':1})
            g.change_creation(0,dict(p,rules=[]))
            for _ in range(4):creation.advance(w)
            self.assertEqual(w.creations[0]['values'],c['values'])
            g.save()
            self.assertEqual(Session(folder).world.creations,w.creations)

    def test_failed_mutations_are_safe(self):
        with tempfile.TemporaryDirectory() as folder:
            g=Session(folder)
            a=g.create(recipe(),'')
            b=g.create(dict(recipe(),name='星核'),'')
            revision=g.revision
            with self.assertRaises(ValueError):g.change_creation(1,recipe())
            with self.assertRaises(ValueError):g.change_creation(-1)
            g.capture=lambda *args:None
            with self.assertRaises(ValueError):g.change_creation(0)
            with self.assertRaises(ValueError):g.change_creation(0,dict(recipe(),steps=6))
            self.assertEqual(revision,g.revision)
            self.assertEqual(g.world.creations,[a,b])

    def test_bad_model_data(self):
        p=recipe()
        for bad in [dict(scale=True),dict(parts=p['parts']*13),dict(action=''),dict(steps=0),
                    dict(rules=[dict(when='使用',target='人口',delta=20)]),dict(xy=[200,0]),
                    dict(parts=[dict(p['parts'][0],kind='script')]),dict(code='print(42)')]:
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                creation.validate(dict(p,**bad))
