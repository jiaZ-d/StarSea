"""Checks on shipped skins, pose geometry and old wildlife records."""
import math
import unittest

import numpy as np

import fauna
import intent
from simulation import World


class Anatomy(unittest.TestCase):
    def test_old_bison_record_retains_its_family_and_appears_at_human_scale(self):
        w=World(42)
        w.height.fill(.03)
        w.wildlife=[dict(name='野牛',key='bison',form='鹿',kind='种群',
                         count=169,xy=[0,0],scale=1.4)]
        groups,herds=fauna.layout(w,np.zeros(2),.03,None,fauna.Motion(),0.,1/30.)
        self.assertEqual(w.wildlife[0]['form'],'鹿')
        self.assertEqual(herds[0]['mesh'],'野牛')
        rows,pose=groups['野牛']
        self.assertEqual(len(rows),10)
        self.assertLess(rows[-1,3],rows[0,3])
        hump=fauna.model('野牛')[0][0][:,2].max()*rows[0,3]
        human=fauna.model('人')[0][0][:,2].max()*.006
        self.assertTrue(.8<hump/human<1.06)
        self.assertGreater(np.ptp(pose[:,13]),.5)
        self.assertNotEqual(herds[0]['act'],'嬉戏')

    def test_player_descriptions_use_species_not_family_mesh(self):
        for prompt,mesh in [('北方出现一群野牛','野牛'),('南方诞生一头野牛','野牛'),
                            ('东方出现一只雪兔','雪兔'),('西方出现一匹野马','野马'),
                            ('出现一只东北虎','虎')]:
            self.assertEqual(fauna.appearance(intent.parse(prompt)),mesh)
        self.assertEqual(fauna.appearance(dict(form='鹿',name='雪微',species='野牛')),'野牛')

    def test_packaged_mesh_directory(self):
        import runpy
        import sys
        from pathlib import Path
        from unittest.mock import patch
        with patch.object(sys,'_MEIPASS','bundle',create=True):
            package=runpy.run_path(fauna.__file__)
            self.assertEqual(package['BAKED'],Path('bundle/blender/fauna'))

    def test_all_skins_and_bone_chains(self):
        for mesh in fauna.SKINS:
            (v,f),(pivot,axis)=fauna.model(mesh)
            self.assertTrue(len(v)>3000 and f.max()<len(v) and f.min()>=0,mesh)
            self.assertTrue(np.isfinite(v).all())
            np.testing.assert_allclose(v[:,10]+v[:,12],1.,atol=1e-5)
            for bone in np.unique(v[:,[9,11]]).astype(int):
                for _ in range(4):
                    if bone<0:break
                    bone=int(axis[bone,3])
                self.assertEqual(bone,-1,mesh)

    def test_support_and_recovery_on_flat_ground(self):
        phase=np.linspace(0,math.tau,121)
        for mesh in fauna.SKINS:
            pose=fauna.grounded_pose(mesh,'游走',phase,phase,phase/math.tau)
            self.assertTrue(np.isfinite(pose).all())
            for i in range(4):
                hip,knee,ankle=fauna.rig(mesh)[0][[i+1,i+5,i+9]][:,[0,2]]
                def down(v,a):
                    return np.linalg.norm(v)*np.cos(math.atan2(v[0],-v[1])+np.radians(a))
                hip_angle=pose[:,1+i]
                knee_angle=hip_angle+(-1 if i<2 else 1)*pose[:,5+i]
                height=hip[1]+pose[:,30]-down(knee-hip,hip_angle)-down(ankle-knee,knee_angle)-ankle[1]
                self.assertGreaterEqual(height.min(),-.0001,mesh)
                self.assertGreater(height.max(),.075,mesh)
                self.assertGreater(np.count_nonzero(abs(height)<.001),55,mesh)

    def test_motion_turn_and_pause(self):
        m=fauna.Motion()
        key=(0,1,'野牛')
        m.trails[key]=(1.,0.,0.,math.pi-.01,.5,0.)
        args=(key,-.02,-.001,-math.pi+.03,.005,.5)
        self.assertEqual(m.steer(*args,1.,0.,'游走'),m.trails[key][1:])
        x,y,yaw,phase,stride=m.steer(*args,1.03,.03,'游走')
        self.assertLess(abs(yaw-math.pi),.08)
        self.assertTrue(0<math.hypot(x,y)<.0001)
        self.assertAlmostEqual((phase-.5)*2.*stride*.005/(math.tau*.62),math.hypot(x,y))

    def test_nearby_trunk_kept_clear(self):
        w=World(30)
        w.plants.fill(1.)
        x,y,_=fauna.trunks(w.seed,0,0)[4][4]
        a,b=fauna.avoid_trees(w,x,y,.004,0.)
        self.assertGreater(math.hypot(a-x,b-y),.001)
