"""Policies are data. Verify outcomes and invariants independently of a model."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import unittest
import numpy as np
import civic,adaptation,journeys,institutions as inst,residents as r,advisor
from simulation import World
from game import Session
from test_journeys import market,stock
from test_civic import pair,answer
from test_council import village


def clause(when=(),**terms):
    return dict(when=[dict(metric=k,op=op,value=v) for k,op,v in when],
                change=[dict(effect=k,amount=v) for k,v in terms.items()])


def plan(*clauses):
    return dict(name='无名',period=3,clauses=list(clauses))


def gift():
    w,e=market()
    a,b=w.civic['towns']
    for t in (a,b):
        t.update(food=0.,fuel=0.,pressure=0.,genes=[0.]*13)
    inst.adopt(a,plan(clause(送出矿=100,亲近=100)),'test','')
    inst.prepare(w,a)
    return w,e,a,b


class Institutions(unittest.TestCase):
    def test_no_special_names_or_untrusted_actions(self):
        w,e=market()
        a,b=w.civic['towns']
        for name in ('屯田','观潮','XYZ'):
            p=plan(clause(传艺=47))
            p['name']=name
            a['customs']=[]
            inst.adopt(a,p,'test','')
            self.assertEqual(inst.evaluate(a),{'传艺':47})
        for p in (plan(clause(直接开战=1)),plan(clause(传艺=101)),plan(clause(记忆=True)),
                  plan(clause([('粮','!=',5)],耕作=2)),plan(clause(亲近=0)),dict(plan(clause(传艺=9)),code='pass')):
            with self.assertRaises(ValueError):inst.adopt(a,p,'test','')

    def test_reject_unreachable_and_ambiguous_directions(self):
        for c in (clause(送出矿=-10),clause([('期龄','>=',4)],亲近=7),
                  clause([('记忆','>=',1)],记忆=1),clause([('薪','>=',44),('薪','<=',10)],采薪=40)):
            with self.assertRaises(ValueError):inst.validate(plan(c))

    def test_age_memory_expiry_and_replay(self):
        w=pair()
        t=w.civic['towns'][0]
        p=plan(clause([('期龄','<=',1)],记忆=4,传艺=40),
               clause([('记忆','>=',4),('期龄','>=',2)],采矿=-35))
        inst.adopt(t,p,'test','时序')
        w.step()
        self.assertEqual(t['intent'],{'记忆':4,'传艺':40})
        self.assertEqual(t['customs'][0]['memory'],4)
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/'mid.npz'
            w.save(path)
            replay=World.load(path)
        for i in range(3):
            w.step()
            replay.step()
            self.assertEqual(w.civic,replay.civic)
            self.assertEqual(t['intent'],{'采矿':-35} if i<2 else {})
        self.assertFalse(t['customs'])
        self.assertEqual(t['experiments'][0]['生效期数'],3)

    def test_neighbor_condition_same_peer_once(self):
        w,e=market()
        a,b=w.civic['towns']
        inst.adopt(a,plan(clause([('邻粮','>=',100),('付矿','>=',4)],记忆=3,行商=14)),'test','')
        x=dict(邻粮=400,付矿=1)
        y=dict(邻粮=30,付矿=7)
        self.assertFalse(inst.evaluate(a,neighbors=[x,y]))
        y['邻粮']=500
        self.assertEqual(inst.evaluate(a,neighbors=[x,y,y])['行商'],14)
        inst.finish(w)
        self.assertEqual(a['customs'][0]['memory'],3)

    def test_recipient_can_refuse(self):
        w,e,a,b=gift()
        b.update(ore=0.)
        inst.adopt(b,plan(clause(送出矿=100)),'test','')
        civic.diplomacy(w,e)
        self.assertFalse(journeys.active(w))

    def test_gift_booked_only_on_delivery(self):
        w,e,a,b=gift()
        before=stock(w)
        civic.diplomacy(w,e)
        trip,=journeys.active(w)
        rel=next(iter(w.civic['ties'].values()))
        self.assertEqual(trip['aid'],[0,1])
        self.assertNotIn('completed',rel)
        np.testing.assert_allclose(before,stock(w)+trip['cargo'])
        journeys.finish(w,civic.note)
        self.assertEqual(rel['completed'],1)
        self.assertEqual(rel['last_cargo'],trip['cargo'])
        self.assertIn('aid',b['accounts'])
        np.testing.assert_allclose(before.sum(axis=0),stock(w).sum(axis=0))

    def test_interrupted_gift_no_false_event(self):
        w,e,a,b=gift()
        before=stock(w)
        civic.diplomacy(w,e)
        w.height[:,w.size//2]=-.2
        w.terrain_changed()
        civic.diplomacy(w,e)
        self.assertNotIn('aid',b.get('accounts',[]))
        self.assertFalse(journeys.active(w))
        np.testing.assert_allclose(before,stock(w))

    def test_unequal_explicit_preferences(self):
        w=pair()
        t=w.civic['towns'][0]
        civic.enact(w,t['id'],['兴学','屯田'],'','玩家')
        inst.adopt(t,plan(clause(师承=-100,传艺=90)),'test','')
        w.step()
        self.assertEqual(t['policy'],'兴学')
        self.assertEqual(t['intent']['师承'],-100)
        self.assertEqual(t['law'],'自治')

    def test_same_state_different_experience_changes_decision(self):
        import copy
        w=pair()
        t=w.civic['towns'][0]
        left,right=copy.deepcopy(t),copy.deepcopy(t)
        for side,sign in ((left,1),(right,-1)):
            side['experience']=[dict(state=inst.context(side),work=[0.,0.,0.,0.,1.,0.,0.],
                                     genes=[.8]*13,delta=sign*.4) for _ in range(4)]
            inst.prepare(w,side)
        self.assertGreater(left['genes'][11],right['genes'][11])
        self.assertNotEqual(left['allocation'],right['allocation'])
        self.assertFalse(t['experience'])

    def test_model_manual_and_stop(self):
        with TemporaryDirectory() as tmp, patch('advisor.request',return_value=(plan(clause(留薪=60)),'理由')):
            g=Session(tmp)
            t=village(g.world).civic['towns'][0]
            g.paused=True
            g.ask('customs',uid=t['id'])
            kind,payload=answer(g)
            self.assertEqual(kind,'customs')
            self.assertFalse(t.get('customs'))
            g.institution(*payload)
            self.assertEqual(len(t['customs']),1)
            g.institution(t['id'],stop=0)
            self.assertFalse(t['customs'])

    def test_model_stale_and_rewind(self):
        with TemporaryDirectory() as tmp, patch('advisor.request',return_value=(plan(clause(耕作=7)),'理由')):
            g=Session(tmp)
            t=village(g.world).civic['towns'][0]
            node=g.capture('前')
            g.customs_auto=True
            g.ask('customs',uid=t['id'],automatic=True)
            g.paused=True
            self.assertEqual(answer(g)[0],'notice')
            self.assertFalse(t.get('customs'))
            g.paused=False
            g.ask('customs',uid=t['id'],automatic=True)
            self.assertEqual(answer(g)[0],'notice')
            self.assertEqual(len(t['customs']),1)
            g.rewind(node['key'])
            self.assertFalse(g.customs_auto)
            self.assertFalse(g.world.civic['towns'][0].get('customs'))

    def test_invalid_save_and_remote_blocked(self):
        w=pair()
        t=w.civic['towns'][0]
        inst.adopt(t,plan(clause(耕作=11)),'test','')
        t['customs'][0]['hits']=[7]
        with TemporaryDirectory() as d:
            p=Path(d)/'m.npz'
            w.save(p)
            with self.assertRaises(ValueError):World.load(p)
            with self.assertRaises(ValueError):
                Session(d).configure(dict(advisor.CONFIG,url='https://example.org/v1'),'',False,customs_auto=True)

    def test_parent_is_a_preference_not_a_command(self):
        people=np.zeros((2,12),np.int64)
        people[:,r.ID]=[8,10]
        people[1,r.KIN]=8
        people[0,r.JOB]=4
        scores=np.zeros((2,7))
        scores[1,0]=1.
        parent,valid=adaptation.mentor({},people,np.array([46,20]),scores)
        self.assertTrue(valid[1])
        self.assertGreater(scores[1,3],0.)
        self.assertEqual(np.argmax(scores[1]),0)
        people[1,r.KIN]=7
        self.assertFalse(adaptation.mentor({},people,np.array([46,20]),scores)[1].any())

