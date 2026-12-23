import json
import time
import unittest
from unittest.mock import patch
from tempfile import TemporaryDirectory
import numpy as np
import advisor
import intent
import landform
from game import Session
from simulation import World, TILE, mean4


class TerrainTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.g=Session(temp.name)
        self.w=self.g.world

    def test_commands(self):
        self.assertEqual(landform.parse('让西北缓慢下沉'),('西北','下沉',False))
        self.assertEqual(landform.parse('东方沉积法则'),('东方','沉积',True))
        self.assertEqual(landform.parse('解除东域地形法则'),('东方','解除',True))
        for phrase in ('地势平坦','崇山峻岭','地形起伏120%','北方出现一群雪狼','仙侠，气温降低'):
            self.assertIsNone(landform.parse(phrase))

    def test_slope_transport(self):
        w=self.w
        w.height.fill(.1)
        w.height[30,30]=.25
        w.moist.fill(.8)
        w.rock.fill(.21)
        before=w.height.sum(dtype=float)
        w.step()
        self.assertLess(w.height[30,30],.25)
        self.assertGreater(w.height[30,29],.1)
        self.assertAlmostEqual(w.height.sum(dtype=float),before,places=5)
        h=w.height
        p=np.pad(h,1,mode='edge')
        np.testing.assert_array_equal(mean4(h),(p[2:,1:-1]+p[:-2,1:-1]+p[1:-1,:-2]+p[1:-1,2:])*.25)

    def test_biology(self):
        control=World(42)
        control.step()
        w=self.w
        intent.apply(w,intent.parse('北方出现一群雪狼'))
        x,y=w.wildlife[0]['xy']
        w.plants[0,0]=1
        w.people[1,1]=1
        w.step()
        delta=w.height-control.height
        self.assertLess(delta[y+w.size//2,x+w.size//2],0)
        self.assertNotEqual(delta[0,0],0)
        self.assertNotEqual(delta[1,1],0)

    def test_herd_home_is_a_hollow_not_a_well(self):
        w=self.w
        w.height.fill(.2)
        w.wildlife.append(dict(name='玉面狐',count=700,kind='种群',form='狼',habitat='广适',region='全境',
                               xy=[3,-4],born=0,stock=700.,origin='baseline',leader='岚羽'))
        i,j=w.size//2-4,w.size//2+3
        curvature=np.zeros_like(w.height)
        for _ in range(1500):
            landform.advance(w,curvature)
        h=w.height
        ring=lambda:min(h[i-1,j],h[i+1,j],h[i,j-1],h[i,j+1])
        self.assertGreater(ring()-h[i,j],0)
        self.assertLessEqual(ring()-h[i,j],landform.TREAD)
        # A save written while the hollow was unbounded carried a well.
        h[i,j]=ring()-.07
        from save_fixtures import save_legacy
        save_legacy(w,self.g.savefile)
        h=World.load(self.g.savefile).height
        self.assertLessEqual(ring()-h[i,j],landform.TREAD)

    def test_gradient_and_law(self):
        w=self.w
        ref=World(42)
        before=w.height.copy()
        self.g.relief(*landform.parse('北方逐渐隆起'))
        np.testing.assert_array_equal(w.height,before)
        w.step()
        ref.step()
        np.testing.assert_array_equal(w.height[:w.size//2],ref.height[:w.size//2])
        for _ in range(23):
            w.step()
            ref.step()
        self.assertFalse(w.relief_jobs)
        self.assertGreater((w.height-ref.height)[-10:].mean(),.02)
        # Sea level couples distant regions through the global water mean.
        np.testing.assert_allclose(w.height[:10],ref.height[:10],atol=.00005)
        np.testing.assert_array_equal(w.height,w.field()[:,:,0])
        self.g.relief('南方','下沉',True)
        for _ in range(30):
            w.step()
            ref.step()
        self.assertLess((w.height-ref.height)[:10].mean(),-.008)
        before=w.height.copy()
        self.g.relief('南方','解除',True)
        self.assertFalse(w.relief_rules)
        np.testing.assert_array_equal(w.height,before)

    def test_saved_transition_and_expansion(self):
        w=self.w
        w.height+=.018
        w.recast(.75)
        self.g.relief('北方','沉积',True)
        self.g.relief('南方','隆起',False)
        for _ in range(4):w.step()
        old=w.height.copy()
        w.expand()
        np.testing.assert_array_equal(w.height[TILE:-TILE,TILE:-TILE],old)
        self.g.save()
        other=World.load(self.g.savefile)
        for a in (w,other):
            for _ in range(3):a.step()
            a.laws['mode']='科技'
            a.reshape('科技')
            for _ in range(12):a.step()
            self.assertGreater((a.height-a._bed).mean(),.012)
        np.testing.assert_array_equal(other.height,w.height)
        self.assertEqual(other.relief_jobs,w.relief_jobs)
        self.assertEqual(other.relief_rules,w.relief_rules)

    def test_model_respects_regional_law(self):
        other=World(42)
        for w in (self.w,other):
            landform.change(w,'北方','沉积',True)
        landform.change(self.w,'东方','下沉',model=True,strength=2)
        self.w.step()
        other.step()
        np.testing.assert_array_equal(other.height[-10:],self.w.height[-10:])
        self.assertLess(self.w.height[0,-1],other.height[0,-1])

    def test_legacy_mid_transition(self):
        w=self.w
        w.recast(.45)
        for _ in range(3):w.step()
        meta,arrays=w.snapshot()
        arrays.pop('bed')
        arrays['shape_from']=World(w.seed).height
        World.write((meta,arrays),self.g.savefile)
        loaded=World.load(self.g.savefile)
        np.testing.assert_array_equal(w.height,loaded.height)
        for _ in range(9):
            loaded.step()
            w.step()
        np.testing.assert_allclose(w.height,loaded.height,atol=1e-6)

    def test_contract(self):
        valid=dict(region='北方',action='隆起',strength=2,reason='山地')
        raw=json.dumps(valid)
        self.assertEqual(advisor.parse(raw,'terrain')[0]['strength'],2)
        for bad in [dict(region='全境'),dict(action='地震'),dict(strength=True),
                    dict(strength=2.0),dict(strength=3),dict(left=10),
                    dict(reason='长'*51),dict(reason='<b>'),dict(reason='  ')]:
            with self.assertRaises(ValueError):
                advisor.parse(json.dumps(valid|bad),'terrain')
        for bad in (raw[:-1]+',"strength":1}',raw+'x','[]','{}'):
            with self.assertRaises(ValueError):
                advisor.parse(bad,'terrain')

    def test_local_only(self):
        for override in (dict(url='https://example.org/v1'),dict(url=advisor.LOCAL+'@example.org'),
                         dict(model='qwen3:cloud')):
            config=advisor.CONFIG|override
            with self.assertRaises(ValueError):
                self.g.configure(config,'',False,True)
            with self.assertRaises(ValueError):
                advisor.request(config,'','terrain',{})

    def test_periodic_failure_retry_pause_and_model_limits(self):
        g=self.g
        def poll():
            for _ in range(200):
                if not g.busy:break
                time.sleep(.005)
                g.result()
            self.assertFalse(g.busy)
        proposal=(dict(region='南方',action='下沉',strength=2),'地壳活动')
        with patch('advisor.request',side_effect=[OSError(),proposal,proposal]) as api:
            g.terrain_auto=True
            for _ in range(15):g.step()
            poll()
            self.assertTrue(g.terrain_auto)
            self.assertFalse(self.w.relief_jobs)
            for _ in range(30):g.step()
            g.paused=True
            g.paused=False
            poll()
            self.assertFalse(self.w.relief_jobs)
            for _ in range(30):g.step()
            poll()
            self.assertEqual(api.call_count,3)
            self.assertEqual(self.w.relief_jobs['南方']['left'],8)
            for _ in range(8):g.step()
            self.assertFalse(self.w.relief_jobs)
            self.assertFalse(self.w.relief_rules)

    def test_late_reply_and_rewind(self):
        g=self.g
        g.terrain_auto=True
        g.busy=('terrain',g.revision,0,True,self.w.rings)
        g.answers.put((g.busy,(dict(region='东方',action='下沉',strength=1),'地壳活动'),None))
        g.relief('东方','隆起',True)
        g.result()
        self.assertFalse(self.w.relief_jobs)
        key=self.w.nodes[-1]['key']
        g.relief('东方','解除',True)
        g.rewind(key)
        self.assertFalse(g.terrain_auto)
        self.assertEqual(g.world.relief_rules,{'东方':'隆起'})
