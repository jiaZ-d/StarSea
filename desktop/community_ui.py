"""Inspect simulated communities without changing the observation clock."""
from html import escape
from PySide6.QtWidgets import QWidget,QVBoxLayout,QComboBox,QTabWidget,QTextBrowser,QLineEdit
import numpy as np
import civic
import institutions
import weave
import cultures
import foodweb
import economy
import journeys
import expedition_view
import residents as r
from rules import UNIT
from widgets import add,row,button,label,dialog

RANK=('氏族','城邦','邦国')
JOBINFO='居民分工按年龄、经历和本地需要调整。点击「查看住址」可定位到住宅所在的地面区域。'


def ledger(t):
    html='<table width="100%" cellspacing="3" cellpadding="5">'
    html+='<tr bgcolor="#204357">'+''.join(f'<th>{k}</th>' for k in ('资源','期初','产出','净交换','消耗与损耗','结余'))+'</tr>'
    for j,k in enumerate(economy.STOCKS):
        data=[t[field][j] for field in ('opening','output','exchange','used')]+[t[k]]
        html+='<tr bgcolor="#143244"><td>'+economy.TITLES[j]+'</td>'
        html+=''.join(f'<td align="center">{v:+.1f}</td>' if i==2 else f'<td align="center">{v:.1f}</td>' for i,v in enumerate(data))+'</tr>'
    return html+'</table>'


def history(w,t):
    data=w.civic
    lines=[]
    if t:
        for rel in data['ties'].values():
            if t['id'] not in rel['pair']:continue
            other=civic.lookup(w,sum(rel['pair'])-t['id'])
            if other:lines.append(f"{escape(other['name'])}　{escape(rel['state'])}    ·    交换 {rel['goods']:.1f} 份    ·    摩擦 {rel['tension']} / 100")
    result=['<b style="color:#f5d194">往来与边境</b>',*(lines or ['尚无相接的陆路。']),'','<b style="color:#f5d194">各地大事</b>']
    result.extend(f'{year:,} 年　{escape(text)}' for year,uid,text in data['journal'][:25])
    if data['departed']:
        result.extend(['','<b style="color:#f5d194">近期离册节选</b>'])
        result.extend(f'{year:,} 年　{r.name(w,uid)}  #{uid}　{age} 岁　{why}' for uid,year,age,why in data['departed'][:12])
    return '<br>'.join(result)


def show(win,uid=None,proposed=None,reason='',draft=None,invention=None):
    g=win.game
    w=g.world
    jobs_list=weave.names(w)
    towns=cultures.all_groups(w)
    a=w._citizens
    box,l=dialog(win,'万族文明',780)
    box.resize(806,586)
    l.setSpacing(9)
    if not len(a) and not towns and not w.civic['total_deaths']:
        label(l,'尚无人群定居。','gold')
        label(l,'人群需要适生时间、水草和可以落脚的缓坡。居民出现后这里会显示名册，部落形成后可查看聚落、收支和方针。','quiet',True)
        button(l,'返回世界',box.accept)
        return win.run_dialog(box)
    top=row(l)
    locations=add(top,QComboBox(),1)
    for t in towns:
        if 'owner' in t:
            locations.addItem(f"{t['name']}  ·  生灵文明    {t['count']} 名成员",t['id'])
            continue
        locations.addItem(f"{t['name']}  ·  {RANK[t['rank']]}    {t['count']} 人",t['id'])
    locations.addItem('散居人群    '+str(int((a[:,r.TOWN]==0).sum()))+' 人',0)
    if uid is not None:locations.setCurrentIndex(max(0,locations.findData(uid)))
    label(top,f"人间在册 {len(a):,}    本步新增 {w.civic['births']:,}    离册 {w.civic['lost']:,}",'quiet')
    tabs=add(l,QTabWidget(),1)
    def tab(name):
        page=QWidget()
        tabs.addTab(page,name)
        col=QVBoxLayout(page)
        col.setContentsMargins(14,12,14,12)
        return col
    daily=tab('聚落与收支')
    overview=add(daily,QTextBrowser(),1)
    people=tab('居民名册')
    filters=row(people)
    search=add(filters,QLineEdit(),1)
    search.setPlaceholderText('按姓名或编号查找本地居民')
    role=add(filters,QComboBox())
    role.addItems(['全部分工',*jobs_list])
    selection=add(people,QComboBox())
    biography=add(people,QTextBrowser(),1)
    hint=label(people,JOBINFO,'quiet',True)
    road=tab('往来与大事')
    line=row(road)
    routes=add(line,QComboBox(),1)
    for trip in journeys.active(w):
        routes.addItem(expedition_view.status(trip),trip['id'])
    if not routes.count():routes.addItem('当前无在途队伍，可选择出现时暂停')
    def follow():
        trip=journeys.find(w,routes.currentData())
        if trip:
            win.view.follow_trip(trip)
            box.accept()
    button(line,'跟随队伍',follow,True).setEnabled(bool(routes.currentData()))
    line=row(road)
    label(line,'观察下一次','quiet')
    def watch(kind):
        g.watch=kind
        box.accept()
        win.toast(('遇到'+kind+'将暂停并跟随。'+('请点继续演化。' if g.paused else '')) if kind else '已取消等候')
    for kind in ('商队','军队'):
        button(line,'遇'+kind+'暂停',lambda k=kind:watch(k))
    button(line,'取消等候',lambda:watch(None)).setEnabled(bool(g.watch))
    detail=label(road,'','data',True)
    def logistics():
        unit=journeys.find(w,routes.currentData())
        if not unit:detail.hide()
        elif unit['kind']=='商队':
            detail.setText(f"距交割还需 {unit['duration']-unit['tick']} 小时。离开面板后可在左侧逐小时推进。")
        else:
            from collections import Counter
            from skirmish import ACTION
            lines=[]
            for i,side in enumerate(unit['ranks']):
                acts=Counter(p[ACTION] for p in side)
                state='　'.join(f'{s} {n}' for s,n in acts.items())
                lines.append(f"{unit['names'][i]}　{state}　·　战殁 {unit['casualties'][i]}　撤离 {unit['routed'][i]}")
            detail.setText('\n'.join(lines))
    routes.currentIndexChanged.connect(logistics)
    logistics()
    notes=add(road,QTextBrowser(),1)
    gov=tab('治理方针')
    current=label(gov,'','data',True)
    label(gov,'每阶段 6 步，期满后恢复自治。方针改变居民分工意愿，实际产出仍取决于劳力和资源。','quiet',True)
    controls=row(gov)
    choices=[]
    for title in ('先','再'):
        label(controls,title,'gold')
        choice=add(controls,QComboBox(),1)
        choice.addItems(civic.POLICIES)
        choices.append(choice)
    label(gov,'屯田促进耕作，工造增加采矿和制器，通商提高交易能力，守土加强防卫，兴学促进知识传授。','quiet',True)
    advice=label(gov,'','gold',True)
    gov.addStretch()
    label(gov,'主模型会收到聚落汇总、成长目标与世界体系。点击后暂停，提案由你决定是否采纳。','quiet',True)
    family=tab('世代')
    label(family,f"累计出生 {w.civic['total_births']:,} 人    ·    累计离册 {w.civic['total_deaths']:,} 人",'data')
    archive=w._kin
    controls=row(family)
    query=add(controls,QLineEdit(),1)
    query.setPlaceholderText('输入居民编号追溯抚育关系')
    query.setMaxLength(20)
    cursor=archive.first+len(archive.years)-1
    def browse(top=None,trace=False):
        nonlocal cursor
        end=archive.first+len(archive.years)-1
        if not archive.first:
            register.setPlainText('初代以前无档案。尚未记录新生儿。')
            return
        cursor=max(archive.first,min(end,top if top is not None else end))
        left=max(archive.first,cursor-63)
        older.setEnabled(left>archive.first)
        newer.setEnabled(cursor<end)
        if trace:
            key=query.text().strip().lstrip('#')
            if not key.isdecimal() or not archive.get(int(key)):
                register.setPlainText(f'请输入已有出生记录的编号 #{archive.first} 至 #{end}。初代及旧档未保留的记录无法追溯。')
                return
            items=archive.ancestors(int(key))
        else:items=(archive.get(i) for i in range(cursor,left-1,-1))
        lines=[]
        for year,child,parent,age,why in items:
            status=f'{year+age:,} 年{why} · {age} 岁' if why else ('在册' if np.any(a[:,r.ID]==child) else '旧档离册年份不详')
            lines.append(f'{year:,} 年生　{r.name(w,child)} #{child}　·　抚育者 {r.name(w,parent)} #{parent}　·　{status}')
        register.setPlainText('\n\n'.join(lines))
    button(controls,'追溯',lambda:browse(trace=True),True)
    query.returnPressed.connect(lambda:browse(trace=True))
    older=button(controls,'更早',lambda:browse(cursor-64))
    newer=button(controls,'较晚',lambda:browse(cursor+64))
    button(controls,'最新',browse)
    label(family,f'收录 {len(archive.years):,} 次出生。每页 64 人，追溯时可接着输入末行抚育者编号。','quiet',True)
    register=add(family,QTextBrowser(),1)
    browse()
    actions=row(gov)
    foot=row(l)
    def town():return civic.lookup(w,locations.currentData())
    trials=tab('制度试验')
    label(trials,'本机模型可拟订多期条款，留空也能提案。到「模型配置」开启自动试行。','quiet',True)
    paper=add(trials,QTextBrowser(),1)
    info=label(trials,'','gold',True)
    inputs=row(trials)
    wish=add(inputs,QLineEdit(),1)
    wish.setMaxLength(500)
    wish.setPlaceholderText('写下愿景或约束，例如让两地轮流承担运输')
    def propose():
        try:g.ask('customs',text=wish.text().strip(),uid=town()['id'])
        except ValueError as exc:
            info.setText(str(exc))
            return
        g.paused=True
        box.accept()
        win.toast('本机模型正在拟订制度')
        win.refresh()
    def apply_trial(stop=False):
        try:g.institution(town()['id'],draft,reason,stop=running.currentIndex() if stop else None)
        except ValueError as exc:
            info.setText(str(exc))
            return
        box.accept()
        win.refresh()
        if win.save():win.toast(w.log[0][1])
    compose=button(inputs,'本机拟订',propose,True)
    manage=row(trials)
    running=add(manage,QComboBox(),1)
    stop=button(manage,'终止选中制度',lambda:apply_trial(True))
    accept=button(manage,'采纳试行',apply_trial,True)
    arts=tab('新业')
    label(arts,'居民可以开创新职业，物资可继续加工。每期按阶段和条件执行一项交互，送达后才履约。','quiet',True)
    protocols=add(arts,QTextBrowser(),1)
    news=label(arts,'','gold',True)
    top_art=row(arts)
    vision=add(top_art,QLineEdit(),1)
    vision.setMaxLength(500)
    vision.setPlaceholderText('想要什么职业、物资或社会关系？留空由当地居民构想')
    def imagine():
        try:g.ask('innovation',text=vision.text().strip(),uid=town()['id'])
        except ValueError as exc:
            news.setText(str(exc))
            return
        g.paused=True
        box.accept()
        win.toast('本机模型正在构想新业')
        win.refresh()
    def change_art(switch=False):
        try:g.innovate(town()['id'],invention,toggle=industries.currentIndex() if switch else None)
        except ValueError as exc:
            news.setText(str(exc))
            return
        box.accept()
        win.refresh()
        if win.save():win.toast(w.log[0][1])
    compose_art=button(top_art,'构想新业',imagine,True)
    management=row(arts)
    industries=add(management,QComboBox(),1)
    suspend=button(management,'停办 / 恢复',lambda:change_art(True))
    approve=button(management,'采纳新业',change_art,True)
    def goto(xy):
        win.view.tracked=win.view.landmark=None
        win.view.leave_walk()
        win.view.shrine=win.view.expedition=None
        win.view.destination[:2]=xy[0]/UNIT,xy[1]/UNIT
        win.view.desired=.075
        win.view.pitch=.84
        box.accept()
    def view():
        if town() and "owner" in town():
            win.view.follow(town()["owner"])
            box.accept()
            return
        if tabs.currentIndex()==1:
            i=selection.currentData()
            if i is not None:goto(a[i,[r.X,r.Y]])
        elif town():goto(town()['xy'])
    def govern(stop=False):
        t=town()
        if not t:return
        plan=[c.currentText() for c in choices]
        suggested=t['id']==uid and proposed==plan
        g.govern(t['id'],None if stop else plan,reason if suggested else '手动安排','主模型' if suggested else '玩家')
        box.accept()
        win.refresh()
        if win.save():win.toast(w.log[0][1])
    def ask():
        try:g.ask('strategy',uid=town()['id'])
        except ValueError as exc:
            advice.setText(str(exc))
            return
        g.paused=True
        box.accept()
        win.toast('主模型正在制定聚落方针')
        win.refresh()
    auto=button(actions,'恢复自治',lambda:govern(True))
    auto.setToolTip('终止当前计划，同时关闭本次主模型自动规划')
    button(actions,'主模型规划',ask)
    button(actions,'采纳十二步方针',govern,True)
    button(foot,'返回世界',box.reject)
    locate=button(foot,'前往聚落',view,True)
    def navigation():
        home=tabs.currentIndex()==1
        locate.setText('查看住址' if home else '追踪族群' if town() and 'owner' in town() else '前往聚落')
        locate.setEnabled(selection.currentIndex()>=0 if home else bool(town()))
    def person():
        navigation()
        i=selection.currentData()
        if i is None:
            biography.setPlainText('未找到符合条件的居民。')
            return
        p=a[i]
        def contact(key):
            ident=int(p[key])
            if not ident:return '暂无记录'
            alive=np.any(a[:,r.ID]==ident)
            return f'{r.name(w,ident)}  #{ident}'+('' if alive else '（已离册）')
        memory='、'.join(v for j,v in enumerate(r.MEMORIES) if p[r.MEM]&(1<<j)) or '尚无特别经历'
        biography.setPlainText(f"{r.name(w,p[r.ID])}    #{p[r.ID]}     ·     {jobs_list[p[r.JOB]]}\n\n"
            f"出生于 {p[r.BORN]:,} 年    ·    {w.year-p[r.BORN]} 岁    ·    当前寿元 {p[r.SPAN]} 年\n"
            f"住址   ({p[r.X]}, {p[r.Y]})     抚育长辈   {contact(r.KIN)}\n"
            f"亲友   {contact(r.FRIEND)}\n\n经历    {memory}"+
            (f"\n最近新增经历于 {p[r.WHEN]:,} 年" if p[r.WHEN] else ''))
    def listing():
        indices=np.flatnonzero(a[:,r.TOWN]==locations.currentData())
        if role.currentIndex()>0:indices=indices[a[indices,r.JOB]==role.currentIndex()-1]
        query=search.text().strip().lstrip('#')
        selection.blockSignals(True)
        selection.clear()
        for i in indices:
            p=a[i]
            name=r.name(w,p[r.ID])
            if query and query not in name and query!=str(p[r.ID]):continue
            selection.addItem(f"{name}    #{p[r.ID]}    {w.year-p[r.BORN]} 岁    ·    {jobs_list[p[r.JOB]]}",int(i))
            if selection.count()>=350:break
        selection.blockSignals(False)
        hint.setText('显示前 350 位，输入姓名或完整编号可查找更多。' if selection.count()==350 else JOBINFO)
        person()
    def refresh():
        t=town()
        notes.setHtml(history(w,t))
        clan=bool(t and 'owner' in t)
        tabs.setTabEnabled(1,not clan)
        tabs.setTabEnabled(4,not clan)
        tabs.setTabEnabled(3,bool(t) and not clan)
        if clan and tabs.currentIndex() in (1,3,4):tabs.setCurrentIndex(0)
        tabs.setTabEnabled(5,bool(t))
        tabs.setTabEnabled(6,bool(t))
        vision.clear()
        wish.clear()
        navigation()
        listing()
        if not t:
            overview.setPlainText('这些居民生活在聚落管辖区之外，按当地水土维持生计。形成连通聚落后才会参与公共仓储、贸易和治理。')
            return
        works=t.get('works',[])
        preview_art=bool(invention and t['id']==uid)
        text=weave.report(w,t)
        if preview_art:
            text='模型设想 · '+reason+'（仅按下列条款结算）'+'\n'+'\n'.join(weave.describe(invention))+'\n\n现有新业\n'+text
        protocols.setPlainText(text)
        industries.clear()
        industries.setPlaceholderText('暂无新业')
        industries.addItems([w.civic['arts'][x['id']]['job']+(' · 运作中' if x['enabled'] else ' · 停办') for x in works])
        if works:industries.setCurrentIndex(0)
        suspend.setEnabled(bool(works))
        approve.setVisible(preview_art)
        compose_art.setEnabled(not g.busy and len(works)<weave.LOCAL_LIMIT)
        news.setText('民用会拆用原料或辅助下期分工。权益按履约结算，停办后库存保留。')
        plans=t.get('customs',[])
        running.clear()
        running.addItems([p['plan']['name'] for p in plans])
        if plans:running.setCurrentIndex(0)
        stop.setEnabled(bool(plans))
        running.setPlaceholderText('暂无试行中的制度')
        compose.setEnabled(len(plans)<3 and not g.busy)
        preview=bool(draft and t['id']==uid)
        accept.setVisible(preview)
        if preview:
            sample={}
            institutions.adopt(sample,draft,'待采纳',reason)
            paper.setPlainText('提案预览\n'+institutions.describe(sample).partition('\n')[2]+'\n\n当前聚落\n'+institutions.describe(t))
        else:
            paper.setPlainText(institutions.describe(t))
        info.setText(('自动试行已开启' if g.customs_auto else '自动试行已关闭')+'　·　福祉为同期变化，多个因素会共同影响结果。')
        effect=escape('、'.join(p['plan']['name'] for p in plans) or '居民自主调整分工')
        occupations=cultures.ROLES+jobs_list[len(r.JOBS):] if clan else jobs_list
        jobs='　'.join(f'{job} {count}' for job,count in zip(occupations,t['jobs']) if count)
        if clan:
            herd=w.wildlife[t['owner']]
            overview.setHtml(f"""<b style="color:#f6d492">{escape(t['name'])}　·　{t['count']} 名成员　·　灵智 {herd['insight']:.0%}</b>
            <p>{escape(foodweb.report(herd))}</p><p>{cultures.observe(w,t)}</p>
            <p>共同分工　{escape(jobs)}　其余成员维持日常生活</p>{ledger(t)}
            <p>制度试验　{escape('、'.join(p['plan']['name'] for p in plans) or '自主分工')}　·　由实际种群组成，随栖息地迁移。可在「新业」查看技艺，在「制度试验」查看条款。</p>""")
            return
        sects='、'.join(t['sects']) or '无'
        ruler=r.name(w,t['leader']) if t['leader'] else '暂由众人'
        season='　'.join(f'{s} {food:.0%}/{heat:.0%}' for s,(food,heat) in zip('春夏秋冬',t.get('seasons',[])))
        overview.setHtml(f"""<b style="color:#f6d492">{t['law']}　·　{ruler}主事　·　信任 {t['trust']:.0%}　·　{t['policy']}</b>
        <p>{escape(jobs)}</p>{ledger(t)}
        <p>{cultures.observe(w,t)}</p><p>本地应对　{t.get("response_text","待下一期评估")}</p><p>末年口粮 / 供暖满足率　{season or "下一期统计"}</p>\n        <p style="color:#91e0d1">本期缺粮 {t['hunger']:.1%}　·　工具 {t['tools']:.1f}　·　矿脉余量 {t['deposit']:.1f}　·　下期承载损失 {t['pressure']:.1%}</p>
        <p>制度影响　{effect}　·　辖内山门　{escape(sects)}<br>粮食和燃料用于生活，燃料与矿石制成工具。发出即扣存，抵达才入账。</p>""")
        o=t['order']
        current.setText('当前执行　'+t['policy']+'　·　'+t['reason']+('\n已排定　'+' → '.join(o['choices'])+f"　余 {o['left']} 步" if o else ''))
        auto.setEnabled(bool(o) or g.strategy_auto)
        proposal=proposed if uid==t['id'] else None
        scores=civic.priorities(t)
        picks=proposal or (o['choices'] if o else sorted(scores,key=scores.get,reverse=True)[:2])
        for j,choice in enumerate(choices):choice.setCurrentText(picks[j])
        advice.setText('主模型提案　'+reason if proposal else '可修改上方两阶段安排，采纳后下一步开始执行。')
    locations.currentIndexChanged.connect(refresh)
    tabs.currentChanged.connect(navigation)
    selection.currentIndexChanged.connect(person)
    search.textChanged.connect(listing)
    role.currentIndexChanged.connect(listing)
    refresh()
    if proposed:tabs.setCurrentIndex(3)
    if draft:tabs.setCurrentIndex(5)
    if invention:tabs.setCurrentIndex(6)
    win.run_dialog(box)
