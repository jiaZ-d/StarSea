"""Native rule and geometry editor. All numeric controls describe runtime data."""
from PySide6.QtWidgets import (QWidget,QLabel,QLineEdit,QComboBox,QSpinBox,QHBoxLayout,QVBoxLayout,
    QTabWidget,QTableWidget,QPushButton,QHeaderView,QAbstractItemView)
from PySide6.QtCore import Signal
import creation
import sweep
import objmesh
import json
from PySide6.QtWidgets import QPlainTextEdit
import intent


def choice(values,value,custom=False):
    q=QComboBox()
    q.setEditable(custom)
    q.addItems(values)
    q.setCurrentText(value)
    return q


def integer(lo,hi,v):
    q=QSpinBox()
    q.setRange(lo,hi)
    q.setValue(v)
    return q


def line(layout,*widgets):
    r=QHBoxLayout()
    for w in widgets:
        r.addWidget(QLabel(w) if isinstance(w,str) else w)
    layout.addLayout(r)
    return r


class Rows(QWidget):
    changed=Signal()

    def __init__(self,names,widths,make,read,entries,help_text):
        super().__init__()
        self.make,self.read=make,read
        l=QVBoxLayout(self)
        l.setContentsMargins(9,9,9,9)
        self.table=t=QTableWidget(0,len(names))
        t.setHorizontalHeaderLabels(names)
        t.verticalHeader().setDefaultSectionSize(39)
        t.setSelectionBehavior(QAbstractItemView.SelectRows)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.Fixed)
        for i,width in enumerate(widths):
            t.setColumnWidth(i,width)
        t.horizontalHeader().setStretchLastSection(True)
        l.addWidget(t)
        for entry in entries:self.append(entry)
        info=QLabel(help_text)
        info.setWordWrap(True)
        info.setObjectName('quiet')
        add,remove=QPushButton('添加一行'),QPushButton('移除选中行')
        add.clicked.connect(lambda:self.append({}))
        remove.clicked.connect(self.remove)
        line(l,info,add,remove)
        l.itemAt(1).layout().setStretch(0,1)

    def append(self,d):
        i=self.table.rowCount()
        if i>=12:return
        self.table.insertRow(i)
        for j,w in enumerate(self.make(d)):
            self.table.setCellWidget(i,j,w)
            signal=w.currentTextChanged if isinstance(w,QComboBox) else w.valueChanged if isinstance(w,QSpinBox) else w.textChanged
            signal.connect(lambda _:self.changed.emit())
        self.table.selectRow(i)
        self.changed.emit()

    def remove(self):
        row=self.table.currentRow()
        if row>=0:
            self.table.removeRow(row)
            self.changed.emit()

    def values(self):
        return [self.read(*[self.table.cellWidget(i,j) for j in range(self.table.columnCount())])
                for i in range(self.table.rowCount())]


def fields(d):
    defaults=dict(x=0,y=0,z=0,radius=10,height=25,count=1)
    return [choice(creation.PRIMITIVES,d.get('kind','球体')),QLineEdit(d.get('color','#63CDB8'))]+[
        integer(lo,hi,d.get(k,defaults[k])) for k,(lo,hi) in creation.PART.items()]


def part(kind,color,*nums):
    return dict(kind=kind.currentText(),color=color.text().strip(),**dict(zip(creation.PART,[n.value() for n in nums])))


def triggers(r):
    return [choice(creation.TIMES,r.get('when','使用')),
            choice(creation.FIELDS[:-2],r.get('target','能量'),True),
            integer(-100,100,r.get('delta',1)),
            choice(('',)+creation.FIELDS,r.get('if',''),True),
            integer(-999999,999999,r.get('min',0)),integer(1,100000,r.get('every',1)),
            integer(1,36,r.get('radius',4)),choice(('起点','终点'),r.get('at','起点'))]


def rule(when,target,delta,check,minimum,every,radius,at):
    return {'when':when.currentText(),'target':target.currentText().strip(),'delta':delta.value(),
            'if':check.currentText().strip(),'min':minimum.value(),'every':every.value(),
            'radius':radius.value(),'at':at.currentText()}


class Editor(QWidget):
    def __init__(self,p):
        super().__init__()
        l=QVBoxLayout(self)
        l.setContentsMargins(0,0,0,0)
        self.name=QLineEdit(p.get('name',''))
        self.name.setPlaceholderText('为造物命名')
        self.end=p.get('end')
        self.stages=p.get('stages')
        self.region=choice(intent.REGIONS+('自定坐标',), '自定坐标' if 'xy' in p else p.get('region','中部'))
        self.scale=integer(10,120,p.get('scale',80))
        self.scale.setSuffix(' %')
        self.steps=integer(1,96,p.get('steps',12))
        if self.stages:
            self.steps.setVisible(False)
            line(l,'名称',self.name,'位置',self.region,'尺度',self.scale,'按世界年数分阶段演化')
        else:
            line(l,'名称',self.name,'位置',self.region,'尺度',self.scale,'成形步数',self.steps)
        self.coords=QWidget()
        coords=QVBoxLayout(self.coords)
        coords.setContentsMargins(0,0,0,0)
        x,y=p.get('xy',[0,0])
        self.x,self.y=integer(-100,100,x),integer(-100,100,y)
        line(coords,'向东',self.x,'向北',self.y,'中心为 0，边界为 ±100。位置固定，不随疆域扩张移动。')
        l.addWidget(self.coords)
        self.region.currentTextChanged.connect(lambda s:self.coords.setVisible(s=='自定坐标'))
        self.coords.setVisible('xy' in p)
        self.action=QLineEdit(p.get('action',''))
        self.action.setPlaceholderText('自定义按钮名，可留空')
        self.dest=QLineEdit(p.get('destination',''))
        self.dest.setPlaceholderText('填写地名即开通往返通道')
        line(l,'交互动作',self.action,'通往',self.dest)
        self.tabs=t=QTabWidget()
        self.parts=Rows(['形态','颜色','东移','北移','底高','半径','高度','数量'],
            [100,118,82,82,82,82,82,84],fields,part,[d for d in p.get('parts',[]) if 'surface' not in d and 'vertices' not in d],
            '每层都可独立设置。颜色用 #RRGGBB。底高越大越悬空，100 为一个高度单位。枝叶的数量控制分枝。')
        self.rules=Rows(['触发','改变属性','增减','条件属性','最低值','间隔','范围','位置'],
            [106,112,77,110,86,74,70,84],triggers,rule,p.get('rules',[]),
            '属性可直接输入新名字。条件留空即无门槛，间隔为触发次数。植被和水分按百分点、地势按千分之一变化。')
        self.imported=next((d for d in p.get('parts',[]) if 'vertices' in d),None)
        if self.imported:
            v,f=objmesh.unpack(self.imported)
            page=QWidget()
            layout=QVBoxLayout(page)
            layout.addWidget(QLabel(f"已载入 {len(v):,} 个顶点 · {len(f):,} 个三角面。网格将随世界存档。"))
            self.paint=QLineEdit(self.imported['color'])
            line(layout,'表面颜色 #RRGGBB',self.paint)
            layout.addStretch()
            t.addTab(page,'本地网格')
        self.curves=None
        curves=[d['surface'] for d in p.get('parts',[]) if 'surface' in d]
        if curves:
            panel=QWidget()
            box=QVBoxLayout(panel)
            box.addWidget(QLabel('控制点依次为东移、北移、高度、半宽、半厚。turns 环绕角度，twist 扭转角度，copies 数量。'))
            self.curves=QPlainTextEdit(json.dumps(curves,ensure_ascii=False,indent=1))
            self.curves.setStyleSheet('background:#10273a')
            box.addWidget(self.curves)
            t.addTab(panel,'曲面控制点')
        t.addTab(self.parts,'形态组合')
        t.addTab(self.rules,'触发与效果')
        t.setMinimumHeight(210)
        l.addWidget(t)
        self.setStyleSheet("""
        QTabWidget::pane,QTableWidget{background:#0d2333;border:1px solid #315364;gridline-color:#203b4c;}
        QTabBar::tab,QHeaderView::section{padding:6px 9px;background:#143247;border:0;color:#9ac4cf;}
        QTabBar::tab:selected{background:#285162;color:#ffdda5;}
        QTableWidget QLineEdit,QTableWidget QSpinBox,QTableWidget QComboBox{padding:3px 2px;}
        QTableWidget::item:selected{background:#305775;}
        """)

    def value(self):
        p=dict(name=self.name.text().strip(),region=self.region.currentText(),
               steps=self.steps.value(),scale=self.scale.value(),action=self.action.text().strip(),
               destination=self.dest.text().strip(),parts=self.parts.values(),rules=self.rules.values())
        if self.imported:p['parts'].insert(0,dict(self.imported,color=self.paint.text().strip()))
        if self.curves is not None:
            text=self.curves.toPlainText()
            if len(text)>30000:raise ValueError('曲面数据过长')
            try:curves=json.loads(text)
            except (ValueError,RecursionError):raise ValueError('曲面格式错误，请检查括号和逗号') from None
            if type(curves)!=list or len(curves)>6:raise ValueError('每件最多六组曲面')
            p['parts']=[sweep.wrap(c) for c in curves]+p['parts']
        if p['region']=='自定坐标':
            p.update(region='中部',xy=[self.x.value(),self.y.value()])
        if p['destination'] and not p['action']:
            p['action']='通行'
        if self.end and p['destination']:
            p['end']=self.end
        if self.stages:p['stages']=self.stages
        creation.validate(p)
        return p
