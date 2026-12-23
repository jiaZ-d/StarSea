"""Chunks are addressed by signed tile coordinates, independent of world growth."""
from collections import OrderedDict
import numpy as np
from simulation import TILE, UNIT

SPAN=TILE/UNIT
FIR_GRID=28  # smaller crowns need more stems to read as woodland
CORNERS=np.array([[x,y,z,1] for x in (0,SPAN) for y in (0,SPAN) for z in (-.21,.64)])


def visible(vp,eye,rings):
    # Reject a tile only if all eight corners lie beyond the same frustum plane.
    k=3+rings
    xy=np.indices((2*k,2*k)).reshape(2,-1).T-k
    origins=xy*SPAN
    boxes=np.broadcast_to(CORNERS,(len(xy),8,4)).copy()
    boxes[:,:,:2]+=origins[:,None,:]
    proj=boxes@vp.T
    w=proj[:,:,3:]
    keep=~(((proj[:,:,:3]<-w).all(axis=1)|(proj[:,:,:3]>w).all(axis=1)).any(axis=1))
    centers=origins[keep]+SPAN*.5
    distances=np.linalg.norm(centers-eye[:2],axis=1)**2+max(0.,eye[2]-.24)**2
    return [(int(x),int(y),4 if d<.28 else 2 if d<1.45 else 1) for (x,y),d in zip(xy[keep],distances)]


def instances(seed,x,y,tree):
    rng=np.random.default_rng([seed,x&0xffffffff,y&0xffffffff,int(tree)])
    side=FIR_GRID if tree else 12
    points=rng.random((side,side,3),dtype='f')
    if not tree:
        points[:,:,:2]=.5+(points[:,:,:2]-.5)*.12
    points[:,:,:2]=((points[:,:,:2]+np.indices((side,side)).transpose(1,2,0))/side+[x,y])*SPAN
    return points.reshape(-1,3)


class ChunkCache:
    """Bounded residency for detailed instance buffers. CPU simulation is authoritative.

    A tile's stems never move, but which plant holds each cell does, so a tile's
    buffers are keyed by the plant map's version. Stems are sorted into one
    group per tree shape, each with its own buffer, so every shape is drawn
    with its own mesh and each stem wears its species' colour.
    """
    def __init__(self,ctx,prog,models,capacity=96):
        self.ctx,self.prog,self.capacity,self.models=ctx,prog,capacity,models
        self.cache=OrderedDict()
        self.stems=OrderedDict()
        self.loads=0

    @staticmethod
    def release(entry):
        for vaos,buf,_ in entry.values():
            for vao in vaos.values():
                vao.release()
            buf.release()

    def get(self,seed,x,y,looks=None,version=0):
        """The groups of one tile: {shape: (vaos by distance, buffer, count)}."""
        key=(seed,x,y,version)
        if key not in self.cache:
            at=(seed,x,y)
            if at not in self.stems:
                self.stems[at]=instances(seed,x,y,True)
                self.stems.move_to_end(at)
                while len(self.stems)>self.capacity*4:
                    self.stems.popitem(last=False)
            points=self.stems[at]
            entry={}
            if len(points):
                shape,wear=(looks(points) if looks is not None else (np.ones(len(points),'f'),np.ones((len(points),4),'f')))
                # Each stem: where it stands, its colour, and how tall it grows.
                data=np.column_stack((points,wear)).astype('f')
                fmt=('3f 3f 1f 2f','vertex','normal','material','twigUV')
                for kind in np.unique(shape):
                    kind=int(kind)
                    if kind not in self.models:
                        continue
                    rows=data[shape==kind]
                    buf=self.ctx.buffer(rows)
                    vaos={lod:self.ctx.vertex_array(self.prog,[(model,*fmt),(buf,'3f 4f /i','point','tint')])
                          for lod,model in self.models[kind].items()}
                    entry[kind]=(vaos,buf,len(rows))
            self.cache[key]=entry
            self.loads+=1
            if len(self.cache)>self.capacity:
                ChunkCache.release(self.cache.popitem(last=False)[1])
        self.cache.move_to_end(key)
        return self.cache[key]
