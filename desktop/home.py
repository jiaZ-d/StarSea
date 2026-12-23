"""Single player entry. The simulation is constructed only after choosing a world."""
from pathlib import Path
from datetime import datetime
import sys

from PySide6.QtCore import Qt,QRectF,QPointF,QTimer
from PySide6.QtGui import QColor,QFont,QLinearGradient,QPainter,QPen,QPixmap
from PySide6.QtWidgets import (QApplication,QWidget,QPushButton,QMessageBox,QFileDialog,
    QListWidget,QListWidgetItem,QLineEdit,QComboBox,QCheckBox,QFormLayout)
from widgets import row,label,button,dialog,add,law_controls,model_dialog
from game import ModelProfile
from simulation import DEFAULT
import storage


class Choice(QPushButton):
    """Keyboard, hover and selection share the same visual treatment."""
    def __init__(self,parent,title,action):
        super().__init__(title,parent)
        self.clicked.connect(lambda checked=False:action())
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)

    def enterEvent(self,event):
        if self.isEnabled():self.setFocus(Qt.MouseFocusReason)
        super().enterEvent(event)

    def keyPressEvent(self,event):
        if event.key() in (Qt.Key_Return,Qt.Key_Enter):
            self.click()
        elif event.key() in (Qt.Key_Up,Qt.Key_Down):
            self.focusNextPrevChild(event.key()==Qt.Key_Down)
        else:super().keyPressEvent(event)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w,h=self.width(),self.height()
        active=self.isEnabled() and self.hasFocus()
        color=QColor('#ffe4ac' if active else '#dfedf6' if self.isEnabled() else '#7d94a5')
        gradient=QLinearGradient(0,0,w,0)
        gradient.setColorAt(0,QColor(223,172,93,58 if active else 0))
        gradient.setColorAt(1,QColor(221,193,132,0))
        p.fillRect(self.rect(),gradient)
        if active:
            for y in (1,h-1):
                line=QLinearGradient(0,0,w,0)
                line.setColorAt(0,QColor(252,220,153,220))
                line.setColorAt(1,QColor(252,220,153,0))
                p.fillRect(QRectF(0,y-1,w,1),line)
        p.save()
        p.translate(19.,h/2)
        p.rotate(45)
        p.setPen(QPen(color if active else QColor('#8fa7b4'),1))
        d=4.8 if active else 2.6
        p.drawRect(QRectF(-d,-d,d*2,d*2))
        if active:p.fillRect(QRectF(-2,-2,4,4),color)
        p.restore()
        font=QFont('Microsoft YaHei UI')
        font.setPixelSize(min(22,max(17,int(h*.4))))
        font.setLetterSpacing(QFont.AbsoluteSpacing,3.)
        p.setFont(font)
        p.setPen(color)
        p.drawText(self.rect().adjusted(42,0,-5,0),Qt.AlignVCenter|Qt.AlignLeft,self.text())
        if active:
            p.drawLine(QPointF(w-62,h/2),QPointF(w-31,h/2))
            p.drawLine(QPointF(w-39,h/2-5),QPointF(w-31,h/2))


class Home(QWidget):
    def __init__(self,base,window_factory,assets=None):
        super().__init__()
        self.base=Path(base)
        self.assets=Path(assets or base)
        self.window_factory=window_factory
        self.active=None
        self.lock=None
        self.profile=ModelProfile(self.base/'model.json')
        self.prefs=storage.preferences(self.base)
        self.setWindowTitle('一隅万象   ·   星海纪')
        self.setMinimumSize(780,540)
        area=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1280,area.width()),min(768,area.height()))
        art=Path(sys._MEIPASS)/'menu.png' if getattr(sys,'frozen',False) else Path(__file__).parent/'previews/v21/云海仙居.png'
        self.art=QPixmap(str(art))
        self.choices=[Choice(self,title,fn) for title,fn in (
            ('继续游戏',self.resume),('开创新世界',self.create),('加载存档',self.load),
            ('体验世界',self.tour),('模型配置',lambda:model_dialog(self,self.profile)),('游戏设置',self.settings))]
        self.refresh()

    def run_dialog(self,box):
        try:return box.exec()
        finally:box.deleteLater()

    def refresh(self):
        try:self.slots=storage.worlds(self.base)
        except OSError:self.slots=[]
        self.choices[0].setEnabled(bool(self.slots))
        self.choices[0 if self.slots else 1].setFocus()
        self.update()

    def resizeEvent(self,event):
        h=self.height()
        self.left=int(self.width()*.082)
        step=min(64,int(h*.079))
        for i,b in enumerate(self.choices):
            b.setGeometry(self.left,round(.318*h+i*step),min(320,max(230,round(self.width()*.247))),step-4)

    def paintEvent(self,event):
        p=QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        w,h=self.width(),self.height()
        p.fillRect(self.rect(),QColor('#061423'))
        if not self.art.isNull():
            k=max(h/self.art.height(),.80*w/self.art.width())
            fw,fh=self.art.width()*k,self.art.height()*k
            p.drawPixmap(QRectF(.683*w-fw/2,(h-fh)*.54,fw,fh),self.art,QRectF(self.art.rect()))
        fade=QLinearGradient(0,0,w,0)
        for x,a in ((0,255),(.29,255),(.4,186),(.57,32),(.75,0),(1,33)):
            fade.setColorAt(x,QColor(6,20,35,a))
        p.fillRect(self.rect(),fade)
        shade=QLinearGradient(0,0,0,h)
        for x,a in ((0,50),(.28,0),(.68,0),(1,194)):shade.setColorAt(x,QColor(1,10,21,a))
        p.fillRect(self.rect(),shade)
        x=self.left
        def write(pos,y,text,px,color,spacing=0,face='Microsoft YaHei UI'):
            font=QFont(face)
            font.setPixelSize(round(px))
            font.setLetterSpacing(QFont.AbsoluteSpacing,spacing)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(QPointF(pos,y),text)
        fs=min(h*.078,w*.049,64)
        write(x-4,h*.184,'一隅万象',fs,'#ffe5ae',fs*.09,'KaiTi')
        gold=QColor('#c0a071')
        for dx in (0,fs*2.98):
            p.setPen(QPen(gold,1))
            p.drawLine(QPointF(x+dx,h*.232),QPointF(x+dx+fs*1.17,h*.232))
        write(x+fs*1.4,h*.232+7,'星海纪',max(16,fs*.33),'#e1c298',fs*.18)
        if self.slots:
            title=self.slots[0].name
            if len(title)>14:title=title[:13]+'…'
            footer='上次游玩   ·   '+title
        else:footer='首次游玩，可开创新世界或进入体验世界'
        write(x,h*.875,footer,14,'#c0d8e7')
        write(x,h*.945,'第一版 · V1.0.1     /     本地存档',13,'#8caab8')
        write(w-178,h*.945,'界外仙岛   ·   实机画面',13,'#d2e3e9')

    def resume(self):
        if self.slots:self.enter(self.slots[0])

    def create(self):
        box,l=dialog(self,'开创新世界',508)
        name=add(l,QLineEdit())
        name.setPlaceholderText('世界名称')
        name.setMaxLength(24)
        name.setText('新世界 '+datetime.now().strftime('%m%d-%H%M'))
        name.selectAll()
        label(l,'新世界从零年开始，使用独立存档。','quiet')
        r,laws=law_controls(l,DEFAULT)
        r.addStretch()
        button(r,'取消',box.reject)
        submit=button(r,'开创',box.accept,True)
        name.textChanged.connect(lambda v:submit.setEnabled(bool(v.strip())))
        if self.run_dialog(box):self.start_new(name.text(),laws=laws())

    def load(self):
        self.refresh()
        box,l=dialog(self,'加载存档',600)
        label(l,'双击进入世界。导入旧版时请选择存放 world.npz 的文件夹，原文件会保留。','quiet',True)
        listing=add(l,QListWidget())
        listing.setStyleSheet('QListWidget{background:#102539;border:1px solid #385065;} QListWidget::item{padding:9px;} QListWidget::item:selected{background:#285069;color:#ffdda3;}')
        listing.setMinimumHeight(220)
        for slot in self.slots:
            try:stamp=datetime.fromtimestamp((slot.path/'world.npz').stat().st_mtime).strftime('%Y-%m-%d   %H:%M')
            except (OSError,ValueError,OverflowError):stamp='存档不可用'
            item=QListWidgetItem(('体验   ' if slot.tour else '世界   ')+slot.name+'      ·      '+stamp)
            item.setToolTip(str(slot.path))
            listing.addItem(item)
        if self.slots:
            listing.setCurrentRow(0)
            listing.itemDoubleClicked.connect(lambda *_:box.accept())
        else:
            label(l,'还没有本地存档，可以从以前的版本导入。','data')
        r=row(l)
        button(r,'导入旧存档',lambda:box.done(2))
        r.addStretch()
        button(r,'取消',box.reject)
        button(r,'进入世界',box.accept,True).setEnabled(bool(self.slots))
        result=self.run_dialog(box)
        if result==2:
            chosen=QFileDialog.getExistingDirectory(self,'选择含 world.npz 的存档目录',str(self.base.parent))
            if chosen:
                source=Path(chosen)
                if not (source/'world.npz').is_file():
                    QMessageBox.warning(self,'无法导入','目录中没有 world.npz，请选择具体的世界子目录。')
                    return
                self.start_new('导入 · '+(source.parent.name if source.name=='saves' else source.name),source=source)
        elif result and listing.currentRow()>=0:self.enter(self.slots[listing.currentRow()])

    def tour(self):
        last=next((s for s in self.slots if s.tour),None)
        box,l=dialog(self,'体验世界',500)
        label(l,'自然   ·   生命初现','gold')
        label(l,'每次生成一片新的天地。第一批微小生命诞生时，时间就会暂停。去纪事里找到它们的故乡，也可以回到创世。','data',True)
        button(l,'从生命初现开始',lambda:box.done(3),True)
        label(l,'仙侠   ·   云泽洲归界','gold')
        label(l,'岛主还剩八十七年仙寿。按原有法则继续演化，九步之后，仙岛会融入母世界的一处边界。','data',True)
        label(l,'独立保存体验进度。每次新体验都会保留之前的世界。','quiet',True)
        r=row(l)
        button(r,'取消',box.reject)
        r.addStretch()
        if last:button(r,'开启新体验',lambda:box.done(2))
        button(r,'继续体验' if last else '进入体验',box.accept,True)
        result=self.run_dialog(box)
        if result==3:self.start_new('自然 · 生命初现',life_start=True)
        elif result==1 and last:self.enter(last)
        elif result:
            source=self.assets/'xianxia'/'saves'
            if not (source/'world.npz').exists() and not getattr(sys,'frozen',False):
                from make_pilgrimage import generate
                from tempfile import TemporaryDirectory
                with TemporaryDirectory() as temp:
                    source=Path(temp)/'tour'
                    generate(source)
                    self.start_new('云泽洲 · 仙侠体验',source=source,tour=True)
            else:self.start_new('云泽洲 · 仙侠体验',source=source,tour=True)

    def settings(self):
        box,l=dialog(self,'游戏设置',448)
        form=QFormLayout()
        l.addLayout(form)
        items={}
        for key,title,choices,suffix in (('speed','进入时演化速度',(1,5,20),' ×'),
                ('fps','目标帧率',(30,60),' 帧 / 秒'),('autosave','自动存档间隔',(15,25,60,120),' 秒')):
            obj=QComboBox()
            for n in choices:obj.addItem(str(n)+suffix,n)
            obj.setCurrentIndex(choices.index(self.prefs[key]))
            items[key]=obj
            form.addRow(title,obj)
        for key,title in (('labels','显示生灵与造物名称'),('thunder','开启雷声'),('fullscreen','全屏游玩')):
            obj=add(l,QCheckBox(title))
            obj.setChecked(self.prefs[key])
            items[key]=obj
        label(l,'应用于下次进入的世界，存档原有的暂停状态会保留。','quiet',True)
        err=label(l,'','gold',True)
        def apply():
            prefs={k:(v.isChecked() if isinstance(v,QCheckBox) else v.currentData()) for k,v in items.items()}
            try:storage.write_json(self.base/'preferences.json',prefs)
            except OSError as exc:
                err.setText(str(exc))
                return
            self.prefs=prefs
            box.accept()
        r=row(l)
        r.addStretch()
        button(r,'取消',box.reject)
        button(r,'保存设置',apply,True)
        self.run_dialog(box)

    def start_new(self,name,**options):
        try:slot=storage.create_slot(self.base,name,**options)
        except Exception as exc:
            QMessageBox.warning(self,'无法创建存档',str(exc))
            return
        self.enter(slot)

    def enter(self,slot):
        if self.active is not None:return
        lock=None
        try:
            g,lock=storage.open_slot(slot)
            g.inherit(self.profile)
            win=self.window_factory(g,self.prefs,self.finished)
            win.setWindowTitle(slot.name+'   ·   一隅万象')
            if slot.tour and g.world.dao['islands'] and g.world.laws['mode']=='仙侠' and g.world.laws['power']:
                win.view.visit_shrine(-g.world.dao['islands'][0]['soul'])
                win.view.target=win.view.destination.copy()
                win.view.zoom=win.view.desired
            self.lock=lock
            self.active=win
            win.setAttribute(Qt.WA_DeleteOnClose)
            if self.testAttribute(Qt.WA_DontShowOnScreen):win.setAttribute(Qt.WA_DontShowOnScreen)
            if self.prefs['fullscreen']:win.showFullScreen()
            else:win.show()
            self.hide()
        except Exception as exc:
            if lock:lock.unlock()
            self.active=self.lock=None
            QMessageBox.warning(self,'无法进入世界',str(exc)+'\n原存档已保留。')
            self.refresh()

    def finished(self,back):
        g=self.active.game
        self.profile.inherit(g)
        self.lock.unlock()
        self.active=self.lock=None
        if back:
            self.refresh()
            self.show()
