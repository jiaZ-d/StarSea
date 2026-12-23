"""Render both realms from an isolated world. Run with desktop OpenGL available."""
from pathlib import Path
from tempfile import TemporaryDirectory
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QPushButton
from main import Window, Session, STYLE
from make_pilgrimage import generate


def check():
    app=QApplication([])
    app.setStyleSheet(STYLE)
    with TemporaryDirectory() as tmp:
        root=Path(tmp)/'tour'
        generate(root)
        game=Session(root)
        win=Window(game)
        win.timer.stop()
        win.setAttribute(Qt.WA_DontShowOnScreen)
        win.show()
        app.processEvents()
        v=win.view

        def settle():
            for _ in range(20):v.move(.09)
            v.grabFramebuffer()
            win.refresh()
            app.processEvents()
            assert v.ready and v.ctx.error=='GL_NO_ERROR'

        def choose(button,name):
            original=win.run_dialog
            clicks=[]
            def select(box):
                try:
                    choice=next(b for b in box.findChildren(QPushButton) if b.text()==name)
                    assert choice.isEnabled()
                    choice.click()
                    clicks.append(name)
                finally:
                    box.deleteLater()
            win.run_dialog=select
            try:button.click()
            finally:win.run_dialog=original
            assert clicks==[name]
            settle()

        try:
            choose(win.dao_button,'前往仙岛')
            for hour in range(24):
                game.world.sky_days=15+hour/24
                v.grabFramebuffer()
                assert v.court_mix==1.
                assert v.sky_program['sunshine'].value==1.
                assert v.palaces.court['sunshine'].value==1.
            v.pan([.11,.02])
            v.desired=.304
            settle()
            assert v.shrine==-1 and v.court_mix==1.
            choose(win.sky_button,'满月之夜')
            t=game.world.sky_days
            assert v.walking and v.court_mix==0. and v.sunshine==0.
            choose(win.dao_button,'前往仙岛')
            assert game.paused and t==game.world.sky_days
            assert v.court_mix==1. and '仙寿' in win.climate.text()
            assert '岛主' in win.climate.text()
            v.visit_shrine(0)
            settle()
            assert v.court_mix==0. and v.sky_program['sunshine'].value==0.
            assert v.palaces.court['sunshine'].value==1.
            choose(win.dao_button,'前往仙岛')
            old=game.world.area_km2
            game.paused=False
            for _ in range(12):
                game.step()
                settle()
                if game.world.fringe:break
            assert game.world.area_km2==old+10000 and v.shrine is None
            game.paused=True
            event=next(e for e in game.world.events if e['id'].startswith('dao-merge-'))
            import numpy as np
            from simulation import UNIT
            np.testing.assert_allclose(v.target[:2],np.array(event['xy'])/UNIT,atol=.00001)
            v.reset()
            settle()
            from PySide6.QtWidgets import QTextBrowser
            from PySide6.QtCore import QUrl
            def visit_new_land(box):
                browser=box.findChild(QTextBrowser)
                assert '前往归岛新土' in browser.toPlainText()
                browser.anchorClicked.emit(QUrl('site:'+str(game.world.events.index(event))))
                box.deleteLater()
            win.run_dialog=visit_new_land
            win.history()
            settle()
            np.testing.assert_allclose(v.target[:2],np.array(event['xy'])/UNIT,atol=.00001)
            print('Island, 24 hours, mortal moon, return, fusion, terrain and journal visit passed')
        finally:
            win.close()


if __name__=='__main__':
    check()
