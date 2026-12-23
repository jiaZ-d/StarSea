import io
import tempfile
import unittest
import wave
from pathlib import Path
import numpy as np
import atmosphere
import weather
import scree
from simulation import World, UNIT, TILE


class TestWeather(unittest.TestCase):
    def test_front_stationary_address_on_expansion(self):
        w=World(59)
        before=weather.precipitation(w,UNIT)
        w.expand()
        np.testing.assert_allclose(before,weather.precipitation(w,UNIT)[TILE:-TILE,TILE:-TILE])
        self.assertGreater(float(np.std(before)),.02)
        w.steps+=11
        self.assertFalse(np.allclose(before,weather.precipitation(w,UNIT)[TILE:-TILE,TILE:-TILE]))

    def test_laws_and_local_climate(self):
        w=World(73)
        w.moist[:]=.73
        w.height[:]=.04
        w.laws.update(rain=0,heat=23)
        self.assertFalse(weather.precipitation(w,UNIT).any())
        for t in range(0,120,3):
            w.steps=t
            p=weather.observe(w,(0.,0.),UNIT)
            self.assertEqual((p.rain,p.snow,p.storm),(0,0,0))
        w.laws.update(rain=250)
        conditions=[]
        for t in range(80):
            w.steps=t
            conditions.append(weather.observe(w,(0.,0.),UNIT))
        self.assertTrue(any(p.storm>.7 for p in conditions))
        self.assertNotEqual(conditions[0].wind,conditions[-1].wind)
        w.steps=next(i for i,p in enumerate(conditions) if p.storm>.7)
        w.laws['heat']=-15
        p=weather.observe(w,(0.,0.),UNIT)
        self.assertTrue(p.snow>.6 and p.rain==0 and p.storm==0)
        w.laws['heat']=20
        w.regional=np.zeros((w.size,w.size,4),'f')
        w.regional[...,0]=1
        self.assertGreater(weather.observe(w,(0.,0.),UNIT).snow,.6)

    def test_observation_is_pure(self):
        w=World(49)
        b=World(49)
        for t in range(5):
            for x in (-.21,.13,.98):weather.observe(w,(x,.1),UNIT,t/5)
            w.step()
            b.step()
        np.testing.assert_equal(w.field(),b.field())
        with tempfile.TemporaryDirectory() as home:
            f=Path(home)/'world.npz'
            w.save(f)
            self.assertEqual(weather.observe(w,(0.,0.),UNIT),weather.observe(World.load(f),(0.,0.),UNIT))

    def test_discharge_and_audio(self):
        path=weather.bolt([0.,0.,1.],[.3,.4,.1],11)
        self.assertLessEqual(path.nbytes,32768)
        self.assertTrue(np.isfinite(path).all())
        self.assertGreater(len(path),256)
        np.testing.assert_allclose(path[0,:3],[0,0,1])
        np.testing.assert_allclose(path[-1,:3],[.3,.4,.1])
        with wave.open(io.BytesIO(weather.rumble(14))) as src:
            self.assertEqual(src.getframerate(),22050)
            signal=np.frombuffer(src.readframes(src.getnframes()),'<i2')
            self.assertGreater(np.max(abs(signal)),1000)
            self.assertEqual(signal[-1],0)

    def test_mesh_anchoring(self):
        w=World(25)
        a=scree.sites(w,(0.,.02),w.sea)
        b=scree.sites(w,(0.,.03),w.sea)
        np.testing.assert_array_equal(a[abs(a[:,1])<.22],b[abs(b[:,1])<.22])
        self.assertEqual(atmosphere.daylight(1),0)
        self.assertEqual(atmosphere.daylight(.1),1)
        m=atmosphere.sun_matrix(np.array([1.,2.,.5]),.1)
        self.assertTrue(np.allclose(m[:2,:3]@atmosphere.SUN,0.))
