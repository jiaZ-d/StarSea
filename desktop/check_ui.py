"""Qt input and camera/streaming smoke test, using an isolated home."""
import tempfile
import numpy as np
from PySide6.QtTest import QTest
from PySide6.QtCore import QPoint,Qt,QTimer,QUrl
from PySide6.QtWidgets import QApplication,QPushButton,QTextBrowser
from main import Window,Session,STYLE

app=QApplication([])
app.setStyleSheet(STYLE)
with tempfile.TemporaryDirectory() as folder:
    game=Session(folder)
    win=Window(game)
    win.timer.stop()
    win.setAttribute(Qt.WA_DontShowOnScreen)
    win.show()
    app.processEvents()
    v=win.view
    def settle():
        for _ in range(12):
            v.move(.09)
        v.grabFramebuffer()
        win.refresh()
        app.processEvents()
    settle()
    assert v.ready and v.chunks==36
    # Zooming in from below must not place the camera inside the slab.
    v.pitch=-1.45
    assert v.camera_position()[2]<-.4
    for zoom in np.linspace(1.,.028,100):
        v.zoom=zoom
        eye=v.camera_position()
        if max(abs(eye[:2]))<=game.world.radius:
            assert eye[2]<-.42 or eye[2]>=v.elevation(*eye[:2])+.014
    # Low orbits, steep terrain and borders, including an interpolating ridge.
    rng=np.random.default_rng(141)
    v.start_heights=game.world.height+.12
    game.phase=.5
    for i in range(300):
        v.target[:2]=rng.uniform(-1,1,2)
        v.target[2]=v.elevation(*v.target[:2])
        v.pitch=-1.56
        v.angle=i*.19
        eye=v.camera_position()
        if max(abs(eye[:2]))<=game.world.radius:
            assert eye[2]>=max(v.current_sea+.014,v.elevation(*eye[:2])+.014)
            x,y=np.rint(eye[:2]*72).astype(int)+game.world.size//2
            assert eye[2]>=game.world.height[y,x]+.06+.018
    game.phase=1.
    v.start_heights=game.world.height
    v.reset()
    settle()
    print('camera terrain clearance passed')
    v.reset()
    QTest.keyClick(v,Qt.Key_F)
    settle()
    assert v.walking and '俯瞰' in win.walk.text()
    before=v.target.copy()
    QTest.keyPress(v,Qt.Key_W)
    settle()
    QTest.keyRelease(v,Qt.Key_W)
    assert .002<np.linalg.norm(v.target[:2]-before[:2])<.06
    assert v.eye[2]>v.target[2] and v.ctx.error=='GL_NO_ERROR'
    assert v.weather and v.storm.sound
    win.thunder.click()
    assert not v.storm.sound
    win.thunder.click()
    QTest.keyClick(v,Qt.Key_F)
    assert not v.walking
    v.reset()
    settle()
    print('ground walk, weather and thunder switch passed')
    QTest.keyClick(v,Qt.Key_Tab)
    assert win.hidden_ui
    QTest.keyClick(v,Qt.Key_Tab)
    QTest.mousePress(v,Qt.LeftButton,pos=QPoint(550,230))
    QTest.mouseMove(v,QPoint(740,562))
    QTest.mouseRelease(v,Qt.LeftButton,pos=QPoint(740,562))
    assert v.pitch>1.56
    settle()
    QTest.mouseDClick(v,Qt.LeftButton,pos=QPoint(658,360))
    settle()
    assert v.zoom<.25 and v.detail and win.atlas.isVisible()
    QTest.keyPress(v,Qt.Key_D)
    old=v.target.copy()
    settle()
    QTest.keyRelease(v,Qt.Key_D)
    assert np.linalg.norm(v.target-old)>.2
    game.world.expand()
    game.world.expand()
    settle()
    QTest.mouseClick(win.atlas,Qt.LeftButton,pos=QPoint(132,130))
    settle()
    assert v.target[0]>1.0
    assert v.chunks<100
    print('expanded view',v.chunks,'high resolution',v.detail)
    QTest.keyClick(v,Qt.Key_R)
    settle()
    assert v.chunks==100
    def confirm():
        modal=app.activeModalWidget()
        next(b for b in modal.findChildren(QPushButton) if b.text()=='应用法则').click()
    win.wish.setText('玄幻 魔力120%')
    QTimer.singleShot(50,confirm)
    win.parameters()
    assert game.world.laws['mode']=='玄幻'
    for _ in range(460):
        game.step()
    win.refresh()
    events=game.world.events
    first=next(i for i,e in enumerate(events) if e['id']=='spell')
    results=[]
    def history_check():
        modal=app.activeModalWidget()
        modal.setAttribute(Qt.WA_DontShowOnScreen)
        browser=modal.findChild(QTextBrowser)
        results.append('第一个部落' in browser.toPlainText())
        next(b for b in modal.findChildren(QPushButton) if b.text().startswith('传奇')).click()
        results.append('第一位法师' in browser.toPlainText() and '部落' not in browser.toPlainText())
        browser.anchorClicked.emit(QUrl('site:'+str(first)))
        modal.close()
    QTimer.singleShot(50,history_check)
    win.history()
    assert results==[True,True]
    np.testing.assert_allclose(v.destination[:2],np.array(events[first]['xy'])/72)
    settle()
    assert len(v.filled)>0
    assert {'mask','needles','groves'}<=v.tex.keys()
    for _ in range(10):
        game.world.expand()
    game.world.viable=4_540_000_000
    game.world.steps+=1
    v.reset()
    settle()
    assert v.chunks==900
    for x in range(16,142,26):
        for y in (26,68,123):
            QTest.mouseClick(win.atlas,Qt.LeftButton,pos=QPoint(x,y))
            settle()
    print('largest world',game.world.size,'cache',len(v.cache.cache),'loaded',v.cache.loads)
    assert v.cache.loads>96 and len(v.cache.cache)<=96
    win.hold.click()
    assert game.paused
    def activate(modal,text):
        next(b for b in modal.findChildren(QPushButton) if b.text().startswith(text)).click()
    def run_action(action):
        def inspect():
            modal=app.activeModalWidget()
            try:
                action(modal)
            finally:
                if modal.isVisible():
                    modal.reject()
        QTimer.singleShot(40,inspect)
    for phrase in ('北方缓慢隆起','东方沉积法则','解除东方地形法则'):
        win.wish.setText(phrase)
        run_action(lambda dialog:activate(dialog,'应用并暂停'))
        win.parameters()
        assert game.paused
        if phrase=='东方沉积法则':
            assert game.world.relief_rules=={'东方':'沉积'}
    assert not game.world.relief_rules and game.world.relief_jobs['北方']['left']==24
    win.wish.setText('北方冰原千里冰封人迹罕至')
    run_action(lambda dialog:activate(dialog,'应用并暂停'))
    win.parameters()
    assert game.paused and game.world.zones['北方']['left']==8
    win.wish.setText('北方出现一群雪狼')
    run_action(lambda dialog:activate(dialog,'应用并继续'))
    win.parameters()
    assert not game.paused and game.world.wildlife[-1]['name']=='雪狼'
    def rewind(dialog):
        browser=dialog.findChild(QTextBrowser)
        key=next(n['key'] for n in game.world.nodes if 'life' in n['events'])
        assert 'rewind:'+key in browser.toHtml()
        browser.anchorClicked.emit(QUrl('rewind:'+key))
        activate(dialog,'确认回退')
    run_action(rewind)
    win.history()
    assert game.paused and game.world.events[-1]['id']=='life'
    assert win.hold.text()=='继续'
    settle()
    assert v.loaded is game.world
    win.wish.setText('仙侠，灵气 180%')
    run_action(lambda dialog:activate(dialog,'应用并继续'))
    win.parameters()
    assert not game.paused and game.world.laws['power']==180
    def recover(dialog):
        activate(dialog,'备份')
        browser=dialog.findChild(QTextBrowser)
        key=next(game.timeline.branches())['key']
        assert 'backup:'+key in browser.toHtml()
        browser.anchorClicked.emit(QUrl('backup:'+key))
        activate(dialog,'确认回退')
    run_action(recover)
    win.history()
    settle()
    assert game.paused and game.world.wildlife[-1]['name']=='雪狼'
    assert v.loaded is game.world and v.chunks==900
    print('pause, new law, rewind and backup recovery passed')
    from PySide6.QtGui import QInputMethodEvent
    QTest.keyClick(v,Qt.Key_Return)
    event=QInputMethodEvent()
    event.setCommitString('拓土 60%，繁育 80%')
    app.sendEvent(win.wish,event)
    assert win.wish.text()=='拓土 60%，繁育 80%'
    # Enter now requests a model plan. Local direction sliders live in Parameters.
    run_action(lambda dialog:activate(dialog,'应用并暂停'))
    win.parameters()
    assert game.world.strengths()==[60,80,0] and game.paused
    def locate(dialog):
        browser=dialog.findChild(QTextBrowser)
        browser.anchorClicked.emit(QUrl('fauna:'+str(len(game.world.wildlife)-1)))
    run_action(locate)
    win.history('生灵')
    settle()
    assert v.tracked==len(game.world.wildlife)-1 and v.zoom<.04
    QTest.keyClick(v,Qt.Key_R)
    assert v.tracked is None
    print('Chinese input, direct evolution and fauna tracking passed')
    from designer import Editor
    def design(dialog):
        e=dialog.findChild(Editor)
        e.name.setText('星潮镜')
        e.region.setCurrentText('自定坐标')
        e.x.setValue(31)
        e.y.setValue(-20)
        e.action.setText('映照')
        e.steps.setValue(1)
        e.parts.append({})
        e.parts.table.cellWidget(0,0).setCurrentText('光环')
        e.tabs.setCurrentIndex(1)
        e.rules.append({})
        t=e.rules.table
        t.cellWidget(0,0).setCurrentText('每步')
        t.cellWidget(0,1).setCurrentText('潮汐')
        t.cellWidget(0,2).setValue(2)
        e.rules.append({})
        t.cellWidget(1,1).setCurrentText('知识')
        t.cellWidget(1,2).setValue(3)
        t.cellWidget(1,3).setCurrentText('潮汐')
        t.cellWidget(1,4).setValue(4)
        activate(dialog,'应用并暂停')
    def manual(dialog):
        run_action(design)
        activate(dialog,'手动设计')
    win.wish.clear()
    run_action(manual)
    win.customize()
    o=game.world.creations[-1]
    assert o['plan']['xy']==[31,-20] and game.paused and game.busy is None
    assert not win.use_object.isVisible()
    game.paused=False
    for i in (1,2):
        game.step()
        settle()
        assert o['values']=={'潮汐':2*i} and win.use_object.text()=='映照'
        k=game.world.knowledge
        win.use_object.click()
        assert game.world.knowledge==k+(3 if i==2 else 0)
    print('manual creation, coordinates, variable and conditional interaction passed')
    game.paused=True
    run_action(lambda d:activate(d,'取消'))
    win.wish.setText('删除星潮镜')
    QTest.keyClick(win.wish,Qt.Key_Return)
    assert not game.busy and game.world.creations==[o]
    def modify(dialog):
        e=dialog.findChild(Editor)
        e.name.setText('通天神树')
        e.parts.table.cellWidget(0,0).setCurrentText('枝叶')
        e.action.setText('登天')
        e.dest.setText('天界')
        activate(dialog,'保存修改')
    def manage(dialog):
        browser=dialog.findChild(QTextBrowser)
        assert 'delete:0' in browser.toHtml()
        run_action(modify)
        browser.anchorClicked.emit(QUrl('edit:0'))
    run_action(manage)
    win.objects.click()
    settle()
    assert win.use_object.text()=='登天' and len(v.constructs.items)==1
    assert game.world.creations[0]['values']==o['values']
    win.use_object.click()
    assert v.arrived
    win.wish.setText('删除通天神树')
    run_action(lambda d:activate(d,'确认删除'))
    QTest.keyClick(win.wish,Qt.Key_Return)
    settle()
    assert not game.world.creations and not win.objects.isVisible() and not game.busy
    assert v.landmark is None and not v.arrived and not v.constructs.items
    assert not Session(folder).world.creations
    print('creation edit, cancellation, deletion and GPU cleanup passed')
    # Plants take their ground, are listed with their gifts and can be visited; a
    # species brought in keeps its own gift or takes the one chosen for it.
    import ecology
    from simulation import WOODS
    from PySide6.QtWidgets import QComboBox,QLineEdit,QLabel
    w=game.world
    w.viable=WOODS+1
    w.plants[:]=.5
    while w.flora is None or not ecology.living(w):
        w.step()
    win.refresh()
    assert win.species.text()==f'动 {ecology.counts(w)[0]} · 植 {len(ecology.living(w))}',win.species.text()
    first=w.flora_kinds.index(ecology.living(w)[0])
    def visit_plant(dialog):
        browser=dialog.findChild(QTextBrowser)
        text=browser.toPlainText()
        assert '动物' in text and '植物' in text and w.flora_kinds[first]['name'] in text
        assert f'href="flora:{first}"' in browser.toHtml()
        browser.anchorClicked.emit(QUrl(f'flora:{first}'))
    run_action(visit_plant)
    win.history('生灵')
    settle()
    x,y=w.flora_kinds[first]['xy']
    np.testing.assert_allclose(v.destination[:2],np.array([x,y])/72)
    def choose_gift(dialog):
        combo=dialog.findChild(QComboBox)
        names=[combo.itemText(i) for i in range(combo.count())]
        assert '自带' in names and '润泽' in names and combo.currentText()=='自带',names
        assert any('捕食周边' in lab.text() for lab in dialog.findChildren(QLabel))
        combo.setCurrentText('润泽')
        assert any('周边土壤水分' in lab.text() for lab in dialog.findChildren(QLabel))
        dialog.findChild(QLineEdit).setText('北原狼群')
        activate(dialog,'应用并暂停')
        if dialog.isVisible():
            raise AssertionError([lab.text() for lab in dialog.findChildren(QLabel) if lab.objectName()=='gold'])
    before=len(w.wildlife)
    win.wish.setText('北方出现一群灰狼')
    run_action(choose_gift)
    win.parameters()
    wolves=w.wildlife[before]
    assert len(w.wildlife)==before+1
    assert (wolves['name'],wolves['leader'],wolves['effect'],wolves['niche'])==('灰狼','北原狼群',['润泽'],ecology.home_of(ecology.BY_NAME['灰狼']['niche'])),wolves
    assert game.paused and w.events[-1]['title']=='北原狼群降生'
    def own_gift(dialog):
        assert dialog.findChild(QComboBox).currentText()=='自带'
        dialog.reject()
    win.wish.setText('南方出现一只赤狐')
    run_action(own_gift)
    win.parameters()
    assert len(w.wildlife)==before+1
    print('plant ranges, the species count and species gifts passed')
    # Touch the model below its top with automatic names turned off.
    if win.labels_on:
        win.names.click()
    assert not win.labels_on
    obj=game.create(dict(name='暮星塔',region='中部',scale=80,steps=2,action='',destination='',rules=[],
                    parts=[dict(kind='晶簇',color='#A692DF',x=0,y=0,z=0,radius=18,height=75,count=1)]),'')
    obj['elapsed']=2
    v.visit(0)
    settle()
    settle()
    QTest.mouseClick(v,Qt.LeftButton,pos=QPoint(v.width()//2,int(v.height()*.45)))
    settle()
    assert v.selected==('creation',0) and '暮星塔' in win.point.text(),(v.selected,win.point.text())
    QTest.mouseClick(v,Qt.LeftButton,pos=QPoint(20,20))
    settle()
    assert v.selected is None and v.ctx.error=='GL_NO_ERROR'
    print('direct object picking without labels passed')
    from unittest.mock import patch
    from test_vision import WISH,proposal
    import creation,vision
    game.paused=True
    win.wish.setText(WISH)
    plan=vision.compile_plan(proposal(),WISH)
    with patch.object(game,'ask') as ask:
        run_action(lambda dialog:activate(dialog,'交给世界演化'))
        win.customize()
        ask.assert_called_once_with('vision',WISH,win.image)
    win.result('vision',(plan,'测试'))
    settle()
    assert game.paused and not win.wish.text() and v.landmark==1
    assert len(v.constructs.items)==1 and not win.use_object.isVisible()
    def phases(dialog):
        s=dialog.findChild(QTextBrowser).toPlainText()
        assert '扎根' in s and '通天' in s and '40 年' in s
        dialog.reject()
    run_action(phases)
    win.collection()
    w.laws['mode']='仙侠'
    w.energy=28.
    w.moist[:]=.51
    w.height[:]=.05
    for j in range(8):
        creation.advance(w,10)
        settle()
        assert len(v.constructs.items)==2 and v.ctx.error=='GL_NO_ERROR'
        assert win.use_object.isVisible()==(j==7)
    w.laws['mode']='自然'
    settle()
    assert not win.use_object.isVisible() and '自然' in win.point.text()
    print('vision enrollment, status, progressive mesh and passage gating passed')
    win.close()
    print('UI passed')
