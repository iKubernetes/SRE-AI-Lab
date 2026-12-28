"""Check a single request across the Web VIP, Tempo and Loki."""
import json,re,sys,time
from urllib import parse,request,error

def get(url):
    with request.urlopen(url, timeout=6) as r:
        return r.headers,json.load(r)

def atts(item):
    return {x['key']:x['value'].get('stringValue','') for x in item.get('attributes',[])}

def evidence(data):
    found=set()
    web_ids=set()
    app_parents=set()
    for batch in data.get('batches',data.get('resourceSpans',[])):
        name=atts(batch.get('resource',{})).get('service.name')
        for scope in batch.get('scopeSpans',batch.get('instrumentationLibrarySpans',[])):
            for span in scope.get('spans',[]):
                if span.get('status',{}).get('code') in (2,'STATUS_CODE_ERROR'):continue
                if name=='ruoyi-nginx' and span.get('spanId'):
                    web_ids.add(span['spanId']);found.add('nginx')
                if name!='ruoyi-backend':continue
                if span.get('kind') in ('SPAN_KIND_SERVER',2,'2'):
                    app_parents.add(span.get('parentSpanId'));found.add('java')
                a=atts(span)
                system=a.get('db.system.name') or a.get('db.system')
                if system in ('mysql','redis'):found.add(system)
    if web_ids & app_parents:found.add('parent')
    return found

def logs(data,tid,rid):
    found=set()
    for stream in data['data']['result']:
        if any(tid in line and rid in line for _,line in stream['values']):
            name=stream['stream'].get('service','')
            if name in ('web1','web2'):found.add('web-log')
            if name in ('app1','app2'):found.add('app-log')
    return found

def verify(port):
    headers,body=get('http://127.0.0.1:'+port+'/prod-api/lab/trace')
    tid=headers.get('X-Trace-ID','');rid=headers.get('X-Request-ID','')
    if body.get('code')!=200 or not all(re.fullmatch('[0-9a-f]{32}',s) and int(s,16) for s in (tid,rid)):
        raise RuntimeError('探针失败或响应头缺少有效的 X-Trace-ID / X-Request-ID')
    print('trace_id='+tid,'request_id='+rid,flush=True)
    target={'nginx','parent','java','mysql','redis','web-log','app-log'}
    seen=set();end=time.monotonic()+90;last={}
    query=parse.urlencode({'query':'{environment="sre07"} |= "'+tid+'"','limit':100})
    while time.monotonic()<end:
        for name,url,fn in [
            ('Tempo','http://127.0.0.1:3200/api/traces/'+tid,evidence),
            ('Loki','http://127.0.0.1:3100/loki/api/v1/query_range?'+query,lambda d:logs(d,tid,rid))]:
            try:
                seen.update(fn(get(url)[1]));last.pop(name,None)
            except (OSError,ValueError,KeyError) as exc:last[name]=str(exc)
        if target<=seen:
            print('OK',sorted(seen));return
        time.sleep(2)
    raise RuntimeError('缺失 '+str(sorted(target-seen))+' '+str(last))

if __name__=='__main__':
    try:verify(sys.argv[1])
    except (OSError,ValueError,RuntimeError) as exc:sys.exit('FAIL '+str(exc))
