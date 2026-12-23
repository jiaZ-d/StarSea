"""Regression tests for settlements, populations and upright people."""
from pathlib import Path
import tempfile
import unittest
import numpy as np

import chronicle
import ecology
import fauna
import intent
from simulation import FARMS, UNIT, World


class HabitatTests(unittest.TestCase):
    def setUp(self):
        self.w=w=World(42)
        w.viable=FARMS
        w.steps=230
        w.moist[:]=.48
        w.height[:]=w.sea+.045
        w.plants[:]=.65
        w.people.fill(0)
        self.k=w.size//2
        self.deer=ecology.BY_NAME['梅花鹿']

    def test_a_new_species_is_born_here(self):
        w,k=self.w,self.k
        w.people[k-10:k+11,k-10:k+11]=.85
        ecology.arrive(w)
        self.assertTrue(w.wildlife)
        s=w.wildlife[0]
        self.assertEqual(ecology.status(w,s),'新诞生')
        self.assertEqual(s['how'],'诞生')
        self.assertEqual(w.events[-1]['title'],s['name']+'诞生')
        self.assertNotIn('迁入',w.events[-1]['story'])
        x,y=s['xy']
        self.assertFalse(ecology.near_people(ecology.settlements(w),k+y,k+x,5))

    def test_centre_of_good_land_is_not_a_building(self):
        fit=np.ones((11,11),'f')
        fit[2:9,2:9]=0
        self.assertGreater(fit[ecology.middle(fit)],0)

    def test_old_chronicle_and_occupied_home(self):
        w,k=self.w,self.k
        s,_=ecology.settle(w,self.deer,[0,0],'wild')
        s.update(how='迁入',leader='云遥')
        chronicle.emit(w,'arrival-1-230',[0,0],'梅花鹿现身','梅花鹿自远方迁入林间。林缘的鹿群。')
        w.people[k-8:k+9,k-8:k+9]=.8
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'world.npz'
            from save_fixtures import save_legacy
            save_legacy(w,path)
            loaded=World.load(path)
            event=loaded.events[-1]
            self.assertEqual(event['title'],'梅花鹿诞生')
            self.assertEqual(event['story'],'本世界的第一群梅花鹿在林间诞生。林缘的鹿群。')
            for key in ('xy','id','year'):
                self.assertEqual(event[key],w.events[-1][key])
            herd=loaded.wildlife[0]
            self.assertEqual((herd['leader'],herd['how']),('云遥','诞生'))
            self.assertGreater(max(map(abs,herd['xy'])),8+ecology.HOME_CLEARANCE)
            loaded.save(path)
            again=World.load(path)
            self.assertEqual(again.events,loaded.events)
            self.assertEqual(again.wildlife,loaded.wildlife)

    def test_growth_of_town_and_formation_edges(self):
        w,k=self.w,self.k
        s,_=ecology.settle(w,self.deer,[0,0],'wild')
        w.people[k-12:k+13,k+5:k+19]=1
        motion=fauna.Motion()
        for t in range(0,80,2):
            groups,herds=fauna.layout(w,(0,0),.1,None,motion,t,.02,steps=w.steps+t)
            self.assertEqual(len(herds),1)
            rows=groups['鹿'][0]
            self.assertEqual(len(rows),min(s['count'],10))
            self.assertTrue(np.all(rows[:,0]*UNIT<2.5))
        w.people[k-5:k+6,k-5:k+6]=.85
        w.steps+=1
        intent.advance_fauna(w)
        x,y=s['xy']
        self.assertFalse(ecology.near_people(ecology.settlements(w),y+k,x+k,5))

    def test_spine_and_feet_have_independent_roots(self):
        pivot,axis=fauna.rig('人')
        self.assertTrue(.38<pivot[0,2]<.48)
        self.assertEqual(tuple(axis[[0,3,4],3]),(-1,-1,-1))
        self.assertEqual(tuple(axis[[1,2,13],3]),(0,0,0))
        t=np.linspace(0,10,51)
        for act in fauna.VILLS:
            pose=fauna.human_pose(act,t,t,t)
            self.assertLessEqual(abs(pose[:,0]).max(),34 if act=='劳作' else 6)
            for leg in (3,4):
                np.testing.assert_allclose(pose[:,leg]+pose[:,leg+4]+pose[:,leg+8],0,atol=1e-5)
