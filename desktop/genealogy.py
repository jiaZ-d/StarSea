"""ID-indexed life register. A branch owns its entire archive, including on import."""
from array import array
import numpy as np

CAUSES=('', '寿终', '战殁', '人口减损')


class Register:
    def __init__(self):
        self.first=0
        self.years=array('q')
        self.parents=array('q')
        self.ends=array('H')

    def born(self,year,uid,parent):
        if not self.first:self.first=uid
        if uid!=self.first+len(self.years):raise ValueError('世代编号不连续')
        self.years.append(year)
        self.parents.append(parent)
        self.ends.append(0)

    def died(self,uid,age,why):
        # Founders and pre-upgrade residents may have no archived birth.
        i=uid-self.first
        if 0<=i<len(self.ends):
            self.ends[i]=(CAUSES.index(why)<<14)+age

    def get(self,uid):
        i=uid-self.first
        if not 0<=i<len(self.years):return
        status=self.ends[i]
        return (self.years[i],uid,self.parents[i],status&16383,CAUSES[status>>14])

    def ancestors(self,uid,limit=64):
        for _ in range(limit):
            item=self.get(uid)
            if item is None:return
            yield item
            uid=item[2]

    def snapshot(self,arrays):
        if not self.years:return
        # Columns and deltas compress much better than per-person JSON.
        # Detach mutable buffers before handing the snapshot to a save worker.
        year=np.frombuffer(self.years,np.int64)
        parent=np.frombuffer(self.parents,np.int64)
        arrays['kin_year']=np.diff(year,prepend=np.int64(0))
        arrays['kin_parent']=np.arange(self.first,self.first+len(year),dtype=np.int64)-parent
        arrays['kin_end']=np.frombuffer(self.ends,np.uint16).copy()

    def restore(self,w,data,version):
        d=w.civic
        if version<4:
            for row in reversed(d['lineage']):self.born(*row)
            for uid,year,age,why in d['departed']:self.died(uid,age,why)
            return
        names=('kin_year','kin_parent','kin_end')
        if not any(k in data for k in names):
            if d['lineage']:raise ValueError('缺少世代记录')
            return
        if not all(k in data for k in names):raise ValueError('世代记录不全')
        years,gaps,ends=(data[k] for k in names)
        n=years.size
        first=d['next_person']-n
        if not (0<first and n>0 and years.dtype==gaps.dtype==np.int64 and ends.dtype==np.uint16
                and years.shape==gaps.shape==ends.shape==(n,) and np.all(years>=0)
                and np.all(gaps>0) and np.all(gaps<np.arange(first,first+n))
                and np.all((ends==0)|(ends>=16384))):
            raise ValueError('世代记录异常')
        np.cumsum(years,out=years)
        if years[-1]>w.year or np.any(years<0):raise ValueError('出生年份异常')
        self.first=first
        self.years.frombytes(years.tobytes())
        self.parents.frombytes((np.arange(first,first+n)-gaps).tobytes())
        self.ends.frombytes(ends.tobytes())
        if any(self.get(uid)[:3]!=(year,uid,parent) for year,uid,parent in d['lineage']):
            raise ValueError('世代索引异常')
