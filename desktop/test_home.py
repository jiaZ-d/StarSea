"""Portable main-menu data. No live profiles or UI are used here."""
import tempfile
from pathlib import Path
import unittest
from game import Session,ModelProfile
import storage
import advisor


class MenuData(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)

    def test_independent_and_locked(self):
        a=storage.create_slot(self.root,'并行/同名')
        b=storage.create_slot(self.root,'并行/同名')
        self.assertNotEqual(a.path,b.path)
        self.assertEqual(len(storage.worlds(self.root)),2)
        g,lock=storage.open_slot(a)
        try:
            self.assertRaises(OSError,storage.open_slot,a)
            g.step()
            g.save()
        finally:lock.unlock()
        self.assertEqual(storage.worlds(self.root)[0],a)
        self.assertEqual(Session(b.path).world.year,0)
        with self.assertRaises(ValueError):storage.open_slot(storage.Slot(self.root/'missing','消失'))

    def test_import_and_restore(self):
        old=Session(self.root/'v21')
        node=old.capture('最初')
        old.step()
        old.save()
        original=old.savefile.read_bytes()
        slot=storage.create_slot(self.root,'导入',source=old.folder)
        copy=Session(slot.path)
        self.assertEqual(old.world.year,copy.world.year)
        copy.rewind(node['key'])
        self.assertEqual(copy.world.year,0)
        self.assertEqual(old.savefile.read_bytes(),original)
        self.assertEqual(len(storage.worlds(self.root)),1)
        with self.assertRaises(OSError):storage.create_slot(self.root,'无效',source=self.root/'missing')
        self.assertEqual(len(storage.worlds(self.root)),1)

    def test_settings(self):
        prefs=self.root/'preferences.json'
        storage.write_json(prefs,{'speed':0,'fps':30,'labels':'invalid','thunder':False})
        current=storage.preferences(self.root)
        self.assertEqual(current['fps'],30)
        self.assertTrue(current['labels'])
        self.assertFalse(current['thunder'])
        self.assertEqual(current['speed'],1)
        cfg=ModelProfile(self.root/'model.json')
        cfg.configure(advisor.CONFIG,'demo-key',True)
        self.assertNotIn('demo-key',cfg.settings.read_text())
        self.assertFalse(ModelProfile(cfg.settings).auto)
        self.assertFalse(storage.worlds(self.root))
