"""Desktop game session. Only the simulation thread may mutate a world."""
from pathlib import Path
import time
import json
import queue
import threading
import secrets
import numpy as np
from simulation import World, FOCUS, valid_laws
from cosmos import Cosmos
import advisor
import institutions
import weave
import cultures
import council
import civic
import journeys
import rules
import planning
import firmament
import intent
import landform
import scenery
import creation
import vision
import wishes
import chronicle
from timeline import Timeline


class ModelProfile:
    """Menu settings do not require creating or opening a world."""
    def __init__(self,settings):
        self.settings=Path(settings)
        self.auto=self.terrain_auto=self.council_auto=self.strategy_auto=self.customs_auto=False
        self.revision=0
        self.config=advisor.CONFIG.copy()
        if self.settings.exists():
            try:
                config=json.loads(self.settings.read_text(encoding='utf8'))
                if not isinstance(config,dict) or not isinstance(config.get('url'),str) or not isinstance(config.get('model'),str):raise ValueError
                advisor.endpoint(config['url'])
                self.config={k:config[k] for k in advisor.CONFIG}
                if config.get('wish_model') in ('main',advisor.WISH_MODEL):
                    self.config['wish_model']=config['wish_model']
                if config.get('council_model') in (advisor.SMALL,planning.ID):
                    self.config['council_model']=config['council_model']
            except (OSError,ValueError,KeyError,TypeError):
                pass
        self.key='ollama' if self.config['url'] in (advisor.LOCAL,advisor.DIRECT) else ''

    def inherit(self,profile):
        self.settings=profile.settings
        self.config=profile.config.copy()
        self.key=profile.key
        self.auto=profile.auto
        self.terrain_auto=profile.terrain_auto
        self.council_auto=profile.council_auto
        self.strategy_auto=profile.strategy_auto
        self.customs_auto=profile.customs_auto

    def configure(self,config,key,auto,terrain_auto=False,council_auto=False,strategy_auto=False,customs_auto=False):
        if auto or terrain_auto or strategy_auto or customs_auto or (council_auto and config.get('council_model')!=planning.ID):
            advisor.require_local(config)
        advisor.endpoint(config['url'])
        if not config['model'].strip():
            raise ValueError('模型名称不能为空')
        from storage import write_json
        write_json(self.settings,config)
        self.config,self.key,self.auto=config,key,auto
        self.terrain_auto=terrain_auto
        self.council_auto=council_auto
        self.strategy_auto=strategy_auto
        self.customs_auto=customs_auto
        self.revision+=1

class Session(ModelProfile):
    def __init__(self,folder,seed=42,laws=None):
        self.folder=Path(folder)
        self.folder.mkdir(parents=True,exist_ok=True)
        self.savefile=self.folder/'world.npz'
        super().__init__(self.folder/'model.json')
        self.speed=1
        self.watch=self.encounter=None
        self.event_watch=self.event_hit=None
        self.phase=0.
        self.busy=None
        self.answers=queue.SimpleQueue()
        self.save_error=False
        self._save_lock=threading.Lock()
        self._save_pending=None
        self._save_busy=False
        self.world=World.load(self.savefile) if self.savefile.exists() else World(seed,laws)
        self.space=Cosmos(self.world.seed+231)
        self.space.evolve(self.world.year)
        self.timeline=Timeline(self.folder,self.world)
        if not self.world.nodes:
            self.capture('旧档接续' if self.savefile.exists() else '方地初凝')

    @property
    def paused(self):
        return self.world.paused

    @paused.setter
    def paused(self,value):
        if self.world.paused!=value:
            self.world.paused=value
            if not value:self.event_hit=None
            if value and self.busy and self.busy[3]:
                self.revision+=1

    def capture(self,title,events=()):
        try:
            return self.timeline.capture(self.world,title,events)
        except OSError:
            self.save_error=True

    def rewind(self,key,backup=False):
        if not self.flush():
            raise OSError('存档仍在写入，请稍后重试。')
        restored=self.timeline.restore(self.world,key,self.savefile,backup)
        self.world=restored
        self.space=Cosmos(restored.seed+231)
        self.space.evolve(restored.year)
        self.auto=False
        self.terrain_auto=False
        self.council_auto=self.strategy_auto=self.customs_auto=False
        self.busy=None
        self.watch=self.encounter=None
        self.event_watch=self.event_hit=None
        self.phase=0.
        self.revision+=1

    def transform(self,plan):
        old=len(self.world.events)
        xy=intent.apply(self.world,plan)
        self.revision+=1
        events=self.world.events[old:]
        self.capture(events[0]['title'] if events else self.world.log[0][1],events)
        return xy

    def save(self):
        """Blocking save. Used where the file must exist on return."""
        if not self.flush():
            raise OSError('存档仍在写入，请稍后重试。')
        self.world.save(self.savefile)

    def save_async(self):
        """Queue a save and return; the disk write happens on a worker thread.

        Only the latest snapshot is kept, so a slow disk cannot make the
        simulation wait and cannot build up a backlog.
        """
        snapshot=self.world.snapshot()
        with self._save_lock:
            self._save_pending=snapshot
            if self._save_busy:
                return
            self._save_busy=True
        threading.Thread(target=self._write_saves,daemon=True).start()

    def _write_saves(self):
        while True:
            with self._save_lock:
                snapshot=self._save_pending
                self._save_pending=None
                if snapshot is None:
                    self._save_busy=False
                    return
            try:
                self.world.write(snapshot,self.savefile)
            except OSError:
                self.save_error=True

    def flush(self,timeout=8.0):
        deadline=time.monotonic()+timeout
        while True:
            with self._save_lock:
                if not self._save_busy and self._save_pending is None:
                    return True
            if time.monotonic()>deadline:
                return False
            time.sleep(.01)

    def reset(self,laws):
        self.save()
        backup=self.folder/f'{self.world.seed}-{time.time_ns()}.npz'
        self.savefile.replace(backup)
        self.world=World(secrets.randbelow(2**31),laws)
        self.timeline=Timeline(self.folder,self.world)
        self.capture('方地初凝')
        self.space=Cosmos(self.world.seed+231)
        self.watch=self.encounter=None
        self.event_watch=self.event_hit=None
        self.phase=0.
        self.revision+=1
        self.auto=False
        self.terrain_auto=False
        self.council_auto=self.strategy_auto=self.customs_auto=False
        self.busy=None
        self.save()

    def set_laws(self,value):
        if not valid_laws(value):
            raise ValueError('无效参数')
        changed=value['mode']!=self.world.laws['mode']
        self.world.laws=value.copy()
        self.world._climate=None
        if changed:
            self.world.reshape(value['mode'])
        self.world.record('{mode} · 降雨 {rain}%  气温 {heat}℃  重力 {gravity}%  强度 {power}%'.format(**value))
        self.revision+=1
        self.capture('法则 · '+self.world.log[0][1])

    def shape_terrain(self,value):
        if not .2<=value<=2.0:
            raise ValueError('地形起伏请取 20% 至 200%')
        self.world.recast(float(value))
        self.revision+=1
        self.capture(self.world.log[0][1])

    def relief(self,region,action,rule):
        landform.change(self.world,region,action,rule)
        self.revision+=1
        self.capture(self.world.log[0][1])

    def realize(self,plan,text):
        """Only accept a validated staged proposal for automatic execution."""
        creation.validate(plan)
        if 'stages' not in plan:
            raise ValueError('缺少演化路径，世界未改动')
        if any(o['plan']['name']==plan['name'] for o in self.world.creations):
            raise ValueError('已有同名愿景，请在「我的造物」中查看或修改。')
        if len(self.world.creations)>=32:
            raise ValueError('本世界已有 32 个造物')
        if not self.capture('愿景前 · '+plan['name']):
            raise ValueError('回退节点未能写入，世界未改动。')
        return self.create(plan,text)

    def create(self,plan,text):
        obj=creation.create(self.world,plan,text)
        self.revision+=1
        self.capture(self.world.events[-1]['title'],self.world.events[-1:])
        return obj

    def change_creation(self,index,plan=None):
        w=self.world
        if not 0<=index<len(w.creations):
            raise ValueError('找不到该造物，请重新选择。')
        old=w.creations[index]
        name=old['plan']['name']
        obj=creation.updated(w,index,plan) if plan is not None else None
        action='修改' if obj else '删除'
        if not self.capture(action+'前 · '+name):
            raise ValueError('没有写入回退节点，已保留原造物。请检查存档目录。')
        if obj:
            w.creations[index]=obj
            story='新设计已生效，保留生长进度和已积累的属性。'
            if plan['name']!=name:story='已更名为「'+plan['name']+'」。'+story
        else:
            del w.creations[index]
            story='造物和关联规则已移除，过去产生的影响保留。'
        event_id=('edited-' if obj else 'deleted-')+str(old['id'])+'-'+str(len(w.events))
        chronicle.emit(w,event_id,(obj or old)['xy'],action+' · '+name,story)
        self.revision+=1
        self.capture(w.events[-1]['title'],w.events[-1:])
        return obj

    def interact(self,index,returning=False):
        w=self.world
        o=w.creations[index]
        p=o['plan']
        if not returning and vision.barrier(self.world,o):
            raise ValueError(vision.barrier(self.world,o))
        if not creation.ready(o) or not p['action'] or (returning and not p['destination']):
            raise ValueError('造物尚未开放此操作')
        if returning:
            creation.trigger(w,o,'返回')
        else:
            creation.trigger(w,o,'使用')
            if p['destination']:
                creation.trigger(w,o,'抵达')
        w.record(p['name']+' · '+('返回' if returning else p['action']))
        self.revision+=1

    def sculpt(self,plan,delta):
        scenery.begin(self.world,plan,delta)
        self.revision+=1
        self.capture(self.world.log[0][1])

    def guide(self,text,scores):
        focus=intent.focus_name(scores)
        w=self.world
        w.focus=focus
        w.custom=scores.copy() if focus=='自定义' else None
        w.goal=text.strip()[:500]
        title='成长方向 · '+intent.strength_text(scores)
        w.record(title+'  '+w.goal)
        self.auto=False
        self.revision+=1
        self.capture(title)

    def direct(self,focus,reason=''):
        if focus not in FOCUS:
            raise ValueError('无效方向')
        self.world.focus=focus
        self.world.custom=None
        self.world.goal=''
        self.world.record(('模型建议 · ' if reason else '主动引导 · ')+focus+' '+reason)
        self.revision+=1
        if not reason:
            self.capture('成长方向 · '+focus)

    def resolve_council(self,xy,action,reason=''):
        if action is None:
            if not self.world.project:return
            council.finish(self.world,'玩家终止')
        else:
            council.start(self.world,xy,action,reason)
        self.revision+=1
        self.capture(self.world.log[0][1])

    def govern(self,uid,choices=None,reason='',source='玩家'):
        t=civic.lookup(self.world,uid)
        if not t:raise ValueError('聚落已消散')
        if choices is None:
            t['order']=None
            self.world.record(t['name']+'恢复本地自治。')
            self.strategy_auto=False
        else:
            civic.enact(self.world,uid,choices,reason,source)
            self.world.record(t['name']+' · '+source+'方针 · '+' → '.join(choices))
        self.revision+=1
        self.capture(self.world.log[0][1])

    def innovate(self,uid,plan=None,automatic=False,toggle=None):
        t=civic.lookup(self.world,uid)
        if not t:raise ValueError('该聚落已消散')
        if toggle is None:
            weave.register(self.world,t,plan,'自主拟订' if automatic else '玩家采纳')
            text='创设'+plan['job']+' · '+plan['charter']
        else:
            if not 0<=toggle<len(t.get('works',[])):raise ValueError('请选择一项新业')
            x=t['works'][toggle]
            x['enabled']=not x['enabled']
            text=('恢复' if x['enabled'] else '停办')+self.world.civic['arts'][x['id']]['charter']
        self.world.record(t['name']+' · '+text)
        self.revision+=1
        self.capture(self.world.log[0][1])

    def institution(self,uid,plan=None,reason='',automatic=False,stop=None):
        t=civic.lookup(self.world,uid)
        if not t:raise ValueError('该聚落已消散')
        if stop is not None:
            trials=t.get('customs',[])
            if not 0<=stop<len(trials):raise ValueError('试行已结束')
            item=trials.pop(stop)
            title='终止了'+item['plan']['name']
        else:
            institutions.adopt(t,plan,'自主提案' if automatic else '玩家采纳',reason)
            title='开始试行'+plan['name']
        self.revision+=1
        self.world.record(t['name']+' · '+title)
        self.capture(self.world.log[0][1])

    def accept_wish(self,path):
        w=self.world
        wishes.check(not wishes.active(w),'请先停止当前愿景或等它完成')
        clean=wishes.new(path['text'],path['actions'])
        if not self.capture('愿景前 · '+path['text'][:28]):
            raise ValueError('回退节点写入失败，世界未改动')
        w.wish_path=clean
        w.record('立愿 · '+path['text'][:100])
        self.revision+=1

    def stop_wish(self):
        if not wishes.active(self.world):return
        path=self.world.wish_path
        path.update(stopped=True,note='已停止后续步骤')
        self.world.record('止愿 · '+path['text'][:80])
        self.revision+=1

    def ask(self,task,text='',image='',automatic=False,xy=None,uid=None):
        if self.busy:
            raise ValueError('已有模型任务在运行')
        w=self.world
        offline=task=='council' and self.config.get('council_model')==planning.ID
        if (automatic or task in ('council','customs','innovation')) and not offline:
            advisor.require_local(self.config)
        self._request_layout=rules.layout(w)
        token=(task,self.revision,w.steps,automatic,w.rings)
        if task=='wish':
            wishes.check(text.strip() and len(text)<=500,'请写下完整愿望')
            wishes.check(not wishes.active(w),'已有愿景在演进中，请先查看进度')
            self.paused=True
            snapshot=wishes.context(w,text)
            self.wish_status='正在准备世界数据'
        elif task=='innovation':
            t=civic.lookup(w,uid)
            if not t or len(t.get('works',[]))>=weave.LOCAL_LIMIT or len(w.civic['arts'])>=weave.LIMIT:
                raise ValueError('无法继续增加新业')
            token+=(uid,t['war'])
            snapshot=weave.snapshot(w,t)
            text=text or w.goal
            image=''
        elif task=='customs':
            t=civic.lookup(w,uid)
            if not t or not t['count'] or len(t.get('customs',[]))>=3:raise ValueError('请选择有空余试行名额的聚落')
            token+=(uid,t['war'])
            snapshot=institutions.snapshot(w,t)
            text=text or w.goal
            image=''
        elif task=='strategy':
            t=civic.lookup(w,uid)
            if not t or (automatic and t['order']):raise ValueError('聚落无法接受新方针')
            token+=(uid,t['war'],t['hunger']>.15)
            snapshot=civic.strategy(w,t)
            text=text or w.goal
            image=''
        elif task=='council':
            snapshot=council.inspect(w,xy)
            if not snapshot or w.project:
                if automatic:return
                raise ValueError('暂时没有可议事的聚落')
            if offline:
                reply=planning.propose(w,xy,snapshot['可选行动'])
                if automatic:
                    if self.council_auto and not self.paused:
                        self.resolve_council(xy,reply[0]['action'],reply[1])
                else:
                    self.busy=token+(tuple(xy),)
                    self.answers.put((self.busy,reply,None))
                return
            token+=(tuple(xy),)
            text=image=''
        else:
            snapshot=dict(state=w.summary(),laws=w.laws.copy(),演化依据=rules.facts(w))
        if task=='vision':
            snapshot.update(vision.context(w,text))
        if task in ('terrain','scenery','vision'):
            snapshot['区域']=landform.summary(w)
        if task=='terrain':
            snapshot['可选区域']=[r for r in landform.REGIONS if r not in w.relief_rules]
        config,key=self.config.copy(),self.key
        if task=='council' and config.get('council_model')==advisor.SMALL:
            config['model']=advisor.SMALL
        def worker():
            try:
                try:
                    if task=='wish':
                        selected=advisor.wish_config(config)
                        if self.busy is not token:return
                        self.wish_model=selected['model']
                        def notify(message):
                            if self.busy is not token:raise ValueError('已放弃旧愿景')
                            self.wish_status=message
                        reply=wishes.compile_request(selected,key,snapshot,text,image,notify)
                        if self.busy is token and selected.get('object_model') and any(a['kind']=='造物' for a in reply[0]['actions']):
                            self.wish_model='Gemma 4 + 千问'
                    else:
                        reply=advisor.request(config,key,task,snapshot,text,image)
                except ValueError as exc:
                    if task!='innovation' or not str(exc).startswith(('新业','首次履约','交互阶段','原料未知','使用公库','提案需要','初始公库')):raise
                    retry='重拟一次，上次未通过校验，原因是'+str(exc)+'。请用两至三条可执行、收支平衡的条款。'+text
                    reply=advisor.request(config,key,task,snapshot,retry,image)
                self.answers.put((token,reply,None))
            except Exception as e:
                self.answers.put((token,None,str(e) if isinstance(e,ValueError) else '模型响应失败'))
        self.busy=token
        threading.Thread(target=worker,daemon=True).start()

    def result(self):
        try:
            token,reply,error=self.answers.get_nowait()
        except queue.Empty:
            return
        if token is not self.busy:
            return
        self.busy=None
        task,rev,step,auto=token[:4]
        if getattr(self,'_request_layout',None) not in (None,rules.layout(self.world)):
            return 'notice','疆域已改变，旧建议已过期。'
        if task in ('innovation','customs'):
            w=self.world
            uid,war=token[5:]
            t=civic.lookup(w,uid)
            if (rev!=self.revision or not t or t['war']!=war or not 0<=w.steps-step<=(30 if auto else 0)
                    or (auto and (not self.customs_auto or self.paused or t['order']))):
                return 'notice','聚落情况已变，制度提案已过期。'
            if error:
                if auto and ('连接' in error or 'HTTP' in error):self.customs_auto=False
                return 'notice',error+'，聚落继续自治。'
            plan,reason=reply
            try:
                if task=='innovation':
                    weave.validate(plan,set(weave.BASE)|weave.known(w,t))
                    if not auto:return 'innovation',(uid,plan,reason)
                    self.innovate(uid,plan,True)
                    return 'notice',w.log[0][1]
                institutions.validate(plan)
                if auto:
                    self.institution(uid,plan,reason,True)
                    return 'notice',w.log[0][1]
            except ValueError as exc:
                return 'notice',str(exc)
            return 'customs',(uid,plan,reason)
        if task=='strategy':
            w=self.world
            uid,war,hungry=token[5:]
            t=civic.lookup(w,uid)
            if (not t or rev!=self.revision or w.steps-step>=12 or t['war']!=war
                    or (t['hunger']>.15)!=hungry or (not auto and w.steps!=step)
                    or (auto and (not self.strategy_auto or self.paused or t['order']))):
                return 'notice','聚落境况已变，旧方针未采纳。'
            if error:
                if auto:self.strategy_auto=False
                return 'notice',error+('，已停止主模型自动规划。' if auto else '，原方针不变。')
            data,reason=reply
            choices=[data['first'],data['second']]
            if auto:
                self.govern(uid,choices,reason,'主模型')
                return 'notice',w.log[0][1]
            return 'strategy',(uid,choices,reason)
        if task=='council':
            xy=token[5]
            w=self.world
            if (rev!=self.revision or w.project or w.steps-step>=30
                    or (auto and (not self.council_auto or self.paused))
                    or (not auto and w.steps!=step)):
                return 'notice','议事条件已变，未执行旧方案。'
            if error:
                if auto:
                    self.council_auto=False
                    return 'notice',error+'，自主议事已关闭'
                return 'council',(xy,None,error)
            data,reason=reply
            action=data['action']
            if not council.allowed(w,xy,action):
                return 'notice','聚落环境已变，未采用提案。'
            if auto:
                self.resolve_council(xy,action,reason)
                return 'notice',w.log[0][1]
            return 'council',(xy,action,reason)
        if task=='terrain':
            w=self.world
            if (not auto or not self.terrain_auto or self.paused or rev!=self.revision
                    or w.steps-step>=180 or token[4]!=w.rings):
                return 'notice','地势建议已过期'
            if error:
                return 'notice','地势推演未采用，保留自然模拟 · '+error
            data,reason=reply
            try:
                landform.change(w,model=True,**data)
            except ValueError as e:
                return 'notice',str(e)
            self.revision+=1
            return 'notice',w.log[0][1]+' · '+reason
        if task=='wish' and (self.world.steps!=step or not self.paused):
            return 'notice','世界已继续演进，保留原文，请重新预览。'
        if rev!=self.revision or (task=='plan' and self.world.steps-step>=30):
            return 'notice','旧建议已过期，保留当前法则。'
        if error:
            if task=='creation':
                return 'creation_error',error
            if auto:
                self.auto=False
            return 'notice',error+('，自主引导已关闭' if auto else '')
        data,reason=reply
        if task=='plan' and auto:
            if self.auto and not self.paused:
                self.direct(data['focus'],reason)
                return 'notice','自主引导 · '+data['focus']
            return
        if task=='story':
            self.world.record('AI 纪事 · '+reason)
            return 'notice',reason
        return task,reply

    def step(self):
        if self.paused:
            return
        old=len(self.world.events)
        last=self.world.log[0] if self.world.log else None
        dt=self.world.interval
        self.world.step()
        self.check_watch()
        self.space.evolve(dt)
        events=self.world.events[old:]
        self.observe_events(events)
        if events:
            self.capture('、'.join(e['title'] for e in events),events)
        elif self.world.log and self.world.log[0] is not last:
            self.capture(self.world.log[0][1])
        w=self.world
        if self.paused:return
        if self.customs_auto and not self.busy and w.steps%8==0:
            available=[t for t in cultures.all_groups(w) if not t['order'] and not t.get('customs')]
            if available:
                t=min(available,key=lambda v:(v.get('last_trial',-1),v['id']))
                t['last_trial']=w.steps
                new=(w.steps%16==0 and len(t.get('works',[]))<weave.LOCAL_LIMIT and len(w.civic['arts'])<weave.LIMIT)
                self.ask('innovation' if new else 'customs',automatic=True,uid=t['id'])
        if self.council_auto and not self.busy and not w.project and w.steps%30==7:
            target=next((t for t in w.civic['towns'] if t['order'] and council.inspect(w,t['xy'])),None)
            xy=target['xy'] if target else council.location(w)
            if xy:self.ask('council',automatic=True,xy=xy)
        if (self.terrain_auto and not self.busy and not w.scenery and w.steps%30==15
                and not (w.relief_jobs or '全境' in w.relief_rules or w._shape_left)
                and len(w.relief_rules)<len(landform.REGIONS)):
            self.ask('terrain',automatic=True)
        if self.strategy_auto and not self.busy and w.steps%30==2:
            available=[t for t in w.civic['towns'] if not t['order']]
            if available:
                t=max(available,key=lambda v:(v['war'],v['hunger'],v.get('last_plan',-1)*-1,v['count']))
                t['last_plan']=w.steps
                self.ask('strategy',automatic=True,uid=t['id'])
        if self.auto and not self.busy and self.world.steps%30==0:
            self.ask('plan',automatic=True)

    def set_path(self,serial,path):
        w=self.world
        s=next((s for s in w.dao['sects'] if s['serial']==serial),None)
        if not firmament.enabled(w) or not s or path not in firmament.PATHS:
            raise ValueError('当前无法调整宗门修行方略')
        if path==s['path']:return
        s['path']=path
        w.record(s['name']+' · '+path)
        self.revision+=1
        self.capture(s['name']+' · '+path)

    def wait_for_event(self,kind=None,term=''):
        """One-shot observer. Never change time controls or simulate hypothetical futures."""
        if kind not in (None,'全部大事','史诗','传奇','人间'):
            raise ValueError('未知的纪事分类')
        self.event_hit=None
        self.event_watch=(kind,term.strip()) if kind else None

    def observe_events(self,events):
        if not self.event_watch:return
        kind,term=self.event_watch
        for event in events:
            if kind!='全部大事' and kind!=event['kind'] and not (kind=='人间' and 'theme' in event):
                continue
            if term and not any(term.casefold() in event.get(k,'').casefold()
                                for k in ('title','actor','story')):
                continue
            self.event_hit=event
            self.event_watch=None
            self.paused=True
            return

    def check_watch(self):
        if not self.watch:return False
        trip=next((t for t in journeys.active(self.world) if t['kind']==self.watch),None)
        if not trip:return False
        self.encounter=trip['id']
        self.watch=None
        self.paused=True
        self.phase=0.
        return True

    @property
    def travel_phase(self):
        return self.world.civic['hour_fraction']

    def travel_hour(self,manual=False):
        w=self.world
        if not journeys.active(w) or (self.paused and not manual):return
        old=len(w.events)
        if manual:self.paused=True
        w.civic['hour_fraction']=0.
        journeys.tick(w,civic.note,manual=manual)
        events=w.events[old:]
        self.observe_events(events)
        if events:self.capture('、'.join(e['title'] for e in events),events)

    def advance(self,seconds):
        if self.paused or self.check_watch():return
        w=self.world
        elapsed=min(.25,max(0.,seconds))
        w.sky_days+=elapsed/firmament.PERIOD
        budget=elapsed*self.speed
        # A journey is an event inside this year. It must finish before
        # demographics can age a contingent by a decade in a single tick.
        heavy=0
        while budget>1e-9 and not self.paused:
            moving=journeys.active(w)
            if moving:
                rate=2 if any(t['kind']=='军队' and t['tick']>=t['duration'] for t in moving) else 12
                remaining=(1-self.travel_phase)/rate
                if budget<remaining-1e-10:
                    w.civic['hour_fraction']+=budget*rate
                    break
                budget-=remaining
                self.travel_hour()
                continue
            if heavy>=2:break
            remaining=1-self.phase
            if budget<remaining-1e-10:
                self.phase+=budget
                break
            budget-=remaining
            self.phase=0.
            self.step()
            heavy+=1
