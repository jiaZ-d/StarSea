"""Permanent world history. Events are facts produced by the simulation, never by text generation."""
import numpy as np
import rules

MILESTONES = {
    'life': ('生命初现', '第一批微小生命在湿润的土壤里繁衍。'),
    'green': ('大地初绿', '最早的陆生植被在此扎根。'),
    'forest': ('第一片森林', '第一片林冠成形，树根开始守住脚下的土壤。'),
    'people': ('人迹初现', '第一批人群在水草丰茂的土地上留下足迹。'),
    'tribe': ('第一个部落', '人群开始在同一片土地上定居。'),
    'city': ('文明之火', '定居者积累的知识第一次跨过文明门槛。'),
}
TRADITIONS = {
    '仙侠': ('cultivation','第一位修行者','感知灵脉，第一次学会引气入体。'),
    '玄幻': ('spell','第一位法师','将水系中的魔力凝成了第一道法术。'),
    '科技': ('machine','第一位机械师','造出了世界上第一台能持续运转的机械。'),
}


def position(world, field):
    y,x=divmod(int(field.argmax()),world.size)
    return [x-world.size//2,y-world.size//2]


def name(seed,xy,tribe=False):
    x,y=xy
    code=(seed+71*x+293*y)&0xffffffff
    first,second=('苍青白玄赤云星风','山泽川林湖谷泉原') if tribe else ('岑江宁陆叶苏林沈','澄微朔遥舟行川岚')
    return first[code%8]+second[(code//8)%8]


def emit(w,key,xy,title,story,actor=''):
    w.events.append(dict(id=key,kind='传奇' if actor else '史诗',year=w.year,
                         xy=xy,title=title,story=story,actor=actor,mode=w.laws['mode'],
                         population=w.population,energy=round(w.energy),legacy=False))


def observe(w,forest_age,settling_age):
    done={event['id'] for event in w.events}
    def epic(key,field=None,xy=None):
        if xy is None:xy=position(w,field)
        title,story=MILESTONES[key]
        if key=='tribe':
            story=f'「{name(w.seed,xy,True)}部」在此定居，族人从此有了共同的家园。'
        emit(w,key,xy,title,story)
        done.add(key)

    if 'life' not in done and w.micro.max()>0:
        epic('life',w.micro)
    if 'green' not in done and w.plants.max()>.1:
        epic('green',w.plants)
    if 'forest' not in done and w.viable>=forest_age and w.plants.max()>.42:
        epic('forest',w.plants)
    if w.viable<settling_age and not w.people.any():
        return
    if 'people' not in done and w.population:
        epic('people',w.people)
    if w.viable<settling_age:
        return
    needs_city='city' not in done and w.knowledge>=rules.CIVIL_KNOWLEDGE
    if 'tribe' not in done or needs_city:
        village=rules.settlement(w)
        if village:
            if 'tribe' not in done:epic('tribe',xy=village)
            if needs_city:epic('city',xy=village)
    if 'tribe' not in done:return

    mode=w.laws['mode']
    if mode not in TRADITIONS:
        return
    key,title,feat=TRADITIONS[mode]
    if key in done or w.laws['power']==0 or w.energy<5:
        return
    # A local tradition accumulates experience over generations. The first
    # successful practitioner is named only at breakthrough, not at its start.
    school=w.schools.get(key)
    if school:
        x,y=school['xy']
        i,j=y+w.size//2,x+w.size//2
        if w.people[i,j]<.05 or w.height[i,j]<=w.sea:
            del w.schools[key]
            school=None
    if not school:
        resource={'仙侠':w.rock,'玄幻':w.moist,'科技':w.people}[mode]
        score=w.people*(.2+resource)*(w.height>w.sea)
        if score.max()<.08:
            return
        school=w.schools[key]=dict(xy=position(w,score),progress=0.)
    x,y=school['xy']
    i,j=y+w.size//2,x+w.size//2
    local={'仙侠':w.rock,'玄幻':w.moist,'科技':w.people}[mode][i,j]
    school['progress']+=float((.4+local)*(.5+w.energy/100)*w.laws['power']*.1)
    if school['progress']>=100:
        taken={e['actor'] for e in w.events}
        actor=next((n for i in range(64) if (n:=name(w.seed+i,school['xy'])) not in taken),
                   name(w.seed,school['xy'])+str(len(w.events)+1))
        emit(w,key,school['xy'],title,f'{actor}{feat}',actor)
        del w.schools[key]


def restore(w,meta):
    if 'events' in meta:
        w.events=meta['events']
        # v12 used immigration wording for procedurally born animals. Retain
        # the stable ID, year and original coordinates used by the timeline.
        origins={}
        for e in w.events:
            key=e['id'].split('-')
            if len(key)!=3 or key[0]!='arrival' or not key[1].isdigit():
                continue
            if e['title'].endswith('现身') and '自远方迁入' in e['story']:
                e['title']=e['title'][:-2]+'诞生'
                e['story']='本世界的第一群'+e['story'].replace('自远方迁入','在',1).replace('。','诞生。',1)
            elif e['title'].endswith('重临'):
                e['title']=e['title'][:-2]+'重现'
                e['story']=e['story'].replace('回到','再次诞生于',1)
            origins[int(key[1])-1]='重现' if e['title'].endswith('重现') else '诞生'
        for i,s in enumerate(w.wildlife):
            if s.get('how')=='迁入':
                s['how']='分化' if s.get('origin')=='split' else origins.get(i,'诞生')
        w.schools=meta.get('schools',{})
        return
    # A previous save has no detailed event locations or exact first dates.
    stages=('原初生命','陆生植被','莽荒山林','早期人群','原始聚落','文明初兴')
    last=max([w.age]+[i for i,stage in enumerate(stages,1)
                      if any(text==f'世界进入「{stage}」。' for _,text in w.log)])
    evidence={'life':last>=1 or w.micro.max()>0,'green':last>=2,
              'forest':last>=3,'people':last>=4,'tribe':last>=5,'city':last>=6 or w.knowledge>=rules.CIVIL_KNOWLEDGE}
    for key,known in evidence.items():
        if known:
            title,_=MILESTONES[key]
            w.events.append(dict(id=key,kind='史诗',year=None,xy=None,title=title,
                story='旧档已有相关进展，首次年份与地点未记录。',actor='',mode=None,legacy=True))
