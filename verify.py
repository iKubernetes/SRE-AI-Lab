import sys,json,urllib.request as http,urllib.parse as parse,time
def get(port,path):
    with http.urlopen('http://127.0.0.1:'+port+path,timeout=10) as r:
        return r.headers,r.read()
def check(ok,info):
    if not ok: raise SystemExit('FAIL '+str(info))
    print('OK',info)
for i,p in enumerate(sys.argv[1:],1):
    check(b'<html' in get(p,'/')[1].lower(),'Vue '+p)
    nodes=set()
    for _ in range(8):
        h,b=get(p,'/prod-api/captchaImage')
        if json.loads(b)['code']!=200 or h.get('X-Web')!='web'+str(i): raise SystemExit('API error')
        nodes.add(h['X-Backend'].split(', ')[-1])
    check(len(nodes)==2,(p,nodes))
get('3000','/api/health')
get('9093','/-/ready')
targets=json.loads(get('9090','/api/v1/targets')[1])['data']['activeTargets']
bad=[t['scrapeUrl']+' '+t['lastError'] for t in targets if t['health']!='up']
check(len(targets)>=15 and not bad,('targets',len(targets),bad))
for expr in ['mysql_up','redis_up','nginx_up','jvm_memory_used_bytes']:
    rows=json.loads(get('9090','/api/v1/query?query='+expr)[1])['data']['result']
    check(len(rows)>=(3 if expr in ("mysql_up","redis_up") else 2) and all(float(r['value'][1])==1 for r in rows if expr.endswith('_up')),expr)
for service in ['web1','web2','app1','app2']:
    q=parse.urlencode(dict(query='{service="'+service+'"}',limit=1))
    for _ in range(15):
        if json.loads(get('3100','/loki/api/v1/query_range?'+q)[1])['data']['result']: break
        time.sleep(2)
    else: raise SystemExit('Loki missing '+service)
    print('OK Loki',service)
