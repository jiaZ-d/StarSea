"""Windows native client. The viewport is always a live OpenGL scene."""
from storage import game_folder,PREFERENCES,probe
from widgets import row,add,label,button,panel,dialog,law_controls,model_dialog
from home import Home
import sys
import re
import time
import secrets
from html import escape
from chronicle import TRADITIONS
import json
from pathlib import Path
from PySide6.QtCore import Qt, QTimer, QLockFile, QUrl, QRectF, QSize
from PySide6.QtGui import (QSurfaceFormat, QDesktopServices, QImage, QPixmap,
                           QPainter, QPen, QColor, QFont)
from PySide6.QtWidgets import (QApplication,QWidget,QLabel,QFrame,QPushButton,QLineEdit,
    QVBoxLayout,QHBoxLayout,QFormLayout,QDialog,QComboBox,QCheckBox,QSpinBox,
    QMessageBox,QFileDialog,QTextBrowser,QTabWidget)
from simulation import (MODES,FOCUS,DEFAULT,LIMITS,LABELS,AGES,duration,interpret,UNIT,FARMS,CELL_KM)
from game import Session
from view import View, Atlas
import advisor
import math
import firmament
import council
import foodweb
import community_ui
import journeys
import expedition_view
import rules
import planning
import intent
import ecology
import fauna
import landform
import scenery
import creation
import vision
import wishes
import genesis
import designer
import numpy as np

STYLE="""
QWidget{color:#e0eaf0;font:14px "Microsoft YaHei UI";}
QDialog,QMessageBox{background:#0c1b29;}
QTabWidget::pane{background:#0e2333;border:1px solid #305062;border-radius:6px;}
QTabWidget>QWidget>QWidget{background:#0e2333;}
QTabBar::tab{background:#10273a;color:#bfd8df;padding:8px 16px;border:1px solid #305062;}
QTabBar::tab:selected{background:#e4c58e;color:#162637;}
QFrame#panel {background:rgba(8,24,39,220);border:1px solid rgba(136,185,205,78);border-radius:15px}
QLabel{background:transparent;}
QLabel#title{font: bold 23px "Microsoft YaHei UI";color:#ffe4b2}
QLabel#gold{color:#f1d09b;font-weight:bold;}
QLabel#quiet,QCheckBox{color:#9db8c8;font-size:13px;}
QLabel#data{color:#8fe0d0;font-weight:bold;}
QPushButton,QComboBox,QSpinBox,QLineEdit,QTextBrowser{border:1px solid #304959;border-radius:8px;background:#10273a;padding:7px 11px;}
QPushButton:hover{background:#1a4053;border-color:#8ebbc9;}
/* One accent system: gold for the single main action of a group and for
   every checked toggle; neutral outlined buttons for everything else. */
QPushButton:checked,QPushButton#main{background:#e4c58e;border-color:#ffdfaa;color:#192535;font-weight:bold;}
QPushButton#main:hover,QPushButton:checked:hover{background:#f7daad;}
QLineEdit:focus{border-color:#deb675;}
QComboBox QAbstractItemView{background:#13293b;selection-background-color:#386069;}
QCheckBox{spacing:7px;}
"""

TIPS_PAUSED='已暂停 · 时间以现实速度流逝，生灵继续生活    ·    输入新法则后预览，可连续修改或应用并继续    ·    在「纪事」中回退'
TIPS_RUNNING='左键环视    右键平移    滚轮缩放    双击聚焦    WASD 移动    R 归中    空格暂停    Tab 隐藏'

class Overlay(QWidget):
    """Name tags over the world view: painted from the view's projected rows."""

    def __init__(self,parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents,True)
        self.setAttribute(Qt.WA_NoSystemBackground,True)

    def paintEvent(self,event):
        view=self.parent().view
        if not view.tags:
            return
        painter=QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        font=QFont(self.font())
        font.setPointSize(max(9,self.font().pointSize()))
        painter.setFont(font)
        metrics=painter.fontMetrics()
        view.tag_boxes=[]
        for (text,x,y,hot),(_,_,kind,index) in zip(view.tags,view.tag_pick):
            wide=metrics.horizontalAdvance(text)+20
            high=metrics.height()+7
            box=QRectF(x-wide/2,y-high-14,wide,high)
            view.tag_boxes.append((box,(kind,index)))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(12,30,44,208) if hot else QColor(12,30,44,158))
            painter.drawRoundedRect(box,6,6)
            if hot:
                painter.setPen(QPen(QColor(255,218,147),1.2))
                painter.setBrush(Qt.NoBrush)
                painter.drawRoundedRect(box,6,6)
            painter.setPen(QColor(255,226,175) if hot else QColor(216,232,241))
            painter.drawText(box,Qt.AlignCenter,text)
        painter.end()


class Window(QWidget):
    def __init__(self,game,prefs=None,finished=None):
        super().__init__()
        self.prefs=prefs or PREFERENCES
        self.finished=finished
        self.to_menu=False
        self.game=game
        self.setWindowTitle('一隅万象   ·   星海纪')
        screen=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1320,screen.width()),min(810,screen.height()))
        self.view=View(game)
        self.view.setParent(self)
        self.overlay=Overlay(self)
        self.labels_on=self.prefs['labels']
        self.hidden_ui=False
        self.modal=False
        self.note_until=0
        self.seen_events=len(game.world.events)
        self.image=''
        self.logo=QLabel('✧   一 隅 万 象',self)
        self.logo.setObjectName('title')
        self.clock,bar=panel(self,6,True)
        self.date=label(bar,'','gold')
        self.date.setFixedWidth(155)
        self.date.setAlignment(Qt.AlignCenter)
        self.hold=button(bar,'暂停',self.pause)
        self.speeds=[]
        for speed in (1,5,20):
            b=button(bar,str(speed)+'×',lambda x=speed:self.speed(x))
            b.setCheckable(True)
            self.speeds.append(b)
        self.tools,bar=panel(self,6,True)
        button(bar,'模型',self.models)
        button(bar,'纪事',self.history)
        self.names=button(bar,'名称',self.toggle_names)
        self.names.setCheckable(True)
        self.names.setChecked(self.labels_on)
        self.names.setToolTip('开关名称和动作。单击生灵、造物或名称查看详情，Esc 取消。')
        self.menu_button=button(bar,'主菜单',self.back)
        self.menu_button.setToolTip('保存当前进度并返回主菜单')
        self.left,l=panel(self,18)
        self.era=label(l,'','title')
        self.mode=label(l,'','data')
        self.interval=label(l,'','quiet')
        self.hour=button(l,'推进一小时',self.travel_hour)
        self.hour.setToolTip('暂停世界并推进所有在途队伍一小时。点击继续，恢复自动演化。')
        self.hour.hide()
        l.addSpacing(8)
        l.setSpacing(9)
        self.stats=[]
        for name in ('方圆','土壤水分','植被覆盖','人口','知识','能量'):
            r=row(l)
            r.setSpacing(9)
            title=label(r,name,'quiet')
            r.addStretch()
            self.stats.append((title,label(r,'','gold')))
        r=row(l)
        r.setSpacing(9)
        title=label(r,'物种','quiet')
        r.addStretch()
        self.species=label(r,'','gold')
        self.species.setToolTip('在世的动物物种与植物物种，详见「纪事 → 生灵」')
        self.climate=label(l,'','quiet',True)
        self.climate.setContentsMargins(2,10,2,0)
        l.addSpacing(12)
        r=row(l)
        button(r,'编辑法则',self.laws)
        button(r,'演化依据',self.explain)
        self.right,l=panel(self,16)
        self.caption=label(l,'星海纪事','gold')
        l.setSpacing(10)
        self.atlas=Atlas(self.view)
        l.addWidget(self.atlas,0,Qt.AlignCenter)
        self.atlas.hide()
        l.addSpacing(2)
        self.latest=label(l,'','',True)
        l.addSpacing(4)
        self.status=label(l,'','data',True)
        self.point=label(l,'','quiet',True)
        r=row(l)
        self.civil_button=button(r,'文明',lambda:community_ui.show(self))
        self.civil_button.setToolTip('查看居民、资源收支、制度、贸易和治理方针')
        self.objects=button(r,'我的造物',self.collection)
        self.use_object=button(l,'使用',self.use_creation,True)
        self.dock,l=panel(self,11)
        r=row(l)
        label(r,'成长方向  ','gold')
        self.paths=[]
        for key in FOCUS:
            b=button(r,key,lambda k=key:self.choose(k))
            b.setCheckable(True)
            self.paths.append(b)
        self.custom=button(r,'自定义',self.customize)
        button(r,'物理',lambda:genesis.physics(self)).setToolTip('新建、修改或查看物理量的空间分布')
        self.custom.setToolTip('写下愿景，让模型按本世界的法则设计演化过程，也可手动设计')
        r.addStretch()
        button(r,'生灵',lambda:self.history('生灵'))
        button(r,'指南',self.guidebook)
        r=row(l)
        label(r,'模型介入  ','gold')
        button(r,'造景',self.landscape).setToolTip('由模型设计独特地貌方案')
        button(r,'推演',lambda:self.ask('plan')).setToolTip('有具体愿景时推演实际效果，留空时建议成长方向')
        self.debate=button(r,'议事',self.meeting)
        self.debate.setToolTip('定居后拉近地图，为附近聚落制定计划。也可请本机千问评议。')
        self.sky_button=button(r,'观星',self.astronomy)
        self.dao_button=button(r,'仙道',self.heaven)
        self.walk=button(r,'入境 F',self.explore)
        self.thunder=button(r,'雷声 开' if self.prefs['thunder'] else '雷声 关',self.toggle_thunder)
        button(r,'写纪事',lambda:self.ask('story')).setToolTip('让模型为这段历史补写一篇纪事')
        r.addStretch()
        r=row(l)
        label(r,'演进方向  ','gold')
        self.wish=add(r,QLineEdit(),1)
        self.wish.setAccessibleName('输入世界演进方向')
        self.wish.setAttribute(Qt.WA_InputMethodEnabled,True)
        self.wish.setMaxLength(500)
        self.wish.setPlaceholderText('直接描述，或用「异兽：」「曲面：」「新物理：」开头')
        self.wish.setToolTip('回车让模型推演完整原话，可包含多段变化。点「参数」手动调整单项。')
        self.wish.returnPressed.connect(self.parse)
        self.attach=button(r,'配图',self.picture)
        button(r,'参数',self.parameters)
        button(r,'进度',self.wish_progress)
        button(r,'预览演进',self.parse,True)
        self.tips=label(l,'','quiet')
        self.tips.setAlignment(Qt.AlignCenter)
        self.tips.setContentsMargins(48,0,48,0)
        self.message=QLabel(self)
        self.message.setTextFormat(Qt.PlainText)
        self.message.setStyleSheet('background:#112d3e;color:#ffe2af;border:1px solid #7b7862;border-radius:9px;padding:9px;')
        self.message.setAlignment(Qt.AlignCenter)
        self.message.setWordWrap(True)
        self.message.hide()
        self.speed(self.prefs['speed'])
        self.view.setFocus()
        self.view.installEventFilter(self)
        self.previous=time.monotonic()
        self.lastsave=self.previous
        self.lastui=0
        self.timer=QTimer(self)
        self.timer.timeout.connect(self.frame)
        self.timer.start(1000//self.prefs['fps'])
        # Provisional sizes carry the first refresh; measure() replaces them.
        self.tools_width,self.left_height,self.dock_size=258,394,QSize(812,166)
        self.refresh()
        self.measure()

    def back(self):
        self.to_menu=True
        self.close()

    def toggle_thunder(self):
        if self.view.ready:
            storm=self.view.storm
            storm.sound=not storm.sound
            self.thunder.setText('雷声 开' if storm.sound else '雷声 关')
            self.view.setFocus()

    def explore(self):
        self.view.toggle_walk()
        self.view.setFocus()
        self.refresh()
        if self.view.walking:self.toast('已进入地表 · 左键环视，WASD 行走，滚轮升降，Tab 隐藏界面，F 返回')

    def eventFilter(self,obj,event):
        if obj is self.view and event.type()==event.Type.KeyPress:
            if event.key() in (Qt.Key_Return,Qt.Key_Enter) and not self.hidden_ui:
                self.wish.setFocus()
                return True
            if event.key() in (Qt.Key_Tab,Qt.Key_H):
                self.hidden_ui=not self.hidden_ui
                for panel_ in (self.logo,self.left,self.right,self.clock,self.tools,self.dock):
                    panel_.setVisible(not self.hidden_ui)
                return True
            if event.key()==Qt.Key_F:
                if not event.isAutoRepeat():self.explore()
                return True
            if event.key()==Qt.Key_R:
                self.view.reset()
                return True
            if event.key()==Qt.Key_Space and not event.isAutoRepeat():
                self.pause()
                return True
            if event.key()==Qt.Key_Escape:
                self.view.selected=None
                return True
        return super().eventFilter(obj,event)

    def measure(self):
        """Size each panel by what it holds. A panel smaller than its layout's
        minimum has its text cut and its buttons crushed, so the dock is as
        wide as the longer of its two hints and as tall as three full rows."""
        for obj in (self.dock,self.left,self.tools):
            obj.ensurePolished()
        layout=self.dock.layout()
        wide=0
        for text in (TIPS_PAUSED,TIPS_RUNNING):
            self.tips.setText(text)
            need=layout.minimumSize()
            wide=max(wide,need.width())
        self.dock_size=QSize(wide+4,need.height())
        self.left_height=max(self.left.heightForWidth(204),self.left.layout().minimumSize().height())
        self.tools_width=self.tools.layout().minimumSize().width()
        self.setMinimumSize(960,84+max(self.left_height,390)+12+self.dock_size.height()+18)

    def resizeEvent(self,event):
        w,h=self.width(),self.height()
        self.view.setGeometry(self.rect())
        self.overlay.setGeometry(self.view.geometry())
        self.logo.setGeometry(26,20,200,46)
        self.clock.setGeometry(min((w-411)//2,w-self.tools_width-443),18,411,52)
        self.tools.setGeometry(w-self.tools_width-20,18,self.tools_width,52)
        bottom=h-self.dock_size.height()-18
        height=390 if self.game.world.creations else 366
        for panel_,width,tall in ((self.left,204,self.left_height),(self.right,206,height)):
            # Side panels float centred, but never reach the dock.
            panel_.setGeometry(20 if panel_ is self.left else w-width-20,
                               max(84,min((h-tall)//2-20,bottom-12-tall)),width,tall)
        self.dock.setGeometry((w-self.dock_size.width())//2,bottom,self.dock_size.width(),self.dock_size.height())
        self.place_message()

    def place_message(self):
        """The notice is as tall as its text and clears both side panels."""
        wide=max(360,min(560,self.width()-476))
        margin=self.message.contentsMargins()
        side=margin.left()+margin.right()
        text=self.message.heightForWidth(wide-side)+margin.top()+margin.bottom()
        self.message.setGeometry((self.width()-wide)//2,82,wide,max(70,text))

    def toast(self,text):
        self.message.setText(text)
        self.place_message()
        self.message.show()
        self.note_until=time.monotonic()+4

    def toggle_names(self):
        self.labels_on=not getattr(self,'labels_on',True)
        self.names.setChecked(self.labels_on)
        self.view.update()

    def travel_hour(self):
        self.game.travel_hour(manual=True)
        self.view.move(0.)
        self.refresh()
        self.view.setFocus()

    def pause(self):
        self.game.paused=not self.game.paused
        self.refresh()
        self.autosave()
        self.view.setFocus()

    def apply_buttons(self,r,box,title,apply):
        button(r,'取消',box.reject)
        if not self.game.paused:
            button(r,title,apply,True)
            return
        def resume():
            apply()
            if box.result()==QDialog.Accepted:
                self.game.paused=False
                self.previous=time.monotonic()
        button(r,'应用并暂停',apply)
        button(r,'应用并继续',resume,True)

    def speed(self,x):
        self.game.speed=x
        for b,s in zip(self.speeds,(1,5,20)):
            b.setChecked(s==x)
        self.view.setFocus()

    def choose(self,key):
        self.game.direct(key)
        self.game.auto=False
        self.autosave()
        self.refresh()
        self.view.setFocus()

    def run_dialog(self,box):
        self.modal=True
        try:
            return box.exec()
        finally:
            self.modal=False
            self.view.setFocus()
            box.deleteLater()

    def guidebook(self):
        path=game_folder()/'用户指南.pdf'
        if path.is_file() and QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            return
        box,l=dialog(self,'游玩指南',650)
        guide=add(l,QTextBrowser())
        guide.setMinimumHeight(400)
        guide.setMarkdown((game_folder()/'README.md').read_text('utf8') if (game_folder()/'README.md').is_file() else '从「纪事」查看演化事件与回退节点。')
        button(l,'返回',box.accept)
        self.run_dialog(box)

    def customize(self):
        self.request_creation(self.wish.text().strip())

    def manage_command(self,text):
        command=creation.management(text)
        if not command:return False
        action,name,value=command
        objects=self.game.world.creations
        index=next((i for i,o in enumerate(objects) if o['plan']['name']==name),None)
        if index is None and action=='edit':
            # Permit a trailing edit description, but never guess deletion targets.
            candidates=[i for i,o in enumerate(objects) if name.startswith(o['plan']['name'])]
            if len(candidates)==1:index=candidates[0]
        if index is None and action=='edit' and re.search('法则|降雨|气温|重力|灵气|地形|地势|拓土|繁育|求知|成长方向|均衡',name):
            return False
        if index is None:
            if objects:
                self.collection('请从下方选择要操作的造物。' if not name else '未找到同名造物「'+name[:36]+'」，请从下方选择。')
            else:
                self.toast('当前世界还没有自定义造物。')
        elif action=='delete':
            self.delete_creation(index,text)
        else:
            plan=objects[index]['plan'].copy()
            if action=='rename':plan['name']=value
            if action=='move':
                region=creation.specified(value).get('region')
                if region:
                    plan.pop('xy',None)
                    plan['region']=region
            self.edit_creation(index,text,plan)
        return True

    def request_creation(self,text):
        if self.manage_command(text):return
        box,l=dialog(self,'愿景演化',600)
        label(l,'写下你希望发生的变化。世界会在条件成熟时逐步实现。','data',True)
        edit=add(l,QLineEdit(text))
        edit.setMaxLength(500)
        edit.setPlaceholderText('例如  西方升起紫晶塔，每步积累星辉，触摸时增加知识')
        inputs=('愿景、配图' if self.image else '愿景')+'、法则、世界摘要和区域采样'
        label(l,'将把'+inputs+'发送到 '+self.game.config['url']+'。模型生成的阶段和效果通过校验后自动加入世界，可在「我的造物」查看，也可从纪事回退。','quiet',True)
        r=row(l)
        button(r,'取消',box.reject)
        button(r,'手动设计',lambda:box.done(2))
        button(r,'导入 OBJ',lambda:box.done(3)).setToolTip('仅读取本机网格，使用 Blender 默认 Y 向上导出')
        go=button(r,'交给世界演化',box.accept,True)
        def update(s):
            go.setEnabled(bool(s.strip()))
            go.setText('管理造物' if creation.management(s) else '交给世界演化')
        edit.textChanged.connect(update)
        update(text)
        edit.returnPressed.connect(go.click)
        result=self.run_dialog(box)
        text=edit.text().strip()
        self.wish.setText(text)
        if result==3:
            import objmesh
            self.modal=True
            try:
                path,_=QFileDialog.getOpenFileName(self,'导入 Blender 网格','','Wavefront OBJ (*.obj)')
            finally:self.modal=False
            if not path:return
            try:part=objmesh.read(path)
            except (ValueError,OSError,OverflowError) as e:return self.toast('网格读取失败 · '+str(e)[:90])
            plan=dict(name=Path(path).stem[:24],parts=[part],region=scenery.region_of(text) or '中部',scale=50,steps=24,action='',destination='',rules=[])
            return self.creation_preview(text,plan,'已在本机读取网格。可调整位置、大小、颜色、成形时间与交互。材质和贴图不导入。')
        if result and self.manage_command(text):return
        if result==2:
            return self.creation_preview(text,creation.specified(text),'手动组合形态和规则。属性可以输入你自己的名字。')
        if not result:return
        try:
            self.game.ask('vision',text,self.image)
            self.creation_text=text
            self.toast('正在根据本世界的法则和环境推演愿景…')
        except ValueError as e:
            self.toast(str(e))

    def edit_creation(self,index,command='',plan=None):
        o=self.game.world.creations[index]
        self.creation_preview(command,plan or o['plan'],
            '修改原造物，保留生长进度和累计属性。保存前自动建立回退节点。',index)

    def delete_creation(self,index,command=''):
        o=self.game.world.creations[index]
        name=o['plan']['name']
        box,l=dialog(self,'删除造物',480)
        label(l,'确定删除「'+name+'」吗？','gold',True)
        label(l,'造物将从地图消失，相关交互和规则停止生效。已经产生的世界变化与纪事保留。','',True)
        label(l,'删除前会自动保存节点，可在「纪事 → 回退节点」恢复当时的整个世界。','quiet',True)
        error=label(l,'','gold',True)
        def remove():
            try:
                self.game.change_creation(index)
            except ValueError as exc:
                error.setText(str(exc))
                return
            focused=self.view.landmark
            self.view.selected=None
            if focused==index:
                self.view.landmark=None
                self.view.arrived=False
            elif focused is not None and focused>index:
                self.view.landmark-=1
            box.accept()
        r=row(l)
        button(r,'取消',box.reject)
        button(r,'确认删除',remove).setStyleSheet('background:#9c403c;color:white')
        if self.run_dialog(box):
            if command and self.wish.text().strip()==command:self.wish.clear()
            self.seen_events=len(self.game.world.events)
            self.refresh()
            self.view.update()
            if self.save():
                self.toast('已删除「'+name+'」 · 可从纪事回退')

    def creation_preview(self,text,plan,reason,index=None):
        editing=index is not None
        box,l=dialog(self,'修改造物' if editing else '自定义造物',860)
        if editing:
            label(l,'正在修改  ·  '+self.game.world.creations[index]['plan']['name']+('    '+text[:80] if text else ''),'gold',True)
        else:
            label(l,('愿景  ·  '+text[:110]) if text else '自由设计','gold',True)
        label(l,reason,'quiet',True)
        editor=add(l,designer.Editor(plan))
        hint=label(l,'','data',True)
        def describe():
            action=editor.action.text().strip()
            dest=editor.dest.text().strip()
            effects=[creation.describe(r) for r in editor.rules.values()]
            if dest:
                effects.insert(0,(action or '通行')+' → '+dest+' · 开放双向通行')
            hint.setText(('将执行  ·  '+'    /    '.join(effects))[:150] if effects else '仅生成形态。可以在「触发与效果」添加实际作用。')
        editor.rules.changed.connect(describe)
        for f in (editor.dest,editor.action):
            f.textChanged.connect(describe)
        editor.tabs.currentChanged.connect(describe)
        describe()
        error=label(l,'','gold',True)
        def apply():
            try:
                if editing:
                    self.game.change_creation(index,editor.value())
                else:
                    self.game.create(editor.value(),text)
            except ValueError as exc:
                error.setText(str(exc))
                return
            self.view.visit(index if editing else len(self.game.world.creations)-1)
            box.accept()
        r=row(l)
        if editing:
            button(r,'删除造物',lambda:box.done(2)).setStyleSheet('color:#ffa69a')
        r.addStretch()
        if editing:
            button(r,'取消',box.reject)
            button(r,'保存修改',apply,True)
        else:
            self.apply_buttons(r,box,'创造',apply)
        result=self.run_dialog(box)
        if editing and result==2:
            return self.delete_creation(index,text)
        if result:
            if self.wish.text().strip()==text:self.wish.clear()
            self.seen_events=len(self.game.world.events)
            self.refresh()
            self.view.update()
            if self.save():
                self.toast('已保存修改 · 可从纪事回退' if editing else '已定位造物 · '+('点击「继续」开始生长' if self.game.paused else '右侧查看进度和交互'))

    def collection(self,notice=''):
        w=self.game.world
        box,l=dialog(self,'我的造物',650)
        if notice:label(l,notice,'gold',True)
        browser=add(l,QTextBrowser())
        browser.setMinimumHeight(284)
        browser.setOpenLinks(False)
        cards=[]
        for i in reversed(range(len(w.creations))):
            o=w.creations[i]
            p=o['plan']
            effects=[creation.describe(r) for r in p['rules']]
            if p['destination']:
                effects.insert(0,p['action']+' → '+p['destination']+f' · 居民往来 {o["trips"]} 次')
            effects.extend(f'{k} {v}' for k,v in o['values'].items())
            info=' · '.join(effects)
            location=str(o['xy']) if 'xy' in p else p['region']
            path=''.join('<br>'+escape(line) for line in vision.outline(p))
            cards.append(f'<p style="line-height:150%"><b style="color:#8fe0d0">{escape(p["name"])}</b>'
                f'　{location}　{escape(vision.status(w,o))} &nbsp;&nbsp; '
                f'<a style="color:#ffda93" href="visit:{i}">前往</a> &nbsp;&nbsp; '
                f'<a style="color:#ffda93" href="edit:{i}">修改</a> &nbsp;&nbsp; '
                f'<a style="color:#ffda93" href="copy:{i}">复制设计</a> &nbsp;&nbsp; '
                f'<a style="color:#ffa69a" href="delete:{i}">删除</a>'
                f'<br>初始愿景 · {escape(o["text"] or "手动设计")}{path}<br>{escape(info)}</p>')
        browser.setHtml(''.join(cards))
        def select(url):
            if not url.path().isdigit():return
            i=int(url.path())
            if not 0<=i<len(w.creations):return
            if url.scheme()=='visit':
                self.view.visit(i)
                box.accept()
            elif url.scheme()=='copy':
                box.done(10+i)
            elif url.scheme()=='edit':
                box.done(50+i)
            elif url.scheme()=='delete':
                box.done(90+i)
        browser.anchorClicked.connect(select)
        button(l,'关闭',box.reject)
        result=self.run_dialog(box)
        if result>=90:
            self.delete_creation(result-90)
        elif result>=50:
            self.edit_creation(result-50)
        elif result>=10:
            o=w.creations[result-10]
            self.creation_preview(o['text'],o['plan'],'复制后可修改名称、地点、形态与规则。原造物将保留。')
        self.refresh()

    def use_creation(self):
        i=self.view.landmark
        if i is None:return
        o=self.game.world.creations[i]
        self.game.interact(i,self.view.arrived)
        if o['plan']['destination']:
            self.view.visit(i,not self.view.arrived)
        self.view.tick=-1
        self.refresh()
        self.autosave()
        self.toast(o['plan']['name']+' · '+('抵达'+o['plan']['destination'] if self.view.arrived else '返回地面' if o['plan']['destination'] else o['plan']['action']+'已触发'))

    def direction_preview(self,scores):
        w=self.game.world
        text=self.wish.text().strip()
        box,l=dialog(self,'成长强度',540)
        label(l,'这里调整演进速度。要创造事物和交互，请点「自定义」。','data')
        goal=add(l,QLineEdit(text or w.goal))
        goal.setMaxLength(500)
        goal.setPlaceholderText('如 拓土 60%，繁育 80%，或优先发展文明')
        fields=[]
        examples=('加快疆域扩张和地质期的隆起','适生条件满足后，促进植被生长','形成定居聚落后，加快知识积累')
        for key,value,desc in zip(intent.DRIVES,scores if scores is not None else w.strengths(),examples):
            r=row(l)
            label(r,key,'gold')
            q=add(r,QSpinBox())
            q.setRange(0,100)
            q.setSuffix(' %')
            q.setValue(value)
            q.setFixedWidth(104)
            fields.append(q)
            label(r,desc,'quiet')
            r.addStretch()
        hint=label(l,'','gold',True)
        label(l,'三项独立生效，0% 表示维持自然速度。应用后关闭本次模型自主引导。','quiet',True)
        r=row(l)
        def submit():
            self.game.guide(goal.text(),[q.value() for q in fields])
            box.accept()
        custom=button(r,'自定义造物',lambda:box.done(2))
        self.apply_buttons(r,box,'应用方向',submit)
        def update(values,invalid=''):
            custom.setVisible(values is None)
            for q in fields:
                q.blockSignals(True)
            if values is not None:
                for q,v in zip(fields,values):
                    q.setValue(v)
            for q in fields:
                q.blockSignals(False)
            hint.setText(invalid or ('将按以下强度演进  ·  '+intent.strength_text(values)
                         if values is not None else '点击「自定义造物」保留原文，设计形态和交互。'))
            for b in box.findChildren(QPushButton):
                if b.text().startswith('应用'):
                    b.setEnabled(values is not None)
        def recognize():
            try:
                update(None if self.is_creation(goal.text()) else intent.direction(goal.text()) if goal.text().strip() else w.strengths())
            except (ValueError,OverflowError) as e:
                update(None,str(e))
        goal.textChanged.connect(recognize)
        for q in fields:
            q.valueChanged.connect(lambda:update([f.value() for f in fields]))
        update(scores if text else w.strengths())
        result=self.run_dialog(box)
        if result==2:
            self.wish.setText(goal.text())
            return self.customize()
        if result:
            self.wish.clear()
            self.save()
            self.refresh()
            self.toast('成长方向已更新 · '+intent.strength_text(w.strengths()))
        else:
            self.wish.setFocus()

    def parse(self):
        text=self.wish.text().strip()
        command=creation.management(text)
        if command and (command[0]!='edit' or any(command[1].startswith(o['plan']['name']) for o in self.game.world.creations)):
            if self.manage_command(text):return
        if not text:
            self.wish.setFocus()
            return self.toast('写下希望发生的变化，可在一句话中描述多个阶段。')
        g=self.game
        if wishes.active(g.world):return self.wish_progress()
        if g.busy:return self.toast('正在推演，可点「进度」查看。')
        if g.config['url'].rstrip('/') not in (advisor.LOCAL,advisor.DIRECT):
            box,l=dialog(self,'发送愿望到已配置的模型',530)
            label(l,g.config['url'],'data',True)
            label(l,'将发送原话、世界摘要、区域与群体信息'+('和所选图片' if self.image else '')+'。新业和制度细节仅可在本机推演。','quiet',True)
            r=row(l)
            button(r,'取消',box.reject)
            button(r,'发送并预览',box.accept,True)
            if not self.run_dialog(box):return
        try:
            g.ask('wish',text,self.image)
            self.wish_image=self.image
            self.refresh()
            self.toast('世界已暂停 · 正在推演完整愿望，点「进度」查看。')
        except ValueError as e:self.toast(str(e))

    def wish_progress(self):
        g=self.game
        if g.busy and g.busy[0]=='wish':
            box,l=dialog(self,'正在推演',480)
            label(l,g.wish_status,'data')
            label(l,'放弃后会忽略本次回复。原文保留在输入框中。','quiet',True)
            r=row(l)
            button(r,'放弃本次',box.accept)
            button(r,'返回',box.reject,True)
            if self.run_dialog(box):g.busy=None
        elif g.world.wish_path:self.wish_review(g.world.wish_path,False)
        else:self.toast('暂无演进记录。输入完整愿望，按回车预览。')

    def wish_review(self,path,preview=True):
        g=self.game
        actions=path['actions']
        idx=path['index']
        box,l=dialog(self,'演进预览' if preview else '愿景进度',690)
        box.resize(730,510)
        state='按顺序推进 · 前一段落实后再开始下一段' if preview else path['note']
        if preview:state+='　·　'+getattr(g,'wish_model',g.config['model'])
        label(l,state,'data',True)
        line=row(l)
        body=add(line,QTextBrowser(),1)
        if preview:
            first=next((a['plan'] for a in actions if a['kind']=='地貌'),None)
            if first:
                col=QVBoxLayout()
                line.addLayout(col)
                h=g.world.height
                for title,z in [('当前地貌',h),('首处地貌预测',h+scenery.elevation(g.world,first))]:
                    label(col,title+' · 上北下南','quiet').setAlignment(Qt.AlignCenter)
                    label(col).setPixmap(self.terrain_picture(z,145))
                box.resize(800,570)
        if preview:
            if first and any(map(genesis.editable,actions)):box.resize(990,570)
            genesis.preview(self.view,line,actions)
        body.setMinimumHeight(190)
        body.setOpenLinks(False)
        html=['<p style="color:#c5d7df">'+escape(path['text'])+'</p>']
        for i,a in enumerate(actions):
            tag=a['kind'] if preview else '已落实' if i<idx else '已停止' if path['stopped'] else '进行中' if i==idx else '待开始'
            html.append(f'<p style="color:#ffda9b"><b>{i+1:02}　{tag}　{escape(a["text"])}</b></p>')
            html.append('<p style="line-height:135%">'+'<br>'.join(escape(line) for line in wishes.describe(a))+'</p>')
        body.setHtml(''.join(html))
        note=label(l,'请核对每段实际效果。条件不足会等待，应用前会保留回退节点。' if preview else
                   '停止只取消后续推进。已开始的地貌、造物、制度等仍会自然演化，完整撤回请用纪事回退。','quiet',True)
        r=row(l)
        if preview:
            button(r,'修改原话',lambda:box.done(2))
            if any(map(genesis.editable,actions)):button(r,'调整细节',lambda:box.done(3))
            r.addStretch()
            def accept():
                try:g.accept_wish(path)
                except ValueError as e:return note.setText(str(e))
                self.wish.clear()
                self.clear_picture()
                box.accept()
            self.apply_buttons(r,box,'应用愿景',accept)
        else:
            if wishes.active(g.world):
                def stop():
                    g.stop_wish()
                    box.accept()
                button(r,'停止后续步骤',stop)
            button(r,'取回原话',lambda:box.done(2))
            r.addStretch()
            if path['xy'] is not None:
                def locate():
                    v=self.view
                    v.leave_walk()
                    v.tracked=v.landmark=v.shrine=v.selected=None
                    x,y=path['xy']
                    last=actions[min(len(actions)-1,idx)]
                    if last['kind']=='造物':
                        for j,o in enumerate(g.world.creations):
                            if o['plan']['name']==last['plan']['name']:
                                v.visit(j)
                                return box.reject()
                    if last['kind']=='生灵':
                        for j,s in enumerate(g.world.wildlife):
                            if s['count'] and last['plan']['name'] in (s.get('name'),s.get('leader')):
                                v.tracked=j
                                v.desired=.042
                                return box.reject()
                    v.destination[:2]=x/UNIT,y/UNIT
                    v.desired=.22
                    v.pitch=.84
                    box.reject()
                button(r,'查看现场',locate)
            button(r,'关闭',box.reject,True)
        result=self.run_dialog(box)
        if result==3:
            genesis.tune(self,path)
            return QTimer.singleShot(0,lambda:self.wish_review(path))
        if result==2:
            self.wish.setText(path['text'])
            self.wish.setFocus()
        if result==1:
            self.autosave()
            self.refresh()
            self.toast(('已加入世界 · '+('继续游戏后开始演进' if g.paused else '可在「进度」查看现场')) if preview else '后续步骤已停止')

    def parameters(self):
        text=self.wish.text().strip()
        if self.manage_command(text):return
        if not text:
            return self.direction_preview(self.game.world.strengths())
        try:
            scores=intent.direction(text)
        except (ValueError,OverflowError) as e:
            self.toast(str(e))
            self.wish.setFocus()
            return
        if scores is not None and re.search('降雨|气温|重力|灵气|魔力|仙侠|玄幻|冰原|沙漠|雨林|地势|地形|下沉|沉积|隆起|一群|一只',text):
            self.wish.setFocus()
            return self.toast('请把成长方向与法则、地形或生灵分开输入，以便分别确认。')
        if scores is not None:
            return self.direction_preview(scores)
        terrain=landform.parse(text)
        if terrain:
            return self.relief(*terrain)
        plan=intent.parse(text)
        shape=intent.terrain(text)
        explicit=bool(re.search('地形|地势|山势|起伏',text))
        if shape is not None and explicit:
            return self.recast(shape)
        if plan:
            return self.transform(plan)
        if shape is not None:
            return self.recast(shape)
        try:
            laws=interpret(text,self.game.world.laws)
            if laws==self.game.world.laws and not re.search('默认|自然法则|现实|灵气|仙侠|魔法|魔力|玄幻|科技|重力|气温|降雨|温度|雨量|强度|多雨|干旱|严寒|酷暑',text):
                return self.direction_preview(self.game.world.strengths())
            self.laws(laws)
        except (ValueError,OverflowError) as e:
            self.toast(str(e))

    @staticmethod
    def is_creation(text):
        return bool(re.search('通道|通往|通向|触摸|点击|每当|每步|每次|抵达|往返|传送|神树|古树|巨树|大树|高塔|神塔|晶塔|楼阁|石碑|神殿|宫殿|浮空|悬空|祭坛|自定义',text))

    def landscape(self):
        if self.manage_command(self.wish.text().strip()):return
        if self.is_creation(self.wish.text()):
            return self.customize()
        if self.game.world.scenery:
            return self.toast('本次造景尚未完成，请等待演化结束或回退。')
        box,l=dialog(self,'模型造景',550)
        label(l,'描述你想看到的地貌、位置和规模。','data')
        edit=add(l,QLineEdit(self.wish.text().strip()))
        edit.setMaxLength(500)
        edit.setPlaceholderText('例如 在南方生成一片群岛，大小不一，之间有宽阔海峡')
        label(l,'模型会组合多层地形。你可以先看俯瞰预览，再决定是否应用。','',True)
        label(l,'将向 '+self.game.config['url']+' 发送文字、法则、世界摘要和区域采样。请求期间世界暂停。','quiet',True)
        r=row(l)
        button(r,'取消',box.reject)
        submit=button(r,'生成预览',box.accept,True)
        submit.setEnabled(bool(edit.text().strip()))
        edit.textChanged.connect(lambda text:submit.setEnabled(bool(text.strip())))
        edit.returnPressed.connect(submit.click)
        if self.run_dialog(box):
            self.wish.setText(edit.text().strip())
            try:
                self.game.ask('scenery',self.wish.text())
                self.scene_request=self.wish.text()
                self.game.paused=True
                self.refresh()
                self.toast('正在推演地貌 · 世界已暂停，等待预览')
            except ValueError as e:
                self.toast(str(e))

    def terrain_picture(self,h,size):
        w=self.game.world
        z=h[::-1]-w.sea
        colors=np.array([[11,45,81],[39,143,173],[141,203,205],[218,200,143],[82,133,88],[83,92,69],[177,159,125],[235,235,225]])
        levels=[-.17,-.03,-.001,0,.025,.09,.17,.34]
        rgb=np.stack([np.interp(z,levels,c) for c in colors.T],axis=-1).astype('uint8')
        img=QImage(rgb.data,w.size,w.size,3*w.size,QImage.Format_RGB888)
        if w._void is not None:rgb[w._void[::-1]]=(9,23,35)
        return QPixmap.fromImage(img).scaled(size,size,Qt.KeepAspectRatio,Qt.SmoothTransformation)

    def landscape_preview(self,plan,reason):
        w=self.game.world
        region=scenery.region_of(self.scene_request)
        if region:
            plan['region']=region
        delta=scenery.elevation(w,plan)
        box,l=dialog(self,'景观预览 · '+plan['name'],590)
        label(l,plan['region']+'    /    '+str(len(plan['layers']))+' 层地貌    /    预计 24 步成形','data')
        r=row(l)
        for title,h in (('当前地貌',w.height),('演化目标',w.height+delta)):
            col=QVBoxLayout()
            r.addLayout(col)
            label(col,title+'   ·   上北下南','quiet').setAlignment(Qt.AlignCenter)
            pic=label(col)
            pic.setAlignment(Qt.AlignCenter)
            pic.setPixmap(self.terrain_picture(h,238))
        label(l,reason,'',True)
        label(l,'按当前海平面预览。海岸和聚落会随演化改变。完成后可从纪事前往原址。','quiet',True)
        def submit():
            self.game.sculpt(plan,delta)
            box.accept()
        self.apply_buttons(row(l),box,'开始造景',submit)
        if self.run_dialog(box):
            if self.wish.text()==self.scene_request:
                self.wish.clear()
            self.save()
            self.refresh()
        else:
            self.wish.setFocus()

    def relief(self,region,action,rule):
        box,l=dialog(self,'地形法则' if rule else '地势渐变')
        label(l,region+' · '+action,'gold')
        if action=='解除':
            detail='停止这个区域的法则和渐变，保留已经形成的山川。'
        elif rule:
            detail='每步持续生效，替换同区域法则和渐变。输入「解除'+region+'地形法则」停止。'
        else:
            detail='接下来 24 步逐渐改变高程，替换同区域渐变。已有法则继续生效。'
        label(l,detail+' 本次只应用上方列出的地势变化。','quiet',True)
        def apply():
            self.game.relief(region,action,rule)
            box.accept()
        self.apply_buttons(row(l),box,'确认应用',apply)
        if self.run_dialog(box):
            self.wish.clear()
            self.save()
            self.refresh()
            self.toast(self.game.world.log[0][1])

    def recast(self,value):
        if abs(value-self.game.world.terrain)<1e-6:
            return self.toast('当前地势已是这个倾向')
        box,l=dialog(self,'改造地势')
        name='平原' if value<.6 else '丘陵' if value<.95 else '崇山峻岭' if value>1.25 else '自然起伏'
        label(l,f'地势倾向   {name} · 起伏 {round(value*100)}%','gold')
        label(l,'山川会在十二步内逐渐改换起伏，海陆格局与生态保持连续。','quiet',True)
        r=row(l)
        def apply():
            try:
                self.game.shape_terrain(value)
            except ValueError as e:
                return self.toast(str(e))
            box.accept()
        self.apply_buttons(r,box,'改变地势',apply)
        if self.run_dialog(box):
            self.wish.clear()
            self.save()
            self.refresh()
            self.toast('地势已改变 · '+name)

    def transform(self,plan):
        box,l=dialog(self,'改造世界')
        region=plan['region']
        label(l,f'将对「{region}」施以如下改变：','gold')
        if plan['biome']!='保持':
            label(l,f'气候    {region} · {plan["biome"]}','',True)
        if plan['density']!='保持':
            label(l,f'定居    {region} · {plan["density"]}','',True)
        if plan['kind']!='无':
            label(l,f'生灵    {plan["kind"]} · {fauna.appearance(plan)} · {plan["habitat"]}','data')
            r=row(l)
            label(r,'名称','quiet')
            name=add(r,QLineEdit(plan['name']),1)
            name.setMaxLength(16)
            label(r,'数量','quiet')
            count=add(r,QSpinBox())
            count.setRange(1,9999 if plan['kind']=='种群' else 1)
            count.setValue(plan['count'])
            count.setEnabled(plan['kind']=='种群')
            # A species may work something on the land about it: the gift it
            # carries in the bestiary, or one chosen for it here in its place.
            r=row(l)
            label(r,'特殊功能','quiet')
            gift=add(r,QComboBox(),1)
            sp=ecology.BY_NAME.get(plan['name']) or ecology.BY_NAME.get(plan.get('species',''))
            own=list(sp['effect']) if sp is not None else []
            for e in intent.EFFECTS:
                if e!='自带' or own:
                    gift.addItem(e)
            note=label(l,'','quiet',True)
            def describe():
                pick=gift.currentText()
                note.setText('图鉴自带  ·  '+'；'.join(ecology.FUNCTIONS[e] for e in own) if pick=='自带' else ecology.FUNCTIONS.get(pick,'不具备特殊功能。'))
            gift.currentTextChanged.connect(describe)
            gift.setCurrentText('自带' if own else plan['effect'])
            describe()
        label(l,'冰原、荒漠与雨林会在数步内渐变成形，地貌、气候和生态随之改变。','quiet',True)
        error=label(l,'','gold')
        r=row(l)
        def apply():
            try:
                if plan['kind']!='无':
                    # A name given here does not part a herd from its species.
                    if sp is not None and name.text().strip()!=sp['name']:
                        plan['species']=sp['name']
                    plan.update(name=name.text().strip(),count=count.value(),effect=gift.currentText())
                self.game.transform(plan)
            except ValueError as e:
                error.setText(str(e))
                return
            box.accept()
        self.apply_buttons(r,box,'改变世界',apply)
        if self.run_dialog(box):
            self.wish.clear()
            self.save()
            self.refresh()
            self.toast(('演化已暂停 · ' if self.game.paused else '已应用 · ')+region+
                       (' · 在「纪事」中前往新生灵原址' if plan['kind']!='无' else ''))

    def explain(self):
        w=self.game.world
        info=rules.facts(w)
        box,l=dialog(self,'演化依据',512)
        label(l,f'{w.laws["mode"]}   /   {AGES[w.age]}     ·     第 {w.steps:,} 步','gold')
        label(l,f'世界历时    {w.year:,} 年\n适生累计    {w.viable:,} 年\n下一步长    {w.interval:,} 年','data',True)
        label(l,f'常年适生度 {info["常年适生度百分比"]}%    ·    '+info['适生限制'],'gold',True)
        label(l,'只有条件满足的年份才计入适生累计。实际结算还会考虑当步的气温、雨水与地形。','quiet',True)
        remaining=info['距时间门槛年']
        label(l,info['阶段条件']+'。'+(f'时间门槛还差 {duration(remaining)}。' if remaining else ''),'data',True)
        label(l,f'微生物峰值 {w.micro.max():.1%}    植被峰值 {w.plants.max():.1%}\n人口 {w.population:,}    知识 {w.knowledge:.2f}    能量 {w.energy:.1f}','quiet',True)
        label(l,f'已生成 {w.area_km2:,} 平方公里    ·    归入边界的地块 {len(w.fringe)}','data',True)
        label(l,'当前未填满的边界以外不计入水土统计。村落和居民往来只计算步行可达的邻域。','quiet',True)
        button(l,'返回世界',box.accept,True)
        self.run_dialog(box)

    def laws(self,proposal=None,reason=''):
        box,l=dialog(self,'世界法则')
        if reason:label(l,'模型建议 · '+reason,'data',True)
        r,laws=law_controls(l,proposal or self.game.world.laws)
        r.addStretch()
        self.apply_buttons(r,box,'应用法则',box.accept)
        if self.run_dialog(box):
            self.game.set_laws(laws())
            self.wish.clear()
            self.clear_picture()
            self.save()
            self.refresh()

    def astronomy(self):
        w=self.game.world
        box,l=dialog(self,'日月与星辰',548)
        label(l,'人间时刻    '+firmament.clock(w.sky_days),'gold')
        if self.view.court_mix>.5:
            label(l,'仙岛依附在母世界天穹之外。观测日月会回到人间。','data',True)
        label(l,'观测时间每 3 分钟走过一个昼夜，月相约 29.5 个昼夜一轮。暂停时天象静止，演化倍速不改变观测速度。','quiet',True)
        s,m,_,_=firmament.sky(w.sky_days)
        label(l,'太阳高度  %.1f°      月亮高度  %.1f°'%(math.degrees(math.asin(s[2])),math.degrees(math.asin(m[2]))),'data')
        label(l,'可调节观测时刻，不改变世界年份。','quiet',True)
        r=row(l)
        def point(moon):
            v=self.view
            direction=firmament.sky(w.sky_days)[int(moon)]
            v.observe_body(direction)
            box.accept()
            self.refresh()
            self.toast('已在附近观星 · 左键环视，F 离开地表')
        def set_time(hour,full=False):
            day=round((w.sky_days/firmament.MONTH)-.5)+.5
            w.sky_days=(round(max(.5,day)*firmament.MONTH) if full else int(w.sky_days))+hour/24.
            self.autosave()
            point(full)
        for name,h in [('日出',6.8),('正午',12),('日落',17.4)]:
            button(r,name,lambda t=h:set_time(t))
        button(r,'满月之夜',lambda:set_time(0,True))
        r=row(l)
        button(r,'关闭',box.reject)
        button(r,'仰望太阳',lambda:point(False)).setEnabled(bool(s[2]>0))
        button(r,'仰望月亮',lambda:point(True)).setEnabled(bool(m[2]>0))
        def orbit():
            self.view.reset()
            box.accept()
        button(r,'俯瞰天地',orbit,True)
        self.run_dialog(box)

    def heaven(self):
        w=self.game.world
        d=w.dao
        box,l=dialog(self,'仙道 · 宗门与界外',686)
        label(l,firmament.status(w),'gold')
        def visit(i):
            self.view.visit_shrine(i)
            box.accept()
        tabs=add(l,QTabWidget())
        def page(title):
            widget=QWidget()
            widget.setObjectName('daoPage')
            widget.setStyleSheet('QWidget#daoPage{background-color:#0e2333;}')
            tabs.addTab(widget,title)
            layout=QVBoxLayout(widget)
            layout.setContentsMargins(14,12,14,12)
            layout.setSpacing(11)
            return layout
        sect=page('山门传人')
        key=self.view.selected
        if not d['sects']:
            label(sect,'第一位修行者出现后，人口、灵气和适生环境达到条件才会建立山门。','data',True)
        else:
            r=row(sect)
            school=add(r,QComboBox(),1)
            for s in d['sects']:
                p=s['person']
                school.addItem(s['name']+'    ·    '+(p['name'] if p else '等待传人'))
            go=button(r,'前往山门',lambda:visit(school.currentIndex()))
            who=label(sect,'','gold',True)
            detail=label(sect,'','data',True)
            r=row(sect)
            label(r,'修行方略')
            path=add(r,QComboBox(),1)
            path.addItems(list(firmament.PATHS))
            def apply():
                s=d['sects'][school.currentIndex()]
                self.game.set_path(s['serial'],path.currentText())
                self.save()
                box.accept()
                self.toast(s['name']+' · '+s['path'])
            save=button(r,'应用方略',apply,True)
            hint=label(sect,'','quiet',True)
            def explain():
                hint.setText(firmament.PATHS[path.currentText()])
                save.setEnabled(firmament.enabled(w) and path.currentText()!=d['sects'][school.currentIndex()]['path'])
            def show_school(i):
                s=d['sects'][i]
                p=s['person']
                state='人烟不足，门人离散中' if s['loss'] else '安定'
                if s['luck']:state=('占得灵脉' if s['luck']>0 else '争脉失利')+f' · 余 {s["until"]-w.year} 年'
                title=f'{s["founder"]}一脉    ·    弟子 {s["disciples"]} 人    ·    {state}'
                if p:
                    prev='    前世 '+p['previous'] if p['previous'] else ''
                    who.setText(f'{p["name"]}    第 {p["life"]} 世    {firmament.realm(s)} {int(s["xp"]%100)}%    寿元 {p["age"]} / {firmament.lifespan(s)} 年'+prev)
                    injury=max(0,p['injury']-w.year)
                    title+=f'\n渡劫失利 {p["attempt"]} 次    ·    依现状渡劫胜算 {firmament.chance(w,s)}%'
                    if injury:title+=f'    ·    养伤余 {injury} 年'
                else:who.setText('传人席位暂空，等待弟子接续。')
                detail.setText(title)
                path.setCurrentText(s['path'])
                go.setEnabled(firmament.site(w,i) is not None)
                explain()
            path.currentIndexChanged.connect(lambda _:explain())
            school.currentIndexChanged.connect(show_school)
            if key and key[0]=='dao' and 0<=key[1]<school.count():school.setCurrentIndex(key[1])
            show_school(school.currentIndex())
        label(sect,'炼气 → 筑基 → 金丹 → 元婴 → 化神 → 渡劫。失败可能重伤跌境或身陨。附近宗门会争夺灵脉，胜负影响百年内的修行和渡劫。','quiet',True)
        sect.addStretch()
        sky=page('界外仙岛')
        if d['islands']:
            r=row(sky)
            islands=add(r,QComboBox(),1)
            for a in d['islands']:
                islands.addItem(a['name']+'    ·    '+a['owner']+'    ·    '+a['school'])
            button(r,'前往仙岛',lambda:visit(-d['islands'][islands.currentIndex()]['soul']),True).setEnabled(firmament.active(w))
            owner=label(sky,'','gold',True)
            origin=label(sky,'','data',True)
            def show_island(i):
                a=d['islands'][i]
                owner.setText(f'{a["owner"]}    第 {a["life"]} 世    ·    仙寿 {a["years"]:,} / {a["span"]:,} 年')
                origin.setText(f'{a["year"]:,} 年飞升    ·    出身 {a["school"]}    ·    依附当前世界'+
                               ('\n前世 '+a['previous'] if a['previous'] else ''))
            islands.currentIndexChanged.connect(show_island)
            if key and key[0]=='dao' and key[1]<0:
                islands.setCurrentIndex(next((i for i,a in enumerate(d['islands']) if a['soul']==-key[1]),0))
                tabs.setCurrentIndex(1)
            show_island(islands.currentIndex())
        else:label(sky,'当前没有仙岛。传人一旦渡劫成功，就会在母世界的天穹之外独自开岛。','data',True)
        label(sky,'一仙一岛，随母世界向外延展。仙人身陨，浮岛当即融入母世界，在对应方位接入一块新土，每岛 10,000 平方公里。疆域达到上限后仅补充灵气。','quiet',True)
        sky.addStretch()
        history=page('轮回与争脉')
        log=add(history,QTextBrowser(),1)
        log.setMinimumHeight(200)
        lines=[f'{p["name"]}  ·  {p["cause"]}  ·  '+(f'尚余 {p["ready"]-w.year} 年' if p['ready']>w.year else '等待山门接引') for p in d['wheel']]
        for e in reversed(w.events):
            if e['id'].startswith('dao-'):
                lines.append(f'{e["year"]:,} 年   {e["title"]}\n{e["story"]}')
            if len(lines)>=100:break
        log.setPlainText('\n\n'.join(lines) or '尚无传承记录。')
        label(history,'寿尽或身陨后，魂魄至少等待 36 年，在山门出现空位时转世。保留部分感悟，重新修炼。','quiet',True)
        if not firmament.enabled(w):label(l,'需在「编辑法则」启用仙侠并开启灵气。','gold')
        r=row(l)
        label(r,'仙岛与传人的经历会随纪事节点一起回退。','quiet')
        r.addStretch()
        button(r,'关闭',box.reject)
        self.run_dialog(box)

    def meeting(self,xy=None,proposed=None,reason=''):
        g=self.game
        w=g.world
        job=w.project
        if job:
            xy=job['xy']
        elif xy is None:
            near=self.view.target[:2]*UNIT if self.view.zoom<w.radius*.72 else None
            xy=council.location(w,near)
        info=council.inspect(w,xy)
        if not job and not info:
            return self.toast('首个部落形成后，拉近到有至少 12 位居民的宜居地区再议事。')
        box,l=dialog(self,'聚落议事',530)
        label(l,f'聚落位置  ({xy[0]}, {xy[1]})    ·    周边约 {round(council.RADIUS*CELL_KM)} 公里','gold')
        if info:
            label(l,'居民 {居民} 人    水分 {土壤水分百分比}%    植被 {植被百分比}%    常年 {常年气温}℃'.format(**info),'data')
        def locate():
            self.view.tracked=self.view.landmark=None
            self.view.leave_walk()
            self.view.shrine=None
            self.view.destination[:2]=xy[0]/UNIT,xy[1]/UNIT
            self.view.desired=.13
            self.view.pitch=.84
            box.accept()
        def resolve(action):
            try:
                g.resolve_council(xy,action,reason if action and action==proposed else '')
            except ValueError as e:
                self.toast(str(e))
                return
            box.accept()
            self.refresh()
            if self.save():self.toast(w.log[0][1])
        if job:
            label(l,f"{job['action']}    ·    余 {job['left']} / {council.STEPS} 步",'data')
            label(l,council.ACTIONS[job['action']]+'  终止后保留已产生的变化。','quiet',True)
            r=row(l)
            button(r,'关闭',box.reject)
            button(r,'终止计划',lambda:resolve(None))
            button(r,'前往聚落',locate,True)
        else:
            if reason:
                label(l,('本机提议 · '+proposed+'\n'+reason if proposed else reason+'。可直接采纳下方方案。'),'gold',True)
            forecast=planning.compare(w,xy,info['可选行动'])
            best=max(forecast,key=lambda name:forecast[name][0])
            label(l,'内置推演建议 · '+best+'    可自行改选。每次执行一项，持续至多 12 步。','quiet',True)
            choice=add(l,QComboBox())
            choice.addItems(info['可选行动'])
            choice.setCurrentText(proposed or best)
            desc=label(l,council.ACTIONS[choice.currentText()],'data',True)
            choice.currentTextChanged.connect(lambda text:desc.setText(council.ACTIONS[text]))
            gain=label(l,'','gold',True)
            def estimate(action):
                gain.setText('预计 12 步直接收益    ·    '+forecast[action][1])
            estimate(choice.currentText())
            choice.currentTextChanged.connect(estimate)
            label(l,'按当前环境与人口估算，实际收益随演化变化。条件不再适宜会提前结束。本机评议会暂停世界。','quiet',True)
            def consult():
                try:
                    g.ask('council',xy=xy)
                except ValueError as e:
                    desc.setText(str(e))
                    return
                g.paused=True
                box.accept()
                self.refresh()
                model=g.config.get('council_model') or g.config['model']
                self.toast('聚落评议中 · '+('内置推演' if model==planning.ID else model))
            r=row(l)
            button(r,'取消',box.reject)
            button(r,'前往聚落',locate)
            button(r,'本机评议',consult)
            button(r,'采纳方案',lambda:resolve(choice.currentText()),True)
        self.run_dialog(box)

    def models(self):
        model_dialog(self,self.game)

    def history(self,initial='全部大事'):
        box,l=dialog(self,'星海纪事',752)
        w=self.game.world
        timeline=self.game.timeline
        backups=list(timeline.branches())
        event_keys={event:node['key'] for node in w.nodes for event in node['events']}
        label(l,f'当前  {w.year:,} 年    ·    {w.laws["mode"]}    ·    适生累计  {w.viable:,} 年    ·    种子 {w.seed}','data')
        line=row(l)
        label(line,'遇事暂停','gold')
        kind_box=add(line,QComboBox())
        kind_box.addItems(['全部大事','史诗','传奇','人间'])
        keyword=add(line,QLineEdit(),1)
        keyword.setPlaceholderText('名字或关键词，可留空')
        keyword.setMaxLength(32)
        if self.game.event_watch:
            kind_box.setCurrentText(self.game.event_watch[0])
            keyword.setText(self.game.event_watch[1])
        elif initial in ('史诗','传奇','人间'):
            kind_box.setCurrentText(initial)
        def wait(enabled):
            self.game.wait_for_event(kind_box.currentText() if enabled else None,keyword.text())
            box.accept()
            self.refresh()
            self.toast(('下一条符合条件的纪事将自动暂停。'+('点「继续」开始演化。' if self.game.paused else '')) if enabled else '已取消等候纪事')
        button(line,'开始等候',lambda:wait(True),True).setToolTip('只等本次游玩的新纪事，原来的暂停和速度不变。')
        button(line,'取消等候',lambda:wait(False)).setEnabled(bool(self.game.event_watch))
        tabs=row(l)
        buttons={}
        beasts=[s for s in w.wildlife if s['count']]
        woods=ecology.living(w)
        lost,folded=ecology.lost(w)
        for kind in ('全部大事','史诗','传奇','人间','生灵','日常','回退节点','备份'):
            n={'生灵':len(beasts)+len(lost)+len(woods),'日常':len(w.log),'回退节点':len(w.nodes),'备份':len(backups)}.get(kind)
            if n is None:
                n=sum(kind=='全部大事' or e['kind']==kind or (kind=='人间' and 'theme' in e) for e in w.events)
            b=button(tabs,f'{kind}  {n}',lambda k=kind:show(k))
            b.setCheckable(True)
            buttons[kind]=b
        browser=add(l,QTextBrowser())
        browser.setMinimumHeight(305)
        browser.setOpenLinks(False)
        hint=label(l,'','quiet',True)
        actions=row(l)
        pending=[]
        def mark():
            if not self.game.capture('手动留存 · '+w.focus):
                hint.setText('节点写入失败，请检查磁盘空间和存档目录权限。')
                return
            self.save()
            buttons['回退节点'].setText(f'回退节点  {len(w.nodes)}')
            show('回退节点')
        def restore():
            if not pending:
                return
            try:
                self.game.rewind(*pending)
            except (ValueError,OSError) as e:
                hint.setText(str(e))
                return
            self.seen_events=len(self.game.world.events)
            self.view.reset()
            self.view.hover=None
            self.refresh()
            box.accept()
            self.toast('已回到 '+format(self.game.world.year,',')+' 年，演化已暂停。回退前的进度保存在「纪事 → 备份」。')
        pin=button(actions,'保存当前节点',mark)
        actions.addStretch()
        cancel=button(actions,'取消回退',lambda:show(active[0]))
        confirm=button(actions,'确认回退',restore,True)
        button(actions,'返回',box.accept)
        active=['全部大事']
        def link(key,backup=False):
            if not key or not timeline.path(key,backup).is_file():
                return '<span style="color:#9db8c8">无快照</span>'
            scheme,title=('backup','恢复备份') if backup else ('rewind','回到此时')
            return f'<a style="color:#ffda93" href="{scheme}:{key}">{title}</a>'
        def show(kind):
            active[0]=kind
            pending.clear()
            pin.show()
            confirm.hide()
            cancel.hide()
            hint.setText('回退会先备份当前进度，再从选定节点暂停。旧纪事没有快照时，只能查看记录。')
            for k,b in buttons.items():
                b.setChecked(k==kind)
            if kind in ('回退节点','备份'):
                backup=kind=='备份'
                cards=[]
                for node in backups if backup else reversed(w.nodes):
                    cards.append(f'<p style="line-height:145%"><b style="color:#8fe0d0">{node["year"]:,} 年 · {escape(node["mode"])}</b>'
                                 f' &nbsp; &nbsp; {link(node["key"],backup)}<br>{escape(node["title"])}</p>')
                browser.setHtml(''.join(cards) or '尚无回退前的进度备份。')
                browser.verticalScrollBar().setValue(0)
                return
            if kind=='生灵':
                hint.setText('追踪会跟随当前栖息地，前往分布区会来到草木最密处。青色圆点为生灵位置。')
                gone={id(s) for s in lost}

                def gifts(s):
                    return ''.join(f'  ·  <span style="color:#ffda93">{escape(e)}</span>' for e in s.get('effect',()) if e!='无')

                def head(word,count):
                    return f'<p style="line-height:150%"><b style="color:#ffda93">{word}  ·  {count} 种在世</b></p>'

                cards=[]
                # The thriving first, the living before the lost.
                for i,s in sorted(((i,s) for i,s in enumerate(w.wildlife) if s['count'] or id(s) in gone),key=lambda p:(not p[1]['count'],-p[1]['count'])):
                    if not cards:
                        cards.append(head('动物',len({s['name'] for s in beasts})))
                    x,y=s['xy']
                    doing=''
                    if s['count']:
                        doing=f' · 正在{self.view.action(i)}'
                    if s['count']:doing+='<br>'+escape(foodweb.report(s))
                    site=f'<a style="color:#ffda93" href="fauna:{i}">追踪生灵</a>' if s['count'] else ''
                    if s['count'] and s.get('clan'):
                        site+=f'　<a style="color:#ffda93" href="clan:{i}">{escape(s["clan"])} · 查看文明</a>'
                    elif s['count'] and s.get('insight',0)>0:
                        doing+=f' · 灵智 {s["insight"]:.0%}'
                    where=ecology.where_of(s['niche']) if s.get('niche') else s['habitat']
                    cards.append(f'<p style="line-height:150%"><b style="color:#8fe0d0">{escape(intent.title(s))}</b>  ·  {ecology.status(w,s)}  ·  {s["count"]:,} 个{doing}{gifts(s)}   &nbsp; &nbsp; {site}'
                                 f'<br>{where}  ·  {s["born"]:,} 年{s.get("how", "降生")}  ·  坐标 ({round(x*CELL_KM):,}, {round(y*CELL_KM):,}) 公里</p>')
                kinds=sorted(((n,k) for n,k in enumerate(w.flora_kinds) if k['area'] or 'gone' in k),key=lambda p:(not p[1]['area'],-p[1]['area']))
                if kinds:
                    cards.append(head('植物',len(woods)))
                for n,k in kinds:
                    state=ecology.plant_status(w,k)
                    span=f'{k["area"]*CELL_KM*CELL_KM:,.0f} 平方公里' if k['area'] else ''
                    site=f'<a style="color:#ffda93" href="flora:{n}">前往分布区</a>' if k['area'] else ''
                    where=ecology.where_of(k['niche']) if k.get('niche') else ''
                    cards.append(f'<p style="line-height:150%"><b style="color:#8fe0d0">{escape(k["name"])}</b>  ·  {state}  ·  {span}{gifts(k)}   &nbsp; &nbsp; {site}'
                                 f'<br>{where}  ·  {escape(k.get("lore",""))}<br>{escape(foodweb.plant_report(k))}</p>')
                browser.setHtml(''.join(cards) or '还没有生灵。世界长出草木后会按气候自行扎根。可在底部输入「北方出现一群雪狼」，预览后确认。')
                return
            if kind=='日常':
                browser.setPlainText('\n\n'.join(f'{n:,} 年    {line}' for n,line in w.log))
                return
            cards=[]
            for i in reversed(range(len(w.events))):
                e=w.events[i]
                if kind not in ('全部大事',e['kind']) and not (kind=='人间' and 'theme' in e):
                    continue
                color='#f4cd88' if e['kind']=='史诗' else '#d7adff'
                date='旧档留痕' if e['legacy'] else f"{e['year']:,} 年"
                head=f'<b style="color:{color};font-size:16px">{e["kind"]} · {escape(e["title"])}</b>'
                details=''
                if e['xy'] is not None:
                    x,y=e['xy']
                    details=(f'<br><span style="color:#a9bfd2">{escape(e["mode"])} · 人口 {e["population"]:,} · 能量 {e["energy"]}</span>'
                             f' &nbsp; &nbsp; <a style="color:#8fe0d0" href="site:{i}">前往原址  ({round(x*CELL_KM):,}, {round(y*CELL_KM):,}) 公里</a>')
                if e.get('theme')=='craft':
                    facts=e['facts']
                    details+=f'<br><span style="color:#e4c58e">抚育者 #{facts["guardian"]}　后辈 #{facts["child"]}　·　在「文明 → 世代」中追溯</span>'
                if e['id'].startswith('dao-merge-'):
                    details=details.replace('前往原址','前往归岛新土')
                if e['id'].startswith('dao-rise-'):
                    details=details.replace('前往原址','前往仙岛' if any(a['event']==e['id'] for a in w.dao['islands']) else '前往归岛新土')
                if e['id'].startswith('arrival-'):
                    idx=int(e['id'].split('-')[1])-1
                    if 0<=idx<len(w.wildlife):
                        details+=f' &nbsp; <a style="color:#ffda93" href="fauna:{idx}">追踪生灵</a>' if w.wildlife[idx]['count'] else ' · 已消亡'
                if e['id'].startswith('flora-'):
                    n=next((i for i,k in enumerate(w.flora_kinds) if k['key']==e['id'].split('-')[-1]),None)
                    if n is not None:
                        details+=f' &nbsp; <a style="color:#ffda93" href="flora:{n}">前往分布区</a>' if w.flora_kinds[n]['area'] else ' · 已绝迹'
                cards.append(f'<p style="line-height:135%">{head} &nbsp; <span style="color:#b3c7d2">{date}</span>'
                             f' &nbsp; {link(event_keys.get(e["id"]))}<br>{escape(e["story"])}{details}</p>')
            empty='尚无传奇。定居后，在仙侠、玄幻或科技体系中积累力量，等待先驱者突破。' if kind=='传奇' else '方地初生，等待第一个生命出现。'
            if kind=='人间':empty='还没有人间故事。聚落经历供给恢复、赠礼送达或技艺传承时，会在这里留下记录。'
            browser.setHtml(''.join(cards) or empty)
            browser.verticalScrollBar().setValue(0)
        def focus_site(url):
            if url.scheme()=='clan' and url.path().isdigit():
                idx=int(url.path())
                box.accept()
                QTimer.singleShot(0,lambda:community_ui.show(self,uid=-1-idx))
                return
            if url.scheme()=='flora' and url.path().isdigit():
                n=int(url.path())
                if 0<=n<len(w.flora_kinds) and w.flora_kinds[n]['area']:
                    kind=w.flora_kinds[n]
                    self.view.tracked=None
                    self.view.landmark=None
                    x,y=kind['xy']
                    self.view.leave_walk()
                    self.view.shrine=None
                    self.view.destination[:2]=x/UNIT,y/UNIT
                    self.view.desired=max(.05,min(.2,kind['area']**.5*1.5/UNIT))
                    self.view.pitch=.84
                    box.accept()
                    self.toast(f'分布区 · {kind["name"]}　{ecology.where_of(kind["niche"])}')
                return
            if url.scheme()=='fauna' and url.path().isdigit():
                i=int(url.path())
                if 0<=i<len(w.wildlife) and w.wildlife[i]['count']:
                    self.view.follow(i)
                    box.accept()
                    self.toast('正在追踪 · '+intent.title(w.wildlife[i])+'　按 R 退出追踪')
                return
            if url.scheme() in ('rewind','backup'):
                backup=url.scheme()=='backup'
                node=next((n for n in (backups if backup else w.nodes) if n['key']==url.path()),None)
                if node:
                    pending[:]=[node['key'],backup]
                    hint.setText(f'回到 {node["year"]:,} 年 · {node["title"]}？\n当前进度会存入「备份」。恢复后世界暂停，模型自主引导关闭。')
                    pin.hide()
                    cancel.show()
                    confirm.show()
                return
            if url.scheme()!='site' or not url.path().isdigit():
                return
            event=w.events[int(url.path())]
            self.view.tracked=None
            self.view.landmark=None
            if event['id'].startswith('dao-') and w.laws['mode']=='仙侠':
                island=next((a for a in w.dao['islands'] if a['event']==event['id']),None)
                if island and firmament.active(w):
                    self.view.visit_shrine(-island['soul'])
                    box.accept()
                    return
                if event['id'].startswith('dao-rise-'):
                    event=next((e for e in w.events if e.get('origin')==event['id']),event)
                for i,s in enumerate(w.dao['sects']):
                    if (event.get('sect')==s['serial'] or event['id'] in ('dao-sect-'+str(s['serial']),
                            'dao-trial-'+str(s['serial']))) and firmament.site(w,i):
                        self.view.visit_shrine(i)
                        box.accept()
                        return
            if event['id'].startswith(('creation-','formed-','cross-','edited-','stage-')):
                uid=int(event['id'].split('-')[1])
                index=next((i for i,o in enumerate(w.creations) if o['id']==uid and o['xy']==event['xy']),None)
                if index is not None:
                    self.view.visit(index)
                    box.accept()
                    return
            x,y=event['xy']
            self.view.leave_walk()
            self.view.shrine=None
            self.view.selected=None
            self.view.destination[:2]=x/UNIT,y/UNIT
            self.view.desired=.15
            self.view.pitch=.84
            box.accept()
            self.toast(f'原址 · {event["title"]}  ({round(x*CELL_KM):,}, {round(y*CELL_KM):,}) 公里　当前地貌')
        hit=self.game.event_hit
        if hit and hit.get('xy') is not None and hit in w.events:
            idx=w.events.index(hit)
            button(actions,'前往等候事件',lambda:focus_site(QUrl(f'site:{idx}')),True).setToolTip(hit['title'])
        browser.anchorClicked.connect(focus_site)
        show(initial)
        self.run_dialog(box)

    def clear_picture(self):
        self.image=''
        self.attach.setText('配图')

    def picture(self):
        if self.image:
            return self.clear_picture()
        self.modal=True
        path,_=QFileDialog.getOpenFileName(self,'选择参考图','','图片 (*.jpg *.jpeg *.png *.webp)')
        self.modal=False
        if path:
            try:
                self.image=advisor.picture(path)
                self.attach.setText('移除图')
            except Exception:
                self.toast('图片无法读取或过大')

    def ask(self,task):
        try:
            if task in ('laws','plan') and self.wish.text().strip():return self.parse()
            if task=='laws':
                self.game.ask(task,self.wish.text(),self.image)
            elif task=='plan':
                self.plan_text=self.wish.text()
                self.game.ask(task,self.plan_text)
            else:
                self.game.ask(task)
            self.toast('推演中  ·  '+self.game.config['model'])
        except (ValueError,OverflowError) as e:
            self.toast(str(e))

    def result(self,kind,payload):
        self.message.hide()
        if kind=='wish':
            path,_=payload
            if self.wish.text().strip()!=path['text'] or self.wish_image!=self.image:
                return self.toast('原话或配图已变化，请重新预览。')
            return self.wish_review(path)
        if kind=='innovation':return community_ui.show(self,uid=payload[0],invention=payload[1],reason=payload[2])
        if kind=='customs':return community_ui.show(self,uid=payload[0],draft=payload[1],reason=payload[2])
        if kind=='strategy':return community_ui.show(self,*payload)
        if kind=='council':
            return self.meeting(*payload)
        if kind=='vision':
            plan,_=payload
            g=self.game
            try:
                obj=g.realize(plan,self.creation_text)
            except ValueError as exc:
                return self.toast(str(exc))
            if self.wish.text().strip()==self.creation_text:self.wish.clear()
            self.view.visit(len(g.world.creations)-1)
            self.seen_events=len(g.world.events)
            self.refresh()
            if self.save():
                suffix=' · 点击继续开始演化' if g.paused else ' · 在「我的造物」查看各阶段'
                self.toast(plan['name']+' · '+vision.status(g.world,obj)+suffix)
            return
        if kind=='creation_error':
            return self.creation_preview(self.creation_text,creation.specified(self.creation_text),
                payload+'。已保留愿景，可手动添加形态与规则，或取消后重试。')
        if kind=='notice':
            return self.toast(payload)
        data,text=payload
        if kind=='creation':
            try:
                plan=creation.reconcile(self.creation_text,data)
            except ValueError as e:
                return self.result('creation_error',str(e))
            return self.creation_preview(self.creation_text,plan,'模型草案 · 请核对形态与效果。只有下方列出的规则会生效，可逐项修改。')
        if kind=='scenery':
            return self.landscape_preview(data,text)
        if kind=='laws':
            return self.laws(data,text)
        box,l=dialog(self,'模型推演')
        label(l,'建议方向  ·  '+data['focus'],'data')
        label(l,text,'',True)
        r=row(l)
        self.apply_buttons(r,box,'应用建议',box.accept)
        if self.run_dialog(box):
            self.game.guide(self.plan_text,[100 if k==data['focus'] else 0 for k in intent.DRIVES])
            if self.wish.text()==self.plan_text:
                self.wish.clear()
            self.save()
            self.refresh()

    def refresh(self):
        g=self.game
        w=g.world
        stats=w.summary()
        self.hold.setText('继续' if g.paused else '暂停')
        self.walk.setText('俯瞰 F' if self.view.walking else '入境 F')
        self.tips.setText('地表漫游    左键环视    WASD 行走    滚轮升降    F 返回    Tab 隐藏' if self.view.walking else TIPS_PAUSED if g.paused else TIPS_RUNNING)
        self.date.setText(f'{w.year:,} 年')
        self.era.setText(AGES[w.age])
        self.mode.setText(w.laws['mode']+'法则    /    '+w.focus)
        moving=journeys.active(w)
        self.interval.setVisible(not moving)
        self.interval.setText('每步  '+duration(w.interval))
        self.hour.setVisible(bool(moving))
        if moving:self.hour.setText(f"第 {max(t['tick'] for t in moving)} 小时  ·  +1 小时")
        self.stats[0][0].setText('疆域' if w.fringe else '方圆')
        for title,value in self.stats:
            name=title.text()
            if name=='疆域':
                value.setText(f'{w.area_km2//10000:,} 万平方公里')
                continue
            value.setText(f'{stats[name]:,}'+('%' if name in ('土壤水分','植被覆盖') else ' 公里' if name=='方圆' else ''))
        beasts,woods=ecology.counts(w)
        self.species.setText(f'动 {beasts} · 植 {woods}')
        local=self.view.weather
        weather_line=local.label if local and self.view.zoom<.64 else '重力  {gravity}%'.format(**w.laws)
        self.dao_button.setText('仙岛' if firmament.active(w) else '仙道')
        self.dao_button.setToolTip(firmament.status(w))
        self.sky_button.setToolTip('日月与星辰 · '+firmament.clock(w.sky_days))
        self.climate.setText('气温  {heat}℃     降雨  {rain}%'.format(**w.laws)+'\n'+weather_line+'\n'+firmament.clock(w.sky_days))
        island=firmament.site(w,self.view.shrine) if self.view.shrine is not None and self.view.shrine<0 else None
        if island:
            self.climate.setText(f'界外 · {island["name"]}\n岛主 {island["owner"]}\n仙寿 {island["years"]} / {island["span"]} 年')
            self.climate.setToolTip('岛主身陨后，浮岛在母世界对应边界化作一块新土。')
        else:
            self.climate.setToolTip('上行为世界法则。拉近后下行为当地天气与气温。重力 '+str(w.laws['gravity'])+'%')
        for b in self.paths:
            b.setChecked(b.text()==w.focus)
        latest=w.events[-1] if w.events else None
        if len(w.events)>self.seen_events:
            self.seen_events=len(w.events)
            hit=g.event_hit
            if hit:
                where='　打开纪事可前往现场' if hit.get('xy') is not None else ''
                self.toast(f'遇事暂停 · {hit["title"]}　{hit["year"]:,} 年\n{hit["story"]}'+where)
            else:
                self.toast(f'{latest["kind"]} · {latest["title"]}　{latest["year"]:,} 年\n{latest["story"]}')
            self.save()
        text=w.log[0][1][:46]
        if latest and not latest['legacy'] and latest['year']>=w.log[0][0]:
            text=latest['kind']+' · '+latest['title']+'\n'+latest['story']
        tradition=TRADITIONS.get(w.laws['mode'])
        if tradition and tradition[0] in w.schools:
            text+=f'\n\n{tradition[1]}  ·  {int(w.schools[tradition[0]]["progress"])}%'
        if w.laws['mode']=='仙侠' and 'cultivation' not in w.schools:
            text+='\n\n'+firmament.status(w)
        self.latest.setText(text)
        close=self.view.zoom<w.radius*.72
        self.latest.setVisible(not close)
        self.caption.setText('方地定位    ·    拖动' if close else f'星海纪事   ·   {len(w.events)} 件大事')
        self.atlas.setVisible(close)
        self.atlas.update()
        active=[k+v+'法则' for k,v in w.relief_rules.items()]
        active.extend(f"{k}{v['action']}余{v['left']}步" for k,v in w.relief_jobs.items())
        self.mode.setToolTip(escape((w.goal+'  '+intent.strength_text(w.strengths())).strip())+'\n'+'、'.join(active))
        self.status.setText('演化已暂停' if g.paused else '模型推演中…' if g.busy else active[0] if active else '本机自主地形已开启' if g.terrain_auto else '自主引导已开启' if g.auto else '本地模拟运行中')
        self.debate.setText(f"议事 {w.project['left']}" if w.project else '议事')
        if w.project:
            self.status.setText(('暂停 · ' if g.paused else '')+w.project['action']+' · 余'+str(w.project['left'])+'步')
        elif g.customs_auto and not g.busy and not g.paused and not active:
            self.status.setText('聚落自主试行制度中')
        elif g.council_auto and not g.busy and not g.paused and not active:
            self.status.setText('本机自主议事已开启')
        if g.busy and g.busy[0]=='scenery':
            self.status.setText('模型造景中…')
        elif w.scenery:
            self.status.setText(('暂停 · ' if g.paused else '')+w.scenery['plan']['name']+'  '+str(scenery.STEPS-w.scenery['left'])+'/24')
        trip=journeys.find(w,self.view.expedition) if self.view.expedition else None
        if trip:
            self.status.setText(expedition_view.status(trip))
        elif g.watch:self.status.setText('等候'+g.watch+' · 出现时暂停')
        if g.busy and g.busy[0]=='wish':
            self.status.setText(g.wish_status)
            self.tips.setText('世界已暂停　·　'+g.wish_status+'　·　点「进度」可放弃')
        elif wishes.active(w):
            p=w.wish_path
            self.tips.setText(('暂停　' if g.paused else '')+f"愿景 {p['index']+1}/{len(p['actions'])}　"+p['note'][:25]+'　·　查看进度')
        if g.event_watch:
            target,term=g.event_watch
            self.status.setText(('暂停 · ' if g.paused else '')+'等候'+target+(' · '+term[:7] if term else ''))
        elif g.event_hit and g.paused:
            self.status.setText('遇事暂停 · '+g.event_hit['title'][:9])
        self.objects.setVisible(bool(w.creations))
        if self.right.height()!=(390 if w.creations else 366):
            self.resizeEvent(None)
        index=self.view.landmark
        o=w.creations[index] if index is not None else None
        self.use_object.setVisible(bool(o and creation.ready(o) and o['plan']['action'] and (self.view.arrived or not vision.barrier(w,o))))
        if o and self.view.selected is None:
            p=o['plan']
            self.use_object.setText('返回地面' if self.view.arrived else p['action'])
            info=(p['destination'] if self.view.arrived else p['name'])+' · '+vision.status(w,o)
            if p['destination']:info+=f'\n居民往来 {o["trips"]} 次'
            if o['values']:info+='\n'+'  '.join(f'{k} {v}' for k,v in o['values'].items())[:34]
            self.point.setText(info)
            return
        if self.view.tracked is not None and self.view.selected is None:
            s=w.wildlife[self.view.tracked]
            gift='  ·  '+'·'.join(s['effect']) if s.get('effect') else ''
            self.point.setText(f'追踪 · {intent.title(s)}  × {s["count"]}{gift}\n正在{self.view.action(self.view.tracked)} · R 退出追踪')
            return
        if self.view.selected is not None:
            kind,i=self.view.selected
            if kind=='fauna' and 0<=i<len(w.wildlife) and w.wildlife[i]['count']:
                s=w.wildlife[i]
                doing=self.view.action(i)
                gift='　·　'+'·'.join(s['effect']) if s.get('effect') else ''
                self.point.setText(f'{intent.title(s)}\n{fauna.appearance(s)} · {ecology.status(w,s)} {s["count"]:,} · {s["habitat"]}{gift}'
                                   f'\n{foodweb.report(s)}\n正在{doing}　·　{s["born"]:,} 年{s.get("how", "降生")}\nEsc 取消选中')
            elif kind=='dao' and firmament.site(w,i):
                s=firmament.site(w,i)
                self.point.setText(s['name']+' · '+(s['owner'] if i<0 else firmament.realm(s))+'\n'+firmament.status(w)+'\n点击下方仙道或仙岛查看详情')
            elif kind=='creation' and 0<=i<len(w.creations):
                o=w.creations[i]
                p=o['plan']
                state=vision.status(w,o)
                rule=p.get('rules')[0] if p.get('rules') else None
                extra=f'\n规则 · {rule["when"]}，{rule["target"]} +{rule["delta"]}' if rule else ''
                self.point.setText(f'{p["name"]} · {state}{extra}\n{p["region"]}    Esc 取消选中')
            else:
                self.view.selected=None
            return
        p=self.view.pick(self.view.hover) if self.view.hover is not None else None
        if p is None:
            self.point.setText(f'视野内 {self.view.chunks} 片  ·  精细 {self.view.detail}\n移动指针查看地表')
        else:
            a,b=np_index(p)
            x,y=a+w.size//2,b+w.size//2
            desc='水域' if w.height[y,x]<w.sea else '聚落' if w.people[y,x]>.1 and w.viable>=FARMS else '林地' if w.plants[y,x]>.35 else '陆地'
            gift=''
            # The plant holding the ground under the pointer, and what it works on the land.
            code=int(w.flora[y,x]) if w.flora is not None and desc in ('林地','陆地') else 0
            if 0<code<=len(w.flora_kinds):
                kind=w.flora_kinds[code-1]
                desc=kind['name']+('林' if ecology.LOOKS.get(kind['look'],0) else '')
                if kind.get('effect'):
                    gift='   功能 '+'、'.join(kind['effect'])
            near=next((s for s in w.wildlife if s.get('count')
                       and abs(s['xy'][0]-a)<7 and abs(s['xy'][1]-b)<7),None)
            if near:
                desc=f'{near["name"]} · {near["kind"]} {near["count"]}'
            self.point.setText(f'{desc}  ·  {round(a*CELL_KM):,} / {round(b*CELL_KM):,} 公里\n水分 {w.moist[y,x]:.0%}   植被 {w.plants[y,x]:.0%}{gift}')

    def frame(self):
        now=time.monotonic()
        dt=min(now-self.previous,.25)
        self.previous=now
        if self.modal:
            return
        if now>self.note_until:
            self.message.hide()
        reply=self.game.result()
        if reply:
            self.result(*reply)
        self.game.advance(dt)
        self.view.move(dt)
        self.view.update()
        self.overlay.update()
        if now-self.lastui>.12:
            self.refresh()
            self.lastui=now
        if now-self.lastsave>self.prefs['autosave']:
            self.autosave()
        if self.game.save_error:
            self.game.save_error=False
            self.toast('存档写入失败，请检查目录权限或磁盘空间。')

    def autosave(self):
        self.game.save_async()
        self.lastsave=time.monotonic()

    def save(self):
        try:
            self.game.save()
        except OSError:
            self.toast('存档写入失败，请检查目录权限或磁盘空间。')
            return False
        self.lastsave=time.monotonic()
        return True

    def closeEvent(self,event):
        self.timer.stop()
        if not self.save():
            self.to_menu=False
            event.ignore()
            self.timer.start()
            return
        if self.finished:self.finished(self.to_menu)
        event.accept()


def np_index(p):
    return [round(v*UNIT) for v in p[:2]]


def main():
    fmt=QSurfaceFormat()
    fmt.setVersion(3,3)
    fmt.setProfile(QSurfaceFormat.CoreProfile)
    fmt.setDepthBufferSize(24)
    fmt.setSamples(4)
    QSurfaceFormat.setDefaultFormat(fmt)
    app=QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    if '--check' not in sys.argv:
        folder=game_folder()
        while True:
            try:
                probe(folder)
                break
            except OSError:
                chosen=QFileDialog.getExistingDirectory(None,'游戏目录不可写，请选择存放世界和设置的目录',str(folder))
                if not chosen:return 0
                folder=Path(chosen)
        home=Home(folder,Window,game_folder())
        home.show()
        return app.exec()
    tour='--pilgrimage' in sys.argv
    root=Path(sys.argv[-1])
    root.mkdir(parents=True,exist_ok=True)
    lock=QLockFile(str(root/'running.lock'))
    if not lock.tryLock(50):return 1
    home=Home(root,Window,game_folder())
    home.setAttribute(Qt.WA_DontShowOnScreen)
    home.show()
    app.processEvents()
    if home.art.isNull() or not home.grab().save(str(root/'menu.png')):return 5
    home.hide()
    g=Session(root,42)
    window=Window(g)
    if tour and firmament.active(g.world):
        window.view.visit_shrine(-g.world.dao['islands'][0]['soul'])
        window.view.target=window.view.destination.copy()
        window.view.zoom=window.view.desired
    window.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    window.timer.stop()
    app.processEvents()
    window.grab().save(str(root/'initial.png'))
    if tour:
        window.close()
        return 0 if window.view.ready and firmament.active(g.world) else 4
    window.view.pitch=1.57079
    window.view.angle=-1.57079
    window.grab().save(str(root/'early.png'))
    g.phase=1.
    for _ in range(480):
        g.step()
    window.view.reset()
    window.seen_events=len(g.world.events)
    window.refresh()
    window.view.pitch=1.57079
    window.view.angle=-1.57079
    app.processEvents()
    window.view.grabFramebuffer()
    window.refresh()
    window.grab().save(str(root/'evolved.png'))
    y,x=divmod(int(g.world.people.argmax()),g.world.size)
    window.view.target[:2]=(x-g.world.size//2)/UNIT,(y-g.world.size//2)/UNIT
    window.view.target[2]=g.world.height[y,x]
    window.view.zoom=.16
    window.view.desired=.16
    window.view.pitch=.55
    window.view.angle=-1.
    window.view.grabFramebuffer()
    window.refresh()
    app.processEvents()
    window.grab().save(str(root/'village.png'))
    window.close()
    (root/'result.txt').write_text(json.dumps(g.world.summary(),ensure_ascii=False),encoding='utf8')
    return 0 if window.view.ready else 3


if __name__=='__main__':
    sys.exit(main())
