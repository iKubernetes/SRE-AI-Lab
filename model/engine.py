"""Deterministic multiclass logistic regression, trained and served using Python only."""
import math,statistics,hashlib,json,zipfile
from pathlib import Path
from collections import Counter

FIELDS=sorted('alerts_count alerts_firing app_rps app_up error_ratio java_span_ms lag_s logs_count logs_errors mysql_span_ms mysql_up p95_ms redis_span_ms redis_up requests web_span_ms web_up'.split())
LABELS=['normal','app','web','db','redis','mysql']
SPLITS=['train','validation','test']
GUIDES={
 'normal':'核对业务错误率与端到端延迟；正常候选不能排除短时故障。',
 'app':'检查两个 Spring Boot 实例的 up 指标、JVM 及应用日志，核对负载均衡分布。',
 'web':'核对 Web VIP 的唯一持有者、Nginx upstream 状态和 HTTP 5xx。',
 'db':'核对数据库 VIP、两个 ProxySQL 的主机组和连接池，检查路由规则是否一致。',
 'redis':'核对三个 Sentinel 返回的主节点、复制链路和切换时间，检查客户端重连。',
 'mysql':'对照 Orchestrator 拓扑、只读标记、GTID 与复制延迟，核实唯一写节点。',
 'unknown':'证据不足。补齐同一时间窗的指标和日志，核对未覆盖的故障类型。'}
def require(ok,msg):
    if not ok:raise ValueError(msg)
def digest(data):return hashlib.sha256(data).hexdigest()
def validate(f):
    require(isinstance(f,dict) and set(f)==set(FIELDS),'需提供完整 17 项特征，缺失值使用 null')
    for k,v in f.items():
        if v is None:continue
        require(type(v) in (float,int) and 0<=v<=1e15 and math.isfinite(v),'无效特征 '+k)
        if k=='error_ratio':require(v<=1,'error_ratio 超出范围')
    require(f['requests'] is not None and f['requests']>=1 and f['error_ratio'] is not None,'缺少请求数或失败比例')
def dataset(src):
    src=Path(src)
    if src.is_dir():
        def read(n):return (src/n).read_bytes()
    else:
        require(zipfile.is_zipfile(src),'输入应为 V0.9 导出目录或 ZIP')
        def read(n):
            with zipfile.ZipFile(src) as z:
                require(z.getinfo(n).file_size<=128*1024*1024,'成员文件过大')
                return z.read(n)
    raw=read('manifest.json');meta=json.loads(raw)
    require(meta['schema']=='0.9' and sorted(meta['features'])==FIELDS and type(meta['synthetic'])==bool,'不兼容的导出清单')
    def rows(n):
        data=read(n+'.jsonl')
        require(digest(data)==meta['sha256'][n+'.jsonl'],n+' 文件摘要不一致')
        return [json.loads(x) for x in data.splitlines() if x.strip()]
    idx=rows('index');groups={x['id']:x['experiment_id'] for x in idx}
    require(len(groups)==len(idx),'索引重复')
    seen=set();splits={}
    for split in SPLITS:
        batch=splits[split]=rows(split)
        require(len(batch)==meta['splits'][split]['size'],'行数不匹配')
        for row in batch:
            key=row['id']
            require(key not in seen and meta['groups'][groups[key]]==split,'样本重复或跨集合泄漏')
            seen.add(key);validate(row['features']);require(row['label'] in LABELS,'非法标签')
    require(seen==set(groups),'索引与样本不一致')
    require(len(set(r['label'] for r in splits['train']))>=2,'训练集至少需要两类，请增加已复核实验')
    return splits,meta,digest(raw)

def vector(model,f):
    return [1.]+[max(-8.,min(8.,((f[k] if f[k] is not None else p['median'])-p['mean'])/p['std'])) for k,p in model['scale'].items()]
def probs(weights,x):
    z=[sum(u*v for u,v in zip(w,x)) for w in weights]
    a=max(z);p=[math.exp(v-a) for v in z];s=sum(p)
    return [v/s for v in p]
def predict(m,f):
    validate(f)
    x=vector(m,f);w=m['weights'];p=probs(w,x)
    i,j=sorted(range(len(p)),key=p.__getitem__,reverse=True)[:2]
    share=sum(f[k] is not None for k in m['scale'])/len(m['scale'])
    label=m['classes'][i] if p[i]>=m['threshold'] and share>=.5 else 'unknown'
    impact=[dict(feature=k,value=f[k],contribution=round((w[i][n]-w[j][n])*x[n],5)) for n,k in enumerate(m['scale'],1) if f[k] is not None]
    return dict(candidate=label,top=m['classes'][i],runner_up=m['classes'][j],scores=dict(zip(m['classes'],[round(a,6) for a in p])),
                coverage=round(share,4),synthetic=m['synthetic'],evidence=sorted(impact,key=lambda a:-abs(a['contribution']))[:4],
                check=GUIDES[label],untrained=[k for k in LABELS if k not in m['classes']])
def evaluate(m,rows):
    if not rows:return None
    classes=sorted(set(m['classes'])|{r['label'] for r in rows})
    cm={k:{j:0 for j in classes} for k in classes};abstain=0
    for r in rows:
        a=predict(m,r['features']);cm[r['label']][a['top']]+=1
        abstain+=a['candidate']=='unknown'
    scores={}
    for k in classes:
        tp=cm[k][k];n=sum(cm[k].values());pred=sum(v[k] for v in cm.values())
        scores[k]=dict(precision=tp/max(1,pred),recall=tp/max(1,n),f1=2*tp/max(1,n+pred),support=n)
    return dict(n=len(rows),accuracy=sum(cm[k][k] for k in classes)/len(rows),macro_f1=statistics.mean(v['f1'] for v in scores.values()),abstentions=abstain,per_class=scores,confusion=cm,
                majority_accuracy=sum(r['label']==m['majority'] for r in rows)/len(rows))
def train(src,threshold=.65):
    splits,meta,sha=dataset(src);rows=splits['train'];freq=Counter(r['label'] for r in rows)
    classes=sorted(freq);K=len(classes);scale={}
    for k in FIELDS:
        vs=[r['features'][k] for r in rows if r['features'][k] is not None]
        if not vs or max(vs)==min(vs):continue
        med=statistics.median(vs);vs+= [med]*(len(rows)-len(vs))
        scale[k]=dict(median=med,mean=statistics.mean(vs),std=statistics.pstdev(vs))
    require(scale,'训练集没有可区分的数值特征')
    m=dict(version='1.0',algorithm='softmax-l2',dataset_sha256=sha,synthetic=meta['synthetic'],classes=classes,
           window_seconds=meta['window_seconds'],scale=scale,majority=freq.most_common(1)[0][0],threshold=threshold)
    samples=[(vector(m,r['features']),classes.index(r['label']),1/(K*freq[r['label']])) for r in rows]
    val=[(vector(m,r['features']),classes.index(r['label'])) for r in splits['validation'] if r['label'] in classes]
    width=len(scale)+1;weights=[[0.]*width for _ in classes];best=math.inf;curve=[]
    for epoch in range(1,201):
        grad=[[0.]*width for _ in classes];loss=0
        for x,y,factor in samples:
            p=probs(weights,x);loss-=factor*math.log(max(1e-15,p[y]))
            for c,g in enumerate(grad):
                d=factor*(p[c]-int(c==y))
                for n,v in enumerate(x):g[n]+=d*v
        for w,g in zip(weights,grad):
            for n,v in enumerate(g):w[n]-=.12*(v+(.01*w[n] if n else 0))
        if epoch%5:continue
        score=-statistics.mean(math.log(max(1e-15,probs(weights,x)[y])) for x,y in val) if val else None
        curve.append(dict(epoch=epoch,train_loss=loss,validation_loss=score))
        if score is None or score<best:
            best=score;m.update(epoch=epoch,weights=[w[:] for w in weights])
    metrics={s:evaluate(m,splits[s]) for s in SPLITS}
    return m,dict(metrics=metrics,curve=curve,validation_used=len(val),warnings=meta['warnings'],dataset_sha256=sha),splits
