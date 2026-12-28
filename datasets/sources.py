"""Fixed loopback sources. Keep numeric summaries, never raw log lines or SQL."""
import json,math,re,http.client
from urllib.parse import urlencode
PORTS={'prometheus':9090,'loki':3100,'tempo':3200}
QUERIES={'app_up':'sum(up{job="springboot"})','web_up':'sum(nginx_up)','mysql_up':'sum(mysql_up)','redis_up':'sum(redis_up)','app_rps':'sum(lab:http_rps:rate2m)','lag_s':'max(mysql_slave_status_seconds_behind_master)'}
ID=re.compile('[a-f0-9]{32}')
def get(source,path,params=None):
    c=http.client.HTTPConnection('127.0.0.1',PORTS[source],timeout=5)
    try:
        c.request('GET',path+('?'+urlencode(params) if params else ''))
        r=c.getresponse()
        if r.status!=200:raise ValueError('HTTP '+str(r.status))
        data=r.read(8*1024*1024+1)
        if len(data)>8*1024*1024:raise ValueError('response too large')
        obj=json.loads(data)
        if source=='tempo':return obj
        if obj['status']!='success':raise ValueError('query failed')
        return obj['data']['result']
    finally:c.close()

def attrs(d):
    return {a['key']:a['value'].get('stringValue','') for a in d.get('attributes',[])}
def spans(obj,tid):
    seen=set()
    for b in obj.get('batches',obj.get('resourceSpans',[])):
        svc=attrs(b.get('resource',{})).get('service.name')
        if svc not in ('ruoyi-backend','ruoyi-nginx'):continue
        for scope in b.get('scopeSpans',b.get('instrumentationLibrarySpans',[])):
            for s in scope.get('spans',[]):
                key=s.get('spanId')
                if not key or key in seen:continue
                seen.add(key)
                a=attrs(s);db=a.get('db.system.name',a.get('db.system'))
                kind=db if db in ('mysql','redis') else ('web' if svc=='ruoyi-nginx' else 'java')
                start,end=int(s['startTimeUnixNano']),int(s['endTimeUnixNano'])
                if 0<start<=end:
                    yield {'trace_id':tid,'component':kind,'start_ms':start//1000000,'end_ms':end//1000000,'duration_ms':round((end-start)/1e6,3),'error':s.get('status',{}).get('code') in (2,'STATUS_CODE_ERROR')}
def collect(meta,requests,limit,offline):
    result={'metrics':[],'logs':[],'spans':[]}
    info={'mode':'offline' if offline else 'online','issues':[],'trace_attempts':0,'log_limit':3000}
    if offline:return result,info
    a,b=meta['start_ms'],meta['end_ms']
    errors=(KeyError,TypeError,ValueError,OSError,http.client.HTTPException,OverflowError,AttributeError)
    for k,q in QUERIES.items():
        try:
            series=get('prometheus','/api/v1/query_range',dict(query=q,start=a/1000,end=b/1000,step=10))
            if not series:info['issues'].append(k+':empty')
            for row in series:
                for ts,v in row['values']:
                    if math.isfinite(float(v)):result['metrics'].append(dict(at_ms=round(float(ts)*1000),metric=k,value=float(v)))
        except errors as e:info['issues'].append(k+':'+type(e).__name__)
    try:
        streams=get('loki','/loki/api/v1/query_range',dict(query='{environment="'+meta['environment']+'",service=~"app[12]|web[12]|mysql[123]|redis[123]|px[12]|sentinel[123]|orc[123]"}',start=a*1000000,end=b*1000000,limit=3000,direction='forward'))
        seen=set();count=0
        for row in streams:
            svc=row['stream']['service']
            if not re.fullmatch(r'(app|web|mysql|redis|px|sentinel|orc)[123]',svc):continue
            for pair in row['values']:
                ts,line=pair[:2];count+=1
                if (svc,ts,line) in seen:continue
                seen.add((svc,ts,line))
                err=bool(re.search(r'\b(error|fatal|exception|failed|timeout)\b|"status"\s*:\s*5\d\d',line,re.I))
                result['logs'].append(dict(at_ms=int(ts)//1000000,service=svc,error=err))
        if count>=3000:info['issues'].append('loki:limit')
        if not count:info['issues'].append('loki:empty')
    except errors as e:info['issues'].append('loki:'+type(e).__name__)
    ids=list(dict.fromkeys(r['trace_id'] for r in requests if ID.fullmatch(str(r.get('trace_id','')))))
    n=min(limit,len(ids));info.update(trace_candidates=len(ids),trace_attempts=n)
    for i in range(n):
        tid=ids[i*len(ids)//n]
        try:result['spans'].extend(spans(get('tempo','/api/traces/'+tid),tid))
        except errors as e:info['issues'].append('tempo:'+type(e).__name__)
    if not result['spans']:info['issues'].append('tempo:empty')
    return result,info
