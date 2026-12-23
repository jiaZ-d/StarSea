import math
import sys
from pathlib import Path
import time
import numpy as np
import moderngl as gl
from PIL import Image
from PySide6.QtCore import Qt, QPoint, QRectF
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QWidget
from PySide6.QtGui import QImage, QPainter, QColor, QPen, QFont

import shaders as s
import atmosphere
import firmament
import territory
import palace
import weather
import scree
import housing
import fauna
import morph
import journeys
import expedition_view
import intent
import construct
import vision
import creation
import ecology
import forest
from simulation import UNIT, TILE, MODES, FARMS, WOODS
from stream import ChunkCache, visible, SPAN, FIR_GRID, instances

ROOT = Path(getattr(sys,'_MEIPASS',Path(__file__).resolve().parent.parent))


WALK_GRID=np.array([(x,y) for y in range(-1,3) for x in range(-1,3)],float)


def lens_factor(zoom):
    """Pull the near camera back with a matching longer lens.
    Framing at the focus point stays constant while the mountains behind
    it retain more of their height relative to foreground trees.
    """
    t=min(1.,max(0.,(.105-zoom)/.077))
    return 1.+.52*t*t*(3.-2.*t)


def grid(n,m):
    a = np.arange((n-1)*m).reshape(-1,m)[:,:-1].ravel()
    return np.stack((a,a+1,a+m,a+1,a+m+1,a+m),axis=1).astype('i')


def rim(n,radius):
    a=np.linspace(-radius,radius,n)
    b=np.full_like(a,radius)
    edge=np.stack((np.r_[a,b,a[::-1],-b],np.r_[-b,a,b,a[::-1]],np.zeros(n*4)),axis=1)
    base = edge.copy()
    base[:,2] = 1
    ring = np.vstack((edge,base,base+[0,0,1],base+[0,0,1]))
    ring[3*len(edge):,:] = (0,0,2)
    return ring.astype('f'),grid(4,len(edge))


def patch(n,lo,hi):
    a=np.linspace(lo,hi,n)
    x,y=np.meshgrid(a,a)
    return np.stack((x,y,x*0-1),axis=-1).astype('f'),grid(n,n)


def unit(v):
    return v/np.linalg.norm(v)


class Atlas(QWidget):
    """Live overview. Its pixels address the identical terrain used for picking."""
    def __init__(self,view):
        super().__init__()
        self.view=view
        self.setFixedSize(142,142)
        self.setCursor(Qt.CrossCursor)
        self.setToolTip('拖动星图定位，双击地面靠近')
        self.stamp=None

    def paintEvent(self,event):
        w=self.view.game.world
        if self.stamp!=(w,w.steps):
            self.stamp=(w,w.steps)
            i=np.linspace(0,w.size-1,142).round().astype(int)
            sel=np.ix_(i[::-1],i)
            h=w.height[sel]-w.sea
            p=w.plants[sel][:,:,None]
            dry=np.array([164,132,88])*(1-p)+p*np.array([40,108,71])
            rgb=np.where((h>0)[:,:,None],dry,np.array([30,99,130]))
            rgb+=np.clip(h*234,-47,90)[:,:,None]
            if w.regional is not None:
                reg=w.regional[sel]
                ice=reg[...,0:1]; arid=reg[...,1:2]; trop=reg[...,2:3]
                rgb=rgb*(1-.85*ice)+np.array([238,245,252])*(.85*ice)
                rgb=rgb*(1-.7*arid)+np.array([214,178,116])*(.7*arid)
                rgb=rgb*(1-.65*trop)+np.array([52,122,74])*(.65*trop)
            if w.viable>=FARMS:
                rgb[w.people[sel]>.055]=[255,220,128]
            if w.fringe:rgb[w._void[sel]]=[10,26,40]
            a=rgb.clip(0,255).astype('uint8')
            self.bitmap=QImage(a.data,142,142,426,QImage.Format_RGB888).copy()
        painter=QPainter(self)
        painter.drawImage(0,0,self.bitmap)
        x,y=self.view.target[:2]/w.radius
        center=QPoint(int((1+x)*71),int((1-y)*71))
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#ffda89'),2))
        for obj in w.creations:
            a,b=obj['xy']
            painter.drawEllipse(QPoint(round(71+a*141/w.size),round(71-b*141/w.size)),4,4)
        painter.setPen(QPen(QColor('#052535'),1))
        painter.setBrush(QColor('#5fffea'))
        for species in w.wildlife:
            if species['count']:
                u,v=species['xy']
                painter.drawEllipse(QPoint(round(71+u*141/w.size),round(71-v*141/w.size)),3,3)
        if w.laws['mode']=='仙侠':
            for i in firmament.sites(w):
                s=firmament.site(w,i)
                if s:
                    if i<0:continue
                    a,b=s['xy']
                    painter.setBrush(QColor('#fff2ac' if i<0 else '#efad61'))
                    painter.drawRect(round(68+a*141/w.size),round(68-b*141/w.size),6,6)
        for trip in journeys.active(w):
            painter.setPen(QPen(QColor('#ff745c' if trip['kind']=='军队' else '#fff3bc'),1.6))
            pts=[QPoint(round(71+u*141/w.size),round(71-v*141/w.size)) for u,v in trip['path']]
            for p,q in zip(pts,pts[1:]):painter.drawLine(p,q)
        painter.setBrush(Qt.NoBrush)
        painter.setPen(QPen(QColor('#ffe1a3'),2))
        painter.drawEllipse(center,5,5)
        a=self.view.angle
        painter.drawLine(center,center+QPoint(int(-math.cos(a)*14),int(math.sin(a)*14)))

    def mousePressEvent(self,e):
        x,y=e.position().toTuple()
        w=self.view.game.world
        if not territory.contains(w,(x-71)/71*w.radius,(71-y)/71*w.radius):return
        self.view.leave_walk()
        self.view.shrine=None
        self.view.expedition=None
        self.view.tracked=None
        self.view.landmark=None
        self.view.destination[:2]=np.clip([(x-71)/71,(71-y)/71],-1,1)*self.view.game.world.radius
        self.view.desired=min(self.view.desired,.25)
        self.view.setFocus()

    def mouseMoveEvent(self,e):
        if e.buttons() & Qt.LeftButton:
            self.mousePressEvent(e)


class View(QOpenGLWidget):
    def __init__(self,game):
        super().__init__()
        self.game=game
        self.weather=None
        self.court_mix=0.
        self.walking=False
        self.local_floors={}
        self.obstacles=None
        self.drag=None
        self.keys=set()
        self.hover=None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.started=time.monotonic()
        self.ready=False
        self.chunks=0
        self.detail=0
        self.last_radius=game.world.radius
        self.motion=fauna.Motion()
        self.stamp=0.
        self.herds=[]
        self.selected=None      # ('fauna',i) or ('creation',i) clicked in the scene
        self.shrine=None
        self.cloud_pan=np.zeros(2)
        self.labels=True        # name tags over the herds and creations
        self.tags=[]            # screen-space label rows for paintEvent
        self.tag_pick=[]        # clickable anchors for the mouse
        self.observed=0.        # real-time steps accumulated while paused
        self._pose_base=0       # first free pose row after the wildlife
        self.reset()

    def follow(self,index):
        self.leave_walk()
        self.selected=None
        self.landmark=None
        self.tracked=index
        self.desired=.022
        self.pitch=.41
        s=self.game.world.wildlife[index]
        x,y=s['xy']
        self.angle=math.atan2(-y,-x) if max(abs(x),abs(y))>self.game.world.size//2-7 else -1.34
        self.destination[:2]=np.array(s['xy'])/UNIT

    def visit(self,index,arrive=False):
        self.leave_walk()
        self.selected=None
        self.tracked=None
        self.landmark=index
        self.arrived=arrive
        o=self.game.world.creations[index]
        self.pitch=.42 if arrive else .30
        self.angle=-1.27
        self.desired=max(.036,(.077 if arrive else .36)*construct.scale(o))
        self.aim()

    def aim(self):
        o=self.game.world.creations[self.landmark]
        p=o['plan']
        pos=construct.anchor(self,o)
        if self.arrived:
            pos+=construct.scale(o)*np.asarray(creation.landing(p))*.01
            pos[2]+=.04*construct.scale(o)
        else:
            extent=max(d['z']+d['height'] for d in p['parts'])
            if p['destination']:
                extent=max(creation.landing(p)[2]+12,extent)
            factor=.09+.91*vision.fraction(o)
            pos[2]+=extent*.005*construct.scale(o)*factor
            self.desired=max(.046,construct.scale(o)*max(.23,.0034*extent)*(.34+.66*factor))
        self.destination=pos

    def visit_shrine(self,index):
        p=palace.anchor(self,index)
        if p is None:return
        self.leave_walk()
        self.tracked=self.landmark=None
        self.selected=('dao',index)
        self.shrine=index
        self.cloud_pan[:]=0.
        self.desired=.084 if index<0 else .039
        self.angle=-1.398
        self.pitch=.32 if index<0 else .33
        self.destination=p+[0.,0.,.023 if index<0 else .022]

    def follow_trip(self,trip):
        self.leave_walk()
        self.selected=self.landmark=self.tracked=self.shrine=None
        self.expedition=trip['id']
        self.pitch=.76
        heading=expedition_view.sample(trip,trip.get('package',{}).get('side',trip.get('aid',[0])[0]),self.game.travel_phase)[1]
        self.angle=heading-1.12
        self.desired=.0135
        self.destination[:2]=expedition_view.focus(trip,self.game.travel_phase)
        self.target[:2]=self.destination[:2]
        self.target[2]=self.destination[2]=self.elevation(*self.target[:2])

    def reset(self):
        self.expedition=None
        self.shrine=None
        self.leave_walk()
        self.selected=self.pending_click=None
        self.tag_boxes=[]
        self.landmark=None
        self.arrived=False
        self.tracked=None
        self.angle=-1.02
        self.pitch=.54
        self.zoom=self.game.world.radius
        self.desired=self.zoom
        self.last_radius=self.zoom
        self.target=np.zeros(3)
        self.destination=self.target.copy()
        self.update()

    def elevation(self,x,y):
        w=self.game.world
        i,j=(np.clip(np.asarray(v)*UNIT+w.size//2,0,w.size-1.0001) for v in (x,y))
        a,b=i.astype(int),j.astype(int)
        u,v=i-a,j-b
        h=w.height
        flat=(h[b,a]*(1-u)+h[b,a+1]*u)*(1-v)+(h[b+1,a]*(1-u)+h[b+1,a+1]*u)*v
        return np.maximum(w.sea, flat+housing.ripple(np.asarray(x,'f'),np.asarray(y,'f'),flat,w.sea))

    def leave_walk(self):
        if not self.walking:return
        self.walking=False
        self.obstacles=None
        self.local_floors={}
        self.pitch=max(.23,self.pitch)
        self.zoom=self.desired=.041
        self.keys.clear()

    def toggle_walk(self):
        if self.walking:
            self.leave_walk()
            return
        self.shrine=None
        self.walking=True
        self.tracked=self.landmark=self.selected=None
        self.arrived=False
        self.keys.clear()
        self.pitch=-.065
        self.walk_height=.0043
        self.zoom=self.desired=.012
        self.target[:2]=np.clip(self.target[:2],-.9999*self.game.world.radius,.9999*self.game.world.radius)
        if not territory.contains(self.game.world,*self.target[:2]):
            edge=(self.game.world.rings+2)/3-.001
            self.target[:2]=np.clip(self.target[:2],-edge,edge)
        self.target[2]=self.elevation(*self.target[:2])
        self.destination=self.target.copy()

    def observe_body(self,direction):
        """Find a nearby, unobstructed sightline on the current terrain."""
        if not self.walking:self.toggle_walk()
        self.walk_height=.034
        self.angle=math.atan2(-direction[1],-direction[0])
        self.pitch=-max(.15,math.asin(direction[2])-.185)
        w=self.game.world
        radii=np.repeat([0.,.054,.10,.18,.27,.4],20)
        angles=np.arange(len(radii))*math.tau/20
        x,y=np.clip(self.target[:2,None]+radii*[np.cos(angles),np.sin(angles)],-.98*w.radius,.98*w.radius)
        base=self.elevation(x,y)+self.walk_height
        travel=np.geomspace(.008,min(2.8*w.radius,.8/max(.04,direction[2])),75)
        xx=x[:,None]+travel*direction[0]
        yy=y[:,None]+travel*direction[1]
        zz=base[:,None]+travel*direction[2]
        obstruction=self.elevation(xx,yy)+.024+travel*.048-zz
        obstruction[np.maximum(abs(xx),abs(yy))>w.radius]=-1
        risk=obstruction.max(axis=1)
        for i in firmament.sites(w):
            pos=palace.anchor(self,i)
            if pos is None:continue
            dist=np.hypot(xx-pos[0],yy-pos[1])
            blocked=(dist<(.41 if i<0 else .039))&(abs(zz-pos[2])<(.28 if i<0 else .066))
            risk[blocked.any(axis=1)]=1.
        if w.fringe:
            risk[[not territory.contains(w,a,b) for a,b in zip(x,y)]]=1e4
        index=np.argmin(radii+np.maximum(0,risk)*60.)
        self.target[:2]=self.destination[:2]=[x[index],y[index]]

    def ground_eye(self):
        """Match the current visible height field and building terraces."""
        w=self.game.world
        loc=self.target[:2]
        # Step back out of solid house footprints, including after a new build.
        buildings=getattr(self,'obstacles',None)
        if buildings is not None and self.loaded is w:
            for _ in range(4):
                delta=loc-buildings[:,:2]
                dist=np.hypot(delta[:,0],delta[:,1])
                push=buildings[:,2]-dist
                k=int(np.argmax(push))
                if push[k]<=0:break
                direction=delta[k]/dist[k] if dist[k]>1e-6 else np.array([1.,0.])
                loc[:]=np.clip(loc+direction*(push[k]+.0002),-w.radius+.001,w.radius-.001)
                self.destination[:2]=loc
        if w.laws['mode']=='仙侠':
            for site in w.dao['sects']:
                centre=np.array(site['xy'])/UNIT
                delta=loc-centre
                dist=np.linalg.norm(delta)
                if dist<.030:
                    direction=delta/dist if dist>.0001 else np.array([0.,-1.])
                    if max(abs(centre+direction*.031))>=w.radius:direction=-direction
                    loc[:]=np.clip(centre+direction*.031,-w.radius+.001,w.radius-.001)
                    self.destination[:2]=loc
        # Bound the near plane over the corners of the displaced terrain mesh.
        stride=UNIT*8
        xy=(np.floor(loc*stride)+WALK_GRID)/stride
        x,y=xy.T
        a,b=np.clip(xy.T*UNIT+w.size//2,0,w.size-1.0001)
        i,j=a.astype(int),b.astype(int)
        u,v=a-i,b-j
        def height(h):
            return (1-v)*((1-u)*h[j,i]+u*h[j,i+1])+v*((1-u)*h[j+1,i]+u*h[j+1,i+1])
        z=height(self.previous[:,:,0])
        if self.before_idx!=self.after_idx:
            z=z*self.game.phase+height(self.start_heights)*(1.-self.game.phase)
        z+=housing.ripple(x,y,z,self.current_sea)
        for rows in self.local_floors.values():
            for cx,cy,h in rows:
                gap=np.abs(xy-[cx,cy])*36.
                dist=.67*gap.max(axis=1)+.33*np.linalg.norm(gap,axis=1)
                t=np.clip((.6-dist)*5.,0.,1.)
                z+=(h-z)*t*t*(3.-2.*t)
        # Smooth on gentle ground; the safety bound takes priority at cliffs.
        t=loc*stride-np.floor(loc*stride)
        a,b=t
        surface=(1-b)*((1-a)*z[5]+a*z[6])+b*((1-a)*z[9]+a*z[10])
        self.target[2]=max(self.current_sea,surface)
        return np.array([*loc,max(self.target[2]+self.walk_height,z.max()+.0008)])

    def camera_position(self):
        if self.walking:return self.ground_eye()
        w=self.game.world
        dist=(5.65-w.scale*.85)*self.zoom*lens_factor(self.zoom)
        # Keep the full underside orbit only while the entire slab fits inside
        # the orbit. Lift the camera before zooming through the crust.
        outer=np.linalg.norm(w.radius+abs(self.target[:2]))+.55
        t=np.clip((dist-outer)/(.65*w.radius),0.,1.)
        self.pitch=max(self.pitch,.04-1.61*t*t*(3-2*t))
        f=math.cos(self.pitch)
        eye=self.target+dist*np.array([f*math.cos(self.angle),f*math.sin(self.angle),math.sin(self.pitch)])
        if dist<=outer and max(abs(eye[:2]))<=w.radius+.02:
            # Bound the whole near plane, including the displaced mesh and
            # both height fields during interpolation, rather than one ray.
            a,b=np.rint(eye[:2]*UNIT).astype(int)+w.size//2
            region=np.s_[max(0,b-2):b+3,max(0,a-2):a+3]
            heights=w.height[region]
            if getattr(self,'start_heights',None) is not None:
                heights=heights*self.game.phase+self.start_heights[region]*(1-self.game.phase)
            eye[2]=max(eye[2],float(heights.max())+.019,self.current_sea+.015)
            # Terrain between here and the target must not swallow the camera:
            # sample the sight line and ride above the tallest intercept, so a
            # close look at a mountainside slides over the slope instead of
            # ending up inside the snow.
            for f in np.linspace(.15,1.,9):
                p=self.target+(eye-self.target)*f
                if max(abs(p[:2]))<=w.radius-.002:
                    eye[2]=max(eye[2],float(self.elevation(p[0],p[1]))+(.006+.018*f if self.expedition else .012+.05*f))
        if self.shrine is not None and self.shrine<0:
            site=palace.anchor(self,self.shrine)
            if site is not None:
                eye[2]=max(eye[2],site[2]+palace.clearance(*(eye[:2]-site[:2])))
        return eye

    def pick(self,pos):
        if not hasattr(self,'inverse'):
            return
        v=self.inverse@np.array([2*pos.x()/self.width()-1,1-2*pos.y()/self.height(),1,1])
        ray=unit(v[:3]/v[3]-self.eye)
        dist=np.linalg.norm(self.eye)
        radius=self.game.world.radius
        samples=(np.geomspace(.00022,dist+1.6*radius,1500) if self.walking else
                 np.linspace(max(.005,dist-1.6*radius),dist+1.6*radius,int(520*radius)))
        pts=self.eye+samples[:,None]*ray
        x,y,z=pts.T
        hits=np.flatnonzero((abs(x)<radius)&(abs(y)<radius)&(z<=self.elevation(x,y))&(z>-.2))
        if self.game.world.fringe and len(hits):
            hits=[k for k in hits if territory.contains(self.game.world,x[k],y[k])]
        if len(hits) and (self.walking or self.eye[2]>-.04):
            p=pts[hits[0]]
            p[2]=self.elevation(*p[:2])
            return p

    def mouseDoubleClickEvent(self,event):
        for box,(kind,i) in reversed(self.tag_boxes):
            if kind=='dao' and box.contains(event.position()):
                self.visit_shrine(i)
                self.moved=8.
                return
        if self.shrine is not None and self.shrine<0:
            self.visit_shrine(self.shrine)
            return
        self.selected=self.pending_click=None
        self.moved=8.
        self.landmark=None
        p=self.pick(event.position())
        if p is not None:
            self.tracked=None
            if self.walking:
                self.target=p.copy()
                self.destination=p
                return
            self.destination=p
            self.desired=min(.22,self.zoom)
            self.pitch=max(.28,self.pitch)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_W,Qt.Key_A,Qt.Key_S,Qt.Key_D):
            self.keys.add(event.key())
        else:
            super().keyPressEvent(event)

    def keyReleaseEvent(self,event):
        self.keys.discard(event.key())

    def focusOutEvent(self,event):
        self.keys.clear()
        super().focusOutEvent(event)

    def pan(self,delta):
        radius=self.game.world.radius
        if self.shrine is not None and self.shrine<0:
            p=palace.anchor(self,self.shrine)
            if p is not None:
                self.cloud_pan+=delta
                self.cloud_pan/=max(1.,np.linalg.norm(self.cloud_pan)/.158)
                self.destination[:2]=p[:2]+self.cloud_pan
                return
        self.destination[:2]=np.clip(self.destination[:2]+delta,-radius,radius)

    def move(self,dt):
        w=self.game.world
        radius=w.radius
        if radius!=self.last_radius:
            if self.desired>=self.last_radius*.78:
                self.desired*=radius/self.last_radius
            self.last_radius=radius
        f=1-math.exp(-dt*10)
        if self.game.encounter:
            trip=journeys.find(w,self.game.encounter)
            self.game.encounter=None
            if trip:self.follow_trip(trip)
        if self.expedition:
            trip=journeys.find(w,self.expedition)
            if trip and not self.walking and self.shrine is None and self.landmark is None and self.tracked is None:
                self.destination[:2]=expedition_view.focus(trip,self.game.travel_phase)
            else:self.expedition=None
        if self.walking and self.desired>.013:
            requested=self.desired
            self.leave_walk()
            self.desired=requested
        self.zoom+=(self.desired-self.zoom)*f
        x,y=math.cos(self.angle),math.sin(self.angle)
        a=(Qt.Key_D in self.keys)-(Qt.Key_A in self.keys)
        b=(Qt.Key_W in self.keys)-(Qt.Key_S in self.keys)
        if self.walking:
            travel=np.array([-x*a-y*b,-y*a+x*b])
            self.destination[:2]=np.clip(self.destination[:2]+travel*min(dt,.08)*.014/max(1.,math.hypot(a,b)),
                                         -radius+.002,radius-.002)
            if not territory.contains(w,*self.destination[:2]):self.destination[:2]=self.target[:2]
            self.target[:2]+=(self.destination[:2]-self.target[:2])*f
            return
        if a or b:
            self.expedition=None
            self.landmark=None
            self.tracked=None
            self.pan(np.array([-y*a-x*b,x*a-y*b])*dt*self.zoom*2)
        self.destination[2]=self.elevation(*self.destination[:2])*np.clip((.8-self.zoom)*2,0,1)
        if self.shrine is not None:
            site=palace.anchor(self,self.shrine)
            if site is None or self.landmark is not None or self.tracked is not None:
                if self.shrine<0 and site is None and self.landmark is None and self.tracked is None:
                    merged=next((e for e in reversed(w.events) if e['id'].startswith('dao-merge-')
                                 and e.get('soul')==-self.shrine and e['year']==w.year),None)
                    self.reset()
                    if merged:
                        self.destination[:2]=np.asarray(merged['xy'])/UNIT
                        self.desired=.195
                        self.pitch=1.19
                        self.angle=-1.57
                    return
                self.shrine=None
            elif self.shrine>=0 and np.linalg.norm(site[:2]-self.destination[:2])>.001:
                self.shrine=None
            else:
                if self.shrine<0:self.destination[:2]=site[:2]+self.cloud_pan
                self.destination[2]=site[2]+(.023 if self.shrine<0 else .022)
        if self.tracked is not None:
            s=self.game.world.wildlife[self.tracked]
            if s['count']:
                lead=next((herd for herd in self.herds if herd['n']==self.tracked),None)
                self.destination[:2]=lead['centre'] if lead else np.array(s['xy'])/UNIT
                self.destination[2]=self.elevation(*self.destination[:2])+(lead['focus'] if lead and lead.get('focus') is not None else
                    .55*lead['top'] if lead and lead['mesh'] in fauna.SKINS else fauna.LIFT.get(s['form'],.005))
            else:
                self.tracked=None
        if self.landmark is not None:
            self.aim()
            f=1-math.exp(-dt*3.4)
        self.target+=(self.destination-self.target)*f

    def mousePressEvent(self,event):
        self.drag=event.position()
        self.moved=0.

    def mouseReleaseEvent(self,event):
        self.drag=None
        if self.moved>7. or event.button()!=Qt.LeftButton:
            self.moved=0.
            return
        self.moved=0.
        self.pending_click=None
        self.selected=next((key for box,key in reversed(self.tag_boxes) if box.contains(event.position())),None)
        if self.selected is None:
            self.pending_click=event.position()
        self.setFocus()
        self.update()

    def mouseMoveEvent(self,event):
        self.hover=event.position()
        if self.drag is not None:
            d=event.position()-self.drag
            self.moved=self.moved+abs(d.x())+abs(d.y())
            self.drag=event.position()
            if event.buttons() & Qt.RightButton:
                self.expedition=None
                self.landmark=None
                self.tracked=None
                x,y=math.cos(self.angle),math.sin(self.angle)
                self.pan(self.zoom*.003*np.array([d.x()*y-d.y()*x,-d.x()*x-d.y()*y]))
            else:
                self.angle-=d.x()*.005
                self.pitch=max(-1.52,min(1.52,self.pitch-d.y()*.004)) if self.walking else max(-1.569,min(1.57079,self.pitch+d.y()*.005))
            self.update()

    def wheelEvent(self,event):
        self.expedition=None
        self.landmark=None
        self.tracked=None
        delta=event.angleDelta().y()
        if self.walking:
            self.walk_height=np.clip(self.walk_height*math.exp(-delta*.00135),.0028,.034)
            self.update()
            return
        self.desired=np.clip(self.desired*math.exp(-delta*.00135),.028,1.95*self.game.world.radius)
        if self.shrine is not None:
            if self.desired<self.game.world.radius*.7:return
            if self.shrine<0:
                self.reset()
                return
            self.shrine=None
        if delta>0:
            p=self.pick(event.position())
            if p is not None:
                self.destination+=(p-self.destination)*min(.8,delta*.0014)
        elif self.desired>=self.game.world.radius:
            self.destination*=.66
        self.update()

    def initializeGL(self):
        ctx=self.ctx=gl.create_context(require=330)
        self.pick_buffer=ctx.simple_framebuffer((9,9),components=4,dtype='f4')
        self.air=atmosphere.Air(ctx)
        self.storm=atmosphere.Storm(ctx)
        self.storm.sound=getattr(self.window(),'prefs',{}).get('thunder',True)
        self.progs=[]
        def program(v,f):
            p=ctx.program(vertex_shader=v,fragment_shader=f)
            self.progs.append(p)
            return p
        self.sky_program=program(s.SKY_V,s.SKY_F)
        self.sky=ctx.vertex_array(self.sky_program,[])
        self.orb=program(s.SKY_V,s.ORB_F)
        self.bodies=ctx.vertex_array(self.orb,[])
        self.star_buf=ctx.buffer(self.game.space.lights())
        self.stars=ctx.vertex_array(program(s.STAR_V,s.STAR_F),[(self.star_buf,'3f 3f','direction','flux')])
        self.ground=program(s.GROUND_V,s.GROUND_F)
        self.stones=scree.Stones(ctx,program(scree.VERT,scree.FRAG),ROOT/'assets/scree.npz')
        self.cover=ctx.program(vertex_shader=s.COVER_V,geometry_shader=s.COVER_G,fragment_shader=s.COVER_F)
        self.progs.append(self.cover)
        self.understory=ctx.vertex_array(self.cover,[])
        self.constructs=construct.Renderer(ctx)
        self.palaces=palace.Renderer(ctx,program)
        self.patches={lod:self.mesh(patch(TILE*lod+1,0,SPAN)) for lod in (1,2,4,8)}
        self.boundary=[]
        lat,lon=np.mgrid[-math.pi/2:math.pi/2:97j,0:math.tau:193j]
        sphere=np.stack((np.cos(lat)*np.cos(lon),np.cos(lat)*np.sin(lon),np.sin(lat)),axis=-1).astype('f')
        self.shell=ctx.vertex_array(program(s.SHELL_V,s.SHELL_F),[(ctx.buffer(sphere),'3f','vertex')],ctx.buffer(grid(97,193)))
        self.tree=program(s.TREE_V,s.TREE_F)
        self.prop=prop=program(s.PROP_V,s.PROP_F)
        self.fauna_buf=ctx.buffer(reserve=8*4*fauna.CAPACITY,dynamic=True)
        self.poses=ctx.texture((fauna.BONES,fauna.CAPACITY),1,dtype='f4')
        self.dynamic_meshes={}
        self.fauna={}
        self.animals={}
        self.joints={}
        # Each mesh owns a program and a joint table: pivot, axis and parent
        # of every bone, read by the shader as a two-row texture.
        for mesh in fauna.MESHES:
            verts,faces=fauna.model(mesh)[0]
            pivot,axis=fauna.rig(mesh)
            table=np.zeros((2,fauna.BONES,4),'f4')
            table[0,:,:3]=pivot
            table[0,:,3]=axis[:,3]
            table[1,:,:3]=axis[:,:3]
            joints=ctx.texture((fauna.BONES,2),4,dtype='f4')
            joints.write(table.tobytes())
            self.joints[mesh]=joints
            prog=self.fauna[mesh]=program(s.FAUNA_V,s.FAUNA_F)
            prog['ghost'].value=float(mesh==fauna.GHOST)
            prog['coatType'].value={'虎':2,'雪豹':3,'野牛':4,'鹿':5}.get(mesh,int(mesh in fauna.SKINS))
            self.animals[mesh]=ctx.vertex_array(prog,[
                (ctx.buffer(verts),'3f 3f 3f 4f 1f','vertex','normal','fur','skin','surface'),
                (self.fauna_buf,'4f 4f /i','site','look')],ctx.buffer(faces))
        # Settlement residents share the fauna shader: same joints layout,
        # their own instance buffer so wildlife rows never crowd them out.
        self.people_buf=ctx.buffer(reserve=8*4*fauna.VILL_BUDGET,dynamic=True)
        verts,faces=fauna.model('人')[0]
        pivot,axis=fauna.rig('人')
        table=np.zeros((2,fauna.BONES,4),'f4')
        table[0,:,:3]=pivot; table[0,:,3]=axis[:,3]; table[1,:,:3]=axis[:,:3]
        self.people_joints=ctx.texture((fauna.BONES,2),4,dtype='f4'); self.people_joints.write(table.tobytes())
        self.people_prog=program(s.FAUNA_V,s.FAUNA_F)
        self.people_prog['ghost'].value=0.
        self.people_prog['biped'].value=True
        self.people_vao=ctx.vertex_array(self.people_prog,[
            (ctx.buffer(verts),'3f 3f 3f 4f 1f','vertex','normal','fur','skin','surface'),
            (self.people_buf,'4f 4f /i','site','look')],ctx.buffer(faces))
        self.expedition_vao={}
        for gear in ('军队','商队'):
            verts,faces=fauna.human(gear)[0]
            self.expedition_vao[gear]=ctx.vertex_array(self.people_prog,[
                (ctx.buffer(verts),'3f 3f 3f 4f 1f','vertex','normal','fur','skin','surface'),
                (self.people_buf,'4f 4f /i','site','look')],ctx.buffer(faces))
        self.shadow=program(s.SHADOW_V,s.SHADOW_F)
        disc=[]
        for i in range(20):
            a,b=i*math.tau/20,(i+1)*math.tau/20
            disc+=[0.,0.,math.cos(a),math.sin(a),math.cos(b),math.sin(b)]
        # The shadow only reads `site`; the tint half of each row is padding.
        self.shadows=ctx.vertex_array(self.shadow,[
            (ctx.buffer(np.asarray(disc,dtype='f4')),'2f','corner'),
            (self.fauna_buf,'4f 16x /i','site')])
        self.shadows_people=ctx.vertex_array(self.shadow,[
            (ctx.buffer(np.asarray(disc,dtype='f4')),'2f','corner'),
            (self.people_buf,'4f 16x /i','site')])
        self.cache=ChunkCache(ctx,self.tree,{look:{lod:ctx.buffer(mesh(lod)) for lod in (1,2,4)} for look,mesh in forest.MESHES.items()})
        self.lot_buf=ctx.buffer(reserve=6*4*512,dynamic=True)
        self.homes={}
        for stage in range(5):
            for style in range(len(housing.STYLES)):
                for near in (True,False):
                    mesh=ctx.buffer(housing.mesh(stage,near,style))
                    self.homes[stage,style,near]=ctx.vertex_array(prop,[
                        (mesh,'3f 3f 1f','vertex','normal','material'),
                        (self.lot_buf,'4f 3f /i','base','variant')])
        self.tex={'crags':ctx.texture((512,512),1,housing.CRAGS.tobytes(),dtype='f4')}
        for name,path in [('stars','assets/void.jpg'),('daylight','assets/daylight.jpg'),
                          ('timber','blender/textures/rough_wood_Diffuse.jpg'),('slates','blender/textures/roof_slates_02_Diffuse.jpg'),
                          ('stoneNormal','blender/textures/rock_face_03_nor_gl.jpg'),('grassNormal','blender/textures/grass_ground_nor_gl.jpg'),('stone','blender/textures/rock_face_03_Diffuse.jpg'),
                          ('needles','blender/textures/fir_tree_01_twig_diff.jpg'),
                          ('mask','blender/textures/fir_tree_01_twig_alpha.png'),
                          ('grass','blender/textures/grass_ground_Diffuse.jpg'),('sand','blender/textures/gravelly_sand_Diffuse.jpg')]:
            with Image.open(ROOT/path) as img:
                if name not in ('stars','daylight'):
                    img.thumbnail((1024,1024))
                texture=ctx.texture(img.size,3,img.convert('RGB').transpose(Image.Transpose.FLIP_TOP_BOTTOM).tobytes())
                texture.build_mipmaps()
                if name=='daylight':texture.repeat_y=False
                if name not in ('daylight','stars'):texture.anisotropy=min(8.,ctx.max_anisotropy)
                self.tex[name]=texture
        # Leaves of every other tree shape are drawn here, not shipped.
        for name,data in zip(('leafmap','leafalpha'),forest.leaves()):
            texture=ctx.texture((256,256),3,data)
            texture.build_mipmaps()
            self.tex[name]=texture
        self.flora_version=-1
        self.flora_dim=0
        self.grove_version=-1
        side=self.game.world.size
        zone=ctx.texture((side,side),4,dtype='f4')
        zone.repeat_x=zone.repeat_y=False
        zone.write(np.zeros((side,side,4),'f4').tobytes())
        self.tex['zone']=zone
        self.zone_version=-1
        self.tex['plots']=ctx.texture((1,1),4,dtype='f4')
        self.tex['poses']=self.poses
        self.plotted={}
        self.empty=np.zeros((TILE//2,TILE//2,4),'f').tobytes()
        self.ready=True
        self.loaded=None

    def sync_bodies(self,w):
        # Only build meshes close enough to be drawn. Evict GPU objects on
        # world changes, extinction and zooming away from the species.
        wanted={morph.key(a['morph']) for n,a in enumerate(w.wildlife)
                if 'morph' in a and a['count'] and (n==self.tracked or
                math.hypot(a['xy'][0]/UNIT-self.target[0],a['xy'][1]/UNIT-self.target[1])<=self.zoom*9+.09)}
        for key in self.dynamic_meshes.keys()-wanted:
            self.animals.pop(key).release()
            self.joints.pop(key).release()
            program=self.fauna.pop(key)
            self.progs.remove(program)
            program.release()
            for buf in self.dynamic_meshes.pop(key):buf.release()
        for key in wanted-self.dynamic_meshes.keys():
            (verts,faces),(pivot,axis),_,_=morph.assemble(key)
            ctx=self.ctx
            table=np.zeros((2,fauna.BONES,4),'f4')
            table[0,:,:3]=pivot
            table[0,:,3]=axis[:,3]
            table[1,:,:3]=axis[:,:3]
            self.joints[key]=ctx.texture((fauna.BONES,2),4,table.tobytes(),dtype='f4')
            import shaders
            prog=self.fauna[key]=ctx.program(vertex_shader=shaders.FAUNA_V,fragment_shader=shaders.FAUNA_F)
            self.progs.append(prog)
            prog['ghost'].value=0.
            prog['coatType'].value=1
            vbo,ibo=ctx.buffer(verts),ctx.buffer(faces)
            self.dynamic_meshes[key]=vbo,ibo
            self.animals[key]=ctx.vertex_array(prog,[
                (vbo,'3f 3f 3f 4f 1f','vertex','normal','fur','skin','surface'),
                (self.fauna_buf,'4f 4f /i','site','look')],ibo)

    def mesh(self,geometry):
        verts,indices=geometry
        return self.ctx.vertex_array(self.ground,[(self.ctx.buffer(verts),'3f','base')],self.ctx.buffer(indices))

    FIELD_BUDGET=6_000_000

    def sync(self):
        """Refresh textures, uploading field rows within a per-frame budget.

        Field data is double buffered: the next snapshot is written into the
        back texture over one or more frames and becomes visible only when the
        whole field is consistent, so no band of stale data is ever sampled.
        """
        w=self.game.world
        frontier=tuple(map(tuple,w.fringe))
        if self.loaded is not w or self.dimension!=w.size or self.frontier!=frontier:
            self.frontier=frontier
            self.dimension=w.size
            if 'groves' in self.tex:
                self.tex['groves'].release()
                self.tex['plots'].release()
            self.tex['zone'].release()
            self.tex['zone']=self.ctx.texture((w.size,w.size),4,dtype='f4')
            self.tex['zone'].repeat_x=self.tex['zone'].repeat_y=False
            self.zone_version=-1
            self.flora_version=-1
            side=(6+2*w.rings)*FIR_GRID
            # One texel per stem: where it stands, how sturdy, and how tall its kind grows.
            self.tex['groves']=self.ctx.texture((side,side),4,dtype='f4')
            self.tex['groves'].write(np.zeros((side,side,4),'f'))
            # One texel per two-cell parcel records the homes drawn on it.
            self.tex['plots']=self.ctx.texture((w.size//2,w.size//2),4,dtype='f4')
            self.tex['plots'].write(np.zeros((w.size//2,w.size//2,4),'f').tobytes())
            self.plotted={}
            self.filled=set()
            for tex in getattr(self,'field',[])+([self.life] if getattr(self,'life',None) else []):
                tex.release()
            self.field=[self.ctx.texture((w.size,w.size),4,dtype='f4') for _ in range(2)]
            for tex in self.field:
                tex.repeat_x=tex.repeat_y=False
            self.life=self.ctx.texture((w.size,w.size),1,dtype='f4')
            self.life.repeat_x=self.life.repeat_y=False
            for mesh in self.boundary:
                mesh.release()
            self.boundary=([self.mesh(data) for data in territory.boundary(w)] if w.fringe else
                           [self.mesh(rim(w.size,w.radius)),self.mesh(patch(2,-w.radius,w.radius))])
            data=w.field()
            self.field[0].write(data)
            self.life.write(w.micro)
            self.star_buf.write(self.game.space.lights())
            self.start_field=data
            self.previous=data
            self.start_heights=data[:,:,0]
            self.before_idx=self.after_idx=0
            self.pending=None
            self.tick=w.steps
            self.loaded=w
        if self.pending is None and self.tick!=w.steps:
            self.pending=[w.field(),w.micro.copy(),0,1-self.after_idx,w.steps]
        if self.pending is not None:
            data,micro,row,target,step=self.pending
            width=w.size
            rows=max(1,min(width-row,self.FIELD_BUDGET//(20*width)))
            end=min(width,row+rows)
            viewport=(0,row,width,end-row)
            self.field[target].write(np.ascontiguousarray(data[row:end]).tobytes(),viewport=viewport)
            self.life.write(np.ascontiguousarray(micro[row:end]).tobytes(),viewport=viewport)
            if end>=width:
                # `previous` still holds the snapshot that was on screen.
                self.start_field=self.previous
                self.start_heights=self.previous[:,:,0]
                self.previous=data
                self.before_idx,self.after_idx=self.after_idx,target
                self.tick=step
                self.star_buf.write(self.game.space.lights())
                self.pending=None
            else:
                self.pending[2]=end
        if self.game.paused and self.tick==w.steps:
            self.before_idx=self.after_idx
            self.start_field=self.previous
            self.start_heights=self.previous[:,:,0]
        version=getattr(w,'regional_version',0)
        if version!=self.zone_version:
            # Zones change only when the player transforms the world, at most
            # a few times per command, so a full upload is infrequent.
            reg=w.regional
            data=reg if reg is not None else np.zeros((w.size,w.size,4),'f4')
            self.tex['zone'].write(np.ascontiguousarray(data,dtype='f4').tobytes())
            self.zone_version=version
        version=(w.size,getattr(w,'flora_version',0))
        if version!=(self.flora_dim,self.flora_version):
            # Plant ranges move a little once an ecology round; the tint they
            # leave on the ground is read again then.
            if 'florac' in self.tex:
                self.tex['florac'].release()
            tex=self.ctx.texture((w.size,w.size),4,dtype='f4',data=np.ascontiguousarray(ecology.flora_tone(w),dtype='f4').tobytes())
            tex.repeat_x=tex.repeat_y=False
            self.tex['florac']=tex
            self.flora_dim,self.flora_version=version

    def looks(self,points):
        """What each stem is: the tree shape of the plant kind holding its cell
        (0 for ground cover, 1 where no kind holds it); and what it wears, the
        kind's colour and how tall it grows."""
        w=self.game.world
        k=w.size//2
        shape=np.ones(len(points),'f')
        wear=np.ones((len(points),4),'f')
        if w.flora is None:
            return shape,wear
        row=np.clip(np.rint(points[:,1]*UNIT).astype(np.int64)+k,0,w.size-1)
        col=np.clip(np.rint(points[:,0]*UNIT).astype(np.int64)+k,0,w.size-1)
        code=w.flora[row,col]
        for n,kind in enumerate(w.flora_kinds,1):
            mine=code==n
            if mine.any():
                shape[mine]=ecology.LOOKS.get(kind.get('look'),1)
                wear[mine,:3]=kind.get('hue') or [1.,1.,1.]
                wear[mine,3]=ecology.STATURE.get(int(shape[mine][0]),1.)*float(kind.get('size') or 1.)
        return shape,wear

    def dress(self,look,params):
        """Bind the leaves and bark one tree shape is drawn with."""
        tree=self.tree
        tree['atlas'].value=look!=1
        if look==1:
            tree['needles'].value=params['needles']
            tree['mask'].value=params['mask']
            tree['uvrect'].value=(0.,0.,1.,1.)
        else:
            # Tiles of the drawn atlas: broadleaf, palm, bamboo, shrub.
            tree['needles'].value=params['leafmap']
            tree['mask'].value=params['leafalpha']
            tree['uvrect'].value=((look-2)%2*.5,(look-2)//2*.5,.5,.5)
        tree['bark'].value=forest.BARK.get(look,forest.BARK[1])

    def plots_sync(self,found):
        """Upload the built parcels of each detailed tile, clearing departed ones."""
        k=self.game.world.rings+3
        side=TILE//2
        parcels=housing.parcels(found)
        for x,y in self.plotted.keys()-parcels.keys():
            self.tex['plots'].write(self.empty,viewport=((x+k)*side,(y+k)*side,side,side))
            del self.plotted[x,y]
        for tile,rows in parcels.items():
            if self.plotted.get(tile) is None or not np.array_equal(self.plotted[tile],rows):
                self.tex['plots'].write(np.ascontiguousarray(rows).tobytes(),viewport=((tile[0]+k)*side,(tile[1]+k)*side,side,side))
                self.plotted[tile]=rows

    def action(self,index):
        w=self.game.world
        steps=w.steps+self.observed if self.game.paused else None
        act,previous,mix=fauna.schedule(w,index,self.game.phase,steps)
        return previous if mix<.45 else act

    def draw_scenery(self,detailed,buildings,params,eye,center=None):
        w=self.game.world
        sun=center is not None
        if params['forest']:
            for x,y,lod in detailed:
                i,j=y*TILE+w.size//2,x*TILE+w.size//2
                patch=np.s_[i:i+TILE+1,j:j+TILE+1,2]
                if self.previous[patch].max()<.084 and self.start_field[patch].max()<.084:continue
                # Reserve dense branch meshes for the nearest small trees.
                dx=max(0.,abs((x+.5)*SPAN-eye[0])-SPAN*.5)
                dy=max(0.,abs((y+.5)*SPAN-eye[1])-SPAN*.5)
                d2=dx*dx+dy*dy+max(0.,eye[2]-.16)**2
                if sun and max(abs((x+.5)*SPAN-center[0]),abs((y+.5)*SPAN-center[1]))>self.air.span*1.85+SPAN*.65:
                    continue
                lod=min(lod,4 if d2<.018 else 2 if d2<.22 else 1)
                # Each tree shape on the tile with its own mesh, leaves and bark.
                for look,(vaos,_,count) in self.cache.get(w.seed,x,y,self.looks,w.flora_version).items():
                    self.dress(look,params)
                    vaos[lod].render(instances=count)
        if buildings:
            for key,rows in buildings.items():
                if sun:
                    rows=rows[np.max(abs(rows[:,:2]-center[:2]),axis=1)<self.air.span*1.8+.045]
                    if not len(rows):continue
                self.lot_buf.orphan(max(self.lot_buf.size,rows.nbytes))
                self.lot_buf.write(rows)
                self.homes[key].render(instances=len(rows))

    def sun_pass(self,tiles,buildings,params,vp):
        # Draw the same animated foliage cutouts, eaves and player creations
        # from the direction of sunlight. Keep camera-dependent LOD unchanged.
        air=self.air
        air.span=min(.74,max(.095,self.zoom*5.8))
        center=self.target.copy()
        if self.walking:
            center[:2]-=.037*np.array([math.cos(self.angle),math.sin(self.angle)])
        air.matrix=atmosphere.sun_matrix(center,air.span,self.high_sun if self.court_mix>.5 else self.light)
        air.sun.use()
        air.sun.clear(depth=1.)
        self.ctx.enable_only(gl.DEPTH_TEST)
        for program in (self.tree,self.prop):
            program['vp'].write(air.matrix.T.astype('f').tobytes())
        self.draw_scenery(tiles,buildings,params,self.eye,center)
        for mesh,rows in self.casters:
            self.joints[mesh].use(self.joint_unit)
            self.fauna_buf.orphan(max(self.fauna_buf.size,rows.nbytes))
            self.fauna_buf.write(rows)
            self.fauna[mesh]['vp'].write(air.matrix.T.astype('f').tobytes())
            self.animals[mesh].render(instances=len(rows))
            self.fauna[mesh]['vp'].write(vp.T.astype('f').tobytes())
        self.constructs.draw(self,air.matrix,False)
        self.palaces.draw(self,air.matrix,False,True)
        for program in (self.tree,self.prop):
            program['vp'].write(vp.T.astype('f').tobytes())

    def paintGL(self):
        if not self.ready:
            return
        self.sync()
        ctx=self.ctx
        fb=ctx.detect_framebuffer(self.defaultFramebufferObject())
        clock=time.monotonic()-self.started
        step_dt=max(0.,min(.1,clock-self.stamp))
        self.stamp=clock
        if self.game.paused:self.observed+=step_dt
        if self.pending_click is not None:
            # Draw only the neighbourhood of the cursor into a floating point
            # target. Opaque terrain, trees and homes still take part in depth.
            self.draw_frame(self.pick_buffer,clock,0.,self.pending_click)
            self.pending_click=None
            pixels=np.frombuffer(self.pick_buffer.read(components=4,dtype='f4'),'f').reshape(9,9,4)
            ys,xs=np.nonzero(pixels[:,:,1]==-8.)
            self.selected=None
            if len(xs):
                m=np.argmin((ys-4)**2+(xs-4)**2)
                code=int(pixels[ys[m],xs[m],0])
                if code<=-palace.PICK:
                    key=-code-palace.PICK
                    self.selected=('dao',8-key if key>8 else key-1)
                elif code<0:
                    self.selected=('creation',-code-1)
                elif 0<code<=len(self.pose_herd):
                    self.selected=('fauna',self.pose_herd[code-1])
        if self.selected and self.selected!=('creation',self.landmark):
            self.landmark=None
            self.arrived=False
        day=atmosphere.daylight(self.zoom)
        if day>0:
            size=tuple(max(1,round(v*self.devicePixelRatioF())) for v in (self.width(),self.height()))
            self.draw_frame(self.air.resize(size),clock,step_dt)
            self.air.finish(fb,self,day)
        else:
            self.draw_frame(fb,clock,step_dt)

    def draw_frame(self,fb,clock,step_dt,cursor=None):
        ctx=self.ctx
        fb.use()
        ratio=self.devicePixelRatioF()
        fb.clear(.02,.04,.08,1,depth=1)
        width,height=round(self.width()*ratio),round(self.height()*ratio)
        picking=cursor is not None
        ctx.viewport=(4-int(cursor.x()*ratio),5+int(cursor.y()*ratio)-height,width,height) if picking else (0,0,width,height)
        w=self.game.world
        self.current_sea=w.sea
        eye=self.camera_position()
        front=(np.array([math.cos(self.pitch)*math.cos(self.angle),math.cos(self.pitch)*math.sin(self.angle),math.sin(self.pitch)])
               if self.walking else unit(eye-self.target))
        right=unit(np.cross([0,0,1],front))
        up=np.cross(front,right)
        self.eye=eye
        mat=np.eye(4)
        mat[:3,:3]=[right,up,front]
        mat[:3,3]=-mat[:3,:3]@eye
        aspect=self.width()/max(self.height(),1)
        hud=not getattr(self.parent(),'hidden_ui',False)
        size=min(1,(self.height()-254)/(.72*self.height())) if hud else 1.
        focal=1.93*min(size,aspect/1.18)*lens_factor(self.zoom)
        offset=80/self.height() if hud else 0.
        proj=np.array([[focal/aspect,0,0,0],[0,focal,-offset,0],[0,0,-1.0002,-.010001],[0,0,-1,0]])
        if self.walking:
            proj[0,0],proj[1,1],proj[1,2]=1.52/aspect,1.52,0.
            proj[2,2:]=(-1.00005,-.00125)
        vp=proj@mat
        self.inverse=np.linalg.inv(vp)
        laws=w.laws
        day=atmosphere.daylight(self.zoom)
        self.weather=local=weather.observe(w,self.target[:2],UNIT,self.game.phase,self.current_sea)
        self.court_centre=palace.anchor(self,self.shrine) if self.shrine is not None and self.shrine<0 else None
        # Keep full daylight when pulling back to include the outer pagodas.
        high_air=atmosphere.daylight(self.zoom,full=.32)
        self.court_mix=0. if self.court_centre is None else float(high_air*np.clip(
            (.55-np.linalg.norm(self.target-self.court_centre))/.24,0,1))
        if not picking:self.storm.advance(self,step_dt,clock,local,day*(1.-self.court_mix))
        self.sun,self.moon,self.light,self.sunshine=firmament.sky(w.sky_days)
        self.high_sun=firmament.high_sun(w.sky_days)
        params=dict(light=tuple(self.light),solarDir=tuple(self.sun),lunarDir=tuple(self.moon),sunshine=self.sunshine,
                    day=day,wind=local.wind,shower=local.rain,cloud=local.cloud,
                    drift=tuple(self.storm.shift),walking=self.walking,eye=tuple(eye),canopyFocal=focal,time=clock,phase=self.game.phase,sea=self.current_sea,radius=w.radius,
                    law=MODES.index(laws['mode']),power=laws['power']*.01 if laws['mode']!='自然' else 0.,
                    heat=float(laws['heat']),culture=min(1.,w.knowledge/45),aspect=aspect,
                    forest=min(1.,max(0.,(w.viable-WOODS)/50e6)),town=float(w.viable>=FARMS),po=w.size//4)
        for i,(key,tex) in enumerate(self.tex.items()):
            tex.use(i)
            params[key]=i
        texunit=len(self.tex)
        for key,tex in (('before',self.field[self.before_idx]),('after',self.field[self.after_idx]),('life',self.life)):
            tex.use(texunit)
            params[key]=texunit
            texunit+=1
        self.sync_bodies(w)
        self.joint_unit=texunit
        for mesh in self.joints:self.fauna[mesh]['joints'].value=texunit
        texunit+=1
        if self.people_joints is not None:
            self.people_joints.use(texunit)
            self.people_prog['joints'].value=texunit
            texunit+=1
        for p in self.progs:
            for k,v in params.items():
                if k in p:
                    p[k].value=v
            if 'vp' in p:
                p['vp'].write(vp.T.astype('f').tobytes())
            if 'cameraVP' in p:p['cameraVP'].write(vp.T.astype('f').tobytes())
            if 'inv' in p:
                p['inv'].write(self.inverse.T.astype('f').tobytes())
        # Keep terrain and its residents on their own clock beneath the clouds.
        if self.court_mix>0:
            for pr in (self.sky_program,):
                for key,value in (('solarDir',tuple(self.high_sun)),('light',tuple(self.high_sun)),
                                  ('sunshine',1.),('cloud',.07),('day',day*(1.-.94*self.court_mix))):
                    if key in pr:pr[key].value=value
        ctx.enable_only(0)
        self.sky.render(vertices=3)
        ctx.enable_only(gl.BLEND|gl.PROGRAM_POINT_SIZE)
        ctx.blend_func=gl.ONE,gl.ONE
        if self.court_mix>0:
            self.stars.program['day'].value=day*(1.-self.court_mix)
            self.shell.program['day'].value=day*(1.-self.court_mix)
        if self.court_mix>0 or day<1. or self.sunshine<1.:self.stars.render(gl.POINTS)
        ctx.enable_only(gl.DEPTH_TEST)
        self.ground['water'].value=0
        tiles=visible(vp,eye,w.rings)
        if w.fringe:
            valid=territory.tiles(w)
            tiles=[item for item in tiles if item[:2] in valid]
        if params['forest']:
            # The same seeded stem positions drive the meshes and soft ground shadows.
            k=w.rings+3
            if self.grove_version!=w.flora_version:
                # Which plant holds each cell has changed: read every stem again.
                self.grove_version=w.flora_version
                self.filled=set()
            for x,y,lod in tiles:
                if lod>1 and (x,y) not in self.filled:
                    points=instances(w.seed,x,y,True)
                    shape,wear=self.looks(points)
                    stems=np.zeros((FIR_GRID,FIR_GRID,4),'f')
                    stems[:,:,:3]=points.reshape(FIR_GRID,FIR_GRID,3)
                    # How tall the stem's kind grows: nothing for ground cover.
                    stems[:,:,3]=np.where(shape==0,0.,wear[:,3]).reshape(FIR_GRID,FIR_GRID)
                    rect=((x+k)*FIR_GRID,(y+k)*FIR_GRID,FIR_GRID,FIR_GRID)
                    self.tex['groves'].write(stems.transpose(1,0,2).copy(),viewport=rect)
                    self.filled.add((x,y))
        self.chunks=len(tiles)
        self.detail=sum(lod>1 for _,_,lod in tiles)
        # Mountain geometry has its own LOD. Keep the expensive forest meshes
        # on their own budget and stitch neighbouring terrain levels together.
        levels={}
        for x,y,lod in tiles:
            d2=((x+.5)*SPAN-self.target[0])**2+((y+.5)*SPAN-self.target[1])**2
            levels[x,y]=8 if self.zoom<.24 and d2<.27 else 4 if self.zoom<.68 and d2<1.24 else max(lod,2 if self.zoom<.65 and d2<5. else 1)
        detailed=[(x,y,lod) for x,y,lod in tiles if lod>1 or
                  (self.zoom<=1.4 and ((x+.5)*SPAN-self.target[0])**2+((y+.5)*SPAN-self.target[1])**2<=2.1)]
        # Homes are surveyed before anything is drawn: the ground, the trees
        # and the lanes all read which parcels are built.
        lots=[(x,y,min(4,levels[x,y])) for x,y,_ in detailed]
        found=(housing.survey(self.start_field,self.previous,self.game.phase,lots,self.current_sea,w.seed,
                              w.viable>=FARMS,w.knowledge,w.laws['mode'],w.energy,w) if w.population and detailed else None)
        self.plots_sync(found)
        self.obstacles=None
        self.local_floors={}
        if self.walking and found is not None:
            at=np.column_stack([(found[a]+found['d'+a])/UNIT for a in ('x','y')])
            mask=found['valid']&(np.max(abs(at-self.target[:2]),axis=1)<.035)
            if mask.any():
                self.obstacles=np.column_stack([at[mask],found['size'][mask]*.010+.0007])
                self.local_floors[0]=np.column_stack([at[mask],found['mid'][mask]])
        for (x,y),lod in levels.items():
            self.ground['origin'].value=x*SPAN,y*SPAN
            self.ground['lod'].value=lod
            if lod>1:
                self.ground['neighbours'].value=(levels.get((x-1,y),1),levels.get((x+1,y),1),
                                                levels.get((x,y-1),1),levels.get((x,y+1),1))
            self.patches[lod].render()
        self.ground['origin'].value=0.,0.
        self.ground['lod'].value=0
        self.boundary[0].render()
        self.ground['water'].value=1
        self.boundary[1].render()
        if day>.8:
            self.cover['seedJitter'].value=(w.seed%8191)/8191.
            if self.walking or self.zoom<.07:
                self.understory.render(mode=gl.POINTS,vertices=256*256)
            self.stones.draw(self)
        buildings=housing.group(found)
        self.draw_scenery(detailed,buildings,params,eye)
        ghost=None
        self.casters=[]
        self.herds=[]
        self.shadow['biped'].value=False
        self._pose_base=0
        self.pose_herd=[]
        steps=w.steps+self.observed if self.game.paused else None
        if w.wildlife and self.zoom<.65:
            groups,self.herds=fauna.layout(w,self.target[:2],self.zoom,self.tracked,self.motion,params['time'],
                                           step_dt,self.game.phase,steps)
            base=0
            for mesh in groups:
                if mesh not in self.animals:
                    continue
                rows,poses=groups[mesh]
                if base+len(rows)>fauna.CAPACITY:break
                self.joints[mesh].use(self.joint_unit)
                self.fauna[mesh]['picking'].value=picking
                if picking:
                    for herd in self.herds:
                        if herd['mesh']==mesh:self.pose_herd.extend([herd['n']]*herd['instances'])
                self.fauna_buf.orphan(max(self.fauna_buf.size,rows.nbytes))
                self.fauna_buf.write(rows)
                self.poses.write(np.ascontiguousarray(poses).tobytes(),viewport=(0,base,fauna.BONES,len(rows)))
                self.fauna[mesh]['row'].value=base
                self.fauna[mesh]['lift'].value=fauna.LEVEL.get(mesh,0.)
                base+=len(rows)
                if mesh==fauna.GHOST and not picking:
                    # Light adds: the spectral stag is drawn once everything solid is in place.
                    ghost=mesh
                    continue
                # The mesh's own rows were just written at the head of the
                # buffer, one instance per row. Without the count the driver
                # draws a single animal for the whole herd.
                self.animals[mesh].render(instances=len(rows))
                if not picking and day>0:self.casters.append((mesh,rows))
                if picking:continue
                # A soft contact shadow seats each animal on the ground.
                ctx.enable_only(gl.DEPTH_TEST|gl.BLEND)
                fb.depth_mask=False
                ctx.blend_func=gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA
                self.shadow['lift'].value=fauna.LEVEL.get(mesh,0.)
                self.shadow['strength'].value=.52
                self.shadows.render(instances=len(rows))
                fb.depth_mask=True
                ctx.enable_only(gl.DEPTH_TEST)
            self._pose_base=base
        # Settlement residents live near the built parcels, on the same clocks
        # as the wildlife: world steps while running, real time while paused.
        people=None
        if found is not None and self.zoom<.3:
            people=fauna.villagers(w,found,params['time'],step_dt,
                                   self.motion,steps,self.target[:2],self.zoom)
        self.people_drawn=self.convoy_drawn=0
        self.clock_time=params['time']
        self.animals_extra=None
        parties=list(expedition_view.batches(w,self.target[:2],self.zoom,self.game.travel_phase,clock,self.expedition))
        if people:
            rows,poses=people
            # Residents shelter off the street while a column is passing.
            for kind,formation,_ in parties:
                if kind!='军队':continue
                safe=np.ones(len(rows),bool)
                for i in range(0,len(formation),64):
                    offset=rows[:,None,:2]-formation[None,i:i+64,:2]
                    safe &= np.all((offset**2).sum(axis=2)>(.48/UNIT)**2,axis=1)
                rows,poses=rows[safe],poses[safe]
            if len(rows):parties.append(('居民',rows,poses))
        first=self._pose_base
        for kind,rows,poses in parties:
            count=min(len(rows),fauna.CAPACITY-first)
            if count<=0:break
            vao=self.people_vao if kind=='居民' else self.expedition_vao[kind]
            if kind=='居民':self.people_drawn=count
            else:self.convoy_drawn+=count
            self.people_buf.orphan(max(self.people_buf.size,rows.nbytes))
            self.people_buf.write(rows)
            self.poses.write(np.ascontiguousarray(poses[:count]).tobytes(),viewport=(0,first,fauna.BONES,count))
            self.people_prog['row'].value=first
            self.people_prog['lift'].value=0.
            first+=count
            vao.render(instances=count)
            ctx.enable_only(gl.DEPTH_TEST|gl.BLEND)
            fb.depth_mask=False
            ctx.blend_func=gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA
            self.shadow['lift'].value=0.
            self.shadow['biped'].value=True
            self.shadow['strength'].value=.66
            self.shadows_people.render(instances=count)
            fb.depth_mask=True
            ctx.enable_only(gl.DEPTH_TEST)
        self.constructs.draw(self,vp,picking)
        self.palaces.draw(self,vp,picking)
        if picking:return
        # A translucent solar halo must never cut a hole in the slab or shell.
        if self.court_mix<=.5:
            ctx.enable_only(gl.DEPTH_TEST|gl.BLEND)
            ctx.blend_func=gl.SRC_ALPHA,gl.ONE_MINUS_SRC_ALPHA
            fb.depth_mask=False
            for moon in (False,True):
                self.orb['moon'].value=moon
                self.bodies.render(vertices=3)
            fb.depth_mask=True
        if ghost:
            ctx.enable_only(gl.DEPTH_TEST|gl.BLEND)
            fb.depth_mask=False
            ctx.blend_func=gl.ONE,gl.ONE
            self.joints[ghost].use(self.joint_unit)
            self.animals[ghost].render(instances=len(groups[ghost][0]))
            fb.depth_mask=True
            ctx.enable_only(gl.DEPTH_TEST)
        ctx.enable_only(gl.DEPTH_TEST|gl.BLEND)
        ctx.blend_func=gl.ONE,gl.ONE
        if day<1. or self.court_mix>0:
            fb.depth_mask=False
            self.shell.render()
            fb.depth_mask=True
        self.storm.draw(self,vp,local,clock,day*(1.-self.court_mix),fb)
        ctx.enable_only(0)
        if day>0:self.sun_pass(detailed,buildings,params,vp)
        self.build_tags(vp,hud)

    def build_tags(self,vp,hud):
        """Project herd and creation anchors into screen rows for paintEvent."""
        self.tags=[]
        self.tag_pick=[]
        self.tag_boxes=[]
        if not hud or not hasattr(self,'elevation'):
            return
        win=self.parent()
        names=getattr(win,'labels_on',True)
        def place(point):
            v=vp@np.array([point[0],point[1],point[2],1.])
            if v[3]<=1e-6:
                return None
            v=v[:3]/v[3]
            if abs(v[0])>1.08 or abs(v[1])>1.08 or v[2]>=1.:
                return None
            return ((v[0]*.5+.5)*self.width(),(1-(v[1]*.5+.5))*self.height())
        w=self.game.world
        for i in firmament.sites(w):
            point=palace.anchor(self,i)
            hot=self.selected==('dao',i)
            if point is None or not (hot or (names and (i<0 or self.zoom<.18))):continue
            if i<0 and self.court_mix>.5 and i!=self.shrine:continue
            at=place(point+[0.,0.,.125 if i<0 else .056])
            if at is None:continue
            site=firmament.site(w,i)
            text=site['name']+' · '+(site['owner'] if i<0 else firmament.realm(site))
            self.tags.append((text,*at,hot))
            self.tag_pick.append((*at,'dao',i))
        for herd in self.herds:
            s=w.wildlife[herd['n']]
            doing=herd['previous'] if herd['mix']<.45 and herd['previous']!=herd['act'] else herd['act']
            text=f'{intent.title(s)} · {doing}'
            x,y=herd['centre']
            at=place((x,y,self.elevation(x,y)+herd['top']+.006))
            if at is None:
                continue
            hot=self.selected==('fauna',herd['n']) or self.tracked==herd['n']
            if names or hot:
                self.tags.append((text,at[0],at[1],hot))
                self.tag_pick.append((at[0],at[1],'fauna',herd['n']))
        for index,o in enumerate(w.creations):
            p=o['plan']
            growth=.09+.91*vision.fraction(o)
            at=place(construct.anchor(self,o)+[0.,0.,.008*growth*construct.scale(o)*
                    max(d['z']+d['height'] for d in p['parts'])+.02])
            if at is None:
                continue
            state=vision.caption(o)
            text=f'{p["name"]} · {state}'
            hot=self.selected==('creation',index)
            if names or hot:
                self.tags.append((text,at[0],at[1],hot))
                self.tag_pick.append((at[0],at[1],'creation',index))

    def paintEvent(self,event):
        super().paintEvent(event)
