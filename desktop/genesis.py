"""Native previews of the generated mesh and the live custom fields."""
import math
import numpy as np
import moderngl as gl
from PySide6.QtCore import Qt
from PySide6.QtGui import QImage,QPixmap
from PySide6.QtWidgets import QLineEdit,QComboBox,QSpinBox,QFormLayout,QVBoxLayout,QSlider,QLabel
from widgets import add,button,dialog,label,row
import intent,dynamics,morph,sweep


def mesh_data(a):
    if 'morph' in a:
        (v,tri),_,_,_=morph.assemble(morph.key(a['morph']))
        return v[:,:9][tri].reshape(-1,9)
    parts=a['plan'].get('parts',[])
    if any('surface' in p for p in parts):
        return np.concatenate([sweep.surface(p['surface'])[:,:9] for p in parts if 'surface' in p])


def preview(view,line,actions):
    parts=[a for a in actions if 'morph' in a or any('surface' in p for p in a['plan'].get('parts',[]))]
    if not parts or not view.ready:return
    col=QVBoxLayout()
    line.addLayout(col)
    choice=add(col,QComboBox())
    choice.addItems([a['plan']['name'] for a in parts])
    picture=label(col)
    picture.setFixedSize(278,278)
    slider=add(col,QSlider(Qt.Horizontal))
    slider.setRange(-180,180)
    slider.setValue(-55)
    label(col,'拖动滑块旋转 · 成形预览','quiet').setAlignment(Qt.AlignCenter)
    cache={}
    def render():
        item=choice.currentIndex()
        if item not in cache:
            cache.clear()
            data=mesh_data(parts[item])
            xyz=data[:,:3]
            xyz-=(xyz.max(axis=0)+xyz.min(axis=0))*.5
            xyz*=.92/max(np.linalg.norm(xyz,axis=1).max(),.001)
            cache[item]=np.ascontiguousarray(data,'f')
        view.makeCurrent()
        ctx=view.ctx
        old=ctx.fbo
        resources=[]
        try:
            fb=ctx.simple_framebuffer((556,556),components=3)
            resources.append(fb)
            fb.use()
            ctx.enable_only(gl.DEPTH_TEST)
            fb.clear(.043,.119,.166,1.)
            pr=ctx.program(vertex_shader=VERT,fragment_shader=FRAG)
            resources.append(pr)
            pr['yaw'].value=math.radians(slider.value())
            vbo=ctx.buffer(cache[item])
            resources.append(vbo)
            vao=ctx.vertex_array(pr,[(vbo,'3f 3f 3f','pos','normal','pigment')])
            resources.append(vao)
            vao.render()
            data=fb.read(components=3,alignment=1)
            img=QImage(data,556,556,556*3,QImage.Format_RGB888).mirrored()
            picture.setPixmap(QPixmap.fromImage(img).scaled(278,278,Qt.KeepAspectRatio,Qt.SmoothTransformation))
        finally:
            if old is not None:old.use()
            for resource in reversed(resources):resource.release()
            view.doneCurrent()
    slider.valueChanged.connect(render)
    choice.currentIndexChanged.connect(render)
    render()


VERT="""#version 330
in vec3 pos,normal,pigment;
uniform float yaw;
out vec3 rgb;
out vec3 norm;
vec3 turn(vec3 p){
 float c=cos(yaw),s=sin(yaw);
 float z=c*p.x+s*p.y;
 return vec3(-s*p.x+c*p.y,.93*p.z-.367*z,-.93*z-.367*p.z);
}
void main(){
 gl_Position=vec4(turn(pos),1.);
 norm=turn(normal);
 rgb=pigment;
}
"""

FRAG="""#version 330
in vec3 rgb,norm;
out vec4 color;
void main(){
 vec3 n=normalize(norm);
 vec3 l=normalize(vec3(-.5,.75,-.43));
 float sun=max(0.,dot(l,n));
 float rim=pow(max(0.,1.-abs(n.z)),3.);
 vec3 c=rgb*(.38+sun*.82+.16*n.y)+rim*vec3(.10,.16,.18);
 c+=vec3(.17,.16,.13)*pow(max(0.,dot(n,normalize(l+vec3(0,0,-1)))),22.);
 color=vec4(c,1.);
}
"""


def map_image(w,n):
    v=w._fields[n]
    c=np.clip(v/max(.01,float(v.max())),0,1)
    rgb=np.stack([np.interp(c,[0,.4,1],ch) for ch in ([12,24,244],[32,150,211],[48,155,138])],axis=-1)
    rgb[w.height<=w.sea]*=[.64,.72,1.]
    if w._void is not None:rgb[w._void]=[5,12,21]
    data=np.ascontiguousarray(rgb[::-1],'uint8')
    img=QImage(data.data,w.size,w.size,3*w.size,QImage.Format_RGB888)
    return QPixmap.fromImage(img).scaled(245,245,Qt.KeepAspectRatio,Qt.SmoothTransformation)


def physics(win):
    g=win.game
    w=g.world
    box,l=dialog(win,'自定义物理量',765)
    label(l,'每块土地独立积累，随环境和邻地变化。可在演进方向输入「新物理：」加自然语言描述。','data',True)
    pick=add(l,QComboBox())
    pick.addItems(list(w.physics)+['＋ 新建物理量'])
    body=row(l)
    col=QVBoxLayout()
    body.addLayout(col)
    pic=label(col)
    pic.setFixedSize(245,245)
    pic.setAlignment(Qt.AlignCenter)
    legend=label(col,'','quiet')
    legend.setAlignment(Qt.AlignCenter)
    form=QFormLayout()
    body.addLayout(form,1)
    name=QLineEdit()
    name.setMaxLength(12)
    name.setPlaceholderText('自取名称')
    region=QComboBox()
    region.addItems(intent.REGIONS)
    initial=QSpinBox()
    initial.setRange(0,100)
    initial.setSuffix(' %')
    rate=QLineEdit()
    effect=QLineEdit()
    for field in (rate,effect):field.setMaxLength(140)
    target=QComboBox()
    target.addItems(dynamics.OUTPUTS)
    for title,field in zip(('名称','区域','初始值','每步增量','反馈目标','反馈增量'),(name,region,initial,rate,target,effect)):
        form.addRow(title,field)
    label(l,'可读取 '+'、'.join(dynamics.INPUTS)+'及已定义的物理量。支持四则运算、半角括号、邻均、扩散、较大、较小、正弦、绝对值、上坡和下坡。','quiet',True)
    label(l,'物理量范围 0～1。暂停会冻结该量，其他公式仍能读取冻结值。保存已有量时保留当前分布。','quiet',True)
    hint=label(l,'','gold',True)
    controls=row(l)
    def change(action):
        i=pick.currentIndex()
        existing=i<len(w.physics)
        n=pick.currentText() if existing else name.text().strip()
        try:
            if action=='save':
                p=dict(name=n,region=region.currentText(),initial=initial.value(),rate=rate.text().strip(),
                       target=target.currentText(),effect=effect.text().strip())
                dynamics.validate(p,w.physics)
                if not existing and (n in w.physics or len(w.physics)>=dynamics.LIMIT):raise ValueError('名称重复或已有六个物理量')
            if action=='delete':
                refs=[other for other,rule in w.physics.items() if other!=n and any(n in dynamics.parse(rule[k])[1] for k in ('rate','effect'))]
                if refs:raise ValueError('仍被以下物理量引用　'+'、'.join(refs))
                if remove.text()!='确认移除':
                    remove.setText('确认移除')
                    return hint.setText('删除会清除本物理量及其分布，可通过纪事回退。')
            if not g.capture('物理变化前 · '+n):raise ValueError('无法保存回退节点')
            if action=='save':
                if existing:w.physics[n]=dict(p,enabled=w.physics[n]['enabled'])
                else:dynamics.install(w,p)
                msg='更新' if existing else '创立'
            elif action=='delete':
                del w.physics[n]
                del w._fields[n]
                msg='移除'
            else:
                w.physics[n]['enabled']=not w.physics[n]['enabled']
                msg='恢复' if w.physics[n]['enabled'] else '冻结'
            w.record(msg+'物理量 · '+n)
            g.revision+=1
            box.accept()
        except ValueError as err:hint.setText(str(err))
    remove=button(controls,'移除',lambda:change('delete'))
    toggle=button(controls,'冻结',lambda:change('toggle'))
    controls.addStretch()
    button(controls,'关闭',box.reject)
    button(controls,'保存物理量',lambda:change('save'),True)
    def load():
        hint.clear()
        remove.setText('移除')
        new=pick.currentIndex()==len(w.physics)
        n=pick.currentText()
        for f in (toggle,remove):f.setVisible(not new)
        for f in (initial,name,region):f.setEnabled(new)
        if new:
            pic.setText('在右侧定义新物理量\n\n存入世界后可查看分布')
            legend.setText('浅金色表示当前高值区')
            name.clear()
            region.setCurrentIndex(0)
            initial.setValue(0)
            rate.clear()
            rate.setPlaceholderText('例　0.04*植被-0.01*月露')
            effect.clear()
            effect.setPlaceholderText('例　0.01*月露')
            return
        p=w.physics[n]
        name.setText(n)
        region.setCurrentText(p['region'])
        initial.setValue(p['initial'])
        rate.setText(p['rate'])
        effect.setText(p['effect'])
        target.setCurrentText(p['target'])
        pic.setPixmap(map_image(w,n))
        toggle.setText('冻结' if p['enabled'] else '恢复')
        a=w._fields[n]
        legend.setText(f'上北下南　峰值 {a.max():.4f}　均值 {a.mean():.4f}')
    pick.currentIndexChanged.connect(load)
    load()
    if win.run_dialog(box):
        win.refresh()
        win.autosave()
        win.toast(w.log[0][1])


def editable(a):
    return a['kind']=='物理' or 'morph' in a or any('surface' in d for d in a['plan'].get('parts',[]))


def tune(win,path):
    """Edit only independent generating parameters, then revalidate the full sequence."""
    from copy import deepcopy
    from PySide6.QtWidgets import QTabWidget,QWidget,QGridLayout,QCheckBox
    import wishes
    box,l=dialog(win,'调整生成细节',635)
    tabs=add(l,QTabWidget())
    edits=[]
    draft=deepcopy(path)
    def section(title,fields,data):
        page=QWidget()
        layout=QGridLayout(page)
        for i,(key,caption,bounds) in enumerate(fields):
            v=data[key]
            if type(v)==bool:
                q=QCheckBox()
                q.setChecked(v)
                read=q.isChecked
            elif type(v)==int:
                q=QSpinBox()
                q.setRange(*bounds)
                q.setValue(v)
                read=q.value
            elif bounds:
                q=QComboBox()
                q.addItems(bounds)
                q.setCurrentText(v)
                read=q.currentText
            else:
                q=QLineEdit(v)
                q.setMaxLength(140)
                read=q.text
            row_index,col=divmod(i,2) if len(fields)>6 else (i,0)
            layout.addWidget(QLabel(caption),row_index,2*col)
            layout.addWidget(q,row_index,2*col+1)
            edits.append((data,key,read))
        tabs.addTab(page,title)
    for a in draft['actions']:
        p=a['plan']
        if a['kind']=='物理':
            section(p['name'],[('initial','初值 %',(0,100)),('rate','每步增量',None),('target','反馈目标',dynamics.OUTPUTS),('effect','反馈增量',None)],p)
        if 'morph' in a:
            fields=morph.fields()
            labels=dict(length='躯干长 cm',legPairs='足的对数',legLength='足高 cm',wingPairs='翼的对数',span='单翼长 cm',
                        horns='角的数量',tails='尾的数量',tailLength='尾长 cm',neck='颈长 cm',body='主色',accent='点缀色',diet='食性')
            section(p['name'],[(key,caption,(fields[key]['minimum'],fields[key]['maximum']) if fields[key]['type']=='integer'
                     else fields[key].get('enum')) for key,caption in labels.items()],a['morph'])
        for i,d in enumerate(p.get('parts',[])):
            if 'surface' in d:
                section(p['name']+' · '+str(i+1),[('copies','副本数',(1,12)),('turns','环绕角度',(-1440,1440)),
                   ('twist','截面扭转',(-1080,1080)),('color','颜色',None),('glow','发光',None)],d['surface'])
    error=label(l,'确认后返回预览，重新核对效果。颜色使用 #RRGGBB。','quiet',True)
    def apply():
        for obj,key,read in edits:obj[key]=read()
        try:
            known=list(win.game.world.physics)
            for a in draft['actions']:
                if a['kind']=='物理':
                    dynamics.validate(a['plan'],known)
                    known.append(a['plan']['name'])
                if 'morph' in a:
                    d=a['morph']
                    a['plan']['form']='飞鸟' if d['wingPairs'] else ('狼' if d['diet']=='捕食' else '鹿')
            wishes.validate(draft)
        except ValueError as e:return error.setText(str(e))
        path['actions']=draft['actions']
        box.accept()
    r=row(l)
    r.addStretch()
    button(r,'取消',box.reject)
    button(r,'更新预览',apply,True)
    win.run_dialog(box)
