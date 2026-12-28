"""Local-only SRE experiment runner. No general command or target inputs."""
import argparse,csv,datetime as dt,fcntl,http.client,json,math,os,secrets,threading,time,signal
from pathlib import Path

ROOT=Path('runs')
RECORDER_PORT=9188
SCENARIOS=('baseline','app','web','db','redis','mysql')
def millis():return time.time_ns()//1000000
def utc(t):return dt.datetime.fromtimestamp(t/1000,dt.timezone.utc).isoformat(timespec='milliseconds')
def request(path,item=None):
    c=http.client.HTTPConnection('127.0.0.1',RECORDER_PORT,timeout=1.5)
    try:
        c.request('GET' if item is None else 'POST',path,None if item is None else json.dumps(item),{'Content-Type':'application/json'})
        r=c.getresponse()
        if r.status!=200:raise RuntimeError('event recorder HTTP '+str(r.status))
        return json.load(r)
    finally:c.close()

def sample(port):
    # No proxy from the environment, redirects or configurable destination.
    c=http.client.HTTPConnection('127.0.0.1',int(port),timeout=3)
    rec={'start_ms':millis(),'ok':False,'http':0}
    start=time.monotonic()
    try:
        c.request('GET','/prod-api/lab/trace')
        r=c.getresponse()
        rec.update(http=r.status,web=r.getheader('X-Web'),backend=r.getheader('X-Backend'),
                   request_id=r.getheader('X-Request-ID'),trace_id=r.getheader('X-Trace-ID'))
        body=json.loads(r.read(8192))
        rec['ok']=r.status==200 and isinstance(body,dict) and body.get('code')==200
    except (OSError,http.client.HTTPException,ValueError) as e:rec['error']=type(e).__name__
    finally:c.close()
    rec.update(end_ms=millis(),elapsed_ms=round(1000*(time.monotonic()-start),2))
    return rec

class Traffic(threading.Thread):
    def __init__(self,port,profile,qps,root):
        super().__init__(daemon=True)
        self.port,self.profile,self.qps,self.root=port,profile,qps,root
        self.halt=threading.Event()
        self.phase='baseline'
        self.rows=[]
        self.failure=None
    def run(self):
        origin=time.monotonic()
        try:
            with (self.root/'requests.jsonl').open('w') as out:
                while not self.halt.is_set():
                    start=time.monotonic()
                    if start-origin>1200:raise RuntimeError('20 min traffic limit')
                    rate=self.qps if self.profile=='steady' else min(self.qps,1+int((start-origin)//5))
                    phase=self.phase
                    row=sample(self.port)
                    row.update(phase=phase,experiment_id=self.root.name,target_rps=rate)
                    out.write(json.dumps(row)+'\n');out.flush()
                    self.rows.append(row)
                    self.halt.wait(max(0,1/rate-(time.monotonic()-start)))
        except Exception as exc:self.failure=type(exc).__name__
    def healthy(self):
        return not self.failure and len(self.rows)>=3 and all(r['ok'] and r['phase']==self.phase for r in self.rows[-3:])

def stats(rows):
    ok=[r for r in rows if r['ok']]
    elapsed=sorted(r['elapsed_ms'] for r in ok)
    def pct(q):return elapsed[math.ceil(q*len(ok))-1] if ok else None
    return dict(requests=len(rows),errors=len(rows)-len(ok),success_pct=round(100*len(ok)/len(rows),2) if rows else None,
                p50_ms=pct(.50),p95_ms=pct(.95),p99_ms=pct(.99))
def readlines(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
def save(path,data):
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
    tmp.replace(path)
def report(folder):
    meta=json.loads((folder/'run.json').read_text())
    rows=readlines(folder/'requests.jsonl')
    events=readlines(folder/'events.jsonl')
    phases={k:stats([r for r in rows if r['phase']==k]) for k in dict.fromkeys(r['phase'] for r in rows)}
    alerts=[];available=True;cursor=0
    try:
        while True:
            batch=request('/events?from=%d&to=%d&after=%d'%(meta['start_ms'],meta['end_ms']+120000,cursor))
            alerts.extend(x for x in batch if x['kind'] in ('firing','resolved'))
            if len(batch)<500:break
            cursor=batch[-1]['id']
    except (RuntimeError,OSError,ValueError,http.client.HTTPException):available=False
    if available:
        (folder/'alerts.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in alerts))
    elif (folder/'alerts.jsonl').exists():alerts=readlines(folder/'alerts.jsonl')
    else:alerts=[]
    start=next((e['at_ms'] for e in events if e['event']=='stop_requested'),None)
    stable=next((e['at_ms'] for e in events if e['event']=='stable'),None)
    result=dict(**meta,total=stats(rows),by_phase=phases,alerts_refreshed=available,
                alert_notifications=len(alerts),stop_to_verified_ms=stable-start if start and stable else None,
                targets=[e['target'] for e in events if e['event']=='stop_requested'])
    save(folder/'summary.json',result)
    with (folder/'phases.csv').open('w',newline='') as out:
        w=csv.DictWriter(out,fieldnames=['phase',*stats([])])
        w.writeheader()
        for k,v in phases.items():w.writerow(dict(phase=k,**v))
    lines=['# '+folder.name,'',meta['scenario']+' · '+meta['status']+' · '+utc(meta['start_ms']),'',
           '|阶段|请求|失败|成功率 %|成功请求 p95 ms|','|---|---:|---:|---:|---:|']
    for k,v in phases.items():lines.append('|%s|%d|%d|%s|%s|'%(k,v['requests'],v['errors'],v['success_pct'],v['p95_ms']))
    lines+=['','## 时间线（UTC）','']
    for e in events:lines.append('- '+e['utc']+' '+e['event']+' '+e.get('target',''))
    lines+=['','窗口内告警通知数 '+(str(len(alerts)) if available else '未刷新，请核对事件服务')+'。按接收时间关联，允许重复，因果关系待复核。','',
            '停止请求至恢复确认耗时（ms） '+str(result['stop_to_verified_ms'])+'，包含预设停机及验收耗时，不代表业务中断时间。']
    (folder/'report.md').write_text('\n'.join(lines)+'\n')
    print(folder/'report.md',result['status'],result['total'])
    return result

def execute(lab,opt):
    scenario=opt.scenario
    lab.init()
    if scenario in ('redis','mysql') and not opt.allow_promotion:
        raise RuntimeError('该场景会改变复制拓扑，仅在可丢弃的实验环境加 --allow-promotion')
    if scenario!='baseline' and 'CORE_IP' in lab.env:
        raise RuntimeError('自动切换实验仅支持单机模式，外部入口请按 edge/README.md 验收')
    if not request('/health')['ok']:raise RuntimeError('事件服务未就绪')
    t=millis()
    folder=ROOT/(time.strftime('EXP-%Y%m%dT%H%M%SZ-',time.gmtime())+secrets.token_hex(4))
    folder.mkdir(mode=0o700)
    meta=dict(experiment_id=folder.name,scenario=scenario,start_ms=t,status='running',profile=opt.profile,
              target_rps=opt.rps,baseline_s=opt.before,observation_s=opt.after,hold_s=opt.hold if scenario in ('baseline','app') else None,
              environment='sre10',label_status='pending_review',recorder_errors=0)
    save(folder/'run.json',meta)
    traffic=Traffic(lab.env['WEBVIP'],opt.profile,opt.rps,folder)
    def emit(name,**fields):
        now=millis()
        item=dict(experiment_id=folder.name,scenario=scenario,event=name,at_ms=now,utc=utc(now),**fields)
        print(item['utc'],name,fields,flush=True)
        try:
            with (folder/'events.jsonl').open('a') as out:out.write(json.dumps(item)+'\n')
            request('/events',item)
        except Exception:meta['recorder_errors']+=1
    def app_ready():
        return all(json.loads(lab.dc('nginx','exec','-T','ha-web1','curl','-fsS','--max-time','4',
                    'http://'+node+':8080/lab/trace')).get('code')==200 for node in ('app1','app2'))
    print(folder,flush=True)
    emit('started')
    traffic.start()
    lab.event_hook=emit
    try:
        time.sleep(opt.before)
        if not traffic.healthy():raise RuntimeError('基线未连续成功三次，未执行停机')
        if scenario!='baseline':
            lab.checkha()
            if scenario=='app' and not app_ready():raise RuntimeError('应用实例未就绪')
            if scenario=='db':lab.checkpair()
        if not traffic.healthy():raise RuntimeError('预检查期间基线异常')
        emit('baseline_ok')
        traffic.phase='control' if scenario=='baseline' else 'fault'
        if scenario=='baseline':time.sleep(opt.hold)
        elif scenario=='app':
            try:
                lab.dc('ruoyi-backend','stop','app1')
                time.sleep(opt.hold)
            finally:lab.dc('ruoyi-backend','start','app1')
        else:lab.drill(scenario)
        traffic.phase='recovery'
        emit('action_complete')
        if scenario=='app':lab.wait(app_ready,180)
        lab.wait(traffic.healthy,60)
        emit('stable')
        traffic.phase='observation'
        time.sleep(opt.after)
        if not traffic.healthy():raise RuntimeError('观察期结束时未连续成功三次')
        meta['status']='completed'
    except BaseException as e:
        meta.update(status='interrupted' if isinstance(e,KeyboardInterrupt) else 'failed',error_type=type(e).__name__)
        raise
    finally:
        lab.event_hook=None
        traffic.halt.set();traffic.join(6)
        if traffic.failure or traffic.is_alive():meta['status']='failed'
        emit('finished',status=meta['status'])
        meta['end_ms']=millis()
        save(folder/'run.json',meta)
        report(folder)
    if meta['status']!='completed':raise RuntimeError('采样未完成')
    if meta['recorder_errors']:raise RuntimeError('事件服务写入有缺口，请核查本地时间线')

def bounded(lo,hi):
    def parse(v):
        i=int(v)
        if not lo<=i<=hi:raise argparse.ArgumentTypeError(f'{lo}..{hi}')
        return i
    return parse
def main(lab,args):
    parser=argparse.ArgumentParser(prog='./lab experiment')
    commands=parser.add_subparsers(dest='action',required=True)
    commands.add_parser('list')
    commands.add_parser('report').add_argument('id')
    p=commands.add_parser('run')
    p.add_argument('scenario',choices=SCENARIOS)
    p.add_argument('--before',type=bounded(5,120),default=15)
    p.add_argument('--after',type=bounded(5,180),default=20)
    p.add_argument('--hold',type=bounded(5,120))
    p.add_argument('--profile',choices=['steady','steps'],default='steady')
    p.add_argument('--rps',type=bounded(1,5),default=2)
    p.add_argument('--allow-promotion',action='store_true')
    opt=parser.parse_args(args)
    ROOT.mkdir(exist_ok=True,mode=0o700)
    if opt.action=='list':
        for f in sorted(ROOT.glob('EXP-*/run.json')):
            x=json.loads(f.read_text());print(f.parent.name,x['scenario'],x['status'])
        return
    with (ROOT/'.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:raise RuntimeError('已有实验或报告任务运行中')
        if opt.action=='report':
            folder=ROOT/opt.id
            if folder.parent!=ROOT or not opt.id.startswith('EXP-') or folder.is_symlink() or not (folder/'run.json').is_file():raise RuntimeError('无效的实验编号')
            if 'end_ms' not in json.loads((folder/'run.json').read_text()):raise RuntimeError('未正常收尾，先检查拓扑及时间线')
            report(folder);return
        if opt.hold is not None and opt.scenario not in ('baseline','app'):parser.error('--hold 仅适用于 baseline 或 app')
        if opt.hold is None:opt.hold=65 if opt.scenario=='app' else 15
        def interrupt(*_):raise KeyboardInterrupt()
        signal.signal(signal.SIGTERM,interrupt)
        try:execute(lab,opt)
        except KeyboardInterrupt:raise RuntimeError('实验已中断，请用 ./lab topology 复核恢复状态')
