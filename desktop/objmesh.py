"""Portable, texture-free OBJ geometry. No reference files are opened."""
from pathlib import Path
from base64 import b64encode,b64decode
import re
import numpy as np


def check(ok):
    if not ok:raise ValueError('模型无效。请导出 Y 向上、三角化的 OBJ，限 8 MB、15000 个顶点、28000 个三角面。')


def read(path):
    path=Path(path)
    check(path.suffix.lower()=='.obj' and path.is_file())
    with path.open('rb') as f:raw=f.read(8*1024*1024+1)
    check(len(raw)<=8*1024*1024)
    verts=[]
    tris=[]
    for line in raw.decode('utf-8-sig',errors='replace').splitlines():
        items=line.partition('#')[0].split()
        if not items:continue
        if items[0]=='v':
            check(len(verts)<15000 and len(items)>=4)
            x,y,z=map(float,items[1:4])
            verts.append((x,-z,y))
        elif items[0]=='f':
            check(4<=len(items)<=5)
            ids=[]
            for token in items[1:]:
                n=int(token.split('/')[0])
                n=n-1 if n>0 else len(verts)+n
                check(0<=n<len(verts))
                ids.append(n)
            for j in range(1,len(ids)-1):tris.append((ids[0],ids[j],ids[j+1]))
            check(len(tris)<=28000)
    check(verts and tris)
    vertices=np.asarray(verts)
    check(np.isfinite(vertices).all() and np.abs(vertices).max()<1.e10)
    low=vertices.min(axis=0)
    extent=vertices.max(axis=0)-low
    check(extent.max()>1.e-9)
    vertices-=low+extent*[.5,.5,0.]
    vertices=np.rint(vertices*(30000./extent.max())).astype('<i2')
    d=dict(kind='网格',z=0,height=max(1,round(int(vertices[:,2].max())/300)),color='#C6A677',
           vertices=b64encode(vertices.tobytes()).decode(),faces=b64encode(np.asarray(tris,dtype='<u2').tobytes()).decode())
    geometry(d)
    return d


def unpack(d):
    check(type(d)==dict and set(d)=={'kind','z','height','color','vertices','faces'} and d['kind']=='网格' and d['z']==0)
    check(type(d['color'])==str and re.fullmatch('#[0-9A-Fa-f]{6}',d['color']))
    def array(k,n,dtype):
        check(type(d[k])==str and 0<len(d[k])<=n*8)
        raw=b64decode(d[k],validate=True)
        check(len(raw)%6==0 and 0<len(raw)<=n*6)
        return np.frombuffer(raw,dtype=dtype).reshape(-1,3)
    v=array('vertices',15000,'<i2')
    faces=array('faces',28000,'<u2')
    check(faces.max()<len(v) and v[:,2].min()==0 and d['height']==max(1,round(int(v[:,2].max())/300)))
    return v.astype('f')/30000,faces


def geometry(d):
    v,faces=unpack(d)
    a,b,c=v[faces].transpose(1,0,2)
    n=np.cross(b-a,c-a)
    valid=np.linalg.norm(n,axis=1)>1.e-12
    check(valid.any())
    n=n[valid]
    n/=np.linalg.norm(n,axis=1,keepdims=True)
    result=np.zeros((len(n),3,10),'f')
    result[:,:,:3]=v[faces[valid]]
    result[:,:,3:6]=n[:,None,:]
    result[:,:,6:9]=np.array([int(d['color'][i:i+2],16) for i in (1,3,5)])/255
    return result.reshape(-1,10)
