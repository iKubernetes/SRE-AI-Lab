"""Training, validation, inference and read-only evidence collection."""
import argparse,http.client,json,os,tempfile,datetime,shutil
from pathlib import Path
from datasets.pipeline import load,save,lines,read,name,sha,OUT
from .engine import train,predict,evaluate,dataset,require,GUIDES
from .service import server
ROOT=Path('models')
def fit(src,folder,threshold):
    require(not folder.exists(),'模型目录已存在，请使用新名称')
    require(.5<=threshold<=.99,'分数阈值应在 0.5 到 0.99 之间')
    m,e,parts=train(src,threshold)
    folder.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder.parent) as temp:
        work=Path(temp)/'model';work.mkdir()
        save(work/'model.json',m);save(work/'evaluation.json',e)
        sample=(parts['test'] or parts['validation'] or parts['train'])[0]
        save(work/'sample.json',dict(features=sample['features'],window_seconds=m['window_seconds']))
        lines(work/'predictions.jsonl',(dict(id=x['id'],split=s,truth=x['label'],**predict(m,x['features'])) for s in parts for x in parts[s]))
        text=['# SRE-AI-Lab · 分类评估','',('合成教学数据，仅演示流程。' if m['synthetic'] else '来源为实验室已复核窗口。'),
              '','训练类别 '+', '.join(m['classes'])+'，选用第 '+str(m['epoch'])+' 轮。','',
              '|集合|窗口数|准确率|Macro F1|多数类基线准确率|低分或缺失拒判|','|---|---:|---:|---:|---:|---:|']
        for k,v in e['metrics'].items():
            text.append('|%s|%d|%.4f|%.4f|%.4f|%d|'%(k,v['n'],v['accuracy'],v['macro_f1'],v['majority_accuracy'],v['abstentions']) if v else '|'+k+'|0|—|—|—|—|')
        text+=['','统计基于最高分分类，拒判另列。空集合不计分。完整混淆矩阵和各类指标见 evaluation.json。','']+e['warnings']
        (work/'report.md').write_text('\n'.join(text)+'\n')
        save(work/'checksums.json',{p.name:sha(p) for p in work.iterdir()})
        work.rename(folder)
    print((folder/'report.md').read_text(),folder)
def artifact(key):
    root=ROOT/name(key);checks=load(root/'checksums.json')
    for k in ('model.json','evaluation.json','sample.json'):
        require(checks[k]==sha(root/k),'模型文件不一致 '+k)
    return root,load(root/'model.json')
def diagnosis(m,src,dest):
    require(not dest.exists(),'报告目录已存在')
    meta=load(src/'manifest.json')
    require(meta['snapshot']==sha(src/'windows.jsonl'),'快照已改动')
    require(m['window_seconds']==meta['seconds'] and m['synthetic']==meta['synthetic'],'时间窗或合成/真实来源不匹配')
    rows=read(src/'windows.jsonl');answers=[]
    text=['# 窗口诊断 · 只读','',('合成样例，请勿用于值班。' if m['synthetic'] else '请按时间窗人工核对。'),'','已训练类别 '+', '.join(m['classes']),'','|UTC 起点|候选|最高分|有效特征覆盖|建议核查|','|---|---|---:|---:|---|']
    for row in rows:
        r=predict(m,row['features'])
        answers.append(dict(id=row['id'],experiment_id=row['experiment_id'],start_ms=row['start_ms'],end_ms=row['end_ms'],trace_ids=row['trace_ids'],**r))
        start=datetime.datetime.fromtimestamp(row['start_ms']/1000,datetime.timezone.utc).isoformat()
        text.append('|%s|%s|%.3f|%.1f%%|%s|'%(start,r['candidate'],max(r['scores'].values()),100*r['coverage'],r['check']))
    dest.mkdir(parents=True);lines(dest/'diagnoses.jsonl',answers)
    (dest/'report.md').write_text('\n'.join(text)+'\n')
    print(dest/'report.md')
def ops(model=None):
    from datasets.sources import get,QUERIES
    def fetch():
        c=http.client.HTTPConnection('127.0.0.1',9093,timeout=4)
        try:
            c.request('GET','/api/v2/alerts?active=true&silenced=false&inhibited=false')
            r=c.getresponse()
            require(r.status==200,'Alertmanager 不可用')
            return json.load(r)
        finally:c.close()
    out={'utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'metrics':{},'alerts':[],'missing':[]}
    if model:
        from .live import observe
        _,m=artifact(model)
        require(not m['synthetic'],'合成模型禁止参与在线诊断')
        env=dict(x.split('=',1) for x in Path('.env').read_text().splitlines() if x and not x.startswith('#'))
        out['window']=observe(m,int(env['WEBVIP']))
    try:
        for item in fetch():
            labels=item['labels'];job=labels.get('job','')
            key={'springboot':'app','mysql':'mysql','redis':'redis','nginx':'web'}.get(job,'unknown')
            out['alerts'].append(dict(alert=labels.get('alertname'),instance=labels.get('instance'),job=job,check=GUIDES[key]))
    except (OSError,ValueError,KeyError,http.client.HTTPException):out['missing'].append('alertmanager')
    for k,q in QUERIES.items():
        try:
            values=get('prometheus','/api/v1/query',{'query':q})
            if not values:raise ValueError()
            out['metrics'][k]=values[0]['value'][1]
        except (OSError,ValueError,KeyError,http.client.HTTPException):out['missing'].append(k)
    try:
        log=get('loki','/loki/api/v1/query',{'query':'sum(count_over_time({environment="sre10",service=~"app[12]|web[12]"} |~ "(?i)error|exception|timeout" [5m]))'})
        out['log_matches_5m']=log[0]['value'][1] if log else None
    except (OSError,ValueError,KeyError,http.client.HTTPException):out['missing'].append('loki')
    print(json.dumps(out,ensure_ascii=False,indent=2))
    require('window' in out or len(out['metrics']) or 'alertmanager' not in out['missing'] or 'loki' not in out['missing'],'无可用观测源')
def main(args):
    p=argparse.ArgumentParser(prog='./lab model');cmd=p.add_subparsers(dest='action',required=True)
    cmd.add_parser('ops').add_argument('--model');cmd.add_parser('list')
    for action in ['demo','train']:
        c=cmd.add_parser(action)
        if action=='train':c.add_argument('source',type=Path)
        c.add_argument('--name',default='demo',required=action=='train');c.add_argument('--threshold',type=float,default=.65)
    for action in ['evaluate','serve','predict','diagnose']:
        c=cmd.add_parser(action);c.add_argument('model')
        if action=='evaluate':c.add_argument('source',type=Path)
        if action=='serve':c.add_argument('--port',type=int,default=8090)
        if action=='predict':c.add_argument('input',type=Path)
        if action=='diagnose':c.add_argument('snapshot');c.add_argument('--name',required=True)
    a=p.parse_args(args)
    if a.action=='ops':return ops(a.model)
    if a.action=='list':
        for f in sorted(ROOT.glob('*/model.json')):print(f.parent.name,load(f)['classes'])
        return
    if a.action in ('train','demo'):
        return fit(a.source if a.action=='train' else Path('examples/demo-export.zip'),ROOT/name(a.name),a.threshold)
    root,m=artifact(a.model)
    if a.action=='evaluate':
        splits,meta,sha256=dataset(a.source)
        require(m['dataset_sha256']==sha256,'请提供训练时使用的原始数据集')
        print(json.dumps({k:evaluate(m,v) for k,v in splits.items()},ensure_ascii=False,indent=2))
    if a.action=='predict':
        item=load(a.input)
        require(set(item)=={'features','window_seconds'} and item['window_seconds']==m['window_seconds'],'请求时间窗或字段不符')
        print(json.dumps(predict(m,item['features']),ensure_ascii=False,indent=2))
    if a.action=='diagnose':return diagnosis(m,OUT/name(a.snapshot),Path('reports')/name(a.name))
    if a.action=='serve':
        require(1024<=a.port<=65535,'端口应为 1024 至 65535')
        with server(('127.0.0.1',a.port),root) as s:
            print('http://127.0.0.1:'+str(a.port),flush=True)
            try:s.serve_forever()
            except KeyboardInterrupt:return
