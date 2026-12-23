import unittest
import numpy as np

import ecology
import housing
from simulation import TILE, UNIT, World


class LandscapeTest(unittest.TestCase):
    def setUp(self):
        self.w=World(42)
        self.a=self.w.field()
        self.a[:,:,0]=.045
        self.a[:,:,1]=.42
        self.a[:,:,3]=1
        self.w.regional=np.zeros_like(self.a)

    def survey(self,knowledge=150,settled=True,lod=4):
        return housing.survey(self.a,self.a,1,[(0,0,lod)],0,42,settled,knowledge,'仙侠',80,self.w)

    def test_terrain_detail_and_boundary(self):
        y=np.linspace(-1,1,400)
        x=np.full_like(y,TILE/UNIT)
        relief=housing.ripple
        np.testing.assert_array_equal(relief(x,y,.01,0),0.)
        self.assertGreater(np.ptp(relief(x,y,.25,0)),.04)
        np.testing.assert_allclose(relief(x-1e-8,y,.25,0),relief(x+1e-8,y,.25,0),atol=1e-5)
        self.assertAlmostEqual(relief(x[11],y[11],.25,0),relief(x,y,.25,0)[11])

    def test_region_changes_the_building_structure(self):
        for channel,style in enumerate([3,5,4,7]):
            self.w.regional.fill(0)
            if channel==3:
                self.a[:,:,0]=.094
            else:
                self.w.regional[:,:,channel]=1
            f=self.survey()
            styles=f['style'][f['valid']]
            self.assertGreater(np.mean(styles==style),.55)
            self.assertGreater(len(set(styles)),1)

    def test_camps_farms_and_mature_settlements(self):
        for k,settled,expected in [(0,False,{0}),(4,True,{1}),(150,True,{1,2,3,4})]:
            f=self.survey(k,settled)
            self.assertEqual(set(f['tier'][f['valid']]),expected)
        self.a[:,:,3]=.19
        f=self.survey()
        self.assertNotIn(4,f['tier'][f['valid']])

    def test_levels_preserve_lots_and_terraces(self):
        f=self.survey()
        for level in (1,2):
            g=self.survey(lod=level)
            for key in ('valid','tier','style','size','mid','dx','dy'):
                np.testing.assert_array_equal(f[key],g[key])
        rows=housing.parcels(f)[0,0]
        built=f['valid']
        off=rows[f['y'][built]//2,f['x'][built]//2,2:]
        np.testing.assert_allclose(2*off,np.column_stack([f['dx'][built],f['dy'][built]]))
        self.assertGreater(np.ptp(off),.25)
        self.a[::2,:,0]=.25
        self.assertFalse(housing.group(self.survey()))
        self.a[:,:,0]=.001
        self.assertFalse(housing.group(self.survey()))

    def test_mesh_variants(self):
        for style in range(len(housing.STYLES)):
            for tier in range(1,5):
                for close in (True,False):
                    m=housing.mesh(tier,close,style)
                    self.assertTrue(len(m) and len(m)%3==0 and np.isfinite(m).all())
                    self.assertTrue((m[:,2]<0).any())

    def test_shifted_habitat_scalar_and_map_agree(self):
        v=np.linspace(-.1,.35,41,dtype='f')
        for d in (-.03,.03):
            expected=[ecology.shelf(x,0,.16,d) for x in v]
            np.testing.assert_allclose(ecology.shelf(v,0,.16,d),expected,atol=1e-6)
