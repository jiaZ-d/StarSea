"""Immutable simulation checkpoints. Each branch retains its own node list."""
from pathlib import Path
import json
import re
import secrets
import time
import zipfile
import numpy as np
from simulation import World


def valid_id(value):
    return isinstance(value,str) and re.fullmatch('[0-9a-f]{32}',value)


class Timeline:
    NODE_LIMIT=40
    BACKUP_LIMIT=8

    def __init__(self, folder, world):
        if not world.timeline:
            world.timeline=secrets.token_hex(16)
        if not valid_id(world.timeline):
            raise ValueError('无效纪事标识')
        self.identity=world.timeline
        self.root=Path(folder)/'timeline'/self.identity
        self.backups=self.root/'backups'

    def path(self,key,backup=False):
        if not valid_id(key):
            raise ValueError('无效节点')
        return (self.backups if backup else self.root)/(key+'.npz')

    def capture(self,w,title,events=()):
        key=secrets.token_hex(16)
        self.root.mkdir(parents=True,exist_ok=True)
        node=dict(key=key,year=w.year,steps=w.steps,title=title,mode=w.laws['mode'],
                  events=[e['id'] for e in events])
        w.nodes.append(node)
        try:
            w.save(self.path(key))
        except Exception:
            w.nodes.pop()
            raise
        self.trim(w)
        return node

    def trim(self,w):
        """Keep the timeline bounded: old snapshots are large files."""
        excess=len(w.nodes)-self.NODE_LIMIT
        if excess>0:
            # Keep the last pre-wish state even during a long sequence.
            pin=None
            if getattr(w,'wish_path',None):
                title='愿景前 · '+w.wish_path['text'][:28]
                pin=next((n for n in reversed(w.nodes) if n['title']==title),None)
            # Preserve the beginning and the first living coast, within the same
            # space budget. Never discard the new node to keep an old one.
            anchors=[pin,
                     next((n for n in w.nodes if 'life' in n['events']),None),
                     next((n for n in w.nodes if n['steps']==0 and n['title']=='方地初凝'),None)]
            keep={w.nodes[-1]['key']}
            for n in anchors:
                if n and len(keep)<self.NODE_LIMIT and self.path(n['key']).is_file():
                    keep.add(n['key'])
            for node in [n for n in w.nodes if n['key'] not in keep][:excess]:
                try:
                    self.path(node['key']).unlink(missing_ok=True)
                except OSError:
                    pass
                w.nodes.remove(node)
        files=sorted(self.backups.glob('*.npz'),key=lambda p:p.stat().st_mtime)
        for file in files[:-self.BACKUP_LIMIT]:
            try:
                file.unlink()
            except OSError:
                pass

    def branches(self):
        for file in sorted(self.backups.glob('*.npz'),key=lambda p:p.name,reverse=True):
            if not valid_id(file.stem):
                continue
            try:
                with np.load(file,allow_pickle=False) as source:
                    meta=json.loads(str(source['meta']))
                if meta['timeline']!=self.identity:
                    continue
                stamp=time.strftime('%m-%d %H:%M:%S',time.localtime(file.stat().st_mtime))
                yield dict(key=file.stem,year=meta['year'],mode=meta['laws']['mode'],
                           title='回退前进度 · '+stamp+' · '+meta['focus'])
            except (OSError,ValueError,KeyError,TypeError,EOFError,zipfile.BadZipFile):
                continue

    def restore(self,w,key,savefile,backup=False):
        expected=None
        if not backup:
            expected=next((node for node in w.nodes if node['key']==key),None)
            if not expected:
                raise ValueError('节点不属于当前历史')
        try:
            restored=World.load(self.path(key,backup))
            if restored.timeline!=self.identity or restored.seed!=w.seed:
                raise ValueError
            if expected and (not restored.nodes or restored.nodes[-1]!=expected
                             or restored.steps!=expected['steps'] or restored.year!=expected['year']):
                raise ValueError
        except (OSError,ValueError,EOFError,KeyError,IndexError,TypeError,zipfile.BadZipFile) as e:
            raise ValueError('节点文件缺失或损坏，原进度已保留。') from e
        # Never overwrite an existing node. Commit to the live slot only after
        # successfully backing up the full state we are about to leave.
        self.backups.mkdir(parents=True,exist_ok=True)
        w.save(self.path(f'{time.time_ns():016x}'+secrets.token_hex(8),True))
        restored.paused=True
        restored.save(savefile)
        return restored
