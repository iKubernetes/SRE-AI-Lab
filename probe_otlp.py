"""Send one synthetic OTLP/HTTP span and confirm that Tempo can retrieve it."""
import json,secrets,sys,time,urllib.request as http,urllib.error

def probe(receiver,tempo):
    tid=secrets.token_hex(16)
    now=time.time_ns()
    span=dict(traceId=tid,spanId=secrets.token_hex(8),name='sre07-smoke',kind=2,startTimeUnixNano=str(now-1000000),endTimeUnixNano=str(now))
    payload=dict(resourceSpans=[dict(resource=dict(attributes=[dict(key='service.name',value=dict(stringValue='lab-smoke'))]),scopeSpans=[dict(spans=[span])])])
    req=http.Request(receiver+'/v1/traces',json.dumps(payload).encode(),{'Content-Type':'application/json'})
    with http.urlopen(req,timeout=6) as r:print('OTLP HTTP',r.status,tid)
    for _ in range(30):
        time.sleep(1)
        try:
            with http.urlopen(tempo+'/api/traces/'+tid,timeout=4) as r:data=json.load(r)
            if 'sre07-smoke' in str(data):
                print('Tempo OK',list(data));return
        except urllib.error.HTTPError as e:
            if e.code!=404:raise
    sys.exit('Tempo 未查到测试 Span')
if __name__=='__main__':probe(*sys.argv[1:])
