"""Shared native controls for the launch menu and world editor."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame,QLabel,QPushButton,QDialog,QHBoxLayout,QVBoxLayout,
    QFormLayout,QComboBox,QSpinBox,QCheckBox,QLineEdit)
from simulation import DEFAULT, MODES, LIMITS, LABELS
import advisor
import planning


def row(layout=None):
    r=QHBoxLayout()
    r.setSpacing(7)
    if layout is not None:
        layout.addLayout(r)
    return r


def add(layout,item,weight=0):
    layout.addWidget(item,weight)
    return item


def label(layout,text='',style='',wrap=False):
    obj=add(layout,QLabel(text))
    obj.setTextFormat(Qt.PlainText)
    obj.setObjectName(style)
    obj.setWordWrap(wrap)
    return obj


def button(layout,text,fn,main=False):
    obj=add(layout,QPushButton(text))
    obj.setAutoDefault(False)
    if main:
        obj.setObjectName('main')
    obj.setFocusPolicy(Qt.NoFocus)
    obj.clicked.connect(lambda checked=False:fn())
    return obj


def panel(parent,pad=15,horizontal=False):
    obj=QFrame(parent)
    obj.setObjectName('panel')
    box=QHBoxLayout(obj) if horizontal else QVBoxLayout(obj)
    box.setContentsMargins(pad,pad,pad,pad)
    box.setSpacing(8)
    return obj,box


def dialog(parent,title,width=480):
    box=QDialog(parent)
    if parent.testAttribute(Qt.WA_DontShowOnScreen):box.setAttribute(Qt.WA_DontShowOnScreen)
    box.setWindowTitle('一隅万象  /  '+title)
    box.setMinimumWidth(width)
    l=QVBoxLayout(box)
    l.setContentsMargins(24,22,24,22)
    l.setSpacing(12)
    label(l,title,'title')
    return box,l


def model_dialog(self,g):
    box,l=dialog(self,'模型配置',574)
    l.setSpacing(6)
    label(l,'兼容 Chat Completions。不会自动切换服务地址。','quiet')
    form=QFormLayout()
    l.addLayout(form)
    url=QLineEdit(g.config['url'])
    model=QLineEdit(g.config['model'])
    key=QLineEdit(g.key)
    key.setEchoMode(QLineEdit.Password)
    for edit in (url,model,key):edit.setMinimumHeight(36)
    url.textChanged.connect(lambda:key.clear())
    form.addRow('Base URL',url)
    form.addRow('模型名称',model)
    form.addRow('API Key',key)
    r=row(l)
    def local(address):
        url.setText(address)
        model.setText(advisor.LOCAL_MODEL)
        key.setText('ollama')
    button(r,'本机 11435',lambda:local(advisor.LOCAL))
    button(r,'Ollama 直连 11434',lambda:local(advisor.DIRECT))
    r=row(l)
    label(r,'演进方向')
    wish=add(r,QComboBox(),1)
    wish.addItem('自动 · 本机默认千问配置优先用已安装的 Gemma 4 E2B','auto')
    wish.addItem('沿用主模型','main')
    wish.addItem('本机 Gemma 4 E2B · '+advisor.WISH_MODEL,advisor.WISH_MODEL)
    wish.setCurrentIndex(max(0,wish.findData(g.config.get('wish_model','auto'))))
    wish.setToolTip('只影响演进方向。本机自动模式由 Gemma 拆句，千问设计造物。外接地址使用主模型。')
    strict=add(l,QCheckBox('约束 JSON 输出格式（服务不支持时可关闭）'))
    strict.setChecked(g.config['strict'])
    auto=add(l,QCheckBox('本次开启自主引导，每 30 步允许模型调整成长方向'))
    auto.setChecked(g.auto)
    terrain_auto=add(l,QCheckBox('本次开启本机自主地形，每 30 步提议一次区域渐变'))
    terrain_auto.setChecked(g.terrain_auto)
    council_auto=add(l,QCheckBox('本次开启本机自主议事，定居后每 30 步评议一次'))
    council_auto.setChecked(g.council_auto)
    customs_auto=add(l,QCheckBox('本次开启聚落自主试行制度与新业，每 8 步由本机模型提案'))
    customs_auto.setChecked(g.customs_auto)
    strategy_auto=add(l,QCheckBox('本次允许本机主模型每 30 步为一处聚落制定两阶段方针'))
    strategy_auto.setChecked(g.strategy_auto)
    r=row(l)
    label(r,'聚落议事模型')
    policy=add(r,QComboBox(),1)
    policy.addItem('沿用本机主模型','')
    policy.addItem('千问 0.8B · 需已安装 '+advisor.SMALL,advisor.SMALL)
    policy.addItem('内置聚落推演 · 离线比较 12 步收益',planning.ID)
    policy.setCurrentIndex(max(0,policy.findData(g.config.get('council_model',''))))
    label(l,'居民日常分工和自治离线运行。主模型规划会读取聚落收支与目标。自主请求仅限本机预设。','quiet',True)
    label(l,'议事只发送本地聚落指标，0.8B 接收水分、植被等级与方针，采用单字母表决。其他任务可发送世界摘要和法则，「预览演进」可发送所选图片和群体概况。密钥仅本次有效。','quiet',True)
    error=label(l,'','gold')
    def apply():
        try:
            config=dict(url=url.text().strip().rstrip('/'),model=model.text().strip(),context=16384,strict=strict.isChecked())
            if wish.currentData()!='auto':config['wish_model']=wish.currentData()
            if policy.currentData():config['council_model']=policy.currentData()
            g.configure(config,key.text().strip(),auto.isChecked(),terrain_auto.isChecked(),council_auto.isChecked(),strategy_auto.isChecked(),customs_auto.isChecked())
            box.accept()
        except (ValueError,OSError) as e:
            error.setText(str(e))
    r=row(l)
    button(r,'取消',box.reject)
    button(r,'保存设置',apply,True)
    self.run_dialog(box)

def law_controls(l,values):
    form=QFormLayout()
    l.addLayout(form)
    mode=QComboBox()
    mode.addItems(MODES)
    mode.setCurrentText(values['mode'])
    form.addRow('世界体系',mode)
    desc=label(l,'','data',True)
    inputs={}
    for k,(lo,hi) in LIMITS.items():
        q=QSpinBox()
        q.setRange(lo,hi)
        q.setSuffix(' ℃' if k=='heat' else ' %')
        q.setValue(values[k])
        inputs[k]=q
        form.addRow(LABELS[k],q)
    def update():
        desc.setText(['自然  ·  水分循环、重力侵蚀、温度与生态承载力约束发展。','仙侠  ·  灵脉隆起高山险峰，滋养植被与异兽，生机凝聚灵气。','玄幻  ·  魔力浸润地脉与土壤水分，水系储存魔能，促进知识增长。','科技  ·  聚落能灌溉并积累技术，开发也会消耗林地。'][mode.currentIndex()])
        inputs['power'].setEnabled(mode.currentIndex()>0)
    mode.currentIndexChanged.connect(update)
    update()
    label(l,'100% 重力约为地球重力。气温为基准值，海拔和纬度会影响局地温度。','quiet',True)
    r=row(l)
    def defaults():
        mode.setCurrentIndex(0)
        for k,q in inputs.items():
            q.setValue(DEFAULT[k])
    button(r,'恢复自然',defaults)
    def laws():
        return dict(mode=mode.currentText(),**{k:q.value() for k,q in inputs.items()})
    return r,laws
