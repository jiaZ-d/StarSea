"""Remote realms have independent latent states. Only light reaches the observer."""
import numpy as np


class Cosmos:
    def __init__(self, seed=91923, count=12000):
        rng = np.random.default_rng(seed)
        rays = rng.normal(size=(count,3))
        self.direction = rays/np.linalg.norm(rays,axis=1)[:,None]
        self.distance = 10**rng.uniform(3,5,count)
        self.age = rng.uniform(0,7e9,count)
        self.rate = rng.uniform(.2,1.6,count)
        self.heat = rng.uniform(-50,80,count)
        self.ocean = rng.uniform(0,1,count)
        self.biosphere = np.zeros(count)
        self.seed = seed
        self.evolve(0)

    def evolve(self, years):
        self.age += years*self.rate
        suitable = np.exp(-((self.heat-16)/24)**2)*self.ocean
        self.biosphere = suitable*np.clip((self.age-9e8)/3.1e9,0,1)

    def lights(self):
        intensity = (.11+.88*(1000/self.distance)**.63)[:,None]
        warm = np.clip((self.heat+30)/96,0,1)
        return np.column_stack((self.direction,
            intensity*np.column_stack((.6+.4*warm,.76+.21*self.biosphere,1-.42*warm)))).astype('f')
