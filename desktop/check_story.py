from pathlib import Path
from unittest.mock import patch
import numpy as np
from simulation import UNIT
import tempfile
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication,QPushButton,QComboBox,QLineEdit
from main import Window,STYLE
from home import Home
app=QApplication([])
app.setStyleSheet(STYLE)
dest=Path(__file__).resolve().parent.parent/'docs'
dest.mkdir(exist_ok=True)
with tempfile.TemporaryDirectory() as tmp:
 h=Home(Path(tmp),Window)
 h.setAttribute(Qt.WA_DontShowOnScreen)
 h.show()
 def click(widget,name):
  next(b for b in widget.findChildren(QPushButton) if b.text()==name).click()
 def interact(dialog):
  assert dialog.testAttribute(Qt.WA_DontShowOnScreen)
  dialog.show()
  app.processEvents()
  click(dialog,'从生命初现开始')
  return dialog.result()
 h.run_dialog=interact
 # Keep documentation captures reproducible without fixing the player’s seed.
 with patch('storage.secrets.randbelow',return_value=1739):
  h.tour()
 app.processEvents()
 win=h.active
 win.timer.stop()
 g=win.game
 assert g.paused and g.world.laws['mode']=='自然' and g.world.seed==1739
 assert g.world.events[-1]['id']=='life' and g.world.events[-1]['year']==g.world.year
 win.resize(1320,810)
 app.processEvents()
 win.refresh()
 app.processEvents()
 if '--shots' in __import__('sys').argv:assert win.grab().save(str(dest/'genesis.png'))
 def configure(d):
  assert d.testAttribute(Qt.WA_DontShowOnScreen)
  d.show()
  d.findChild(QComboBox).setCurrentText('史诗')
  d.findChild(QLineEdit).setText('初绿')
  app.processEvents()
  if '--shots' in __import__('sys').argv:assert d.grab().save(str(dest/'watch.png'))
  click(d,'开始等候')
  return d.result()
 win.run_dialog=configure
 win.history()
 assert g.event_watch==('史诗','初绿') and g.paused
 win.speed(20)
 win.pause()
 for _ in range(80):
  g.advance(.25)
  if g.paused:break
 win.refresh()
 assert g.paused and g.event_hit['id']=='green' and g.event_hit['year']==g.world.year
 def visit(d):
  click(d,'前往等候事件')
  return d.result()
 win.run_dialog=visit
 win.history()
 np.testing.assert_allclose(win.view.destination[:2],np.array(g.event_hit['xy'])/UNIT,atol=1e-6)
 win.view.makeCurrent()
 assert win.view.ctx.error=='GL_NO_ERROR'
 win.view.doneCurrent()
 win.close()
 h.close()
 print('PASS natural world, watch, visit, GL, saved',g.world.year)