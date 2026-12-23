"""Exercise the six launch paths and a full in-process window round trip off screen."""
import sys
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from PySide6.QtCore import Qt,QEvent,QTimer
from PySide6.QtWidgets import (QApplication,QMessageBox,QComboBox,QPushButton,
                               QListWidget,QCheckBox,QLineEdit)
from main import Home,Window,STYLE
import storage


def run(source,shots=None):
    app=QApplication.instance() or QApplication([])
    app.setStyleSheet(STYLE)
    with TemporaryDirectory() as temp, patch.object(QMessageBox,'warning') as warning:
        root=Path(temp)
        shutil.copytree(source,root/'xianxia'/'saves')
        h=Home(root,Window)
        h.setAttribute(Qt.WA_DontShowOnScreen)
        h.resize(1280,768)
        h.show()
        def settle():
            app.processEvents()
            app.sendPostedEvents(None,QEvent.DeferredDelete)
            app.processEvents()
            assert not warning.called,warning.call_args
        def shot(obj,name):
            if shots:obj.grab().save(str(shots/(name+'.png')))
        def click(i,action=None,select=None):
            def interact(box):
                assert box.testAttribute(Qt.WA_DontShowOnScreen)
                box.show()
                settle()
                if select:select(box)
                shot(box,'dialog'+str(i))
                next(b for b in box.findChildren(QPushButton) if b.text()==action).click()
                result=box.result()
                box.deleteLater()
                return result
            if action:h.run_dialog=interact
            h.choices[i].click()
            settle()
            if h.active:
                assert h.active.testAttribute(Qt.WA_DontShowOnScreen)
                h.active.timer.stop()
                assert h.active.view.ready and not h.isVisible()
        def back():
            win=h.active
            folder=win.game.folder
            win.menu_button.click()
            settle()
            assert h.active is None and h.isVisible() and h.choices[0].isEnabled()
            assert not (folder/'running.lock').exists()
        settle()
        assert not h.choices[0].isEnabled()
        shot(h,'menu')
        def model(box):
            box.findChildren(QLineEdit)[2].setText('test-session-key')
        click(4,'保存设置',model)
        assert 'test-session-key' not in (root/'model.json').read_text()
        def settings(box):
            for c in box.findChildren(QComboBox):c.setCurrentIndex(0)
            for c in box.findChildren(QCheckBox):c.setChecked(False)
        click(5,'保存设置',settings)
        assert storage.preferences(root)==h.prefs
        assert not (root/'saves').exists()
        click(1,'取消')
        assert not storage.worlds(root)
        def create(box):
            box.findChildren(QLineEdit)[0].setText('问道山河')
            box.findChild(QComboBox).setCurrentText('玄幻')
        click(1,'开创',create)
        a=h.active
        assert not a.labels_on and not a.view.storm.sound and a.timer.interval()==33
        assert a.game.world.laws['mode']=='玄幻' and a.game.key=='test-session-key'
        a.game.paused=True
        seed=a.game.world.seed
        with patch.object(a.game,'save',side_effect=OSError('disk')):
            a.menu_button.click()
            assert h.active is a and h.lock.isLocked()
            a.timer.stop()
        back()
        shot(h,'continue')
        click(0)
        assert h.active.game.world.seed==seed and h.active.game.paused
        back()
        click(3,'进入体验')
        assert h.active.view.shrine<0 and h.active.game.paused
        idx=h.active.game.folder
        assert idx!=root/'xianxia'/'saves'
        h.active.game.paused=False
        h.active.game.step()
        h.active.game.paused=True
        trial_step=h.active.game.world.steps
        back()
        click(3,'继续体验')
        assert h.active.game.folder==idx and h.active.game.world.steps==trial_step
        back()
        click(2,'进入世界',lambda box:box.findChild(QListWidget).setCurrentRow(1))
        assert h.active.game.world.seed==seed and len(h.slots)==2
        back()
        h.close()
        settle()
        print('Six actions, GL launch, settings, save failure, lock release, continue, demo and load passed.')


if __name__=='__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else None)
