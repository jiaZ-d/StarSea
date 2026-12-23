"""Procedural settlement meshes and foundations fitted to rendered terrain."""
import numpy as np
from simulation import TILE, UNIT
import weather


STYLES=('正屋','长屋','偏院','雪乡木屋','架空水榭','土坯院','重楼','山石民居')


def parcel_seed(x,y,seed):
    """Stable lot draws shared by building and habitat surveys."""
    return ((x*139+y*617+seed%10007+x*y*179)%1009).astype('f')/1009


def survey(before,after,phase,tiles,sea,seed,settled,knowledge,mode,energy,world=None):
    """Every candidate parcel in the tiles: ground bounds, tier and scale.

    A parcel covers two simulation intervals and is named by its centre, an odd
    cell coordinate, so the mesh, the plot texture and the shaders agree on it.
    Corner nodes bound every triangle inside the parcel, since finer base
    heights are bilinear interpolations.
    """
    if not len(tiles):
        return None
    tile=np.asarray(tiles,dtype=np.int32)
    x=(tile[:,0,None,None]*TILE+np.arange(1,TILE,2)[None,None,:])
    y=(tile[:,1,None,None]*TILE+np.arange(1,TILE,2)[None,:,None])
    k=len(after)//2
    a=before if before is not None else after
    def sample(i,j,c):
        lo=a[i,j,c]
        return lo+(after[i,j,c]-lo)*phase
    # Stable variation independent of streaming order, camera and world size.
    r=parcel_seed(x,y,seed)
    # A second, independent draw picks which of the three silhouettes a
    # parcel builds, so one street mixes long roofs, square hips and camps.
    style=((x*31+y*97+x*y*163+seed%991)%3)
    density=sample(y+k,x+k,3)
    if not settled:
        for dx,dy in ((-1,-1),(0,-1),(-1,0)):
            density=np.maximum(density,sample(y+k+dy,x+k+dx,3))
    t,b,c=np.nonzero(density>(.035+.26*r if settled else .025+.12*r))
    if not len(t):
        return None
    tx,ty,lod=tile[t,0],tile[t,1],tile[t,2]
    x=x[t,0,c]
    y=y[t,b,0]
    density=density[t,b,c]
    r=r[t,b,c]
    style=style[t,b,c]
    z=sample(y[:,None]+k+np.repeat([-1,0,1],3),x[:,None]+k+np.tile([-1,0,1],3),0)
    # Survey the same nine terrain nodes regardless of camera distance.
    # Include outcrops when computing the height range of a foundation.
    z+=ripple((x[:,None]+np.tile([-1,0,1],3))/UNIT,
              (y[:,None]+np.repeat([-1,0,1],3))/UNIT,z,sea)
    low=z.min(axis=1)
    high=z.max(axis=1)
    mid=z[:,4]
    # The playable core is graded to the centre. Reject coastal and
    # high-relief parcels consistently even when a distant tile streams in.
    coast=low>sea+.003
    size=(.70+.19*r+.12*np.minimum(density,1.)) if settled else .69+.13*r
    valid=coast&(high-low<.016*size)
    # Cultural progress unlocks techniques, local density determines how
    # many homes can afford the next tier. Only mature settlements get towers.
    tier=np.zeros(len(x),dtype=int)
    if settled:
        tier[:]=1
        tier[(knowledge>=12+18*r)&(density>.12)]=2
        if mode=='仙侠':
            tier[(knowledge>=20+30*r)&(density>.14+.14*r)]=3
            tier[(knowledge>=60+45*r)&(density>.38)&(energy>=25)&(r>.80)]=4
    dx=np.zeros_like(r)
    dy=np.zeros_like(r)
    if world is not None:
        if mode=='仙侠' and hasattr(world,'dao'):
            for site in world.dao['sects']:
                sx,sy=site['xy']
                valid &= (x-sx)**2+(y-sy)**2>2.65**2
        # Long-term climate at the parcel, never the camera LOD or season.
        i,j=y+k,x+k
        ice,dry,trop=(world.regional[i,j,:3].T if world.regional is not None else (0.,0.,0.))
        warm=2.5*world._aura['warm'][i,j] if getattr(world,'_aura',None) else 0.
        temp=weather.temperature(world.laws['heat'],mid-sea,world.latitude[i,0],ice,warm)
        wet=sample(i,j,1)
        arid=(dry>.35)|((wet<.24)&(temp>11))
        damp=(trop>.4)|((wet>.6)&(temp>6))|((mid-sea<.026)&(wet>.38))
        cold=(ice>.35)|(temp<2.5)
        mountain=(mid-sea>.085)|(high-low>.009)
        # Leave small groves, common ground and winding gaps between clusters.
        parcel=((x*107+y*211+seed%1013+x*y*79)%1013)/1013
        gap=np.sin(x*.32+np.sin(y*.23)*1.7)+np.cos(y*.37-x*.14)
        valid&=(parcel>.14+.18*(gap>1.)+.09*mountain)&(abs(gap)>.16)
        size*=np.where(mountain,.83,.93)*(.79+.23*parcel)
        # Let streets follow broad curves while keeping adjacent homes apart.
        # Reduce the setback on slopes so the foundation stays on surveyed land.
        shift=np.clip(1.-(high-low)/.012,.12,1.)
        dx=shift*(.38*np.sin(.46*y+seed%47)+.085*np.sin(167*r))
        dy=shift*(.38*np.cos(.44*x+seed%71)+.085*np.cos(113*r))
        if settled:
            urban=(knowledge>48+48*parcel)&(density>.31+.22*parcel)
            if mode!='仙侠':
                tier[urban&(r>.59)]=3
                tier[urban&(r>.88)&(knowledge>=100)]=4
            style[urban&(parcel>.60)]=6
            local=parcel<.81
            style[mountain&local]=7
            style[damp&local]=4
            style[arid&local]=5
            style[cold&local]=3
            # A settlement develops in waves. Older roofs and small farms
            # survive beside the new civic buildings, even at high knowledge.
            tier[(tier>2)&(parcel<.31)]=2
            tier[(tier>1)&(r<.12)]=1
            tier[(tier>=2)&(density<.2)&(parcel<.5)]=1
            size*=np.where(style==6,.88,np.where(style==4,.91,1.))
    return dict(x=x,y=y,dx=dx,dy=dy,tx=tx,ty=ty,lod=lod,low=low,high=high,mid=mid,r=r,size=size,tier=tier,style=style,valid=valid)


def group(found):
    """Instance rows of one mesh tier and silhouette: x, y, floor, skirt, variation, scale, graded."""
    if found is None:
        return {}
    valid=found['valid']
    keys=np.stack((found['tier'],found['style'],(found['lod']==4).astype(int)),axis=1)
    graded=(found['lod']>1).astype('f')
    # A graded parcel is level at its own centre height. Far tiles keep the
    # ungraded mesh, so their skirt still reaches the lowest rendered corner.
    top=np.where(graded>0,found['mid']+.00012,found['high']+.00035)
    data=np.column_stack(((found['x']+found['dx'])/UNIT,(found['y']+found['dy'])/UNIT,top,found['low']-.0006,
                          found['r'],found['size'],graded)).astype('f')
    out={}
    for key in np.unique(keys[valid],axis=0):
        sel=valid&np.all(keys==key,axis=1)
        out[(int(key[0]),int(key[1]),bool(key[2]))]=data[sel]
    return out


def lots(before,after,phase,tiles,sea,seed,settled,knowledge,mode,energy):
    return group(survey(before,after,phase,tiles,sea,seed,settled,knowledge,mode,energy))


def smooth(t):
    """The shader's smoothstep 0..1."""
    t=np.clip(t,0,1)
    return t*t*(3-2*t)


# A repeating lattice of scalar samples, accessed at rotated, incommensurate
# frequencies. The renderers use this same table with linear filtering.
CRAGS=np.random.default_rng(9151).uniform(-1,1,(512,512)).astype('f')


def noise(x,y):
    a,b=np.floor(x),np.floor(y)
    u,v=x-a,y-b
    u,v=u*u*(3-2*u),v*v*(3-2*v)
    i,j=a.astype(np.int32)&511,b.astype(np.int32)&511
    k,l=(i+1)&511,(j+1)&511
    return ((1-u)*CRAGS[j,i]+u*CRAGS[j,k])*(1-v)+((1-u)*CRAGS[l,i]+u*CRAGS[l,k])*v


def ripple(x,y,h,sea):
    """Continuous detail shared by the meshes, house surveys and camera."""
    high=smooth((h-sea-.055)/.17)
    low=.0023*smooth((h-sea-.012)/.09)*np.sin(x*75+y*40)*np.cos(y*60)
    if np.ndim(high)==0 and high<=0:return low
    u=x+.045*np.sin(y*12+x*5)+.009*np.sin(x*32-y*21)
    v=y+.035*np.sin(x*14-y*9)+.008*np.cos(y*39+x*17)
    crest=1-np.abs(noise(7*u+3*v,7*v-3*u))
    spur=1-np.abs(noise(13*u-11*v+crest*.85,13*v+11*u))
    ribs=1-np.abs(noise(34*u+9*v,34*v-9*u+spur*.67))
    cut=noise(47*u-52*v,47*v+52*u)
    return low+high*(.047*(crest**2-.44)+(.013+.014*crest)*(spur**2-.46)
                     +.009*(ribs**2-.46)+.0037*cut)


def parcels(found):
    """Plot texture rows for each tile: built flag, levelled floor, offset.

    A texture row is a parcel, addressed like the simulation grid.
    """
    out={}
    if found is None:
        return out
    built=found['valid']&(found['lod']>1)
    side=TILE//2
    tiles=np.stack((found['tx'],found['ty']),axis=1)
    for tile in np.unique(tiles,axis=0):
        rows=np.zeros((side,side,4),'f')
        sel=np.flatnonzero(built&np.all(tiles==tile,axis=1))
        if len(sel):
            rows[(found['y'][sel]-tile[1]*TILE)//2,(found['x'][sel]-tile[0]*TILE)//2]=np.column_stack(
                (np.ones(len(sel)),found['mid'][sel],found['dx'][sel]*.5,found['dy'][sel]*.5))
        out[int(tile[0]),int(tile[1])]=rows
    return out


def mesh(tier,close=True,style=0):
    """0 camp, 1 farm, 2 tiled home, 3 swept roof hall, 4 two-storey pavilion.

    The silhouette bends three ways without leaving its tier: style 0 keeps
    the drawn ridge, styles 1 and 2 add long roofs and annexes. Other
    styles change the structure for snow, wet ground, heat or urban density.
    """
    faces=[]
    def quad(a,b,c,d,m):
        n=np.cross(np.subtract(b,a),np.subtract(c,a))
        norm=np.linalg.norm(n)
        if norm<1.e-9:
            return
        n/=norm
        for v in (a,b,c,a,c,d):
            faces.append((*v,*n,m))
    def box(x,y,w,d,z,h,m,top=True,parts=1):
        q=[(x-w,y-d),(x+w,y-d),(x+w,y+d),(x-w,y+d)]
        for i,a in enumerate(q):
            b=q[(i+1)%4]
            # Split the skirt so its foot can follow the ground between corners.
            for j in range(parts):
                u,t=j/parts,(j+1)/parts
                p=tuple(a[k]*(1-u)+b[k]*u for k in (0,1))
                r=tuple(a[k]*(1-t)+b[k]*t for k in (0,1))
                quad((*p,z),(*r,z),(*r,h),(*p,h),m)
        if top:
            quad(*[(*p,h) for p in q],m)
    def roof(z,w,d,rise,up,mat):
        # The ridge runs east-west. The four slopes share their hip curves.
        # The style decides how long the ridge runs and how steep the slopes
        # climb; square houses trade their tiles for thatch.
        across=8 if close and up else 4 if up else 2
        steps=4 if close and up else 2 if up else 1
        ridge=ridge_f*(.57*w if tier else .18*w)
        rise*=rise_f
        if style==2:
            mat=2
        def pt(side,u,t):
            a=w+(ridge-w)*t
            b=d*(1-t)
            x,y=((u*a,-b),(a,u*b),(-u*a,b),(-a,-u*b))[side]
            return (x,y,z+rise*(.46*t+.54*t*t)+up*(abs(u)**3)*(1-t)**2)
        for s in range(4):
            for i in range(across):
                u,v=2*i/across-1,2*(i+1)/across-1
                for j in range(steps):
                    t,h=j/steps,(j+1)/steps
                    quad(pt(s,u,t),pt(s,v,t),pt(s,v,h),pt(s,u,h),mat)
                a,b=pt(s,u,0),pt(s,v,0)
                quad((*a[:2],a[2]-.064),(*b[:2],b[2]-.064),b,a,5)
                quad((0,0,z-.06),(*b[:2],b[2]-.064),(*a[:2],a[2]-.064),(0,0,z-.06),1)
            if close and up:
                for j in range(steps):
                    a,b=pt(s,1,j/steps),pt(s,1,(j+1)/steps)
                    quad((a[0]-.035,a[1],a[2]+.03),(a[0]+.035,a[1],a[2]+.03),
                         (b[0]+.035,b[1],b[2]+.03),(b[0]-.035,b[1],b[2]+.03),5)
        if tier:
            box(0,0,ridge+.065,.047,z+rise-.015,z+rise+.065,5)
            if up and close:
                for s in (-1,1):
                    box(s*(ridge+.05),0,.036,.042,z+rise,z+rise+.145,5)
    w,d=(.63,.50) if tier==0 else (.78,.58) if tier==1 else (.87,.63)
    # Style in numbers: ridge length, roof steepness, and what the plan
    # does to the footprint before anything is drawn.
    ridge_f=1. if style==0 else 1.18 if style==1 else .62
    rise_f=1. if style==0 else .78 if style==1 else 1.3
    chimney=close and tier>=2 and style==1
    annex=close and 1<=tier<=3 and style==2
    if style==1:
        w*=1.24; d*=.80
    if style==2:
        w*=.90; d*=1.02
    if style==3:
        w,d,ridge_f,rise_f=.76,.62,1.64,1.92
    elif style==4:
        w,d,ridge_f,rise_f=.73,.57,1.35,1.15
    elif style==5:
        w,d=.92,.79
    elif style==6:
        w,d=.84,.69
    elif style==7:
        w,d,ridge_f,rise_f=.79,.63,1.40,1.2
    # The skirt follows the rendered ground; only the stone course shows.
    box(0,0,w+.06,d+.06,-1,.045,0,parts=3)
    box(0,0,w+.098,d+.098,.045,.12,6)
    if tier==0:
        box(0,0,w*.8,d*.8,.12,.53,7)
        roof(.48,w+.17,d+.17,.69,0,2)
    elif style==5:
        # Sun-dried courtyard homes have stepped flat roofs and a shaded entry.
        cap=.92 if tier==1 else 1.12
        box(0,0,w,d,.12,cap,14)
        box(0,0,w+.04,d+.04,cap,cap+.08,15)
        for sign in (-1,1):
            box(0,sign*d,w,.046,cap+.08,cap+.21,14)
            box(sign*w,0,.046,d,cap+.08,cap+.21,14)
            box(.49*sign,-d-.24,.035,.035,.05,.76,1)
        box(0,-d-.13,.57,.19,.75,.81,2)
        if tier>=2:
            box(-.35,.17,.40,.41,cap+.08,cap+.60,14)
            box(-.35,.17,.45,.46,cap+.60,cap+.69,15)
        if tier>=3:
            box(.45,.25,.16,.16,cap+.08,cap+1.1,14)
            box(.45,.25,.21,.21,cap+1.1,cap+1.19,15)
    else:
        raised=.42 if style==4 else 0.
        if raised:
            for x in (-w,0,w):
                for y in (-d,d):
                    box(x,y,.055,.055,.12,.56,1)
            box(0,-.09,w+.21,d+.29,.48,.54,1)
            for j in range(5):
                box(0,-d-.38-j*.086,.235,.046,-1,.51-.094*j,6)
        if style==7:
            box(0,0,w+.05,d+.05,.12,.35,17)
            box(0,-d-.13,.24,.14,-1,.19,6)
        stories=1+int(tier==4 or style==6)+int(style==6 and tier==4)
        for j in range(stories):
            floor=.12+raised+j*1.02
            eave=floor+(.79 if tier==1 else .94)
            wall=(18+j if raised else 16 if style==3 else 17 if style==7 else 8 if j else 3)
            box(0,0,w,d,floor,eave,wall)
            box(0,0,w+.075,d+.075,eave-.115,eave+.028,1)
            if close:
                for s in (-1,1):
                    for v in (-1,1):
                        box(w*s,d*v,.044,.044,floor,eave,1,False)
                        if tier>=3:
                            box(w*s,d*v,.108,.108,eave-.14,eave-.064,5)
                    for v in (-1,1):
                        box(.235*s,d*v,.026,.028,floor,eave,1,False)
            if j<stories-1:
                roof(eave,w+.25,d+.22,.24,.14 if tier>=3 else 0,4)
                w,d=w*.84,d*.85
            else:
                roof(eave,w+(.41 if style==4 else .26),d+.28,.54 if tier>=3 else .48,
                     .23 if tier>=3 and style not in (3,7) else 0,4 if tier>1 else 2)
        if style==3:
            box(.38,.21,.095,.095,eave,eave+.97,17)
            box(.38,.21,.14,.14,eave+.97,eave+1.05,6)
        if annex:
            # A lean-to room against the north wall, under its own thatch.
            cap=.72 if tier>1 else .58
            box(0,d+.30,w*.46,.22,.12,cap,3)
            box(0,d+.30,w*.52,.25,cap,cap+.045,2)
        if chimney:
            # A timber stack breaks the long roofline.
            box(.34*w,.12,.055,.055,eave+.16,eave+.46,5)
            box(.34*w,.12,.075,.075,eave+.46,eave+.50,5)
    return np.asarray(faces,dtype='f')
