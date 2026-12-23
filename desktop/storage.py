"""Portable save selection. Avoid writing to a profile or the process working directory."""
import os
import json
import shutil
from dataclasses import dataclass
from tempfile import TemporaryDirectory
from pathlib import Path
import secrets
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QFileDialog, QMessageBox


def game_folder():
    return Path(sys.executable if getattr(sys,'frozen',False) else __file__).resolve().parent


def probe(folder):
    folder.mkdir(parents=True,exist_ok=True)
    # Both new files and atomic renames are required by the save writer.
    prefix='.write-test-'+secrets.token_hex(12)
    first=folder/prefix
    second=folder/(prefix+'.tmp')
    with first.open('xb') as stream:
        stream.write(b'1')
    try:
        first.rename(second)
    except OSError:
        first.unlink(missing_ok=True)
        raise
    second.unlink()


def choose_storage(base,manual=False):
    default=base/'saves'
    folder=None if manual else default
    while True:
        if folder is None:
            selected=QFileDialog.getExistingDirectory(None,'选择存档目录（直接存放 world.npz）',str(base))
            if not selected:
                return None
            folder=Path(selected)
        try:
            probe(folder)
            lock=QLockFile(str(folder/'running.lock'))
            if lock.tryLock(50):
                return folder,lock
            if lock.error()==QLockFile.LockFailedError:
                QMessageBox.information(None,'一隅万象','此存档已在另一个窗口中使用。')
                return None
            raise OSError('无法创建存档锁')
        except OSError as error:
            QMessageBox.warning(None,'请选择其他存档目录',
                f'无法写入 {folder}\n{error}\n\n请选择可以写入的文件夹。取消将退出游戏。')
            folder=None


def offer_legacy(root):
    # A legacy save is only ever read; never automatically overwrite a portable one.
    local=os.environ.get('LOCALAPPDATA')
    if not local or (root/'world.npz').exists():
        return
    source=Path(local)/'Wanxiang'/'StarSea'
    try:
        if not (source/'world.npz').is_file() or (source/'running.lock').exists():
            return
    except OSError:
        return
    if QMessageBox.question(None,'发现旧存档',f'将旧世界复制到 {root} 继续游玩？\n原文件保留在 {source}。')!=QMessageBox.Yes:
        return
    for name in ('world.npz','model.json'):
        target=root/name
        if not target.exists() and (source/name).is_file():
            data=(source/name).read_bytes()
            with target.open('xb') as out:
                out.write(data)

# The directory name stays independent from the player's title and its punctuation.
PREFERENCES=dict(labels=True,thunder=True,speed=1,fps=60,autosave=25,fullscreen=False)


def read_json(path):
    try:
        value=json.loads(path.read_text(encoding='utf8'))
        if isinstance(value,dict):return value
    except (OSError,ValueError):
        pass
    return {}


def write_json(path,value):
    tmp=path.with_name('.'+path.name+'-'+secrets.token_hex(8)+'.tmp')
    try:
        with tmp.open('x',encoding='utf8') as out:
            json.dump(value,out,ensure_ascii=False,indent=2)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def preferences(base):
    raw=read_json(base/'preferences.json')
    options={'speed':(1,5,20),'fps':(30,60),'autosave':(15,25,60,120)}
    result=PREFERENCES.copy()
    for k,default in PREFERENCES.items():
        if type(raw.get(k)) is type(default) and (k not in options or raw[k] in options[k]):
            result[k]=raw[k]
    return result


@dataclass(frozen=True)
class Slot:
    path:Path
    name:str
    tour:bool=False


def worlds(base):
    root=base/'saves'
    paths=[root]
    if root.is_dir():
        paths.extend(p for p in root.iterdir() if p.is_dir() and not p.name.startswith('.'))
    result=[]
    for path in paths:
        try:
            file=path/'world.npz'
            if not file.is_file():continue
            info=read_json(path/'slot.json')
            name=info.get('name') or ('初始世界' if path==root else path.name)
            result.append((file.stat().st_mtime_ns,Slot(path,str(name)[:28],info.get('tour') is True)))
        except OSError:
            continue
    return [slot for _,slot in sorted(result,key=lambda pair:pair[0],reverse=True)]


def open_slot(slot):
    from game import Session
    if not (slot.path/'world.npz').is_file():raise ValueError('存档已移动，请重新选择。')
    probe(slot.path)
    lock=QLockFile(str(slot.path/'running.lock'))
    if not lock.tryLock(50):raise OSError('存档已被占用或不可写，请关闭其他游戏窗口后重试。')
    try:return Session(slot.path),lock
    except Exception:
        lock.unlock()
        raise


def create_slot(base,name,laws=None,source=None,tour=False,life_start=False):
    """Publish only after the new world, copied history and metadata are complete."""
    from game import Session
    from timeline import valid_id
    root=base/'saves'
    probe(root)
    token=secrets.token_hex(10)
    slot=Slot(root/('world-'+token),name.strip()[:28] or '无名世界',tour)
    with TemporaryDirectory(dir=root,prefix='.creating-') as staging:
        folder=Path(staging)/'data'
        folder.mkdir()
        if source is None:
            game=Session(folder,secrets.randbelow(2**31),laws=laws)
            if life_start:
                # Advance a fresh world to its own first recorded life event.
                # Bound the work even if this climate never supports life.
                for _ in range(96):
                    game.step()
                    if game.save_error:
                        raise OSError('纪事保存失败，请检查存档位置。')
                    if any(e['id']=='life' for e in game.world.events):
                        game.paused=True
                        break
                else:
                    raise ValueError('这片天地暂未孕育生命。请另开一次体验，或从创世开始。')
            game.save()
        else:
            if (source/'running.lock').exists():raise ValueError('请先关闭正在使用这个存档的游戏，再导入副本。')
            shutil.copyfile(source/'world.npz',folder/'world.npz')
            game=Session(folder)
            uid=game.timeline.identity
            # Only the selected timeline is relevant. Never copy a key, lock or unrelated worlds.
            for part in ('','backups'):
                src=source/'timeline'/uid/part
                for file in src.glob('*.npz'):
                    if valid_id(file.stem) and not file.is_symlink():
                        dest=game.timeline.root/part/file.name
                        dest.parent.mkdir(parents=True,exist_ok=True)
                        shutil.copyfile(file,dest)
            game.save()
        write_json(folder/'slot.json',dict(name=slot.name,tour=tour))
        folder.rename(slot.path)
    return slot

