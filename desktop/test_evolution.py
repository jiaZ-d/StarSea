import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import numpy as np
import intent, fauna, housing, scenery, advisor
from simulation import World, TILE, UNIT, DEFAULT, FARMS
from game import Session


def proposal():
    return dict(region='南方',name='风涌湾',water=72,layers=[
        dict(shape='散点',x=50,y=50,width=14,depth=16,height=75,angle=65),
        dict(shape='脊',x=25,y=35,width=35,depth=28,height=50,angle=12)])


class Evolution(unittest.TestCase):
    def test_player_text(self):
        for term,scores in [('拓土',[100,0,0]),('优先发展文明',[0,0,100]),
                            ('扩大疆域，同时促进植被生长',[100,100,0]),
                            ('繁育优先',[0,100,0]),('均衡发展',[0,0,0]),
                            ('拓土 60％，繁育 80%',[60,80,0])]:
            self.assertEqual(intent.direction(term),scores)
        for term in ('仙侠，灵气160%','北方出现一群雪狼','南方冰原','不想扩张','造景'):
            self.assertIsNone(intent.direction(term))
        with self.assertRaises(ValueError):
            intent.direction('繁育101%')

    def test_custom_evolution_and_rewind(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            g.auto=True
            g.guide('我的方向',[60,80,15])
            key=g.world.nodes[-1]['key']
            self.assertFalse(g.auto)
            g.step()
            self.assertAlmostEqual(g.world.frontier,.013*1.6)
            g.save()
            g=Session(folder)
            self.assertEqual(g.world.strengths(),[60,80,15])
            g.direct('均衡')
            self.assertFalse(g.world.goal)
            g.rewind(key)
            self.assertEqual(g.world.goal,'我的方向')
            self.assertEqual(g.world.strengths(),[60,80,15])

    def test_changed_knowledge_and_biology(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            g.guide('求知和繁育',[0,85,100])
            ref=World(42)
            for w in (ref,g.world):
                w.viable=FARMS
                w.height[:]=.07
                w.micro[:]=1
                w.plants[:]=.55
                w.people[:]=.15
                w.moist[:]=.65
                w.step()
            self.assertGreater(g.world.knowledge,ref.knowledge)
            self.assertGreater(g.world.plants.mean(),ref.plants.mean())

    def test_model_geometry_contract(self):
        p=proposal()
        data,reason=advisor.parse(json.dumps(dict(p,reason='test')),'scenery')
        self.assertEqual(data,p)
        for bad in (dict(p,extra='x'),dict(p,water=True),dict(p,layers=p['layers']*5),
                    dict(p,layers=[dict(p['layers'][0],width=0)]),dict(p,name='<invalid>')):
            with self.assertRaises(ValueError):
                scenery.validate(bad)
        w=World(42)
        for shape in scenery.SHAPES:
            p['layers'][0]['shape']=shape
            delta=scenery.elevation(w,p)
            self.assertTrue(np.isfinite(delta).all())
            self.assertGreater(np.std(delta),.002)
            self.assertFalse(delta[w.size//2:].any())

    def test_islands_saved_expansion_and_rewind(self):
        with TemporaryDirectory() as folder:
            g=Session(folder)
            w=g.world
            p=proposal()
            delta=scenery.elevation(w,p)
            field=w.field()
            self.assertTrue((w.field()==field).all())
            g.sculpt(p,delta)
            key=w.nodes[-1]['key']
            for _ in range(5):
                g.step()
            w.expand()
            np.testing.assert_array_equal(w._sculpt[TILE:-TILE,TILE:-TILE],delta/24)
            g.save()
            restored=Session(folder)
            self.assertEqual(restored.world.scenery['left'],19)
            for _ in range(19):
                g.step()
                restored.step()
            self.assertIsNone(w.scenery)
            self.assertEqual(w.events[-1]['title'],'风涌湾成形')
            np.testing.assert_array_equal(w.height,restored.world.height)
            restored.rewind(key)
            self.assertTrue(restored.paused)
            self.assertEqual(restored.world.scenery['left'],24)

    def test_house_progress_and_ground(self):
        w=World(42)
        a=w.field()
        a[:,:,0]=.058
        a[:,:,3]=1
        b=a.copy()
        b[:,:,0]+=.014
        def sample(settled,knowledge,mode='仙侠',energy=80):
            return housing.lots(a,b,.5,[(0,0,4)],0,42,settled,knowledge,mode,energy)
        self.assertEqual(set(sample(False,0)),{(0,0,True),(0,1,True),(0,2,True)})
        self.assertEqual(set(sample(True,0)),{(1,0,True),(1,1,True),(1,2,True)})
        self.assertEqual(set(sample(True,120,'自然')),{(2,0,True),(2,1,True),(2,2,True)})
        self.assertEqual(set(sample(True,120,energy=0)),{(3,0,True),(3,1,True),(3,2,True)})
        homes=sample(True,120)
        self.assertEqual(set(homes),{(3,0,True),(3,1,True),(3,2,True),(4,0,True),(4,1,True),(4,2,True)})
        # The tier/style key decodes back to real tiers: 4 tiers, 3 silhouettes.
        self.assertTrue(all(k[0]<=4 and k[1]<3 for k in homes))
        for rows in homes.values():
            # The floor is the parcel's own centre height and the ground
            # around it is graded level, so the house never stands on a podium.
            self.assertTrue(np.all(abs(rows[:,2]-.065)<.005))
            self.assertTrue(np.all(rows[:,2]>rows[:,3]))
            self.assertTrue(np.all(rows[:,6]==1))
        for stage in range(5):
            for style in range(3):
                self.assertTrue(np.isfinite(housing.mesh(stage,True,style)).all())
        # tier 5 does not exist: the tier/style key must decode cleanly
        self.assertTrue(all(k[0]<=4 for k in homes))
        a[::2,:,0]=.22
        self.assertFalse(sample(True,120))

    def test_parcels_record_built_plots(self):
        w=World(42)
        a=w.field()
        a[:,:,0]=.058
        a[:,:,3]=1
        found=housing.survey(a,a,1,[(0,0,4),(2,2,1)],0,42,True,120,'仙侠',80)
        tiles=housing.parcels(found)
        self.assertEqual(set(tiles),{(0,0),(2,2)})
        rows=tiles[0,0]
        self.assertEqual(rows.shape,(TILE//2,TILE//2,4))
        built=found['valid']&(found['lod']>1)
        ys,xs=np.nonzero(rows[:,:,0])
        self.assertEqual(sorted(zip(xs.tolist(),ys.tolist())),
                         sorted(((x-1)//2,(y-1)//2) for x,y in zip(found['x'][built],found['y'][built])))
        self.assertTrue(np.all(rows[rows[:,:,0]==1][:,1]>.05))
        # Far tiles have no graded terrain and keep no plot.
        self.assertFalse(tiles[2,2].any())

    def test_legacy_saves_get_named_creatures(self):
        # Old saves carry unnamed baseline herds; loading fills in leaders and
        # gives lone special creatures proper names, deterministically.
        with TemporaryDirectory() as folder:
            g=Session(folder)
            w=g.world
            w.wildlife=[dict(name='玄鹿',count=12,kind='种群',form='鹿',habitat='林栖',region='全境',
                             xy=(63,-17),born=w.year,stock=12.,origin='baseline'),
                        dict(name='山魈',count=1,kind='生灵',form='灵体',species='山魈',habitat='林栖',
                             region='全境',xy=(352,15),born=w.year,stock=1.,origin='baseline')]
            g.save()
            with np.load(Path(folder)/'world.npz',allow_pickle=False) as data:
                meta=json.loads(str(data['meta']))
                arrays={k:data[k] for k in data.files if k!='meta'}
            np.savez(Path(folder)/'world.npz',meta=json.dumps(meta,ensure_ascii=False),**arrays)
            w=World.load(Path(folder)/'world.npz')
            herd,lone=w.wildlife
            self.assertTrue(herd.get('leader'))
            self.assertNotEqual(herd['leader'],lone['name'])
            self.assertNotEqual(lone['name'],lone['species'])
            self.assertEqual(intent.title(herd),herd['leader']+' · 玄鹿')
            w2=World.load(Path(folder)/'world.npz')
            self.assertEqual(w2.wildlife[0]['leader'],herd['leader'])
            self.assertEqual(w2.wildlife[1]['name'],lone['name'])

    def test_paused_year_freezes_and_creatures_keep_living(self):
        # Observation mode: the year freezes with the simulation while the
        # herds keep cycling through their actions on the view's real-time clock.
        with TemporaryDirectory() as folder:
            g=Session(folder)
            w=g.world
            w.viable=FARMS
            w.plants[:]=.55
            w.people[:]=.1
            w.step()
            year,steps=w.year,w.steps
            g.paused=True
            g.advance(5.)
            self.assertEqual((w.year,w.steps),(year,steps))
        intent.apply(w,intent.parse('出现一群白鹿'))
        self.assertGreater(fauna.TRAVEL['游荡'][0],0)      # wandering herds drift
        now=fauna.schedule(w,0)
        self.assertEqual(now,fauna.schedule(w,0))
        acts={fauna.schedule(w,0,0.,steps=w.steps+b)[0] for b in range(fauna.PERIOD*5)}
        self.assertGreater(len(acts),1)                    # the observation clock moves them on
        blended=fauna.schedule(w,0,0.,steps=w.steps+2.5)
        self.assertTrue(np.isfinite(blended[2]) and 0<=blended[2]<=1)

    def test_villagers_follow_houses_and_population(self):
        # Settlement residents are open-ended: every occupied house near the
        # view sends out one to three people, busy towns more than faded ones.
        w=World(42)
        a=w.field(); a[:,:,0]=.058; a[:,:,3]=1
        b=a.copy(); b[:,:,0]+=.014
        found=housing.survey(a,b,1.,[(0,0,4),(2,2,1)],w.sea,42,True,120,'仙侠',80)
        w.people[:]=.4
        motion=fauna.Motion()
        rows,poses=fauna.villagers(w,found,1.,.016,motion,None,(0,0),.1)
        self.assertGreater(len(rows),0)
        self.assertLessEqual(len(rows),fauna.VILL_BUDGET)
        self.assertTrue(np.isfinite(rows).all() and np.isfinite(poses).all())
        # Residents stand on their parcels, within the view's resident circle.
        self.assertTrue(np.all(np.hypot(rows[:,0],rows[:,1])<=.1*2.6+.03))  # zoom circle plus home jitter
        # A faded neighbourhood empties out.
        w.people[:]=.01
        self.assertIsNone(fauna.villagers(w,found,1.,.016,motion,None,(0,0),.1))
        # The observation clock keeps them moving while paused.
        w.people[:]=.4
        _,p1=fauna.villagers(w,found,1.,.016,motion,None,(0,0),.1)
        _,p2=fauna.villagers(w,found,1.,.016,motion,w.steps+36,(0,0),.1)
        self.assertFalse(np.allclose(p1,p2))
        # The mesh itself stays within contract.
        (verts,faces),_=fauna.model('人')
        self.assertEqual(verts.shape[1],14)
        self.assertTrue(np.isfinite(verts).all() and int(faces.max())<len(verts))

    def test_villagers_live_a_village_round(self):
        # The round of village life: residents leave their own doorstep to
        # walk lanes, visit neighbours and gather at the heart, instead of
        # orbiting their home. The old doorstep circle stayed under one cell;
        # a genuine lane walk between parcels spans two cells or more.
        w=World(42)
        a=w.field(); a[:,:,0]=.058; a[:,:,3]=1
        b=a.copy(); b[:,:,0]+=.014
        found=housing.survey(a,b,1.,[(0,0,4)],0,42,True,120,'仙侠',80)
        w.people[:]=.4
        motion=fauna.Motion()
        heart=(found['x'][found['valid']].astype('f').mean()/UNIT,
               found['y'][found['valid']].astype('f').mean()/UNIT)
        samples=[]
        for t in range(0,500,25):
            rows,_=fauna.villagers(w,found,float(t),.05,motion,None,None,.1)
            if rows is not None:
                samples.append(rows)
        self.assertTrue(samples)
        n=min(len(s) for s in samples)
        self.assertGreaterEqual(n,6)                      # a real street, not a lone hut
        diam=np.zeros(n)
        for i in range(n):
            pts=np.stack([s[i,:2] for s in samples if len(s)>i])
            d=np.hypot(pts[:,None,0]-pts[None,:,0],pts[:,None,1]-pts[None,:,1])
            diam[i]=d.max()
        self.assertTrue((diam>.02).all())                # every resident travels beyond a doorstep orbit
        # The same moment always shows the same round.
        r1,_=fauna.villagers(w,found,137.,.05,fauna.Motion(),None,None,.1)
        r2,_=fauna.villagers(w,found,137.,.05,fauna.Motion(),None,None,.1)
        np.testing.assert_allclose(r1,r2)
        # Somewhere in the round the village gathers at its heart.
        crowd=0
        for t in range(0,500,10):
            rows,_=fauna.villagers(w,found,float(t),.05,fauna.Motion(),None,None,.1)
            if rows is None:
                continue
            d=np.hypot(rows[:,0]-heart[0],rows[:,1]-heart[1])
            crowd=max(crowd,int((d<2.2/UNIT).sum()))
        self.assertGreaterEqual(crowd,5)                  # the market window draws a cluster
        # Neighbours meet and face each other midway between their homes.
        face=0
        for t in range(0,500,10):
            rows,_=fauna.villagers(w,found,float(t),.05,fauna.Motion(),None,None,.1)
            if rows is None or len(rows)<2:
                continue
            xy=rows[:,:2]
            d=np.hypot(xy[:,None,0]-xy[None,:,0],xy[:,None,1]-xy[None,:,1])
            np.fill_diagonal(d,np.inf)
            dy=np.abs(((rows[:,None,2]-rows[None,:,2]+np.pi)%(2*np.pi))-np.pi)
            face=max(face,int(((d<1.5/UNIT)&(dy<.9)).sum()//2))
        self.assertGreaterEqual(face,1)                  # a talking pair occurs

    def test_villagers_never_teleport(self):
        # Every walk takes the time its length needs. Followed a fifth of a
        # second at a time, nobody may change place faster than a walk. The
        # private round after a pair meeting was planned with the whole round
        # still to spend, so half the first-born were out on a lane when the
        # round turned, and popped home.
        w=World(42)
        a=w.field(); a[:,:,0]=.058; a[:,:,3]=1
        b=a.copy(); b[:,:,0]+=.014
        found=housing.survey(a,b,1.,[(i,j,2) for i in (-1,0,1) for j in (-1,0,1)],0,42,True,120,'仙侠',80)
        w.people[:]=.4
        valid=found['valid']&(found['lod']>1)
        xs=found['x'][valid].astype(int); ys=found['y'][valid].astype(int)
        town=(np.sin(float(xs[0])*12.9898+float(ys[0])*78.233+len(xs))*43758.55)%1
        period=(150.+80.*town)/fauna.VILL_PACE                     # a round in real seconds
        turns=[(n-town)*period for n in (1,2,3)]                    # when the round turns
        times=sorted({round(float(t),4) for t0 in turns for t in np.arange(t0-3.,t0+3.01,.2)}
                     |{round(float(t),4) for t in np.arange(0.,period,1.)})
        last=None; at=None; worst=0.
        for t in times:
            rows,_=fauna.villagers(w,found,t,.016,fauna.Motion(),None,None,.1)
            if rows is None or last is None or len(rows)!=len(last):
                last=rows; at=t; continue
            if len(rows):
                worst=max(worst,float(np.hypot(rows[:,0]-last[:,0],rows[:,1]-last[:,1]).max())/(t-at))
            last=rows; at=t
        # A walk covers VILL_SPEED*VILL_PACE world units a real second at most; lanes sway, so allow three times that.
        self.assertLessEqual(worst,3*fauna.VILL_SPEED*fauna.VILL_PACE)

    def test_herds_have_bounded_instance_counts(self):
        w=World(42)
        for text in ('出现一群白鹿','出现30只雪狼','出现一群灵鹤','出现一个生灵'):
            intent.apply(w,intent.parse(text))
        motion=fauna.Motion()
        groups,herds=fauna.layout(w,(0,0),.3,None,motion,1.,.016,0.)
        self.assertEqual(set(groups),set(fauna.FORMS))
        alive=sum(1 for s in w.wildlife if s['count']>0)
        for mesh,(rows,poses) in groups.items():
            self.assertEqual(len(rows),len(poses))
            self.assertLessEqual(len(rows),10*alive)
            self.assertTrue(np.isfinite(rows).all())
            self.assertTrue(np.isfinite(poses).all())
        self.assertEqual(len(herds),alive)
        for herd in herds:
            self.assertTrue(np.isfinite(herd['centre']).all())
        # The baked meshes carry two skin influences per vertex and legal faces.
        for mesh in fauna.MESHES:
            (verts,faces),(pivot,axis)=fauna.model(mesh)
            self.assertEqual(verts.shape[1],14)
            self.assertTrue(np.isfinite(verts).all())
            self.assertTrue(np.all(verts[:,10]+verts[:,12]>0))
            self.assertTrue(np.all((faces>=0)&(faces<len(verts))))
            self.assertEqual(pivot.shape,(fauna.BONES,3))
        again,_=fauna.schedule(w,0,0.),fauna.schedule(w,0,0.)
        self.assertEqual(again[0],fauna.schedule(w,0,0.)[0])
