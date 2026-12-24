"""Run in txf-advice-data. All wall clock boundaries are Taipei time."""
import datetime as dt
import json, subprocess, sys, time, urllib.request
from pathlib import Path

def now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=8)))

def session(t):
    m=t.hour*60+t.minute
    return (t.weekday()<5 and (525<=m<825 or m>=900)) or (1<=t.weekday()<=5 and m<300)

def slot(t):
    return t.replace(minute=t.minute//30*30).strftime('%Y-%m-%d %H:%M')

def api(name):
    for attempt in range(3):
        try:
            with urllib.request.urlopen('https://txf-cockpit.vercel.app/api/'+name+'?tick='+str(time.time_ns()),timeout=100) as response:
                data=json.load(response)
            if data.get('ok'): return data
            raise ValueError(name)
        except (ValueError,OSError):
            if attempt==2: raise
            time.sleep(8)

def git(*args):
    return subprocess.check_output(['git',*args],text=True)

def read(name):
    return json.loads(Path(name).read_text())

def write(name,obj):
    Path(name).write_text(json.dumps(obj,ensure_ascii=False,separators=(',',':')))

def publish(*paths):
    git('add','--',*paths)
    if git('diff','--cached','--name-only','--',*paths):
        git('commit','-m','TXF cloud '+slot(now()),'--',*paths)
        git('push','origin','HEAD:main')

def snapshot():
    if not session(now()):
        print('Outside session')
        return
    d=api('snap-advice')
    if not session(now()) or d['slot']!=slot(now()) or d['dir'] not in ('多','空','觀望'):
        raise ValueError('unexpected snapshot')
    print('Snapshot validated',d['slot'],d['dir'])
    if '--test' in sys.argv:return
    git('pull','--ff-only','origin','main')
    obj=read('records.json')
    rows=obj['records']
    if not rows: raise ValueError('empty history')
    if any(r['slot']==d['slot'] for r in rows):return
    d.pop('ok',None)
    d.pop('weights',None)
    obj['records']=sorted(rows+[d],key=lambda r:r['slot'],reverse=True)[:300]
    write('records.json',obj)
    publish('records.json')

def review():
    r=api('auto-review')
    print('Reviewed',r['ranNow'],'skipped or failed',r['failed'])
    if any('無建議紀錄' not in f for f in r['failed']):raise RuntimeError('review failed')

def duel():
    t=now()
    report=read('duel.json')
    if t.hour<15 or t.weekday()>4 or report.get('barsTo','').startswith(str(t.date())):return
    root=Path('engine')
    pin='507470aa44328dfb7692c497aaeb7e2153646dfe'
    if not root.exists():
        git('clone','--no-checkout','https://github.com/mrnielin-max/txf-cockpit.git',str(root))
        git('-C',str(root),'checkout',pin,'--','scripts/duel.py','scripts/duel_run.py','scripts/txbars.py')
    data=root/'data/duel'
    data.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(root/'scripts'))
    import duel_run
    state={k:v for k,v in report.items() if k not in ('asOf','barsTo','cost','validation','monitor','missing','reasons','expires')}
    write(data/'state.json',state)
    rows={}
    revisions=git('log','--since=370 days ago','--format=%H','--','records.json').splitlines()
    for rev in revisions[::120]+revisions[-1:]:
        for r in json.loads(git('show',rev+':records.json'))['records']:
            if not r.get('backfilled') and r.get('dir'):
                rows.setdefault(r['slot'],r)
    cutoff=str(t.date()-dt.timedelta(days=370))
    rows={k:v for k,v in rows.items() if k>=cutoff}
    (root/'data/snap-archive.jsonl').write_text(''.join(json.dumps(dict(r,ok=True))+'\n' for r in rows.values()))
    result=duel_run.build()
    if result['barsTo']<report['barsTo']:raise RuntimeError('incomplete market history')
    print(result['version'],result['status'],result['barsTo'])
    if '--test' in sys.argv:return
    write('duel.json',result)
    publish('duel.json')

if __name__=='__main__':
    {'snapshot':snapshot,'review':review,'duel':duel}[sys.argv[1]]()
