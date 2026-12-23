"""Instanced trees, one shared mesh per kind and viewing distance.

Every mesh is a list of triangles in one flat format - position, normal,
material, texture coordinates - so one shader draws them all. Material 0 is
bark, 1 a card of foliage read from a leaf texture, 2 a solid mass of leaves
for trees seen from far off.
"""
import math
import numpy as np


def quad_into(triangles,corners,normals,material,coords=((0,0),(1,0),(1,1),(0,1))):
    for i in (0,1,2,0,2,3):
        triangles.append((*corners[i],*normals[i],material,*coords[i]))


def tube(triangles,rings,sides,material=0):
    """A tapering stem through rings of (centre, radius) around the vertical."""
    for i in range(sides):
        a,b=i*math.tau/sides,(i+1)*math.tau/sides
        n,m=[np.array([math.cos(t),math.sin(t),0.]) for t in (a,b)]
        for (c0,r0),(c1,r1) in zip(rings,rings[1:]):
            quad_into(triangles,(n*r0+c0,m*r0+c0,m*r1+c1,n*r1+c1),(n,m,m,n),material)


def fir(lod):
    rng=np.random.default_rng(9056)
    triangles=[]
    # Tapered bark extends through the surface even at the edge of a slope.
    tube(triangles,[(np.array([0.,0.,z]),r) for z,r in ((-.009,.00134),(.004,.00104),(.034,.00055),(.054,.00008))],{1:5,2:7,4:10}[lod])

    count={1:24,2:54,4:106}[lod]
    # UV rectangle of the complete fir spray in the existing Poly Haven atlas.
    uv=((.30,.218),(.645,.218),(.645,.60),(.30,.60))
    up=np.array((0.,0.,1.))
    for i in range(count):
        t=(i+rng.uniform(0,.8))/count
        angle=i*2.399963+rng.uniform(-.27,.27)
        r=np.array((math.cos(angle),math.sin(angle),0.))
        side=np.array((-r[1],r[0],0.))
        root=up*(.010+t*.043)
        length=(.0135*(1-t)**.74+.0012)*rng.uniform(.74,1.18)
        incline=t*.79-.36+rng.uniform(-.21,.18)
        tip=root+(r+up*incline)*length
        if lod==4:
            width=side*.00022*(1.-.72*t)
            quad_into(triangles,(root-width,root+width,tip+width*.12,tip-width*.12),(up,)*4,0)
        sprays={1:1,2:2,4:3}[lod]
        for j in range(sprays):
            fork=(j-(sprays-1)*.5)*.44
            roll=rng.uniform(-.92,.92)
            cross=side-r*fork+up*roll
            cross/=np.linalg.norm(cross)
            start=root+(tip-root)*(.19*abs(fork)*2)
            end=tip+(side*fork+up*rng.uniform(-.24,.28))*length
            span=cross*(length*.55+.00055)*(1.42 if lod==1 else 1.)
            norm=np.cross(end-start,cross)
            norm/=np.linalg.norm(norm)
            quad_into(triangles,(start-span,start+span,end+span,end-span),(norm,)*4,1,uv)
    return np.array(triangles,'f')


def broadleaf(lod,shrub=False):
    """A round-crowned tree: a tapering trunk, a few boughs, and a shell of
    leaf cards. As a shrub the same crown sits on almost no trunk."""
    rng=np.random.default_rng(5513 if not shrub else 7727)
    triangles=[]
    foot=-.009
    top=.030 if not shrub else .007
    tube(triangles,[(np.array([0.,0.,foot]),.0021 if not shrub else .0013),(np.array([0.,0.,top*.4]),.0015 if not shrub else .0009),
                    (np.array([0.,0.,top]),.0008 if not shrub else .0004)],{1:5,2:7,4:9}[lod])
    # The fir beside it stands .054 tall and .017 wide.
    centre=np.array([0.,0.,top+.013 if not shrub else top+.011])
    reach=np.array([.014,.014,.010]) if not shrub else np.array([.013,.013,.009])
    if not shrub:
        # Three boughs carry the crown.
        for i in range(3):
            a=i*2.1+.4
            r=np.array([math.cos(a),math.sin(a),0.])
            side=np.array([-r[1],r[0],0.])
            start=np.array([0.,0.,top-.004])
            end=centre+r*.008-np.array([0.,0.,reach[2]*.5])
            width=side*.0007
            quad_into(triangles,(start-width,start+width,end+width*.3,end-width*.3),(side,)*4,0)
    cards={1:11,2:20,4:34}[lod]
    size={1:.017,2:.013,4:.0105}[lod]*(1. if shrub else 1.)
    for i in range(cards):
        # Spread evenly over the crown with a little irregularity.
        z=1.-2.*(i+.5)/cards
        a=i*2.399963+rng.uniform(-.3,.3)
        ring=math.sqrt(max(0.,1.-z*z))
        out=np.array([ring*math.cos(a),ring*math.sin(a),z*.92])
        spot=centre+reach*out
        n=out/np.linalg.norm(out)+np.array([rng.uniform(-.25,.25) for _ in range(3)])
        n/=np.linalg.norm(n)
        t1=np.cross(n,[0.,0.,1.])
        if np.linalg.norm(t1)<1e-4:
            t1=np.array([1.,0.,0.])
        t1/=np.linalg.norm(t1)
        t2=np.cross(n,t1)
        roll=rng.uniform(0,math.tau)
        u=t1*math.cos(roll)+t2*math.sin(roll)
        v=-t1*math.sin(roll)+t2*math.cos(roll)
        s=size*rng.uniform(.8,1.15)
        quad_into(triangles,(spot-u*s-v*s,spot+u*s-v*s,spot+u*s+v*s,spot-u*s+v*s),(n,n,n,n),1)
    if lod==1:
        # Far off, a solid core keeps the crown from thinning out between cards.
        sides,rings=9,5
        grid=[]
        for j in range(rings+1):
            phi=math.pi*j/rings
            grid.append([centre+reach*np.array([math.sin(phi)*math.cos(i*math.tau/sides),math.sin(phi)*math.sin(i*math.tau/sides),math.cos(phi)]) for i in range(sides)])
        for j in range(rings):
            for i in range(sides):
                a,b,c,d=grid[j][i],grid[j][(i+1)%sides],grid[j+1][(i+1)%sides],grid[j+1][i]
                n=[(p-centre)/reach for p in (a,b,c,d)]
                n=[x/np.linalg.norm(x) for x in n]
                quad_into(triangles,(a,b,c,d),n,2)
    return np.array(triangles,'f')


def bough(triangles,start,end,base,tip,sides):
    axis=end-start
    axis/=np.linalg.norm(axis)
    u=np.cross(axis,[0.,1.,0.])
    u/=np.linalg.norm(u)
    v=np.cross(axis,u)
    for j in range(sides):
        n,m=[u*math.cos(i*math.tau/sides)+v*math.sin(i*math.tau/sides) for i in (j,j+1)]
        quad_into(triangles,(start+n*base,start+m*base,end+m*tip,end+n*tip),(n,m,m,n),0)


def woodland(lod):
    """Twisting scaffold limbs, forked shoots, and separate sprays of leaves."""
    rng=np.random.default_rng(829)
    tris=[]
    up=np.array([0.,0.,1.])
    def ray(a):return np.array([math.cos(a),math.sin(a),0.])
    path=np.array([[0,0,-.009],[0,0,0],[.0004,-.0005,.006],[-.0005,.0002,.015],
                   [.0009,.001,.023],[0,-.0004,.033],[-.001,-.001,.042],[.0005,.002,.052]])
    widths=[.0021,.0022,.00136,.00121,.001,.00074,.00044,.00012]
    tube(tris,list(zip(path,widths)),{1:4,2:6,4:9}[lod])
    if lod==4:
        for i in range(7):
            a=2.4*i
            bough(tris,path[2]-.003*up,ray(a)*rng.uniform(.003,.006)-up*.0012,.0011,.00019,5)
    ends=[]
    for j in range(10):
        t=j/10
        a=2.4*j+rng.uniform(-.21,.21)
        origin=path[3+j//3]
        elbow=origin+ray(a)*(.0075-.004*t)+up*rng.uniform(.0048,.008)
        end=elbow+ray(a+.28)*(.008-.004*t)+up*rng.uniform(.003,.009)
        if lod>1:
            bough(tris,origin,elbow,.00074-.00036*t,.00038,5 if lod==4 else 3)
            bough(tris,elbow,end,.0004,.00013,4 if lod==4 else 3)
        else:
            side=ray(a+1.57)*.0006
            quad_into(tris,(origin-side,origin+side,end+side*.24,end-side*.24),(up,)*4,0)
        ends.append(end)
        for sign in (-1,1):
            twig=elbow+ray(a+sign*1.05)*rng.uniform(.005,.012)+up*rng.uniform(.005,.013)
            if lod>1:bough(tris,elbow,twig,.00032,.000085,3)
            ends.append(twig)
    ends.append(path[-1])
    for k,end in enumerate(ends):
        for j in range({1:1,2:3,4:6}[lod]):
            yaw=k*1.43+j*2.4
            d=ray(yaw)
            u=ray(yaw+math.pi*.5)
            tilt=rng.uniform(-.5,1.25)
            v=d*math.cos(tilt)+up*math.sin(tilt)
            n=np.cross(v,u)
            s={1:.009,2:.0068,4:.00485}[lod]*rng.uniform(.65,1.19)
            center=end+v*s*.59+d*rng.uniform(0,.002)
            quad_into(tris,(center-u*s-v*s,center+u*s-v*s,center+u*s+v*s,center-u*s+v*s),(n,)*4,1)
    return np.array(tris,'f')


def palm(lod):
    """A leaning stem and a crown of drooping fronds."""
    rng=np.random.default_rng(8419)
    triangles=[]
    lean=np.array([.0055,.0025,0.])
    top=np.array([0.,0.,.047])
    rings=[(lean*t**1.7+np.array([0.,0.,-.009+(top[2]+.009)*t]),.00165-.00075*t) for t in (0.,.25,.5,.75,1.)]
    tube(triangles,rings,{1:5,2:6,4:8}[lod])
    up=np.array([0.,0.,1.])
    fronds={1:6,2:9,4:12}[lod]
    pieces={1:1,2:2,4:3}[lod]
    for i in range(fronds):
        a=i*2.399963+.4+rng.uniform(-.15,.15)
        r=np.array([math.cos(a),math.sin(a),0.])
        side=np.array([-r[1],r[0],0.])
        length=.031*rng.uniform(.85,1.12)
        lift=rng.uniform(.006,.012)
        droop=rng.uniform(.013,.019)
        along=lambda t:top+r*(length*t)+up*(lift*math.sin(t*math.pi*.85)-droop*t*t)
        for j in range(pieces):
            t0,t1=j/pieces,(j+1)/pieces
            p0,p1=along(t0),along(t1)
            w0,w1=.0012+.0095*math.sin(t0*math.pi)**.6,.0012+.0095*math.sin(t1*math.pi)**.6
            d=p1-p0
            n=np.cross(d,side)
            if np.linalg.norm(n)<1e-9:
                n=up.copy()
            else:
                n/=np.linalg.norm(n)
                if n[2]<0:n=-n
            quad_into(triangles,(p0-side*w0,p0+side*w0,p1+side*w1,p1-side*w1),(n,)*4,1,((0,t0),(1,t0),(1,t1),(0,t1)))
    return np.array(triangles,'f')


def bamboo(lod):
    """A clump of slim culms, each hung with sprays of narrow leaves."""
    rng=np.random.default_rng(3917)
    triangles=[]
    culms={1:3,2:5,4:7}[lod]
    sprays={1:2,2:4,4:6}[lod]
    for i in range(culms):
        a=rng.uniform(0,math.tau)
        base=np.array([math.cos(a)*.005*rng.random(),math.sin(a)*.005*rng.random(),0.])
        height=rng.uniform(.034,.052)
        tilt=np.array([rng.uniform(-.004,.004),rng.uniform(-.004,.004),0.])
        top=base+tilt+np.array([0.,0.,height])
        rings=[(base*(1-t)+top*t+np.array([0.,0.,-.009*(1-t)]),.00062*(1-.35*t)) for t in (0.,.5,1.)]
        # A three-sided stem reads as a culm at any distance and costs little.
        for k in range(3):
            b,c=k*math.tau/3+math.pi/6,(k+1)*math.tau/3+math.pi/6
            n,m=[np.array([math.cos(t),math.sin(t),0.]) for t in (b,c)]
            for (c0,r0),(c1,r1) in zip(rings,rings[1:]):
                quad_into(triangles,(n*r0+c0,m*r0+c0,m*r1+c1,n*r1+c1),(n,m,m,n),0)
        for j in range(sprays):
            t=rng.uniform(.55,1.)
            spot=base*(1-t)+top*t+np.array([rng.uniform(-.004,.004),rng.uniform(-.004,.004),0.])
            yaw=rng.uniform(0,math.tau)
            u=np.array([math.cos(yaw),math.sin(yaw),0.])
            v=np.array([0.,0.,1.])*.8+np.array([-math.sin(yaw)*.4,math.cos(yaw)*.4,0.])
            v/=np.linalg.norm(v)
            n=np.cross(u,v)
            s=rng.uniform(.0065,.0085)
            quad_into(triangles,(spot-u*s*.35-v*s,spot+u*s*.35-v*s,spot+u*s*.35+v*s,spot-u*s*.35+v*s),(n,)*4,1)
    return np.array(triangles,'f')


# Which mesh each plant look draws with: 1 conifer, 2 broadleaf, 3 palm,
# 4 bamboo, 5 shrub. Ground cover (0) draws no tree.
MESHES={1:fir,2:woodland,3:palm,4:bamboo,5:lambda lod:broadleaf(lod,shrub=True)}
BARK={1:(.27,.175,.097),2:(.27,.175,.097),3:(.55,.47,.34),4:(.60,.70,.34),5:(.30,.22,.12)}


def leaves(size=128):
    """Leaf textures drawn here rather than shipped: four tiles in one atlas,
    each the card its mesh shows. Returns two 3-channel images as bytes, row 0
    at the bottom: colour, and coverage repeated into every channel for the
    mask sampler. Tiles run 2 broadleaf, 3 palm, 4 bamboo, 5 shrub, left to
    right and bottom to top.
    """
    n=size*2                       # supersampled, then halved
    atlas=np.zeros((size*2,size*2,3),'f')
    mask=np.zeros((size*2,size*2),'f')
    rng=np.random.default_rng(20261216)

    class Tile:
        def __init__(self,index):
            self.index=index
            self.cover=np.zeros((n,n),'f')
            self.dye=np.zeros((3,n,n),'f')
            self.axis=(np.arange(n)+.5)/n

        def blob(self,cx,cy,aa,bb,angle,tint,soft=16.,lit=True):
            """One ellipse: coverage soft at the rim, lit from above."""
            reach=max(aa,bb)*1.15+.004
            r0,r1=int(max(0,(cy-reach)*n)),int(min(n,(cy+reach)*n)+1)
            c0,c1=int(max(0,(cx-reach)*n)),int(min(n,(cx+reach)*n)+1)
            if r1<=r0 or c1<=c0:
                return
            x=self.axis[None,c0:c1]-cx
            y=self.axis[r0:r1,None]-cy
            u=x*math.cos(angle)+y*math.sin(angle)
            v=-x*math.sin(angle)+y*math.cos(angle)
            e=np.clip((1.05-(u/aa)**2-(v/bb)**2)*soft,0.,1.)
            shade=.74+.36*np.clip(-v/bb,-1.,1.) if lit else 1.
            self.cover[r0:r1,c0:c1]+=e
            for channel in range(3):
                self.dye[channel][r0:r1,c0:c1]+=e*tint[channel]*shade

        def line(self,cx,cy,angle,half,width,tint):
            """A stalk or twig along a direction."""
            reach=half+width*4
            r0,r1=int(max(0,(cy-reach)*n)),int(min(n,(cy+reach)*n)+1)
            c0,c1=int(max(0,(cx-reach)*n)),int(min(n,(cx+reach)*n)+1)
            if r1<=r0 or c1<=c0:
                return
            x=self.axis[None,c0:c1]-cx
            y=self.axis[r0:r1,None]-cy
            u=x*math.cos(angle)+y*math.sin(angle)
            v=-x*math.sin(angle)+y*math.cos(angle)
            e=np.clip((1.-(u/half)**2)*30.,0.,1.)*np.clip((1.-(v/width)**2)*30.,0.,1.)*(u>0.)
            self.cover[r0:r1,c0:c1]+=e
            for channel in range(3):
                self.dye[channel][r0:r1,c0:c1]+=e*tint[channel]

        def finish(self):
            cover=np.clip(self.cover,0.,1.)
            dye=[cover*c/np.maximum(self.cover,1e-6) for c in self.dye]
            halve=lambda a:a.reshape(size,2,size,2).mean(axis=(1,3))
            cover,dye=halve(cover),[halve(c) for c in dye]
            col,row=self.index%2,self.index//2
            r,c=row*size,col*size
            for channel in range(3):
                atlas[r:r+size,c:c+size,channel]=dye[channel]
            mask[r:r+size,c:c+size]=cover

    # Branchlets with fine paired leaves. Veins and gaps survive up close.
    broad=Tile(0)
    for j in range(7):
        a=math.pi*.5+(j-3)*.35
        length=.78-.105*abs(j-3)
        x=.5
        y=.06+.06*abs(j-3)
        broad.line(x,y,a,length*.5,.005,(.44,.34,.16))
        for k in range(9):
            t=(k+.8)/10.
            for sign in (-1.,1.):
                orient=a+sign*rng.uniform(.52,1.26)
                r=rng.uniform(.033,.068)
                xx=x+math.cos(a)*length*t+r*math.cos(orient)
                yy=y+math.sin(a)*length*t+r*math.sin(orient)
                g=rng.uniform(.36,.82)
                broad.blob(xx,yy,r,r*.43,orient,(g*.66,g,g*.34))
    broad.finish()

    # 3: one feather frond, the stalk up the middle
    palm=Tile(1)
    palm.line(.5,.015,math.pi/2,.47,.007,(.70,.74,.42))
    for k in range(24):
        t=.09+.86*k/24
        span=.21*(1.-abs(t-.52)*1.2)+.025
        for sign in (-1.,1.):
            angle=math.atan2(.40,sign*.92)
            palm.blob(.5+sign*span*.5*math.cos(angle),t+span*.5*math.sin(angle),span*.5,.0085*(1.-abs(t-.52)*.4),
                      angle,(.64+.2*t,.72+.18*t,.40))
    palm.finish()

    # 4: three twigs hung with long narrow leaves
    bamboo=Tile(2)
    for k in range(3):
        angle=math.pi/2+(k-1)*.66
        dx,dy=math.cos(angle),math.sin(angle)
        bamboo.line(.5,.03,angle,.45,.006,(.66,.74,.44))
        for j in range(4):
            along=.45*(.28+.72*(j+.5)/4)
            side=1 if j%2 else -1
            leaf=angle+side*1.02
            lx,ly=.5+along*dx+.03*dy,along*dy
            g=rng.uniform(.70,.92)
            bamboo.blob(lx+math.cos(leaf)*.085,ly+math.sin(leaf)*.085,rng.uniform(.15,.19),.022,leaf,(g*.58,g,g*.3))
    bamboo.finish()

    # 5: many small dark leaves packed close
    shrub=Tile(3)
    for i in range(64):
        a=rng.uniform(0,math.tau)
        d=.4*math.sqrt(rng.uniform(0,1))
        g=rng.uniform(.44,.64)
        shrub.blob(.5+math.cos(a)*d,.5+math.sin(a)*d*.9,rng.uniform(.046,.062),rng.uniform(.034,.046),
                   rng.uniform(0,math.tau),(g*.62,g,g*.36),soft=18.)
    shrub.finish()

    colour=np.clip(atlas*255.,0,255).astype('uint8')
    cover=np.clip(mask*255.,0,255).astype('uint8')
    return np.ascontiguousarray(colour).tobytes(),np.ascontiguousarray(np.repeat(cover[:,:,None],3,axis=2)).tobytes()
