"""End-to-end checks for the living register, resources and model authority."""
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
import numpy as np

import advisor
import civic
import council
import economy
import journeys
import skirmish
import residents as r
import rules
from game import Session
from simulation import World,FARMS
from test_council import village


def pair():
    w=World(55)
    w.year=w.viable=FARMS
    w.height[:]=.06
    w.moist[:]=.55
    w.plants[:]=.76
    w.micro[:]=1.
    n=w.size//2
    for x in (n-6,n+6):w.people[n-2:n+3,x-2:x+3]=.65
    w.knowledge=60
    w.step()
    return w


def answer(g):
    for _ in range(100):
        v=g.result()
        if v is not None:return v
        time.sleep(.01)
    raise AssertionError('no reply')


class Society(unittest.TestCase):
    def test_lives_relationships_and_aging(self):
        w=pair()
        a=w._citizens
        self.assertEqual(w.population,len(a))
        self.assertEqual(len(a),len(np.unique(a[:,r.ID])))
        self.assertTrue(np.any(a[:,r.KIN]>0))
        self.assertTrue(np.any(a[:,r.FRIEND]>0))
        self.assertTrue(np.all(a[:,r.FRIEND]!=a[:,r.ID]))
        self.assertTrue(np.all((w.year-a[:,r.BORN])<a[:,r.SPAN]))
        old=a.copy()
        uid=a[0,r.ID]
        a[0,r.SPAN]=w.year-a[0,r.BORN]+1
        w.step()
        self.assertNotIn(uid,w._citizens[:,r.ID])
        self.assertTrue(len(np.intersect1d(old[:,r.ID],w._citizens[:,r.ID]))>30)
        self.assertEqual(w.population,len(w._citizens))
        row=w._citizens[0]
        self.assertIn(row[r.ID],r.household(w,row[r.X],row[r.Y])[:,r.ID])
        w.paused=True
        before=w._citizens.copy()
        w.step()
        np.testing.assert_array_equal(w._citizens,before)

    def test_no_cross_water_trade(self):
        w=pair()
        self.assertTrue(w.civic['ties'])
        w.height[:,w.size//2]=-.2
        w.step()
        self.assertEqual(len(w.civic['towns']),2)
        self.assertFalse(w.civic['ties'])

    def test_conservation_and_bankruptcy(self):
        w=pair()
        for _ in range(15):
            w.step()
            total=np.zeros(3)
            for t in w.civic['towns']:
                stock=np.array([t[k] for k in economy.STOCKS])
                np.testing.assert_allclose(stock,np.array(t['opening'])+t['output']+t['exchange']-t['used'],atol=1e-7)
                self.assertTrue((stock>=0).all())
                self.assertGreaterEqual(t['deposit'],0)
                self.assertEqual(sum(t['jobs']),t['count'])
                total+=t['exchange']
            # A newly dispatched shipment has left the stock ledger.
            for trip in journeys.active(w):total+=np.sum(trip['cargo'],axis=0)
            np.testing.assert_allclose(total,0,atol=1e-8)
        self.assertTrue(w.civic['towns'])
        t=w.civic['towns'][0]
        t.update(ore=0.,fuel=0.,food=0.)
        idx=np.flatnonzero(w._citizens[:,r.TOWN]==t['id'])
        economy.consume(w,t,idx,10)
        self.assertEqual(t['hunger'],1.)
        cap=np.ones_like(w.people)
        civic.pressure(w,cap)
        self.assertLess(cap.min(),1.)
        self.assertEqual(cap[0,0],1.)
        self.assertTrue(np.all((w._citizens[idx,r.MEM]&1)>0))

    def test_trade_tension_war_truce(self):
        w=pair()
        a,b=w.civic['towns']
        a.update(food=0.,ore=150.,fuel=0.,hunger=0.)
        b.update(food=500.,ore=0.,fuel=300.,hunger=0.)
        start=[a[k]+b[k] for k in economy.STOCKS]
        edge=[(a['id'],b['id'])]
        w.civic['ties']={}
        civic.diplomacy(w,edge)
        journeys.finish(w,civic.note)
        np.testing.assert_allclose(start,[a[k]+b[k] for k in economy.STOCKS])
        rel=next(iter(w.civic['ties'].values()))
        self.assertEqual(rel['completed'],1)
        a['intent']={}
        a['genes'][12]=1.
        a.update(hunger=1.,pressure=.65,trust=0.)
        civic.diplomacy(w,edge)
        self.assertEqual(rel['war'],skirmish.HOURS)
        for _ in range(rel['trip']['duration']-1):
            civic.diplomacy(w,edge)
            self.assertEqual(a['loss'],0)
        journeys.finish(w,civic.note)
        self.assertGreater(a['loss'],0)
        self.assertGreater(rel['truce'],0)
        self.assertEqual(rel['war'],0)

    def test_authority_and_rollback(self):
        with TemporaryDirectory() as tmp:
            g=Session(tmp)
            w=village(g.world)
            t=w.civic['towns'][0]
            node=g.capture('方针前')
            before=w._citizens.copy()
            g.govern(t['id'],['兴学','工造'])
            g.strategy_auto=True
            g.step()
            self.assertEqual(t['policy'],'兴学')
            self.assertEqual(t['order']['left'],11)
            g.rewind(node['key'])
            self.assertFalse(g.strategy_auto)
            self.assertIsNone(g.world.civic['towns'][0]['order'])
            np.testing.assert_array_equal(g.world._citizens,before)

    def test_switching_cosmology_preserves_mine_yields(self):
        w=pair()
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'switch.npz'
            for mode in ('仙侠','自然','玄幻','科技'):
                w.laws['mode']=mode
                w.reshape(mode)
                w.step()
                w.save(path)
                copy=World.load(path)
                np.testing.assert_array_equal(copy.rock,w.rock)
                copy.step()
                w.step()
                self.assertEqual(w.civic,copy.civic)
                np.testing.assert_array_equal(copy.field(),w.field())

    def test_stage_boundary_replay(self):
        w=pair()
        t=w.civic['towns'][0]
        civic.enact(w,t['id'],['屯田','工造'],'','玩家')
        for _ in range(6):w.step()
        self.assertEqual(t['policy'],'屯田')
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'world.npz'
            w.save(path)
            replay=World.load(path)
            for _ in range(6):
                w.step()
                replay.step()
                np.testing.assert_array_equal(w._citizens,replay._citizens)
                self.assertEqual(w.civic,replay.civic)
        self.assertEqual(t['policy'],'工造')
        self.assertIsNone(t['order'])

    def test_manual_and_stale_proposal(self):
        for raw in ('{"first":"飞升","second":"通商","reason":"好"}',
                    '{"first":"守土","second":"兴学","reason":"好","food":80}'):
            with self.assertRaises(ValueError):advisor.parse(raw,'strategy')
        with TemporaryDirectory() as tmp,patch.object(advisor,'request',return_value=(
                dict(first='屯田',second='工造'),'民以食为天')) as request:
            g=Session(tmp)
            w=village(g.world)
            t=w.civic['towns'][0]
            g.ask('strategy',uid=t['id'])
            self.assertEqual(answer(g)[0],'strategy')
            self.assertIsNone(t['order'])
            self.assertNotIn('citizens',str(request.call_args))
            g.strategy_auto=True
            g.ask('strategy',uid=t['id'],automatic=True)
            t['war']=True
            self.assertIn('未采纳',answer(g)[1])
            self.assertIsNone(t['order'])
            g.ask('strategy',uid=t['id'],automatic=True)
            self.assertEqual(answer(g)[0],'notice')
            self.assertEqual(t['order']['left'],12)
            self.assertEqual(t['order']['source'],'主模型')
            g.govern(t['id'])
            self.assertIsNone(t['order'])
            self.assertFalse(g.strategy_auto)
            with self.assertRaises(ValueError):
                g.configure(dict(g.config,url='https://example.org/v1'),'',False,strategy_auto=True)

    def test_plan_guides_local_ballot(self):
        with TemporaryDirectory() as tmp,patch.object(advisor,'request',side_effect=[
                    (dict(first='兴学',second='守土'),'重视教育'),
                    (dict(action='传授技艺'),'传授知识')]) as call:
            g=Session(tmp)
            w=village(g.world)
            w.knowledge=50
            g.configure(dict(g.config,council_model=advisor.SMALL),'ollama',False,council_auto=True,strategy_auto=True)
            w.steps=1
            g.step()
            self.assertEqual(answer(g)[0],'notice')
            for _ in range(5):g.step()
            self.assertEqual(answer(g)[0],'notice')
            self.assertEqual(call.call_args_list[0].args[0]['model'],advisor.LOCAL_MODEL)
            self.assertEqual(call.call_args_list[1].args[0]['model'],advisor.SMALL)
            self.assertEqual(call.call_args_list[1].args[3]['治理方针'],'兴学')
            self.assertEqual(w.project['action'],'传授技艺')
