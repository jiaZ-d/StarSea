"""Sparse frontier for returned immortals. A larger buffer is not all playable land."""
import math
import numpy as np


def refresh(w):
    from simulation import TILE
    w._void=None
    w._edge=set()
    w._seams=[]
    if not w.fringe:return
    k=w.rings+2
    if not w.rings or not isinstance(w.fringe,list) or len(w.fringe)>8*k+4:
        raise ValueError('无效的归岛疆域')
    mask=np.ones_like(w.height,dtype=bool)
    mask[TILE:-TILE,TILE:-TILE]=False
    for pair in w.fringe:
        if not isinstance(pair,list) or len(pair)!=2 or any(type(z)!=int for z in pair):
            raise ValueError('无效的归岛坐标')
        x,y=pair
        if max(x,y,-x-1,-y-1)!=k or (x,y) in w._edge:raise ValueError('无效的归岛位置')
        w._edge.add((x,y))
        i,j=(k+1+y)*TILE,(k+1+x)*TILE
        mask[i:i+TILE+1,j:j+TILE+1]=False
    w._void=mask
    # Build only on boundary edits. Store the active and missing ends of each edge.
    for axis in (0,1):
        for sign in (-1,1):
            delta=np.diff(mask.astype(np.int8),axis=axis)
            i,j=np.nonzero(delta==sign)
            dy,dx=int(axis==0),int(axis==1)
            edge=(i,j,i+dy,j+dx)
            w._seams.append(edge if sign==1 else edge[2:]+edge[:2])
    clear(w)


def clear(w):
    if w._void is None:return
    w.height[w._void]=-.20
    for a in (w.people,w.plants,w.micro,w.moist):
        a[w._void]=0.


def tiles(w):
    r=3+w.rings-int(bool(w.fringe))
    return {(x,y) for x in range(-r,r) for y in range(-r,r)} | w._edge


def contains(w,x,y):
    if not w.fringe:return max(abs(x),abs(y))<=w.radius
    return (math.floor(x*3),math.floor(y*3)) in w._edge or max(abs(x),abs(y))<=(w.rings+2)/3


def mean(w,a):
    if w._void is None:return float(a.mean())
    return float(np.mean(a,where=~w._void))


def changed(w):
    """Partial annexation can change topology without resizing any array."""
    import intent
    import ecology
    w._masks.clear()
    w._aura=None
    intent.rebuild(w)
    w.terrain_changed()
    ecology.aura(w)


def fill(w):
    # Ordinary expansion later fills the missing pieces, keeping joined cells intact.
    from simulation import clip
    mask=w._void
    w.height[mask]=w._bed[mask]
    w.moist[mask]=clip(.23-w.height[mask]*1.8)
    w.fringe=[]
    refresh(w)
    changed(w)
    w.record(f'新土连成一片，方地边长 {w.extent_km:,} 公里。')


def attach(w,a):
    from simulation import TILE,ISLAND_RINGS
    # Choose one unoccupied, face-connected boundary tile along the island bearing.
    occupied=tiles(w)
    if not w.fringe and w.rings>=ISLAND_RINGS:return
    k=3+w.rings-int(bool(w.fringe))
    options={(x+dx,y+dy) for x,y in occupied for dx,dy in ((1,0),(-1,0),(0,1),(0,-1))
             if max(x+dx,y+dy,-x-dx-1,-y-dy-1)==k} - occupied
    dx,dy=a['direction'][:2]
    x,y=max(options,key=lambda p:(((p[0]+.5)*dx+(p[1]+.5)*dy)/math.hypot(p[0]+.5,p[1]+.5),p))
    if not w.fringe:
        w.expand(from_island=True)
        fresh=np.ones_like(w.height,dtype=bool)
        fresh[TILE:-TILE,TILE:-TILE]=False
    else:fresh=w._void
    w.fringe.append([x,y])
    refresh(w)
    # All existing vertices, even the shared seam, retain their exact values.
    fresh=fresh & ~w._void
    i,j=np.nonzero(fresh)
    u,v=(j-w.size//2)/TILE-x,(i-w.size//2)/TILE-y
    # Tie the imported terrain into existing banks over the first few cells.
    height=w._bed[i,j]
    hill=np.exp(-((u-.5)**2+(v-.5)**2)*12.)
    ridge=.11+.024*a['style']
    high=w.sea-.013+ridge*hill+.40*height
    high+=.021*np.cos(u*12.+a['style'])*np.sin(v*10.)
    weight=np.zeros_like(high)
    blend=np.zeros_like(high)
    for off,axis,bank in (((-1,0),u,w.height[i,(k+1+x)*TILE]),
                          ((1,0),1-u,w.height[i,(k+2+x)*TILE]),
                          ((0,-1),v,w.height[(k+1+y)*TILE,j]),
                          ((0,1),1-v,w.height[(k+2+y)*TILE,j])):
        if (x+off[0],y+off[1]) not in occupied:continue
        alpha=np.maximum(0.,1.-axis*3.2)**2
        weight+=alpha
        blend+=bank*alpha
    w.height[i,j]=np.clip(high*(1.-np.minimum(1.,weight))+blend/np.maximum(1.,weight),-.18,.51)
    w.moist[i,j]=.49+.26*hill
    if len(w.fringe)==8*k+4:
        w.fringe=[]
        refresh(w)
    changed(w)
    return [x*TILE+TILE//2,y*TILE+TILE//2]


def boundary(w):
    """Sides, underside and water follow the union of occupied squares."""
    from simulation import TILE
    cells=tiles(w)
    walls=[]
    faces=[]
    for x,y in sorted(cells):
        q=np.array([[x,y],[x+1,y],[x+1,y+1],[x,y+1]],'f')/3
        faces.append(q)
        for j,(dx,dy) in enumerate(((0,-1),(1,0),(0,1),(-1,0))):
            if (x+dx,y+dy) not in cells:
                walls.append(np.linspace(q[j],q[(j+1)%4],TILE+1))
    def quads(xy,z):
        v=np.column_stack([xy.reshape(-1,2),np.full(xy.size//2,z)]).astype('f')
        idx=np.arange(len(v),dtype='i').reshape(-1,4)[:,[0,1,2,0,2,3]]
        return v,np.ascontiguousarray(idx)
    water=quads(np.array(faces),-1)
    bottom,base=quads(np.array(faces),2)
    wxy=np.array(walls).reshape(-1,2)
    side=np.vstack([np.column_stack([wxy,np.full(len(wxy),z)]) for z in (0,1,2)]).astype('f')
    n=len(wxy)
    a=np.arange(n,dtype='i').reshape(-1,TILE+1)[:,:-1].reshape(-1,1)
    ids=a+np.array([0,1,n,n,1,n+1],dtype='i')
    return (np.vstack([side,bottom]),np.ascontiguousarray(np.vstack([ids,ids+n,base+len(side)]))),water
