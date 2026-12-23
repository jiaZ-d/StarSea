"""Build the optional playable history by running the normal simulation."""
import sys
from pathlib import Path
from simulation import World,DEFAULT
from timeline import Timeline
from firmament import active
import journeys, civic


def generate(root):
    root.mkdir(parents=True,exist_ok=False)
    w=World(6023,dict(DEFAULT,mode='仙侠'))
    history=Timeline(root,w)
    history.capture(w,'方地初凝')
    for _ in range(700):
        old=len(w.events)
        w.step()
        selected=[e for e in w.events[old:] if e.get('theme') or e['id'] in
                  ('life','forest','tribe','cultivation','dao-sect-0','civic-商队启程','civic-两军交锋','civic-新物问世','civic-异族文明','civic-新物交割') or e['id'].startswith(('dao-rise-','dao-rebirth-','dao-failed-','dao-death-'))]
        if selected:
            history.capture(w,'、'.join(e['title'] for e in selected),w.events[old:])
        if '两军交锋' not in w.civic['first'] and any(t['kind']=='军队' for t in journeys.active(w)):
            start=len(w.events)
            while journeys.active(w) and '两军交锋' not in w.civic['first']:
                journeys.tick(w,civic.note,True)
            if '两军交锋' in w.civic['first']:
                history.capture(w,'两军交锋',w.events[start:])
        if active(w) and min(a['span']-a['years'] for a in w.dao['islands'])<=90:
            history.capture(w,'仙陨前夕 · 观察归界')
            w.paused=True
            w.save(root/'world.npz')
            print('Cultivation timeline',w.steps,len(w.nodes))
            return
    raise RuntimeError('The cultivation world did not reach an island return')


if __name__=='__main__':
    generate(Path(sys.argv[1]))
