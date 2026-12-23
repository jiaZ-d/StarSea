import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import storage
from game import Session


class StorageTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)/'中文 解压目录'
        self.base.mkdir()

    def test_next_to_exe_and_reload(self):
        with patch.object(storage.sys,'frozen',True,create=True),patch.object(storage.sys,'executable',str(self.base/'StarSea.exe')):
            root,lock=storage.choose_storage(storage.game_folder())
        self.assertEqual(root,self.base/'saves')
        try:
            game=Session(root)
            game.step()
            game.save()
            self.assertEqual(Session(root).world.year,game.world.year)
            with patch.object(storage.QMessageBox,'information') as info:
                self.assertIsNone(storage.choose_storage(self.base))
                info.assert_called_once()
        finally:
            lock.unlock()

    def test_denied_then_choice(self):
        chosen=self.base/'其他存档'
        actual=storage.probe
        def probe(path):
            if path.name=='saves':
                raise PermissionError(5,'拒绝访问')
            actual(path)
        with patch.object(storage,'probe',probe),patch.object(storage.QMessageBox,'warning') as warning,patch.object(storage.QFileDialog,'getExistingDirectory',return_value=str(chosen)):
            root,lock=storage.choose_storage(self.base)
            warning.assert_called_once()
            self.assertEqual(root,chosen)
            lock.unlock()
            self.assertFalse(list(root.iterdir()))

    def test_manual_cancel(self):
        with patch.object(storage.QFileDialog,'getExistingDirectory',return_value=''):
            self.assertIsNone(storage.choose_storage(self.base,True))
        self.assertFalse((self.base/'saves').exists())

    def test_legacy_copy(self):
        folder=self.base/'saves'
        storage.probe(folder)
        old=self.base/'Wanxiang'/'StarSea'
        Session(old,276).save()
        with patch.dict(os.environ,LOCALAPPDATA=str(self.base)),patch.object(storage.QMessageBox,'question',return_value=storage.QMessageBox.Yes):
            storage.offer_legacy(folder)
            self.assertEqual(Session(folder).world.seed,276)
            Session(old,52).world.save(old/'world.npz')
            storage.offer_legacy(folder)
            self.assertTrue((old/'world.npz').exists())
            self.assertEqual(Session(folder).world.seed,276)
