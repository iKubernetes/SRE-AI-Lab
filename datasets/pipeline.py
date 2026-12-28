"""Build immutable window snapshots, review them and publish only approved rows."""
import argparse,csv,hashlib,json,math,os,re,shutil,statistics,tempfile,zipfile
from pathlib import Path
from collections import Counter
from .sources import collect,QUERIES,ID
RUNS=Path('runs')
OUT=Path('artifacts')
LABELS=['normal','app','web','db','redis','mysql','unknown','exclude']
def check(ok,msg):
    if not ok:raise ValueError(msg)
def name(s):
    check(re.fullmatch('[A-Za-z0-9][A-Za-z0-9_-]{0,80}',s),'名称只允许字母、数字、横线和下划线')
    return s
def dump(v):return json.dumps(v,ensure_ascii=False,allow_nan=False,sort_keys=True)
def save(p,v):p.write_text(dump(v)+'\n',encoding='utf-8')
def lines(p,rows):p.write_text(''.join(dump(r)+'\n' for r in rows),encoding='utf-8')
def load(p):return json.loads(p.read_text(encoding='utf-8'))
def read(p):return [json.loads(x) for x in p.read_text(encoding='utf-8').splitlines() if x.strip()]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def clean(folder):
    meta=load(folder/'run.json');eid=folder.name
    check(meta['experiment_id']==eid and meta['status']=='completed','仅接收已完成且编号一致的实验 '+eid)
    check(meta['environment'] in ('sre08','sre09','sre10') and meta['scenario'] in ['baseline',*LABELS[1:6]],'未知实验格式')
    start,end=meta['start_ms'],meta['end_ms']
    check(type(start)==type(end)==int and 0<start<end<=start+3600000,'无效实验时间')
    seen=set();rows=[];drops=Counter()
    for x in read(folder/'requests.jsonl'):
        a,b,v=x.get('start_ms'),x.get('end_ms'),x.get('elapsed_ms')
        if not (x.get('experiment_id')==eid and type(a)==type(b)==int and start<=a<=b<=end and type(x.get('ok'))==bool and type(v) in (float,int) and math.isfinite(v) and v>=0):
            drops['invalid']+=1;continue
        rid=x.get('request_id')
        key=rid if ID.fullmatch(str(rid)) else (a,b)
        if key in seen:drops['duplicate']+=1;continue
        seen.add(key)
        rows.append(dict(start_ms=a,end_ms=b,ok=x['ok'],elapsed_ms=v,trace_id=x.get('trace_id') if ID.fullmatch(str(x.get('trace_id'))) else None))
    check(rows,'无有效请求')
    events=[{'at_ms':e['at_ms'],'event':e['event']} for e in read(folder/'events.jsonl') if e.get('experiment_id')==eid and type(e.get('at_ms'))==int and start<=e['at_ms']<=end and re.fullmatch('[a-z_]{1,40}',str(e.get('event','')))]
    alerts=[];keys=set()
    if (folder/'alerts.jsonl').exists():
        for x in read(folder/'alerts.jsonl'):
            t=x['received_ms'];body=x['body'];kind=x['kind']
            if not start<=t<end or kind not in ('firing','resolved'):continue
            k=(body.get('fingerprint') or dump(body.get('labels',{})),kind,body.get('startsAt'))
            if k in keys:continue
            keys.add(k);alerts.append(dict(at_ms=t,kind=kind))
    return meta,sorted(rows,key=lambda r:r['end_ms']),sorted(events,key=lambda r:r['at_ms']),alerts,dict(drops)

def window_rows(meta,req,events,alerts,extra,width):
    eid=meta['experiment_id'];sc=meta['scenario']
    def when(key):return next((e['at_ms'] for e in events if e['event']==key),None)
    stop,start,stable=map(when,['stop_completed','start_requested','stable'])
    for a in range(meta['start_ms'],meta['end_ms']-width+1,width):
        b=a+width
        rr=[r for r in req if a<=r['end_ms']<b]
        if not rr:continue
        ok=sorted(r['elapsed_ms'] for r in rr if r['ok'])
        f={'requests':len(rr),'error_ratio':round(1-len(ok)/len(rr),6),'p95_ms':ok[math.ceil(len(ok)*.95)-1] if ok else None}
        for key in QUERIES:
            values=[r['value'] for r in extra['metrics'] if r['metric']==key and a<=r['at_ms']<b]
            f[key]=round(statistics.mean(values),5) if values else None
        for kind in ['logs','alerts']:
            group=[r for r in (alerts if kind=='alerts' else extra[kind]) if a<=r['at_ms']<b]
            f[kind+'_count']=len(group) if (extra['logs'] and not extra.get('incomplete_logs') if kind=='logs' else extra['alerts_available']) else None
            f[kind+'_errors' if kind=='logs' else 'alerts_firing']=sum(r.get('error',r.get('kind')=='firing') for r in group) if f[kind+'_count'] is not None else None
        for c in ['web','java','mysql','redis']:
            vals=[s['duration_ms'] for s in extra['spans'] if a<=s['end_ms']<b and s['component']==c]
            f[c+'_span_ms']=round(statistics.mean(vals),4) if vals else None
        label='unknown'
        if sc=='baseline' and len(ok)==len(rr):label='normal'
        elif sc!='baseline' and stop and start and stop<=a and b<=start:label=sc
        elif sc!='baseline' and when('stop_requested') and (b<=when('stop_requested') or (stable and a>=stable)) and len(ok)==len(rr):label='normal'
        yield dict(id=hashlib.sha256(f'{eid}:{a}:{b}'.encode()).hexdigest()[:20],experiment_id=eid,start_ms=a,end_ms=b,
                   scenario=sc,suggestion=label,features=f,trace_ids=[r['trace_id'] for r in rr if r.get('trace_id')][:3])
def review_page(dest,rows,manifest):
    data=dump(dict(snapshot=manifest['snapshot'],rows=rows,labels=LABELS,quality=manifest['quality'])).replace('<','\\u003c')
    (dest/'review.html').write_text(Path(__file__).with_name('review.html').read_text().replace('__DATA__',data),encoding='utf-8')
def build(dest,folders,seconds=10,limit=24,offline=False,fixture=None):
    check(not dest.exists(),'同名快照已存在，请使用新名称')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        work=Path(td)/'data';work.mkdir()
        rows=[];quality={};periods=[]
        for folder in folders:
            m,rr,ev,alerts,drops=clean(folder);eid=folder.name
            check(all(m['end_ms']<=a or m['start_ms']>=b for a,b in periods),'实验时间重叠或重复，无法可靠分组')
            periods.append((m['start_ms'],m['end_ms']))
            if fixture is None:ext,info=collect(m,rr,limit,offline)
            else:ext,info=fixture(m,rr)
            ext['alerts_available']=(folder/'alerts.jsonl').exists()
            if 'loki:limit' in info['issues']:
                info['issues'].append('loki:features_suppressed')
                ext['incomplete_logs']=True
            part=list(window_rows(m,rr,ev,alerts,ext,seconds*1000))
            check(part,'没有完整且有请求的窗口，请缩短窗口 '+eid)
            rows+=part
            evidence=work/'evidence'/eid;evidence.mkdir(parents=True)
            for k,data in [('events',ev),('alerts',alerts),('requests',rr),('metrics',ext['metrics']),('logs',ext['logs']),('spans',ext['spans'])]:
                lines(evidence/(k+'.jsonl'),data)
            quality[eid]=dict(info,discarded=drops,requests=len(rr),windows=len(part),alerts_available=ext['alerts_available'],recorder_errors=m.get('recorder_errors',0),events=ev,counts={k:len(ext[k]) for k in ['metrics','logs','spans']})
        rows.sort(key=lambda r:r['start_ms'])
        check(rows,'没有实验数据')
        p=work/'windows.jsonl';lines(p,rows)
        manifest=dict(schema='0.9',snapshot=sha(p),synthetic=fixture is not None,quality=quality,seconds=seconds,windows=len(rows),labels=LABELS)
        save(work/'manifest.json',manifest)
        review_page(work,rows,manifest)
        work.rename(dest)
    print(dest/'review.html',len(rows),'windows')
    for k,q in quality.items():print(k,q['mode'],q['counts'],'issues',q['issues'][:8])

def export(src,review,dest):
    check(not dest.exists() and not dest.with_suffix('.zip').exists(),'同名导出已存在')
    meta=load(src/'manifest.json');labels=load(review);rows=read(src/'windows.jsonl')
    check(meta['snapshot']==sha(src/'windows.jsonl')==labels['snapshot'],'复核文件和快照不一致')
    byid={r['id']:r for r in rows};choices=labels['decisions']
    check(isinstance(choices,dict) and set(choices)<=set(byid) and all(x in LABELS for x in choices.values()),'无效的复核编号或标签')
    selected=[r for r in rows if choices.get(r['id']) in LABELS[:6]]
    check(selected,'没有已确认且可训练的窗口')
    groups=list(dict.fromkeys(r['experiment_id'] for r in selected))
    n=len(groups);hold=max(1,int(n*.15)) if n>=3 else 0
    split={g:('train' if i<n-2*hold else 'validation' if i<n-hold else 'test') for i,g in enumerate(groups)}
    features=sorted(selected[0]['features'])
    report=dict(schema='0.9',snapshot=meta['snapshot'],synthetic=meta['synthetic'],review_sha256=sha(review),window_seconds=meta['seconds'],features=features,labels=LABELS[:6],pending=len(rows)-len(choices),excluded=sum(x in LABELS[6:] for x in choices.values()),groups=split,splits={},warnings=[])
    if meta['synthetic']:report['warnings'].append('合成数据仅供流程演示，不能用于报告真实系统效果。')
    if n<3:report['warnings'].append('少于三个已复核实验，仅生成有数据的训练集，不能评估泛化能力。')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as td:
        work=Path(td)/'export';work.mkdir()
        for group in ('train','validation','test'):
            data=[{'id':r['id'],'features':r['features'],'label':choices[r['id']]} for r in selected if split[r['experiment_id']]==group]
            lines(work/(group+'.jsonl'),data)
            with (work/(group+'.csv')).open('w',newline='',encoding='utf-8') as f:
                w=csv.DictWriter(f,fieldnames=features+['label']);w.writeheader()
                for row in data:w.writerow(dict(row['features'],label=row['label']))
            report['splits'][group]={'size':len(data),'classes':dict(Counter(r['label'] for r in data)),'nulls':{k:sum(r['features'][k] is None for r in data) for k in features}}
        if any(set(d['classes'])-set(report['splits']['train']['classes']) for d in report['splits'].values()):report['warnings'].append('验证集或测试集含训练集未见类别，请增加实验。')
        if len(report['splits']['train']['classes'])<2:report['warnings'].append('训练集不足两个类别。')
        lines(work/'index.jsonl',({k:r[k] for k in ['id','experiment_id','start_ms','end_ms']} for r in selected))
        report['sha256']={p.name:sha(p) for p in work.iterdir()}
        save(work/'manifest.json',report);work.rename(dest)
    shutil.make_archive(str(dest),'zip',root_dir=dest)
    print(dest.with_suffix('.zip'),{k:v['size'] for k,v in report['splits'].items()},*report['warnings'])

def main(args):
    parser=argparse.ArgumentParser(prog='./lab dataset')
    cmd=parser.add_subparsers(dest='action',required=True)
    cmd.add_parser('list')
    demo=cmd.add_parser('demo');demo.add_argument('--name',default='demo')
    b=cmd.add_parser('build');b.add_argument('ids',nargs='+')
    b.add_argument('--name',required=True);b.add_argument('--window',type=int,default=10,choices=[5,10,15,30,60])
    b.add_argument('--offline',action='store_true');b.add_argument('--traces',type=int,default=24)
    ex=cmd.add_parser('export');ex.add_argument('snapshot');ex.add_argument('review',type=Path);ex.add_argument('--name',required=True)
    a=parser.parse_args(args)
    if a.action=='list':
        for path in sorted(OUT.glob('*/manifest.json')):
            x=load(path)
            if 'windows' in x:print(path.parent.name,x['windows'],'synthetic' if x['synthetic'] else 'lab')
        return
    dest=OUT/name(a.name)
    if a.action=='build':
        check(0<=a.traces<=100,'--traces 范围 0 至 100')
        folders=[RUNS/name(k) for k in a.ids]
        check(all(f.name.startswith('EXP-') and not f.is_symlink() for f in folders),'需要指定 runs 下的 EXP- 编号')
        build(dest,folders,a.window,a.traces,a.offline)
    elif a.action=='demo':
        from .demo import generate
        generate(dest)
    else:export(OUT/name(a.snapshot),a.review,dest)
