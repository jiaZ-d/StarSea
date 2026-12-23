"""Cross-system tests for societies, open protocols and ecological memory."""
import copy,tempfile,unittest
from pathlib import Path
import numpy as np
import civic,cultures,ecology,foodweb,institutions as inst,journeys,weave,residents
from simulation import World
from test_ecology import grown,seat
from test_journeys import market


def program(item='矿',job='拾晖师',product='流辉砂',target='邻地'):
    return dict(job=job,product=product,charter='归雁协约',account='寄羽',use='拆用',
                inputs=[dict(item=item,parts=1)],rules=[
        dict(action='共藏',stage=1,next=2,metric='工龄',op='>=',value=1,source='私库',target='公库',amount=100,delta=3),
        dict(action='投羽',stage=2,next=1,metric='权益',op='>=',value=3,source='公库',target=target,amount=100,delta=-3)])


def pending():
    w,edges=market()
    a,b=w.civic['towns']
    p=program()
    weave.register(w,a,p,'测试')
    x=a['works'][0]
    x['workers']=1
    b['pressure']=0.
    b['trust']=1.
    weave.advance(w,a,weave.catalog(w))
    x['workers']=0
    weave.advance(w,a,weave.catalog(w))
    civic.diplomacy(w,edges)
    return w,edges


def animal():
    w=grown(6,.55,mode='仙侠')
    s=seat(w,ecology.BY_NAME['玄鹿'],count=160)
    w.wildlife=[s]
    s['habit']=foodweb.instinct(s)
    s['habit'].update(energy=.95,cohesion=.92,rounds=80)
    w.energy=95
    w.rock[:]=.85
    return w,s


class OpenWorld(unittest.TestCase):
    def test_different_names_equal_mechanics(self):
        w,e=market()
        a,b=w.civic['towns']
        weave.register(w,a,program(),'测试')
        weave.register(w,b,program(job='凝光者',product='远岫'), '测试')
        self.assertEqual(weave.catalog(w)['远岫'],weave.catalog(w)['流辉砂'])
        self.assertEqual(weave.names(w)[9:],('拾晖师','凝光者'))

    def test_product_can_become_input(self):
        w,e=market()
        a=w.civic['towns'][0]
        weave.register(w,a,program(),'测试')
        weave.credit(a,'私库','流辉砂',3.)
        weave.register(w,a,program('流辉砂','筑梦人','星盘'),'测试')
        a['works'][0]['enabled']=False
        a['works'][1]['workers']=2
        weave.advance(w,a,weave.catalog(w))
        self.assertAlmostEqual(a['wares']['流辉砂']+a['commons']['星盘'],3.)
        self.assertEqual(weave.catalog(w)['星盘'],[0.,1.,0.])

    def test_real_workers(self):
        w,e=market()
        a=w.civic['towns'][0]
        weave.register(w,a,program(),'测试')
        w.step()
        self.assertGreater(a['jobs'][9],0)
        self.assertEqual(sum(a['jobs']),a['count'])
        self.assertEqual(int(sum(w._citizens[:,residents.JOB]==9)),a['jobs'][9])
        self.assertGreater(a['converted'][1],0.)

    def test_contract_replay_and_arrival(self):
        w,e=pending()
        trip,=journeys.active(w)
        a,b=w.civic['towns']
        self.assertTrue(a['works'][0]['pending'])
        self.assertEqual(a['rights']['寄羽'],0)
        self.assertEqual(weave.quantity(b,'流辉砂'),0)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'mid.npz'
            w.save(path)
            other=World.load(path)
        for state in (w,other):journeys.finish(state,civic.note)
        self.assertEqual(w.civic,other.civic)
        self.assertAlmostEqual(weave.quantity(b,'流辉砂'),trip['package']['amount'])
        self.assertEqual(a['works'][0]['done'],2)
        self.assertEqual(b['works'][0]['id'],0)

    def test_lost_route_refunds_rights_and_goods(self):
        w,e=pending()
        a=w.civic['towns'][0]
        w.height[:,w.size//2]=-.2
        w.terrain_changed()
        journeys.finish(w,civic.note)
        self.assertAlmostEqual(a['commons']['流辉砂'],.6)
        self.assertEqual(a['rights']['寄羽'],3)
        self.assertEqual(a['works'][0]['done'],1)
        self.assertNotIn('新物交割',w.civic['first'])

    def test_bad_program(self):
        for field,v in [('amount',110),('delta',-1),('next',3),('source','邻地'),('action','<abc>')]:
            p=program()
            p['rules'][0][field]=v
            with self.assertRaises(ValueError):weave.validate(p)
        with self.assertRaises(ValueError):weave.validate(program(item='流辉砂'))
        with self.assertRaises(ValueError):weave.validate(program(item='不存在'),set(weave.BASE))

    def test_mixed_goods_cannot_create_raw_material(self):
        w,e=market()
        t=w.civic['towns'][0]
        t['fuel']=80.
        p=program(target='民用')
        p['inputs'].append(dict(item='薪',parts=3))
        weave.register(w,t,p,'测试')
        before=[t[k] for k in inst.STOCKS]
        t['works'][0]['workers']=2
        weave.advance(w,t,weave.catalog(w))
        t['works'][0]['workers']=0
        weave.advance(w,t,weave.catalog(w))
        np.testing.assert_allclose(before,[t[k] for k in inst.STOCKS])

    def test_clan_independent_of_humanity(self):
        w,s=animal()
        for i in range(130):cultures.awaken(w)
        self.assertEqual(w.population,0)
        self.assertEqual(len(w.civic['clans']),1)
        civic.advance(w,10)
        t=w.civic['clans'][0]
        self.assertEqual(t['count'],s['count'])
        self.assertLessEqual(sum(t['jobs']),s['count'])
        self.assertEqual(len(w._citizens),0)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'a.npz'
            w.save(path)
            clone=World.load(path)
            self.assertEqual(clone.civic,w.civic)
        s['count']=0
        civic.advance(w,10)
        self.assertFalse(w.civic['clans'])

    def test_powerless_and_poor_world(self):
        w,s=animal()
        w.laws['power']=0
        for i in range(200):cultures.awaken(w)
        self.assertFalse(w.civic['clans'])
        w.laws['power']=150
        s['habit']['energy']=0.
        for i in range(200):cultures.awaken(w)
        self.assertFalse(w.civic['clans'])

    def test_independent_habits_and_pressure(self):
        w,s=animal()
        q=copy.copy(s)
        foodweb.fork(s,q)
        q['habit']['clock'][0]=0.
        self.assertNotEqual(s['habit']['clock'],q['habit']['clock'])
        old=w.plants.copy()
        foodweb.live(w,s,0,1.,0.)
        self.assertTrue(np.any(old>w.plants))
        self.assertGreater(s['habit']['alert'],.1)
        self.assertEqual(q['habit']['alert'],.1)

    def test_seed_requires_suitable_land_and_existing_plant(self):
        w,s=animal()
        i,j=s['xy'][1]+w.size//2,s['xy'][0]+w.size//2
        w.flora=np.zeros(w.height.shape,np.uint8)
        template=next(p for p in ecology.SPECIES if p['kind']=='植物')
        p=ecology.plant_record(w,template)
        p.update(niche=s['niche'],area=1)
        w.flora[i,j]=1
        w.flora_kinds=[p]
        h=s['habit']
        h['seed']=[1,4]
        w.plants[i+1,j]=.01
        foodweb.disperse(w,h,[(i+1,j)])
        self.assertEqual(p['area'],1)
        w.plants[i+1,j]=.55
        import unittest.mock as mock
        with mock.patch('ecology.fitness',return_value=1.):
            foodweb.disperse(w,h,[(i+1,j)])
            foodweb.disperse(w,h,[(i+1,j)])
        self.assertEqual(p['area'],2)
        self.assertEqual(h['spread'],1)
        self.assertEqual(int((w.flora==1).sum()),2)
