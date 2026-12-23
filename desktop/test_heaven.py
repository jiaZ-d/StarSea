"""Invariants of the daylight realm, independent of the mortal clock."""
import unittest
from types import SimpleNamespace
import numpy as np
import atmosphere
import firmament
import heaven
import palace


class Heaven(unittest.TestCase):
    def test_high_sun(self):
        self.assertEqual(firmament.sky(15)[3],0.)
        for t in np.arange(14,16,1/96):
            light=firmament.high_sun(t)
            self.assertGreater(light[2],.5)
            self.assertAlmostEqual(np.linalg.norm(light),1.)
            np.testing.assert_allclose(light,firmament.high_sun(t+1))
        self.assertGreater(np.linalg.norm(firmament.high_sun(15)-firmament.high_sun(15.5)),.2)

    def test_islands_outside_sky(self):
        w=SimpleNamespace(laws=dict(mode='仙侠',power=100),
                          dao={'islands':[dict(soul=1,xy=[0,0],direction=[.8,0.,.6],layer=0)]})
        view=SimpleNamespace(game=SimpleNamespace(world=w))
        for detail in (False,True):
            mesh=heaven.model(detail)
            self.assertEqual(mesh.shape[1],10)
            self.assertEqual(len(mesh)%3,0)
            self.assertTrue(np.isfinite(mesh).all())
            self.assertIn(9,mesh[:,9])  # Falls are present at both distances.
            for w.radius in (1.,5/3,3.):
                p=palace.anchor(view,-1)
                self.assertGreater(p[2],.9)
                self.assertGreater(np.linalg.norm(p+mesh[:,:3],axis=1).min(),1.62*w.radius)
        w.dao['islands'].clear()
        self.assertIsNone(palace.anchor(view,-1))

    def test_orbit(self):
        self.assertGreater(palace.clearance(0,.046),.14)
        self.assertLess(palace.clearance(0,-.12),.06)
        self.assertEqual(atmosphere.daylight(.32,full=.32),1.)
        self.assertEqual(atmosphere.daylight(.64,full=.32),0.)

    def test_cloud_texture(self):
        volume=atmosphere.cloud_volume()
        self.assertEqual(volume.shape,(96,96,96))
        self.assertEqual(volume.dtype,np.uint8)
        self.assertGreater(volume.std(),10.)
